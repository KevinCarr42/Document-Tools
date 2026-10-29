# Candidate paragraph pairs for the Tier 1 case bank
# (docs/TODO/MODEL_EVALUATION_TEST_PLAN.md, Section 4.1 and Step 2.1).
#
# Reads published CSAS English/French document pairs ("<doc> English.docx" and
# "<doc> French.docx" in region folders), works out which language each pair
# was translated from, aligns their body paragraphs, and writes the confidently
# aligned prose pairs to a JSON file that the case writer picks from.
#
# Translation direction comes from Word's revision-session ids (rsids). The
# Translation Bureau overwrites a copy of the source file, so both files share
# the author's editing sessions, but only the original still has most of its
# text in those shared sessions; the translation was retyped in new ones. Pairs
# with no shared history (rebuilt from scratch by the publications team) or no
# clear difference are left out rather than guessed from the region.
#
# Run from the repo root:
#   python -m scripts.build_case_candidates "C:/.../DocxPublications" --out eval/candidates.json

import argparse
import json
import math
import re
import zipfile
from pathlib import Path

from docx import Document

STOP_HEADINGS = re.compile(
    r"^(references( cited)?|literature cited|sources? of information|références( citées)?|"
    r"sources de renseignements|ouvrages cités|appendix|annexe)( [A-Z0-9]{1,2})?[.:]?$", re.IGNORECASE)
SKIPPED_STYLES = ("heading", "titre", "caption", "légende", "toc", "title", "footer", "header")
WORD_PATTERN = re.compile(r"[A-Za-zÀ-ÿœŒ]+")
NUMBER_PATTERN = re.compile(r"\d+(?:[.,]\d+)?")

# The original keeps at least this share of its text in shared sessions, and
# several times the translation's share.
MIN_SHARED_GAP = 0.10
MIN_SHARED_RATIO = 2.5


def session_ids(archive):
    settings = archive.read("word/settings.xml").decode("utf-8", "replace")
    return set(re.findall(r'<w:rsid w:val="([0-9A-F]+)"', settings))


def shared_text_share(archive, shared_sessions):
    document = archive.read("word/document.xml").decode("utf-8", "replace")
    total = 0
    shared = 0
    for attributes, body in re.findall(r"<w:r\b([^>]*)>(.*?)</w:r>", document, re.S):
        length = len("".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", body)).strip())
        session = re.search(r'w:rsidR="([0-9A-F]+)"', attributes)
        total += length
        if session and session.group(1) in shared_sessions:
            shared += length
    return shared / total if total else 0.0


def translation_direction(english_path, french_path):
    with zipfile.ZipFile(english_path) as english_archive, zipfile.ZipFile(french_path) as french_archive:
        shared_sessions = session_ids(english_archive) & session_ids(french_archive)
        english_share = shared_text_share(english_archive, shared_sessions)
        french_share = shared_text_share(french_archive, shared_sessions)
    evidence = {"english_shared": round(english_share, 3), "french_shared": round(french_share, 3)}
    if english_share - french_share >= MIN_SHARED_GAP and english_share >= MIN_SHARED_RATIO * french_share:
        return "en-fr", evidence
    if french_share - english_share >= MIN_SHARED_GAP and french_share >= MIN_SHARED_RATIO * english_share:
        return "fr-en", evidence
    return None, evidence


def find_pairs(root):
    pairs = {}
    for path in root.rglob("*"):
        if path.suffix.lower() != ".docx":
            continue
        match = re.match(r"(.+?) (English|French)(.*)$", path.stem)
        if match:
            key = (path.parent.name, match.group(1), match.group(3))
            pairs.setdefault(key, {})[match.group(2)] = path
    return {key: pair for key, pair in sorted(pairs.items()) if len(pair) == 2}


def body_paragraphs(path):
    paragraphs = []
    for paragraph in Document(path).paragraphs:
        text = re.sub(r"\s+", " ", paragraph.text).strip()
        if not text:
            continue
        style = (paragraph.style.name if paragraph.style is not None else "").lower()
        if STOP_HEADINGS.match(text) and not style.startswith("toc"):
            break
        paragraphs.append({"text": text, "style": style})
    return paragraphs


def features(text):
    words = [word.lower() for word in WORD_PATTERN.findall(text)]
    return {
        "numbers": set(NUMBER_PATTERN.findall(text.replace(" ", "").replace("\u00a0", ""))),
        "names": {word for word in WORD_PATTERN.findall(text) if word[0].isupper() and len(word) > 2},
        "stems": {word[:5] for word in words if len(word) >= 6},
        "length": len(text),
    }


def dice(first, second):
    if not first and not second:
        return None
    return 2 * len(first & second) / (len(first) + len(second))


def similarity(english, french):
    scores = []
    weights = []
    for key, weight in (("numbers", 2.0), ("names", 1.5), ("stems", 1.0)):
        score = dice(english[key], french[key])
        if score is not None:
            scores.append(score * weight)
            weights.append(weight)
    overlap = sum(scores) / sum(weights) if weights else 0.0
    # French runs about 15% longer than English.
    length_penalty = abs(math.log((french["length"] + 20) / (1.15 * (english["length"] + 20))))
    return overlap - 0.5 * length_penalty


# Monotonic alignment over a band around the diagonal; each English paragraph
# matches one French paragraph or none.
def align(english_features, french_features, band=6, skip_cost=-0.05):
    rows = len(english_features)
    columns = len(french_features)
    scores = [[-math.inf] * (columns + 1) for _ in range(rows + 1)]
    moves = [[None] * (columns + 1) for _ in range(rows + 1)]
    scores[0][0] = 0.0
    for row in range(rows + 1):
        diagonal = row * columns / rows if rows else 0
        low = max(0, int(diagonal) - band * 3)
        high = min(columns, int(diagonal) + band * 3)
        for column in range(low, high + 1):
            current = scores[row][column]
            if current == -math.inf:
                continue
            if row < rows and column < columns:
                candidate = current + similarity(english_features[row], french_features[column])
                if candidate > scores[row + 1][column + 1]:
                    scores[row + 1][column + 1] = candidate
                    moves[row + 1][column + 1] = "match"
            if row < rows and current + skip_cost > scores[row + 1][column]:
                scores[row + 1][column] = current + skip_cost
                moves[row + 1][column] = "skip_english"
            if column < columns and current + skip_cost > scores[row][column + 1]:
                scores[row][column + 1] = current + skip_cost
                moves[row][column + 1] = "skip_french"
    matches = []
    row, column = rows, columns
    while row > 0 or column > 0:
        move = moves[row][column]
        if move == "match":
            matches.append((row - 1, column - 1))
            row, column = row - 1, column - 1
        elif move == "skip_english":
            row -= 1
        elif move == "skip_french":
            column -= 1
        else:
            break
    return list(reversed(matches))


# A match is confident when it beats every other French paragraph within two
# positions by a clear margin.
def confident_matches(english_features, french_features, matches, min_score, min_margin):
    confident = []
    for english_index, french_index in matches:
        score = similarity(english_features[english_index], french_features[french_index])
        neighbours = [similarity(english_features[english_index], french_features[other])
                      for other in range(max(0, french_index - 2), min(len(french_features), french_index + 3))
                      if other != french_index]
        margin = score - max(neighbours) if neighbours else score
        if score >= min_score and margin >= min_margin:
            confident.append((english_index, french_index, round(score, 3), round(margin, 3)))
    return confident


def is_prose(paragraph, min_words, max_words):
    words = len(paragraph["text"].split())
    if words < min_words or words > max_words:
        return False
    if any(paragraph["style"].startswith(style) for style in SKIPPED_STYLES):
        return False
    if not paragraph["text"].rstrip().endswith((".", ":", ")")):
        return False
    # Figure and table call-outs, URLs, and citation lists make poor cases.
    if re.match(r"^(figure|table|tableau)\s+\d", paragraph["text"], re.IGNORECASE):
        return False
    return "http" not in paragraph["text"]


def main():
    parser = argparse.ArgumentParser(description="Find aligned EN/FR paragraph pairs for the case bank.")
    parser.add_argument("root", help="Folder of region subfolders holding the CSAS .docx pairs.")
    parser.add_argument("--out", default="eval/candidates.json")
    parser.add_argument("--min-words", type=int, default=40)
    parser.add_argument("--max-words", type=int, default=160)
    parser.add_argument("--min-score", type=float, default=0.30)
    parser.add_argument("--min-margin", type=float, default=0.15)
    args = parser.parse_args()
    
    candidates = []
    documents = []
    for (folder, document_name, suffix), pair in find_pairs(Path(args.root)).items():
        direction, evidence = translation_direction(pair["English"], pair["French"])
        documents.append({"folder": folder, "document": document_name + suffix,
                          "direction": direction, **evidence})
        if direction is None:
            continue
        english = body_paragraphs(pair["English"])
        french = body_paragraphs(pair["French"])
        english_features = [features(paragraph["text"]) for paragraph in english]
        french_features = [features(paragraph["text"]) for paragraph in french]
        matches = align(english_features, french_features)
        kept = 0
        for english_index, french_index, score, margin in confident_matches(
                english_features, french_features, matches, args.min_score, args.min_margin):
            if not (is_prose(english[english_index], args.min_words, args.max_words)
                    and is_prose(french[french_index], args.min_words, args.max_words * 1.3)):
                continue
            source, target = english[english_index]["text"], french[french_index]["text"]
            if direction == "fr-en":
                source, target = target, source
            candidates.append({
                "folder": folder, "document": document_name + suffix, "direction": direction,
                "english_index": english_index, "french_index": french_index,
                "score": score, "margin": margin, "source": source, "target": target,
            })
            kept += 1
        print(f"{folder}/{document_name}{suffix}: {direction}, {len(matches)} aligned, {kept} kept", flush=True)
    
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(candidates, ensure_ascii=False, indent=1), encoding="utf-8")
    out_path.with_name(out_path.stem + "_directions.json").write_text(
        json.dumps(documents, ensure_ascii=False, indent=1), encoding="utf-8")
    by_direction = {}
    for candidate in candidates:
        by_direction[candidate["direction"]] = by_direction.get(candidate["direction"], 0) + 1
    print(f"{len(candidates)} candidate pairs: {by_direction}")


if __name__ == "__main__":
    main()
