import io
import random

import pytest
from docx import Document
from PIL import Image

from scripts.seed_prompts import (
    SYSTEM_PROMPT_LEXICAL,
    SYSTEM_PROMPT_TARGET_ONLY,
    SYSTEM_PROMPT_TRANSLATION,
)
from src.repositories import PromptRepository, WorkflowRepository


@pytest.fixture(autouse=True)
def no_llm_usage_log(monkeypatch):
    # helpers loads .env on import; keep a developer's LLM_USAGE_LOG setting from
    # making the suite append fake calls to the real usage log.
    monkeypatch.delenv("LLM_USAGE_LOG", raising=False)
    monkeypatch.delenv("LLM_LOG_RUN", raising=False)


@pytest.fixture
def seeded_db(tmp_path):
    # A throwaway SQLite file with the two locked workflows + their default
    # prompts wired up. Lets proofreader tests exercise the workflow-driven
    # path without touching the real data/document_tools.db.
    db_path = tmp_path / "test.db"
    prompts = PromptRepository(str(db_path))
    prompts.save_version("translation_default", SYSTEM_PROMPT_TRANSLATION, author="test")
    prompts.save_version("target_only_default", SYSTEM_PROMPT_TARGET_ONLY, author="test")
    prompts.save_version("lexical_default", SYSTEM_PROMPT_LEXICAL, author="test")
    workflows = WorkflowRepository(str(db_path))
    tx = workflows.create(
        "translation", "Translation review",
        requires_source=True, locked=True,
    )
    workflows.add_step(tx.id, 100, "prompt", prompt_name="translation_default")
    workflows.add_step(
        tx.id, 9999, "lexical",
        prompt_name="lexical_default", locked_order=True,
    )
    tg = workflows.create(
        "target_only", "Target-only review",
        requires_source=False, locked=True,
    )
    workflows.add_step(tg.id, 100, "prompt", prompt_name="target_only_default")
    return str(db_path)


# Dict that also supports attribute access, mimicking st.session_state closely
# enough for i18n / tab_guard (which use both `state["k"]` and `state.k`).
class FakeSessionState(dict):
    def __getattr__(self, name):
        if name in self:
            return self[name]
        raise AttributeError(name)
    
    def __setattr__(self, name, value):
        self[name] = value
    
    def __delattr__(self, name):
        del self[name]


@pytest.fixture
def fake_session_state(monkeypatch):
    state = FakeSessionState()
    monkeypatch.setattr("streamlit.session_state", state, raising=False)
    return state


@pytest.fixture
def make_docx():
    def build(paragraphs):
        doc = Document()
        for text in paragraphs:
            doc.add_paragraph(text)
        buffer = io.BytesIO()
        doc.save(buffer)
        return buffer.getvalue()
    
    return build


@pytest.fixture
def noise_image():
    # Random-noise image: many distinct colours and poor JPEG compressibility,
    # so re-encoding at lower quality / smaller size reliably shrinks it.
    def build(width, height, fmt="JPEG", quality=95, seed=0):
        raw = random.Random(seed).randbytes(width * height * 3)
        img = Image.frombytes("RGB", (width, height), raw)
        buffer = io.BytesIO()
        if fmt == "JPEG":
            img.save(buffer, format=fmt, quality=quality)
        else:
            img.save(buffer, format=fmt)
        return buffer.getvalue()
    
    return build


@pytest.fixture
def make_docx_with_image(noise_image):
    def build(path, width=1600, height=1600):
        image_bytes = noise_image(width, height, fmt="JPEG", quality=95)
        doc = Document()
        doc.add_paragraph("Document with an embedded image.")
        doc.add_picture(io.BytesIO(image_bytes))
        doc.save(str(path))
        return path
    
    return build
