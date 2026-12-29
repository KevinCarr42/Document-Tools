import contextlib
import contextvars
import datetime
import hashlib
import json
import logging
import os
import re
import time
import zipfile
from pathlib import Path

from azure.ai.translation.document import SingleDocumentTranslationClient
from azure.core.credentials import AzureKeyCredential
from dotenv import load_dotenv
from openai import APIError, BadRequestError, OpenAI

from src.repositories import AppSettingRepository, ModelAssignmentRepository, RunRepository

load_dotenv(override=True)

logger = logging.getLogger("doc_tools.helpers")

# Content-filter blocks that don't surface categories inline are dumped here in
# full (response payload + the input that triggered them) so the trigger can be
# inspected after the fact. Gitignored.
_DUMP_DIR = Path(__file__).resolve().parent.parent / "logs"

# Per-call usage log (JSONL, one line per LLM call) for cost tracking and model
# evaluation. Off unless LLM_USAGE_LOG names a file (relative paths resolve from
# the repo root). LLM_LOG_RUN tags every line with a free-text run label, and
# llm_log_context() adds document/step/chunk/iteration fields from the caller.
_LOG_CONTEXT = contextvars.ContextVar("llm_log_context", default={})

# Token and cost totals for the run in progress (see track_run), summed over
# every LLM call it makes so the whole run is written to the runs table as one row.
_RUN_TOTALS = contextvars.ContextVar("llm_run_totals", default=None)


@contextlib.contextmanager
def llm_log_context(**fields):
    token = _LOG_CONTEXT.set({**_LOG_CONTEXT.get(), **fields})
    try:
        yield
    finally:
        _LOG_CONTEXT.reset(token)


def document_fingerprint(data):
    return hashlib.sha256(data).hexdigest()[:12]


def _usage_counts(response):
    # Responses API and Chat Completions name the same counts differently. Output
    # tokens already include reasoning tokens, and cached tokens are a subset of
    # input tokens, so neither should be added on top when costing a call.
    usage = getattr(response, "usage", None)
    if usage is None:
        return {}
    if hasattr(usage, "input_tokens"):
        input_details = getattr(usage, "input_tokens_details", None)
        output_details = getattr(usage, "output_tokens_details", None)
        return {
            "input_tokens": usage.input_tokens,
            "cached_input_tokens": getattr(input_details, "cached_tokens", 0) or 0,
            "output_tokens": usage.output_tokens,
            "reasoning_tokens": getattr(output_details, "reasoning_tokens", 0) or 0,
        }
    input_details = getattr(usage, "prompt_tokens_details", None)
    output_details = getattr(usage, "completion_tokens_details", None)
    return {
        "input_tokens": usage.prompt_tokens,
        "cached_input_tokens": getattr(input_details, "cached_tokens", 0) or 0,
        "output_tokens": usage.completion_tokens,
        "reasoning_tokens": getattr(output_details, "reasoning_tokens", 0) or 0,
    }


@contextlib.contextmanager
def track_run(task, db_path, model_mode=None, usage_id=None, instruction=None):
    totals = {"calls": 0, "models": [], "input_tokens": 0, "cached_input_tokens": 0,
              "output_tokens": 0, "cost_cad": 0.0}
    token = _RUN_TOTALS.set(totals)
    status = "failed"
    try:
        yield totals
        status = "ok"
    finally:
        _RUN_TOTALS.reset(token)
        if totals["calls"]:
            RunRepository(str(db_path)).record(task, model_mode, usage_id, status, totals, instruction)


def _add_to_run_totals(response):
    totals = _RUN_TOTALS.get()
    if totals is None:
        return
    counts = _usage_counts(response)
    if not counts:
        return
    model_key = _LOG_CONTEXT.get().get("model_key")
    totals["calls"] += 1
    totals["input_tokens"] += counts["input_tokens"]
    totals["cached_input_tokens"] += counts["cached_input_tokens"]
    totals["output_tokens"] += counts["output_tokens"]
    totals["cost_cad"] += call_cost(model_key, counts)
    if model_key is not None and model_key not in totals["models"]:
        totals["models"].append(model_key)


def _log_llm_call(record, status, response=None):
    if response is not None:
        _add_to_run_totals(response)
    log_setting = os.getenv("LLM_USAGE_LOG")
    if not log_setting:
        return
    log_path = Path(log_setting)
    if not log_path.is_absolute():
        log_path = _DUMP_DIR.parent / log_path
    entry = {
        "timestamp": datetime.datetime.now().isoformat(timespec="milliseconds"),
        "run": os.getenv("LLM_LOG_RUN"),
        **_LOG_CONTEXT.get(),
        **record,
        "status": status,
    }
    if response is not None:
        entry["response_model"] = getattr(response, "model", None)
        entry.update(_usage_counts(response))
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as log_file:
        log_file.write(json.dumps(entry, default=str) + "\n")


def log_llm_event(status, **fields):
    # For outcomes only the caller can see, e.g. a response that failed to parse.
    _log_llm_call(fields, status)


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


def _timed_request(call, record):
    started = time.perf_counter()
    try:
        response = _request(call)
    except (LLMTruncatedError, APIError) as error:
        record["latency_seconds"] = round(time.perf_counter() - started, 3)
        _log_llm_call(record, getattr(error, "reason", None) or type(error).__name__)
        raise
    record["latency_seconds"] = round(time.perf_counter() - started, 3)
    return response


# Registry of named models. Each entry maps a short name to the deployed model
# id, its tier, and the API path it must use: codex=True routes through
# /responses; codex=False routes through
# /chat/completions. Add new models here rather than minting another wrapper.
#
# The GPT-6 entries are reasoning models, so they go through /responses (Chat
# Completions rejects max_tokens for them). Reasoning effort is a per-request
# parameter, not a deployment setting: one Azure deployment serves every effort
# level, so each (model, effort) pair under evaluation is its own entry here.
# Each tier is one deployment on the shared resource; its name comes from
# AZURE_OPENAI_<TIER> in .env so it can match whatever was created in Azure.
TIERS = ("MINI", "STANDARD", "ADVANCED", "MAX")
_MINI = os.getenv("AZURE_OPENAI_MINI") or "gpt-6-luna"
_STANDARD = os.getenv("AZURE_OPENAI_STANDARD") or "gpt-6.1-terra"
_ADVANCED = os.getenv("AZURE_OPENAI_ADVANCED") or "gpt-6.1-sol"
_MAX = os.getenv("AZURE_OPENAI_MAX") or "gpt-6-astra"

#
# "prices" are CAD list prices per 1M tokens (input, cached input, output),
# Canada East Global Standard, short context, from AzureCostCalculator/prices.js
# (retrieved 2026-10-26; Terra is converted from OpenAI's USD list price). They
# must be updated by hand when Azure changes them.
MODELS = {
    "gpt-6-luna-low": {"model": _MINI, "tier": "MINI", "codex": True, "reasoning_effort": "low",
                       "prices": (0.142, 0.015, 0.709)},
    "gpt-6.1-terra-low": {"model": _STANDARD, "tier": "STANDARD", "codex": True, "reasoning_effort": "low",
                          "prices": (1.42, 0.07, 7.08)},
    "gpt-6.1-sol-low": {"model": _ADVANCED, "tier": "ADVANCED", "codex": True, "reasoning_effort": "low",
                        "prices": (2.84, 0.15, 14.17)},
    "gpt-6.1-sol-medium": {"model": _ADVANCED, "tier": "ADVANCED", "codex": True, "reasoning_effort": "medium",
                           "prices": (2.84, 0.15, 14.17)},
    "gpt-6-astra-medium": {"model": _MAX, "tier": "MAX", "codex": True, "reasoning_effort": "medium",
                           "prices": (14.17, 1.42, 70.83)},
}

# Fallback for direct chat calls that name no model; tasks fall back to
# TASK_DEFAULTS instead. The CLIs take --model to run one registry entry for
# every task. NO_LLM selects the proofreader's no-LLM baseline (deterministic
# passes only) and is deliberately not a registry entry.
DEFAULT_MODEL = "gpt-6-luna-low"
NO_LLM = "none"

# Every place a model is called, each assignable to its own model. Calls made
# from the same function share a task (e.g. the summary's first pass and its
# refinements; the lexical checklist's body and table-cell tracks).
MODEL_TASKS = (
    "proofread_translation",
    "proofread_target_only",
    "lexical_checklist",
    "summary",
    "format",
)

# Each task has a fast and a high-quality model, one of which is its default.
MODEL_MODES = ("fast", "high")

# Used until a task is saved in Settings > Models. Picked by the model
# evaluation (docs/eval_reports/07_final_report.md): Terra proofreads by
# default with Sol (low) as the high-quality option; Astra summarizes by
# default with Sol (low) as the lower-cost option.
_PROOFREAD_DEFAULTS = {"fast_model": "gpt-6.1-terra-low", "high_model": "gpt-6.1-sol-low", "default_mode": "fast"}
TASK_DEFAULTS = {
    "proofread_translation": _PROOFREAD_DEFAULTS,
    "proofread_target_only": _PROOFREAD_DEFAULTS,
    "lexical_checklist": _PROOFREAD_DEFAULTS,
    "summary": {"fast_model": "gpt-6.1-sol-low", "high_model": "gpt-6-astra-medium", "default_mode": "high"},
    # Not evaluated: the formatting questions are short and narrow, so they
    # start on the proofreading models.
    "format": _PROOFREAD_DEFAULTS,
}


# A refinement can explicitly escalate to the most capable model. It is never
# the automatic choice: the evaluation found Astra no better than Sol (low) at
# proofreading, for up to 5 times the cost.
REFINE_ESCALATION_MODEL = "gpt-6-astra-medium"


def task_assignment(task, db_path):
    assignment = ModelAssignmentRepository(str(db_path)).get(task)
    if assignment is None:
        return dict(TASK_DEFAULTS[task])
    return assignment


# Low data mode (Settings, admin) runs every task on one cheap model, with a
# single proofreading pass. Settings > Models picks that model.
def low_data_mode(db_path):
    return AppSettingRepository(str(db_path)).get("low_data_mode") == "yes"


def low_data_model(db_path):
    model_name = AppSettingRepository(str(db_path)).get("low_data_model")
    if model_name in MODELS:
        return model_name
    return DEFAULT_MODEL


# The assignment a run actually uses: the saved one, or the low data model in
# both modes while low data mode is on.
def active_task_assignment(task, db_path):
    if low_data_mode(db_path):
        model_name = low_data_model(db_path)
        return {"fast_model": model_name, "high_model": model_name, "default_mode": "fast"}
    return task_assignment(task, db_path)


def task_model(task, db_path, mode=None):
    assignment = active_task_assignment(task, db_path)
    if mode is None:
        mode = assignment["default_mode"]
    model_name = assignment[f"{mode}_model"]
    if model_name in MODELS:
        return model_name
    return TASK_DEFAULTS[task][f"{mode}_model"]


# Cost

# The account pays this fraction of list price: every meter on the Azure bill
# of 2026-11-03 was 0.766 times the list-price cost of the logged tokens
# (docs/eval_reports/MODEL_EVALUATION_TEST_PLAN.md).
BILLED_PRICE_FACTOR = 0.766

# Whole-run tokens per word of the uploaded document (input, output), measured
# on the Tier 2 full-document runs of 2026-11-04 (logs/llm_usage.jsonl) with
# words counted by count_docx_words: the default translation workflow for
# proofreading (between Terra and Sol (low)) at the default 3 passes, and the
# summary. Output varies with how much each model rewrites, so an estimate is
# only approximate.
TOKENS_PER_WORD = {
    "proofread": (14.3, 4.4),
    "summary": (1.3, 0.035),
}

# Share of the 3-pass proofreading cost spent with 1, 2, and 3 passes, from the
# same runs. Later passes cost less but not much less: each pass re-sends the
# whole chunk, and most chunks were still making edits at pass 3. Beyond pass 3
# nothing was measured, so each further pass is guessed at LATER_PASS_DECAY
# times the one before (pass 3 cost about 0.7 times pass 2).
PASS_COST_FACTORS = (0.65, 0.86, 1.0)
LATER_PASS_DECAY = 0.7

# Above this estimated cost (CAD) a page warns before running.
COST_WARNING_THRESHOLD = float(os.getenv("COST_WARNING_THRESHOLD") or 1.0)


def call_cost(model_key, counts):
    config = MODELS.get(model_key)
    if config is None:
        return 0.0
    input_price, cached_price, output_price = config["prices"]
    uncached_tokens = counts["input_tokens"] - counts["cached_input_tokens"]
    list_cost = (uncached_tokens * input_price
                 + counts["cached_input_tokens"] * cached_price
                 + counts["output_tokens"] * output_price) / 1_000_000
    return list_cost * BILLED_PRICE_FACTOR


def pass_cost_factor(passes):
    if passes <= len(PASS_COST_FACTORS):
        return PASS_COST_FACTORS[passes - 1]
    pass_share = PASS_COST_FACTORS[-1] - PASS_COST_FACTORS[-2]
    factor = PASS_COST_FACTORS[-1]
    for _ in range(passes - len(PASS_COST_FACTORS)):
        pass_share *= LATER_PASS_DECAY
        factor += pass_share
    return factor


def estimate_cost(run_task, model_key, words, passes=None):
    input_per_word, output_per_word = TOKENS_PER_WORD[run_task]
    counts = {
        "input_tokens": words * input_per_word,
        "cached_input_tokens": 0,
        "output_tokens": words * output_per_word,
    }
    cost = call_cost(model_key, counts)
    if passes is not None:
        cost *= pass_cost_factor(passes)
    return cost


def docx_body_text(source):
    # Reads only the body XML, so it stays cheap for uploads full of images.
    # Tags inside a paragraph are dropped without a space because Word splits
    # one word across several runs.
    if not zipfile.is_zipfile(source):
        return None
    with zipfile.ZipFile(source) as archive:
        if "word/document.xml" not in archive.namelist():
            return None
        body = archive.read("word/document.xml").decode("utf-8")
    return re.sub(r"<[^>]+>", "", body.replace("</w:p>", " "))


def count_docx_words(source):
    text = docx_body_text(source)
    if text is None:
        return None
    return len(text.split())


MAX_WORDS_PER_PAGE = 1000


# The page count Word stored when it last saved the document, or None. Another
# program can leave an old count behind, so it is only trusted when the word
# count stored with it is close to the real one. Word itself sometimes saves
# "1 page" for a long document, so a count with too many words a page is not
# used either.
def count_docx_pages(source, words):
    if not words or not zipfile.is_zipfile(source):
        return None
    with zipfile.ZipFile(source) as archive:
        if "docProps/app.xml" not in archive.namelist():
            return None
        properties = archive.read("docProps/app.xml").decode("utf-8")
    stored_pages = re.search(r"<Pages>(\d+)</Pages>", properties)
    stored_words = re.search(r"<Words>(\d+)</Words>", properties)
    if stored_pages is None or stored_words is None or int(stored_pages.group(1)) == 0:
        return None
    if abs(int(stored_words.group(1)) - words) > 0.25 * words:
        return None
    if words / int(stored_pages.group(1)) > MAX_WORDS_PER_PAGE:
        return None
    return int(stored_pages.group(1))


def chat_with(name, msg, system=None, max_output_tokens=None):
    config = MODELS[name]
    with llm_log_context(model_key=name):
        return chat(
            msg,
            model=config["model"],
            codex=config["codex"],
            system=system,
            max_output_tokens=max_output_tokens,
            reasoning_effort=config.get("reasoning_effort"),
        )


def chat(msg, model, codex=False, system=None, max_output_tokens=None, reasoning_effort=None):
    client = get_azure_client()
    record = {
        "deployment": model,
        "api": "responses" if codex else "chat.completions",
        "reasoning_effort": reasoning_effort,
        "max_output_tokens": max_output_tokens,
    }

    if codex:
        kwargs = {"model": model, "input": msg}
        if system is not None:
            kwargs["instructions"] = system
        if max_output_tokens is not None:
            kwargs["max_output_tokens"] = max_output_tokens
        if reasoning_effort is not None:
            kwargs["reasoning"] = {"effort": reasoning_effort}
        response = _timed_request(lambda: client.responses.create(**kwargs), record)
        if getattr(response, "status", None) == "incomplete":
            details = getattr(response, "incomplete_details", None)
            reason = getattr(details, "reason", "unknown") if details is not None else "unknown"
            _log_llm_call(record, reason, response)
            if reason == "content_filter":
                _raise_content_filter(reason, response, request_input=msg)
            raise LLMTruncatedError(_truncation_message(reason), reason=reason)
        _log_llm_call(record, "ok", response)
        return response.output_text

    messages = []
    if system is not None:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": msg})
    completion_kwargs = {"model": model, "messages": messages}
    if max_output_tokens is not None:
        completion_kwargs["max_tokens"] = max_output_tokens
    if reasoning_effort is not None:
        completion_kwargs["reasoning_effort"] = reasoning_effort
    response = _timed_request(lambda: client.chat.completions.create(**completion_kwargs), record)
    finish_reason = getattr(response.choices[0], "finish_reason", None)
    if finish_reason in ("content_filter", "length"):
        _log_llm_call(record, finish_reason, response)
    if finish_reason == "content_filter":
        _raise_content_filter(finish_reason, response, request_input=msg)
    if finish_reason == "length":
        raise LLMTruncatedError(_truncation_message(finish_reason), reason=finish_reason)
    _log_llm_call(record, "ok", response)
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
