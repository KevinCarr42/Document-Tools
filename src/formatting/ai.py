import json

from src.helpers import chat_with, llm_log_context, task_model
from src.repositories import PromptRepository

# What an ai_check rule sends to the model and how its answer is read. The
# model is asked a narrow question about a small part of the document and
# answers in the form described by REPLY_FORMAT, which every formatting
# prompt ends with.

MODEL_TASK = "format"
MAX_OUTPUT_TOKENS = 1_500
# A cover page or a citation is a few hundred characters; anything much
# longer is cut so that one item can't send a whole report.
MAX_PART_CHARS = 6_000

REPLY_FORMAT = """Answer with one JSON object and nothing else:
{"verdict": "ok" | "issue" | "unsure", "findings": [{"quote": "...", "en": "...", "fr": "..."}]}
- "ok": the text meets the requirement. Leave "findings" empty.
- "issue": it does not. Give one finding per problem.
- "unsure": you cannot tell from the text you were given. Say why in one finding.
- "quote" is the exact text you are judging, copied from what you were given, at most 150 characters.
- "en" and "fr" say the same thing in English and in French: what is wrong and what it should be, in one sentence.
Judge only the requirement you are given. Do not comment on anything else."""

VERDICTS = ("ok", "issue", "unsure")


# parts is a list of (label, text).
def build_message(requirement, language, parts, show_formatting=False):
    lines = [f"DOCUMENT LANGUAGE: {language}"]
    if requirement:
        lines.append(f"REQUIREMENT: {requirement}")
    if show_formatting:
        lines.append("FORMATTING: <i>…</i> marks italic text and <sup>…</sup> superscript text. Leave the marks out of quotes.")
    for label, text in parts:
        if len(text) > MAX_PART_CHARS:
            text = text[:MAX_PART_CHARS] + "\n[cut]"
        lines.append(f"\n--- {label} ---\n{text}")
    return "\n".join(lines)


# Returns (verdict, findings), or (None, []) when the answer can't be read.
# findings is a list of (quote, {"en", "fr"}).
def parse_reply(reply):
    text = str(reply or "")
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        return None, []
    try:
        answer = json.loads(text[start:end + 1])
    except ValueError:
        return None, []
    if not isinstance(answer, dict) or answer.get("verdict") not in VERDICTS:
        return None, []
    findings = []
    for item in answer.get("findings") or []:
        if not isinstance(item, dict):
            continue
        english = str(item.get("en") or item.get("fr") or "").strip()
        french = str(item.get("fr") or item.get("en") or "").strip()
        if english:
            findings.append((str(item.get("quote") or "").strip() or None, {"en": english, "fr": french}))
    return answer["verdict"], findings


# The function a run uses to put a question to the model: (prompt name,
# message) -> the model's answer. Calls made through it are counted by
# src.helpers.track_run when the run is inside one.
def make_asker(db_path, model_mode=None):
    prompts = PromptRepository(str(db_path))
    model_name = task_model(MODEL_TASK, db_path, model_mode)

    def ask(prompt_name, message):
        prompt = prompts.active(prompt_name)
        if prompt is None:
            raise ValueError(f"prompt {prompt_name!r} not found (deleted or never seeded)")
        with llm_log_context(step="format", prompt=prompt_name):
            return chat_with(model_name, message, system=prompt.body, max_output_tokens=MAX_OUTPUT_TOKENS)

    return ask
