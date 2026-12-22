import difflib
import re
from collections import namedtuple

# What a run changed, so it can be written into the document as comments.

# paragraph is a position in Snapshot.blocks, or None for a change in a header
# or footer. before and after are None when only the formatting changed.
Change = namedtuple("Change", ["paragraph", "before", "after"])

# More replacements than this in one paragraph are counted, not listed.
MAX_REPLACEMENTS = 8
# A number is one token with its separators, so "12.5" to "12,5" is quoted whole.
_TOKEN = re.compile(r"\d+(?:[.,\s]\d+)*|\w+|\s+|[^\w\s]")


# Pairs up the paragraphs of two versions of a document. Returns
# (new position of each old paragraph, changes); most fixes keep the number of
# paragraphs, so they only need to be compared one by one.
def text_changes(before, after):
    if len(before) == len(after):
        pairs = list(zip(range(len(before)), range(len(after))))
        added = []
    else:
        pairs = []
        added = []
        matcher = difflib.SequenceMatcher(None, before, after, autojunk=False)
        for _, before_start, before_end, after_start, after_end in matcher.get_opcodes():
            shared = min(before_end - before_start, after_end - after_start)
            pairs.extend((before_start + offset, after_start + offset) for offset in range(shared))
            added.extend(range(after_start + shared, after_end))
    changes = [
        Change(new, before[old], after[new]) for old, new in pairs if before[old] != after[new]
    ]
    changes.extend(Change(new, "", after[new]) for new in added if after[new].strip())
    return dict(pairs), sorted(changes, key=lambda change: change.paragraph)


def _without_spaces(text):
    return "".join(text.split())


# Whether nothing but spaces changed (a non-breaking space before a colon).
def only_spacing(change):
    return change.before is not None and _without_spaces(change.before) == _without_spaces(change.after)


# The words that changed, as [(old, new)]. Changes with only a space or a
# punctuation mark between them are joined, so a rewritten phrase is quoted
# whole. Changes to spaces alone are left out, and the same change is listed once.
def replacements(before, after):
    old_tokens = _TOKEN.findall(before)
    new_tokens = _TOKEN.findall(after)
    groups = []
    matcher = difflib.SequenceMatcher(None, old_tokens, new_tokens, autojunk=False)
    for tag, old_start, old_end, new_start, new_end in matcher.get_opcodes():
        if tag == "equal":
            continue
        if groups and old_start - groups[-1][1] <= 2:
            groups[-1][1] = old_end
            groups[-1][3] = new_end
        else:
            groups.append([old_start, old_end, new_start, new_end])
    found = []
    for old_start, old_end, new_start, new_end in groups:
        # Punctuation alone says little, so the word before it is quoted too.
        changed = old_tokens[old_start:old_end] + new_tokens[new_start:new_end]
        while old_start and new_start and not re.search(r"\w", "".join(changed)):
            old_start -= 1
            new_start -= 1
            changed.append(old_tokens[old_start])
        old = "".join(old_tokens[old_start:old_end])
        new = "".join(new_tokens[new_start:new_end])
        if _without_spaces(old) != _without_spaces(new):
            pair = (" ".join(old.split()), " ".join(new.split()))
            if pair not in found:
                found.append(pair)
    return found


# A change in words, one line for each replacement.
def describe(change, translate):
    lines = []
    found = replacements(change.before, change.after)
    for old, new in found[:MAX_REPLACEMENTS]:
        if not old:
            lines.append(translate("formatting.change_added", new=new))
        elif not new:
            lines.append(translate("formatting.change_removed", old=old))
        else:
            lines.append(translate("formatting.change_replaced", old=old, new=new))
    if len(found) > MAX_REPLACEMENTS:
        lines.append(translate("formatting.change_more", count=len(found) - MAX_REPLACEMENTS))
    return lines
