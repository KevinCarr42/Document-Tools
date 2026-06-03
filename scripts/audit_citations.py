import sys
from docx import Document
from docx.oxml.ns import qn

_T = qn("w:t")
_RUN = qn("w:r")
_SDT = qn("w:sdt")
_SDT_CONTENT = qn("w:sdtContent")
_TAG = qn("w:tag")
_VAL = qn("w:val")
_HYPERLINK = qn("w:hyperlink")

CITATION_TAG_PREFIX = "MENDELEY_CITATION_v3_"


def sdt_is_citation(sdt):
    tag = sdt.find(".//" + _TAG)
    return tag is not None and CITATION_TAG_PREFIX in (tag.get(_VAL) or "")


def segments(p_elem):
    # Return ordered list of (kind, text): kind in {run, cite, sdt, link, other}
    out = []
    for child in p_elem:
        if child.tag == _RUN:
            out.append(("run", "".join(t.text or "" for t in child.findall(_T))))
        elif child.tag == _SDT:
            content = child.find(_SDT_CONTENT)
            inner = "".join(t.text or "" for t in content.iter(_T)) if content is not None else ""
            out.append(("cite" if sdt_is_citation(child) else "sdt", inner))
        elif child.tag == _HYPERLINK:
            out.append(("link", "".join(t.text or "" for t in child.iter(_T))))
        else:
            inner = "".join(t.text or "" for t in child.iter(_T))
            if inner:
                out.append(("other", inner))
    return out


def render(segs):
    wrap = {"run": ("", ""), "cite": ("«", "»"), "sdt": ("⟦", "⟧"),
            "link": ("‹", "›"), "other": ("⦃", "⦄")}
    return "".join(wrap[k][0] + t + wrap[k][1] for k, t in segs)


def flat(segs):
    return "".join(t for _, t in segs)


def bracket_balance(text):
    issues = []
    for open_ch, close_ch in [("(", ")"), ("[", "]")]:
        depth = 0
        for ch in text:
            if ch == open_ch:
                depth += 1
            elif ch == close_ch:
                depth -= 1
                if depth < 0:
                    issues.append(f"unmatched '{close_ch}'")
                    depth = 0
        if depth > 0:
            issues.append(f"{depth} unmatched '{open_ch}'")
    return issues


def adjacency_flags(segs):
    # Flag doubled brackets straddling a citation boundary.
    flags = []
    for i, (kind, text) in enumerate(segs):
        if kind != "cite":
            continue
        prev_text = segs[i - 1][1] if i > 0 else ""
        next_text = segs[i + 1][1] if i + 1 < len(segs) else ""
        if text.rstrip().endswith(")") and next_text.lstrip().startswith(")"):
            flags.append("doubled ')' : citation ends ')' and following run starts ')'")
        if text.lstrip().startswith("(") and prev_text.rstrip().endswith("("):
            flags.append("doubled '(' : preceding run ends '(' and citation starts '('")
    return flags


def main(path):
    doc = Document(path)
    print(f"==== {path} ====")
    for i, paragraph in enumerate(doc.paragraphs):
        segs = segments(paragraph._p)
        if not any(k == "cite" for k, _ in segs):
            continue
        text = flat(segs)
        bal = bracket_balance(text)
        adj = adjacency_flags(segs)
        flagged = bal or adj
        marker = "  <<< ISSUE" if flagged else ""
        print(f"\n[p{i}]{marker}")
        print(f"  RENDER: {render(segs)}")
        if bal:
            print(f"  BRACKETS: {', '.join(bal)}")
        if adj:
            print(f"  ADJACENCY: {'; '.join(adj)}")


if __name__ == "__main__":
    main(sys.argv[1])
