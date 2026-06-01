import datetime
import json
import logging
import os
from pathlib import Path

from azure.ai.translation.document import SingleDocumentTranslationClient
from azure.core.credentials import AzureKeyCredential
from dotenv import load_dotenv
from openai import BadRequestError, OpenAI

load_dotenv(override=True)

logger = logging.getLogger("doc_tools.helpers")

# Content-filter blocks that don't surface categories inline are dumped here in
# full (response payload + the input that triggered them) so the trigger can be
# inspected after the fact. Gitignored.
_DUMP_DIR = Path(__file__).resolve().parent.parent / "logs"


def get_azure_client():
    return OpenAI(
        base_url=os.getenv('AZURE_OPENAI_ENDPOINT'),
        api_key=os.getenv('AZURE_API_KEY')
    )


# Chat

class LLMTruncatedError(RuntimeError):
    """Raised when the model's response was cut off before completion."""
    
    def __init__(self, message, reason=None):
        super().__init__(message)
        self.reason = reason


def _truncation_message(reason, detail=""):
    if reason == "content_filter":
        message = (
            f"Response stopped by the Azure content filter (reason: {reason}). "
            f"The filter flagged either the input or the generated output; "
            f"on scientific or clinical text this is usually a false positive, and "
            f"increasing the output token limit will not help. "
            f"Try proofreading a smaller section to locate the trigger, or "
            f"request a modified content filter for your Azure deployment."
        )
        if detail:
            message += f" Flagged categories: {detail}."
        return message
    return (
        f"Response truncated before completion (reason: {reason}). "
        f"Increase max_output_tokens or shorten the input."
    )


def _as_plain(obj):
    # Azure attaches content-filter results as either plain dicts or pydantic
    # models depending on the API path; normalise both to a dict.
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    return None


def _format_filter_results(results):
    # results: {"hate": {"filtered": bool, "severity": str}, ...}
    results = _as_plain(results)
    if not results:
        return ""
    flagged = []
    for category, info in results.items():
        info = _as_plain(info) if not isinstance(info, (bool, dict)) else info
        if isinstance(info, dict):
            if info.get("filtered") or info.get("detected"):
                flagged.append(f"{category}={info.get('severity') or 'detected'}")
        elif info:
            flagged.append(category)
    return ", ".join(sorted(flagged))


def _response_filter_detail(response):
    # Categories Azure flagged on a completed-but-filtered response: the output
    # itself, plus any per-prompt results it reports.
    parts = []
    choices = getattr(response, "choices", None) or []
    if choices:
        output_detail = _format_filter_results(getattr(choices[0], "content_filter_results", None))
        if output_detail:
            parts.append(f"output: {output_detail}")
    for entry in getattr(response, "prompt_filter_results", None) or []:
        entry = _as_plain(entry) or {}
        prompt_detail = _format_filter_results(entry.get("content_filter_results"))
        if prompt_detail:
            parts.append(f"prompt: {prompt_detail}")
    return "; ".join(parts)


def _badrequest_filter_detail(error):
    # When the prompt is rejected outright, Azure returns a 400 whose body
    # carries the flagged categories under error.innererror.content_filter_result.
    body = _as_plain(getattr(error, "body", None)) or {}
    inner = (body.get("error") or {}).get("innererror") or {}
    return _format_filter_results(inner.get("content_filter_result"))


def _is_content_filter_error(error):
    body = _as_plain(getattr(error, "body", None)) or {}
    return (body.get("error") or {}).get("code") == "content_filter"


def _payload(obj):
    # A response object exposes its data via model_dump(); a BadRequestError
    # carries it on .body. Normalise either to a plain dict for scanning/dumping.
    body = getattr(obj, "body", None)
    if body is not None:
        plain = _as_plain(body)
        if plain is not None:
            return plain
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    return {}


def _deep_filter_detail(payload):
    # The Responses API buries content-filter results in shapes we don't
    # special-case, so walk the whole payload for any category block (a dict
    # whose entries carry "filtered"/"detected" + "severity").
    found = {}
    
    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if isinstance(value, dict) and ("filtered" in value or "detected" in value):
                    if value.get("filtered") or value.get("detected"):
                        found[key] = value.get("severity") or "detected"
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)
    
    walk(payload)
    return ", ".join(f"{category}={severity}" for category, severity in sorted(found.items()))


def _content_filter_detail(obj):
    # Targeted reads first (chat.completions, prompt-side 400, test fakes), then
    # a deep scan of the serialized payload as a fallback for the Responses API.
    detail = _response_filter_detail(obj) or _badrequest_filter_detail(obj)
    if detail:
        return detail
    return _deep_filter_detail(_payload(obj))


def _dump_filter_payload(payload):
    _DUMP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    path = _DUMP_DIR / f"content_filter_{stamp}.json"
    path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    return path


def _raise_content_filter(reason, obj, request_input=None):
    response_payload = _payload(obj)
    detail = _content_filter_detail(obj)
    dump_path = None
    if response_payload:
        dump_path = _dump_filter_payload({
            "reason": reason,
            "flagged_categories": detail,
            "input": request_input,
            "response": response_payload,
        })
    logger.warning(
        f"[content_filter] {detail or 'no categories returned in payload'}"
        + (f"; raw response saved to {dump_path}" if dump_path is not None else "")
    )
    message = _truncation_message(reason, detail)
    if dump_path is not None:
        message += f" Raw filter response saved to {dump_path}."
    raise LLMTruncatedError(message, reason=reason)


def _request(call):
    # Translate Azure's prompt-side content-filter rejection (a 400) into the
    # same LLMTruncatedError as an output-side block; let every other error pass.
    try:
        return call()
    except BadRequestError as error:
        if _is_content_filter_error(error):
            _raise_content_filter("content_filter", error)
        raise


# Registry of named models. Each entry maps a short name to the deployed model
# id and the API path it must use: codex=True routes through /responses
# (gpt-4.1 and the codex-tuned models); codex=False routes through
# /chat/completions. Add new models here rather than minting another wrapper.
MODELS = {
    "gpt-4.1": {"model": "gpt-4.1", "codex": True},
    "gpt-mini": {"model": "gpt-4.1-mini", "codex": False},
    "gpt-codex": {"model": "gpt-5.3-codex", "codex": True},
}


def chat_with(name, msg, system=None, max_output_tokens=None):
    config = MODELS[name]
    return chat(
        msg,
        model=config["model"],
        codex=config["codex"],
        system=system,
        max_output_tokens=max_output_tokens,
    )


def chat(msg, model, codex=False, system=None, max_output_tokens=None):
    client = get_azure_client()
    
    if codex:
        kwargs = {"model": model, "input": msg}
        if system is not None:
            kwargs["instructions"] = system
        if max_output_tokens is not None:
            kwargs["max_output_tokens"] = max_output_tokens
        response = _request(lambda: client.responses.create(**kwargs))
        if getattr(response, "status", None) == "incomplete":
            details = getattr(response, "incomplete_details", None)
            reason = getattr(details, "reason", "unknown") if details is not None else "unknown"
            if reason == "content_filter":
                _raise_content_filter(reason, response, request_input=msg)
            raise LLMTruncatedError(_truncation_message(reason), reason=reason)
        return response.output_text
    
    messages = []
    if system is not None:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": msg})
    completion_kwargs = {"model": model, "messages": messages}
    if max_output_tokens is not None:
        completion_kwargs["max_tokens"] = max_output_tokens
    response = _request(lambda: client.chat.completions.create(**completion_kwargs))
    finish_reason = getattr(response.choices[0], "finish_reason", None)
    if finish_reason == "content_filter":
        _raise_content_filter(finish_reason, response, request_input=msg)
    if finish_reason == "length":
        raise LLMTruncatedError(_truncation_message(finish_reason), reason=finish_reason)
    return response.choices[0].message.content


# Translation

def get_translator_client():
    return SingleDocumentTranslationClient(
        os.getenv('AZURE_TRANSLATOR_ENDPOINT'),
        AzureKeyCredential(os.getenv('AZURE_TRANSLATOR_API_KEY'))
    )


# limits as of 2026-05-01
# https://learn.microsoft.com/en-us/azure/ai-services/translator/service-limit
MAX_MB_SYNCHRONOUS = 10
MAX_MB_BATCH = 40
SYNC_DOCUMENT_TRANSLATION_MAX_BYTES = MAX_MB_SYNCHRONOUS * 1024 * 1024

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def translate_document_bytes(data, source_language="en", filename="document.docx", content_type=DOCX_MIME):
    size = len(data)
    if size > SYNC_DOCUMENT_TRANSLATION_MAX_BYTES:
        raise NotImplementedError(
            f"document is {size / 1024 / 1024:.1f} MB; "
            f"SingleDocumentTranslationClient caps at {MAX_MB_SYNCHRONOUS} MB. "
            f"Use the async batch client for larger files (up to {MAX_MB_BATCH} MB)."
        )
    
    if source_language.lower() == "en":
        target_language = "fr"
    elif source_language.lower() == "fr":
        target_language = "en"
    else:
        raise ValueError("Unsupported language.")
    
    client = get_translator_client()
    response = client.translate(
        target_language=target_language,
        body={"document": (filename, data, content_type)}
    )
    return bytes(response)


def translate_document(file_path, input_language="en"):
    with open(file_path, "rb") as f:
        data = f.read()
    translated = translate_document_bytes(
        data,
        source_language=input_language,
        filename=file_path.name,
    )
    output_file_path = file_path.with_stem(f"{file_path.stem}_translated")
    with open(output_file_path, "wb") as f:
        f.write(translated)
