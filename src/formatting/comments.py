import io

from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph

from src.formatting.changes import describe, only_spacing
from src.formatting.report import finding_text, outcome_title, pick, translator
from src.formatting.snapshot import build_snapshot, clean

# Writes what a run found and changed into a copy of the document as Word
# comments, each on the paragraph it is about. A finding carries the words it
# quoted, not a position, so the paragraph is found again by those words; what
# can't be placed is listed in one comment at the top.

AUTHOR = "Document Tools"
INITIALS = "DT"
STATUS_LABELS = {
    "problem": "formatting.status_problem",
    "check_this": "formatting.status_check_this",
    "fixed": "formatting.status_fixed",
}
# Shorter quotes ("N/A", a year) turn up in too many paragraphs to place.
MIN_QUOTE_CHARS = 8
# A clean-up can change every paragraph. Past this many, corrections are
# counted in the comment at the top; problems always get their comment.
MAX_CHANGE_COMMENTS = 300
_P = qn("w:p")


def _tidy(text):
    return " ".join(clean(str(text)).split())


def _paragraphs(document):
    found = []
    for element in document.element.body.iter(_P):
        paragraph = Paragraph(element, document._body)
        if paragraph.runs:
            found.append((paragraph, _tidy(paragraph.text)))
    return found


def _place(paragraphs, excerpt):
    quote = _tidy(excerpt or "").rstrip("…").strip()
    if len(quote) < MIN_QUOTE_CHARS:
        return None
    for paragraph, text in paragraphs:
        if quote in text:
            return paragraph
    return None


# Adds comments to one document, and gathers what has no place of its own for
# the comment at the top.
class _Notes:
    def __init__(self, docx_bytes, language):
        snapshot = build_snapshot(docx_bytes)
        self.document = snapshot.document
        self.blocks = snapshot.blocks
        self.paragraphs = _paragraphs(self.document)
        self.translate = translator(language)
        self.placed = 0
        self.unplaced = []
        self.change_comments = 0
        self.changes_not_shown = 0
        self.findings_not_shown = 0
        self.spacing_only = 0

    def add(self, paragraph, text):
        self.document.add_comment(paragraph.runs, text=text, author=AUTHOR, initials=INITIALS)
        self.placed += 1

    def has_text(self, position):
        return position < len(self.blocks) and bool(Paragraph(self.blocks[position].element, self.document._body).runs)

    # Past the limit, the paragraphs are counted instead.
    def add_at(self, position, text):
        if self.placed >= MAX_CHANGE_COMMENTS:
            self.findings_not_shown += 1
            return
        self.add(Paragraph(self.blocks[position].element, self.document._body), text)

    # lines overrides the wording of the change itself.
    def add_change(self, change, heading, lines=None):
        if lines is None and change.before is not None:
            if only_spacing(change):
                self.spacing_only += 1
                return
            lines = describe(change, self.translate)
        text = "\n".join([heading, *(lines or [])])
        if change.paragraph is None:
            self.unplaced.append(f"{text}\n{self.translate('formatting.change_in_header')}")
            return
        paragraph = Paragraph(self.blocks[change.paragraph].element, self.document._body)
        if not paragraph.runs:
            self.unplaced.append(text)
        elif self.change_comments >= MAX_CHANGE_COMMENTS:
            self.changes_not_shown += 1
        else:
            self.add(paragraph, text)
            self.change_comments += 1

    # Returns (docx_bytes, placed, unplaced).
    def save(self):
        if self.spacing_only:
            self.unplaced.append(self.translate("formatting.change_spacing", count=self.spacing_only))
        if self.changes_not_shown:
            self.unplaced.append(self.translate("formatting.change_not_shown", count=self.changes_not_shown))
        if self.findings_not_shown:
            self.unplaced.append(self.translate("formatting.finding_not_shown", count=self.findings_not_shown))
        if self.unplaced and self.paragraphs:
            text = self.translate("formatting.comments_unplaced") + "\n\n" + "\n\n".join(self.unplaced)
            self.document.add_comment(self.paragraphs[0][0].runs, text=text, author=AUTHOR, initials=INITIALS)
        buffer = io.BytesIO()
        self.document.save(buffer)
        return buffer.getvalue(), self.placed, len(self.unplaced)


# Whether a run has anything to write as a comment.
def has_comments(outcomes):
    return any(outcome.status in STATUS_LABELS for outcome in outcomes)


# Returns (docx_bytes, placed, unplaced): how many comments are on their own
# paragraph, and how many notes are in the list at the top.
def add_comments(docx_bytes, outcomes, language):
    notes = _Notes(docx_bytes, language)
    translate = notes.translate
    for outcome in outcomes:
        if outcome.status not in STATUS_LABELS:
            continue
        # A dash, because a colon is spaced differently in English and French.
        heading = f"{translate(STATUS_LABELS[outcome.status])} — {outcome_title(outcome, language)}"
        rule_help = pick(outcome.rule.get("help"), language)
        if outcome.status == "fixed" and outcome.changes:
            for change in outcome.changes:
                notes.add_change(change, heading)
            continue
        by_place = {}
        for finding in outcome.findings:
            # What is known to be about certain paragraphs goes on each of them.
            places = [place for place in finding.places if notes.has_text(place)]
            for place in places:
                by_place.setdefault(place, []).append(finding_text(finding, translate, language))
            if places:
                continue
            note = f"{heading}\n{finding_text(finding, translate, language)}"
            if rule_help:
                note = f"{note}\n{rule_help}"
            paragraph = _place(notes.paragraphs, finding.excerpt)
            if paragraph is None:
                notes.unplaced.append(note + (f"\n{translate('formatting.found')} {finding.excerpt}" if finding.excerpt else ""))
                continue
            notes.add(paragraph, note)
        for place in sorted(by_place):
            notes.add_at(place, "\n".join([heading, *by_place[place], *([rule_help] if rule_help else [])]))
    return notes.save()


# The same for a tool that isn't a checklist (proofreading, the built-in
# clean-up): changes are what it changed, reasons is {paragraph: what to say
# about that change}, warnings is {paragraph: what to check there}, and
# general is said once at the top.
def add_change_comments(docx_bytes, changes, language, reasons=None, warnings=None, general=()):
    notes = _Notes(docx_bytes, language)
    notes.unplaced.extend(general)
    reasons = reasons or {}
    for change in changes:
        notes.add_change(change, notes.translate("formatting.status_fixed"), reasons.get(change.paragraph))
    for position, lines in (warnings or {}).items():
        text = "\n".join([notes.translate("formatting.status_check_this"), *lines])
        paragraph = Paragraph(notes.blocks[position].element, notes.document._body)
        if paragraph.runs:
            notes.add(paragraph, text)
        else:
            notes.unplaced.append(text)
    return notes.save()
