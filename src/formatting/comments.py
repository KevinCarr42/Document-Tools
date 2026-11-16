import io

from docx import Document
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph

from src.formatting.report import finding_text, pick, translator
from src.formatting.snapshot import clean

# Writes what a run found into a copy of the document as Word comments, each
# on the paragraph it is about. A finding carries the words it quoted, not a
# position, so the paragraph is found again by those words; what can't be
# placed is listed in one comment at the top.

AUTHOR = "Document Tools"
INITIALS = "DT"
STATUS_LABELS = {"problem": "formatting.status_problem", "check_this": "formatting.status_check_this"}
# Shorter quotes ("N/A", a year) turn up in too many paragraphs to place.
MIN_QUOTE_CHARS = 8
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


# Returns (docx_bytes, placed, unplaced): how many findings became a comment
# on their own paragraph, and how many are in the list at the top.
def add_comments(docx_bytes, outcomes, language):
    document = Document(io.BytesIO(docx_bytes))
    translate = translator(language)
    paragraphs = _paragraphs(document)
    placed = 0
    unplaced = []
    for outcome in outcomes:
        if outcome.status not in STATUS_LABELS:
            continue
        # A dash, because a colon is spaced differently in English and French.
        heading = f"{translate(STATUS_LABELS[outcome.status])} — {pick(outcome.rule.get('title'), language)}"
        for finding in outcome.findings:
            note = f"{heading}\n{finding_text(finding, translate, language)}"
            paragraph = _place(paragraphs, finding.excerpt)
            if paragraph is None:
                unplaced.append(note + (f"\n{translate('formatting.found')} {finding.excerpt}" if finding.excerpt else ""))
                continue
            document.add_comment(paragraph.runs, text=note, author=AUTHOR, initials=INITIALS)
            placed += 1
    if unplaced and paragraphs:
        text = translate("formatting.comments_unplaced") + "\n\n" + "\n\n".join(unplaced)
        document.add_comment(paragraphs[0][0].runs, text=text, author=AUTHOR, initials=INITIALS)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue(), placed, len(unplaced)
