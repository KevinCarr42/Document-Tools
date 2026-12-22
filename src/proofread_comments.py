import re

from src.formatting.changes import describe, only_spacing, text_changes
from src.formatting.comments import add_change_comments
from src.formatting.report import translator
from src.formatting.snapshot import build_snapshot
from src.proofreader import _iter_table_cell_paragraphs

# Turns a proofread document and its change log into a copy with a Word
# comment on every paragraph that changed. The log (_render_changes_text in
# proofreader.py) gives the AI's reasons; the two versions of the document say
# what really changed, including what was corrected without the AI.

_SECTION = re.compile(r"^=== (.*) ===$")
_CHANGE_LINE = re.compile(r"^\d+\.\s+(?:\d+\.\s*)?\[(\d+)\]\s*(.+)$")
_WARNING_LINE = re.compile(r"^- (Paragraph|Table cell paragraph) (\d+)\b:?\s*(.+)$")
# How the glossary step ends a line, in place of a reason.
_CHECKLIST_ITEM = re.compile(r"\s*-\s*item\s+\d+\s*$", re.IGNORECASE)


# Returns (reasons, warnings), each {("body" or "table", paragraph number): lines}.
def parse_change_log(changes_text, translate):
    reasons = {}
    warnings = {}
    story = "body"
    for line in changes_text.splitlines():
        section = _SECTION.match(line)
        if section:
            story = "table" if section.group(1).startswith("table ") else "body"
            continue
        change = _CHANGE_LINE.match(line)
        if change:
            text = _CHECKLIST_ITEM.sub(f" - {translate('proofread.reason_term')}", change.group(2))
            lines = reasons.setdefault((story, int(change.group(1))), [])
            if text not in lines:
                lines.append(text)
            continue
        warning = _WARNING_LINE.match(line)
        if warning:
            where = "body" if warning.group(1) == "Paragraph" else "table"
            warnings.setdefault((where, int(warning.group(2))), []).append(warning.group(3))
    return reasons, warnings


# original_texts comes from body_texts() on the document before proofreading.
def comment_proofread(docx_bytes, original_texts, changes_text, language):
    translate = translator(language)
    snapshot = build_snapshot(docx_bytes)
    positions = {block.element: block.index for block in snapshot.blocks}
    numbered = {
        "body": [paragraph._p for paragraph in snapshot.document.paragraphs],
        "table": [paragraph._p for paragraph in _iter_table_cell_paragraphs(snapshot.document)],
    }

    # Paragraph numbers of the change log -> positions in the snapshot.
    def placed(notes):
        found = {}
        for (story, number), lines in notes.items():
            if number <= len(numbered[story]) and numbered[story][number - 1] in positions:
                found.setdefault(positions[numbered[story][number - 1]], []).extend(lines)
        return found

    reasons, warnings = (placed(notes) for notes in parse_change_log(changes_text, translate))
    _, changes = text_changes(original_texts, [block.text for block in snapshot.blocks])
    lines = {}
    for change in changes:
        if change.paragraph not in reasons or only_spacing(change):
            continue
        given = reasons[change.paragraph]
        # Corrected without the AI (an acronym, a number): not in the log.
        others = [line for line in describe(change, translate) if not _mentioned(line, given)]
        lines[change.paragraph] = given + others
    return add_change_comments(docx_bytes, changes, language, lines, warnings)[0]


def _mentioned(line, given):
    quoted = re.findall(r"“([^”]+)”|« ([^»]+) »", line)
    words = [english or french for english, french in quoted]
    return bool(words) and all(any(word.strip() in text for text in given) for word in words)
