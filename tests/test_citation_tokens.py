import base64
import io
import json

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from src import proofreader
from src.citation_tokens import flatten_citations, rehydrate_citations
from src.proofreader import proofread_bytes


def _tag_value(citation_id, citeproc=None, override=None):
    blob = {"citationID": citation_id, "properties": {"noteIndex": 0}}
    if citeproc is not None or override is not None:
        blob["manualOverride"] = {
            "isManuallyOverridden": override is not None,
            "citeprocText": citeproc,
            "manualOverrideText": override,
        }
    # Compact separators match the real Mendeley blob the decoder expects.
    payload = json.dumps(blob, separators=(",", ":"))
    encoded = base64.b64encode(payload.encode("utf-8")).decode("ascii")
    return "MENDELEY_CITATION_v3_" + encoded


def _citation_sdt(citation_text, citation_id, citeproc=None, override=None):
    sdt = OxmlElement("w:sdt")
    sdt_pr = OxmlElement("w:sdtPr")
    tag = OxmlElement("w:tag")
    tag.set(qn("w:val"), _tag_value(citation_id, citeproc, override))
    sdt_pr.append(tag)
    sdt.append(sdt_pr)
    content = OxmlElement("w:sdtContent")
    run = OxmlElement("w:r")
    t = OxmlElement("w:t")
    t.set(qn("xml:space"), "preserve")
    t.text = citation_text
    run.append(t)
    content.append(run)
    sdt.append(content)
    return sdt


def _inline_doc(pre, citation_text, post, citation_id="C1", citeproc=None, override=None):
    doc = Document()
    paragraph = doc.add_paragraph()
    paragraph.add_run(pre)
    paragraph._p.append(_citation_sdt(citation_text, citation_id, citeproc, override))
    paragraph.add_run(post)
    return doc


def _docx_bytes(doc):
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def _para_text(docx_bytes, index=0):
    doc = Document(io.BytesIO(docx_bytes))
    p = doc.paragraphs[index]._p
    return "".join(t.text or "" for t in p.iter(qn("w:t")))


def _has_sdt(docx_bytes):
    doc = Document(io.BytesIO(docx_bytes))
    return doc.element.body.find(".//" + qn("w:sdt")) is not None


def _sdt_texts(docx_bytes):
    doc = Document(io.BytesIO(docx_bytes))
    out = []
    for sdt in doc.element.body.iter(qn("w:sdt")):
        content = sdt.find(qn("w:sdtContent"))
        out.append("".join(t.text or "" for t in content.iter(qn("w:t"))))
    return out


def _replace_in_runs(docx_bytes, old, new):
    # Simulate an NMT edit to a token (drop / bracket-strip) by editing the first
    # w:t node that contains `old`.
    doc = Document(io.BytesIO(docx_bytes))
    for t in doc.element.body.iter(qn("w:t")):
        if t.text and old in t.text:
            t.text = t.text.replace(old, new, 1)
            break
    return _docx_bytes(doc)


def _split_token_across_runs(docx_bytes, n=1):
    # Simulate the NMT splitting "[[1]]" into separate runs "[[", "1", "]]".
    import copy as _copy
    doc = Document(io.BytesIO(docx_bytes))
    token = f"[[{n}]]"
    for run in list(doc.element.body.iter(qn("w:r"))):
        if "".join(t.text or "" for t in run.findall(qn("w:t"))) == token:
            for part in ("[[", str(n), "]]"):
                clone = _copy.deepcopy(run)
                for t in clone.findall(qn("w:t")):
                    t.text = part
                run.addprevious(clone)
            run.getparent().remove(run)
            break
    return _docx_bytes(doc)


class TestRehydrateRoundTrip:
    def test_inline_citation_restored_and_localized(self):
        doc = _inline_doc("(Lower Thompson et North Thompson ; ", "DFO 2015a)", ".")
        flattened, backup = flatten_citations(_docx_bytes(doc))
        rehydrated, summary = rehydrate_citations(flattened, backup)
        assert summary["recovered"] == 1
        assert summary["lost_ids"] == [] and summary["ambiguous_ids"] == []
        # SDT is back, content localized, brackets balanced around it.
        assert _sdt_texts(rehydrated) == ["MPO 2015a"]
        assert _para_text(rehydrated) == "(Lower Thompson et North Thompson ; MPO 2015a)."
    
    def test_self_contained_citation_localized(self):
        doc = _inline_doc("Threatened ", "(COSEWIC 2017)", ".")
        flattened, backup = flatten_citations(_docx_bytes(doc))
        rehydrated, summary = rehydrate_citations(flattened, backup)
        assert _sdt_texts(rehydrated) == ["COSEPAC 2017"]
        assert _para_text(rehydrated) == "Threatened (COSEPAC 2017)."
    
    def test_multiple_citations_one_paragraph_in_order(self):
        doc = Document()
        p = doc.add_paragraph()
        p.add_run("a ")
        p._p.append(_citation_sdt("(X 2020)", "C1"))
        p.add_run(" b ")
        p._p.append(_citation_sdt("(Y 2021)", "C2"))
        p.add_run(" c.")
        flattened, backup = flatten_citations(_docx_bytes(doc))
        rehydrated, summary = rehydrate_citations(flattened, backup)
        assert summary["recovered"] == 2
        assert _sdt_texts(rehydrated) == ["X 2020", "Y 2021"]
        assert _para_text(rehydrated) == "a (X 2020) b (Y 2021) c."


class TestRehydrateDamage:
    def test_dropped_token_is_flagged_not_guessed(self):
        doc = _inline_doc("x ", "DFO 2015a)", ".")
        flattened, backup = flatten_citations(_docx_bytes(doc))
        damaged = _replace_in_runs(flattened, "[[1]]", "")
        rehydrated, summary = rehydrate_citations(damaged, backup)
        assert summary["recovered"] == 0
        assert summary["lost_ids"] == [1]
        assert not _has_sdt(rehydrated)
    
    def test_bracket_stripped_token_still_recovered(self):
        doc = _inline_doc("x ", "DFO 2015a)", ".")
        flattened, backup = flatten_citations(_docx_bytes(doc))
        damaged = _replace_in_runs(flattened, "[[1]]", "[[1]")  # lost a closing bracket
        rehydrated, summary = rehydrate_citations(damaged, backup)
        assert summary["recovered"] == 1
        assert _sdt_texts(rehydrated) == ["MPO 2015a"]
    
    def test_token_split_across_runs_recovered(self):
        doc = _inline_doc("x ", "DFO 2015a)", ".")
        flattened, backup = flatten_citations(_docx_bytes(doc))
        damaged = _split_token_across_runs(flattened, 1)
        rehydrated, summary = rehydrate_citations(damaged, backup)
        assert summary["recovered"] == 1
        assert _sdt_texts(rehydrated) == ["MPO 2015a"]
    
    def test_duplicated_token_is_ambiguous(self):
        doc = _inline_doc("x ", "DFO 2015a)", ".")
        flattened, backup = flatten_citations(_docx_bytes(doc))
        # A second [[1]] elsewhere — we cannot tell which is the citation.
        damaged = _replace_in_runs(flattened, ".", ". autre [[1]]")
        rehydrated, summary = rehydrate_citations(damaged, backup)
        assert summary["recovered"] == 0
        assert summary["ambiguous_ids"] == [1]
        assert not _has_sdt(rehydrated)


def _no_change_llm(*args, **kwargs):
    return "CHANGED\nNONE\nCHANGES\nNONE\n"


class TestProofreadBytesCitationBackup:
    def test_backup_rehydrates_and_reports_dropped(self, monkeypatch, seeded_db):
        monkeypatch.setattr(proofreader, "chat_with", _no_change_llm)
        # Two citations; flatten, then simulate the NMT dropping token 2.
        doc = Document()
        p = doc.add_paragraph()
        p.add_run("a ")
        p._p.append(_citation_sdt("(X 2020)", "C1"))
        p.add_run(" b ")
        p._p.append(_citation_sdt("(Y 2021)", "C2"))
        p.add_run(" c.")
        flattened, backup = flatten_citations(_docx_bytes(doc))
        translated = _replace_in_runs(flattened, "[[2]]", "")
        
        out_bytes, changes = proofread_bytes(
            translated, workflow_slug="target_only", max_iterations=1,
            db_path=seeded_db, citation_backup=backup,
        )
        
        # Citation 1 came back as an SDT; citation 2 is flagged, not guessed.
        assert _sdt_texts(out_bytes) == ["X 2020"]
        assert "Citations needing manual placement" in changes
        assert "Y 2021" in changes
    
    def test_no_backup_leaves_citation_path_unchanged(self, monkeypatch, seeded_db):
        # Without a backup the new section is absent (old behaviour preserved).
        monkeypatch.setattr(proofreader, "chat_with", _no_change_llm)
        out_bytes, changes = proofread_bytes(
            _docx_bytes(_inline_doc("x ", "(Z 2020)", ".")),
            workflow_slug="target_only", max_iterations=1, db_path=seeded_db,
        )
        assert "Citations needing manual placement" not in changes


class TestRehydrateCellLevel:
    def test_cell_level_citation_restored(self):
        doc = Document()
        cell = doc.add_table(rows=1, cols=1).cell(0, 0)
        cell._tc.append(_citation_sdt("(Holt 2023b)", "C9"))
        flattened, backup = flatten_citations(_docx_bytes(doc))
        rehydrated, summary = rehydrate_citations(flattened, backup)
        assert summary["recovered"] == 1
        clean = Document(io.BytesIO(rehydrated))
        tc = clean.tables[0].cell(0, 0)._tc
        assert tc.find(".//" + qn("w:sdt")) is not None
        assert _sdt_texts(rehydrated) == ["Holt 2023b"]


class TestFlattenInline:
    def test_trailing_bracket_moved_and_token_balanced(self):
        # p8 shape: prose carries "(", the SDT carries the matching ")".
        doc = _inline_doc("(Lower Thompson et North Thompson ; ", "DFO 2015a)", ".")
        flattened, backup = flatten_citations(_docx_bytes(doc))
        assert _para_text(flattened) == "(Lower Thompson et North Thompson ; [[1]])."
        assert not _has_sdt(flattened)
    
    def test_leading_and_trailing_brackets_moved(self):
        doc = _inline_doc("Threatened ", "(COSEWIC 2017)", ".")
        flattened, _ = flatten_citations(_docx_bytes(doc))
        assert _para_text(flattened) == "Threatened ([[1]])."
    
    def test_token_numbering_follows_document_order(self):
        doc = Document()
        p = doc.add_paragraph()
        p.add_run("a ")
        p._p.append(_citation_sdt("(X 2020)", "C1"))
        p.add_run(" b ")
        p._p.append(_citation_sdt("(Y 2021)", "C2"))
        p.add_run(" c.")
        flattened, backup = flatten_citations(_docx_bytes(doc))
        assert _para_text(flattened) == "a ([[1]]) b ([[2]]) c."
        assert [r["n"] for r in backup] == [1, 2]
        assert [r["citation_id"] for r in backup] == ["C1", "C2"]


class TestBackup:
    def test_backup_captures_blob_and_sdt_xml(self):
        doc = _inline_doc(
            "x ", "DFO 2015a)", ".",
            citation_id="abc-123",
            citeproc="(DFO 2015a)",
            override="DFO 2015a)",
        )
        _, backup = flatten_citations(_docx_bytes(doc))
        record = backup[0]
        assert record["citation_id"] == "abc-123"
        assert record["rendered_text"] == "DFO 2015a)"
        assert record["citeproc_text"] == "(DFO 2015a)"
        assert record["override_text"] == "DFO 2015a)"
        assert record["is_overridden"] is True
        # The verbatim SDT is what makes the citation reconstructable later.
        assert "MENDELEY_CITATION_v3_" in record["sdt_xml"]
        assert "w:sdt" in record["sdt_xml"]


class TestFlattenCellLevel:
    def test_cell_level_citation_becomes_paragraph_not_bare_run(self):
        # A citation whose parent is a table cell cannot host a sibling run
        # (that produced an unopenable file before); it must become a paragraph.
        doc = Document()
        cell = doc.add_table(rows=1, cols=1).cell(0, 0)
        cell._tc.append(_citation_sdt("Holt (2023a, 2023b); MPO (2024a)", "C9"))
        flattened, backup = flatten_citations(_docx_bytes(doc))
        
        clean = Document(io.BytesIO(flattened))
        tc = clean.tables[0].cell(0, 0)._tc
        assert tc.find(qn("w:r")) is None  # no invalid bare run in the cell
        assert tc.find(".//" + qn("w:sdt")) is None  # the SDT was flattened
        cell_text = "".join(
            t.text or "" for p in clean.tables[0].cell(0, 0).paragraphs for t in p._p.iter(qn("w:t"))
        )
        assert "[[1]]" in cell_text
        assert backup[0]["citation_id"] == "C9"
