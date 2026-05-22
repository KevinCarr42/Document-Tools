from collections import namedtuple

# A pipeline stage. `run(docx_bytes) -> (docx_bytes, summary)` transforms the
# document; `render(summary, t) -> list[str]` produces that stage's report
# section (`t` is the i18n translator). `key` is a stable identifier.
Step = namedtuple("Step", ["key", "run", "render"])


def run_pipeline(docx_bytes, steps):
    # Thread the document through each step in order, collecting (step, summary)
    # pairs so the caller can render a per-step report. A step that raises
    # aborts the run — the caller never sees a partially-processed document.
    results = []
    for step in steps:
        docx_bytes, summary = step.run(docx_bytes)
        results.append((step, summary))
    return docx_bytes, results
