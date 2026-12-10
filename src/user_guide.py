from collections import namedtuple
from pathlib import Path

GUIDE_DIR = Path(__file__).resolve().parent.parent / "docs" / "user_guide"
FALLBACK_LANGUAGE = "en"

# A chapter is one Markdown file named "NN_slug.md", NN setting the order.
# Its "# " line is the title, the text before the first "## " heading is the
# introduction, and each "## " heading starts a section.
Chapter = namedtuple("Chapter", ["slug", "title", "intro", "sections"])
Section = namedtuple("Section", ["title", "body"])
# One search hit: the chapter, and the section in it (None for the intro).
Match = namedtuple("Match", ["chapter", "section"])

TITLE_WEIGHT = 5


def _parse(path):
    slug = path.stem.split("_", 1)[1]
    title = slug
    intro = []
    sections = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("# ") and title == slug and not intro and not sections:
            title = line[2:].strip()
        elif line.startswith("## "):
            sections.append(Section(line[3:].strip(), []))
        elif sections:
            sections[-1].body.append(line)
        else:
            intro.append(line)
    return Chapter(
        slug, title, "\n".join(intro).strip(),
        [Section(section.title, "\n".join(section.body).strip()) for section in sections],
    )


# Returns (chapters, language): the guide in the language asked for, or in
# English when that language has no guide yet.
def load_chapters(language, guide_dir=GUIDE_DIR):
    for folder_language in (language, FALLBACK_LANGUAGE):
        paths = sorted((guide_dir / folder_language).glob("*.md"))
        if paths:
            return [_parse(path) for path in paths], folder_language
    return [], language


def _score(words, title, body):
    title = title.lower()
    text = f"{title}\n{body.lower()}"
    if not all(word in text for word in words):
        return 0
    return sum(text.count(word) + TITLE_WEIGHT * title.count(word) for word in words)


# Every section (and chapter introduction) that has all the words of the
# query, best first: a word in a heading counts more than one in the text.
def search(chapters, query):
    words = query.lower().split()
    if not words:
        return []
    scored = []
    for chapter in chapters:
        score = _score(words, chapter.title, chapter.intro)
        if chapter.intro and score:
            scored.append((score, Match(chapter, None)))
        for section in chapter.sections:
            score = _score(words, f"{chapter.title} {section.title}", section.body)
            if score:
                scored.append((score, Match(chapter, section)))
    scored.sort(key=lambda item: -item[0])
    return [match for _, match in scored]
