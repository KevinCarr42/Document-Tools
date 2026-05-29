import os

from azure.ai.translation.document import SingleDocumentTranslationClient
from azure.core.credentials import AzureKeyCredential
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv(override=True)


def get_azure_client():
    return OpenAI(
        base_url=os.getenv('AZURE_OPENAI_ENDPOINT'),
        api_key=os.getenv('AZURE_API_KEY')
    )


# Chat

class LLMTruncatedError(RuntimeError):
    """Raised when the model's response was cut off before completion."""


def _truncation_message(reason):
    if reason == "content_filter":
        return (
            f"Response stopped by the Azure content filter (reason: {reason}). "
            f"This is not a token-limit or quota issue, so raising max_output_tokens "
            f"or quota will not help. The filter flagged either the input or the "
            f"generated output; on scientific or clinical text this is usually a false "
            f"positive. Try proofreading a smaller section to locate the trigger, or "
            f"request a modified content filter for your Azure deployment."
        )
    return (
        f"Response truncated before completion (reason: {reason}). "
        f"Increase max_output_tokens or shorten the input."
    )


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
        response = client.responses.create(**kwargs)
        if getattr(response, "status", None) == "incomplete":
            details = getattr(response, "incomplete_details", None)
            reason = getattr(details, "reason", "unknown") if details is not None else "unknown"
            raise LLMTruncatedError(_truncation_message(reason))
        return response.output_text
    
    messages = []
    if system is not None:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": msg})
    completion_kwargs = {"model": model, "messages": messages}
    if max_output_tokens is not None:
        completion_kwargs["max_tokens"] = max_output_tokens
    response = client.chat.completions.create(**completion_kwargs)
    finish_reason = getattr(response.choices[0], "finish_reason", None)
    if finish_reason in ("length", "content_filter"):
        raise LLMTruncatedError(_truncation_message(finish_reason))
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
