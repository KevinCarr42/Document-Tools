import gc
import json
import logging
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

logger = logging.getLogger("doc_tools.subprocess_helpers")

# We run the heavy doc operations (image compression, LLM proofreading) in
# child Python processes so their RSS is reclaimed by the OS on exit. The
# parent Streamlit process otherwise holds onto allocator arenas indefinitely
# on Windows, which compounds across consecutive multi-GB documents.
#
# Sources can be passed as bytes OR as a file-like object (e.g. Streamlit's
# UploadedFile). File-likes are streamed to disk in chunks so the parent never
# materializes a full copy of the upload — critical for multi-GB inputs.
# Once a file-like upload has been copied to disk we also release Streamlit's
# MemoryUploadedFileManager entry: that dict is the second 2 GB ref-holder
# (the first is the UploadedFile in the widget's session_state, which the
# caller is responsible for clearing).

_CHUNK = 8 * 1024 * 1024


def _python():
    return sys.executable


def _write_source(source, path):
    if isinstance(source, (bytes, bytearray, memoryview)):
        path.write_bytes(bytes(source))
        return
    if hasattr(source, "seek"):
        source.seek(0)
    with open(path, "wb") as f:
        shutil.copyfileobj(source, f, length=_CHUNK)


def _parse_progress(line):
    # A child process reports progress as "PROGRESS done/total" on stdout.
    # Returns (done, total) for a well-formed line, or None for anything else
    # (non-progress chatter, malformed payload, non-numeric counts).
    if not line.startswith("PROGRESS "):
        return None
    payload = line[len("PROGRESS "):]
    if "/" not in payload:
        return None
    done_str, total_str = payload.split("/", 1)
    if not (done_str.isdigit() and total_str.isdigit()):
        return None
    return int(done_str), int(total_str)


def _classify_subprocess_failure(stderr_text):
    # Map a child process's stderr to the exception the parent should raise.
    # "too large" is a validation-style failure the page surfaces to the user;
    # anything else is treated as a developer-facing RuntimeError.
    if "too large" in stderr_text.lower():
        return ValueError(stderr_text)
    return RuntimeError(stderr_text)


def release_upload(source):
    if not hasattr(source, "file_id"):
        return
    try:
        from streamlit.runtime import get_instance
        from streamlit.runtime.scriptrunner import get_script_run_ctx
        ctx = get_script_run_ctx()
        if ctx is None:
            return
        runtime = get_instance()
        mgr = getattr(runtime, "uploaded_file_mgr", None) or getattr(runtime, "_uploaded_file_mgr", None)
        if mgr is not None and hasattr(mgr, "remove_file"):
            mgr.remove_file(ctx.session_id, source.file_id)
    except Exception as e:
        # We poke streamlit private internals (uploaded_file_mgr.remove_file) to
        # free the upload's bytes ref. A future streamlit release could rename,
        # move, or change the semantics of any of these; surface it loudly enough
        # to be investigated rather than silently leak memory.
        logger.warning("release_upload: failed to remove upload from streamlit cache: %s", e)


def run_shrink(source, filename, target_bytes=None, maintain_image_quality=True, extreme_only=False):
    with tempfile.TemporaryDirectory(prefix="shrink_") as tmp:
        tmp = Path(tmp)
        in_path = tmp / filename
        _write_source(source, in_path)
        release_upload(source)
        gc.collect()
        out_path = tmp / f"{Path(filename).stem}_out.docx"
        
        cmd = [
            _python(), "-m", "src.shrink_cli",
            str(in_path),
            "--output", str(out_path),
        ]
        if target_bytes is not None:
            cmd.extend(["--target-bytes", str(target_bytes)])
        if not maintain_image_quality:
            cmd.append("--no-maintain-quality")
        if extreme_only:
            cmd.append("--extreme-only")
        
        # Diagnostic marker printed by THIS process. If this line is missing
        # from the console, the Streamlit server is running stale code.
        print("[run_shrink] launching shrink subprocess", file=sys.stderr, flush=True)
        # No stdout/stderr redirection: the child inherits this process's
        # console, so its prints, shrinker logs, and tracebacks appear live.
        result = subprocess.run(cmd)
        if result.returncode != 0:
            raise RuntimeError("shrink subprocess failed (see console output)")
        
        out = out_path.read_bytes()
        gc.collect()
        return out


# Returns (docx_bytes, results). results is {"records": [...], "metadata":
# ...} as written by format_cli.
# bundle, when given, is an export bundle to run the workflow from in place
# of what is published (unpublished changes being tried out).
# second, when given, is the same publication in the other language.
def run_format(source, filename, workflow_slug, db_path, stage_keys=None, apply_fixes=True, inputs=None,
               bundle=None, second=None, ai=False, usage_id=None, metadata=None):
    with tempfile.TemporaryDirectory(prefix="format_") as tmp:
        tmp = Path(tmp)
        in_path = tmp / filename
        _write_source(source, in_path)
        release_upload(source)
        gc.collect()
        docx_out = tmp / "out.docx"
        results_out = tmp / "results.json"

        cmd = [
            _python(), "-m", "src.format_cli",
            str(in_path),
            "--workflow", workflow_slug,
            "--db", str(db_path),
            "--output", str(docx_out),
            "--results-out", str(results_out),
            "--report-out", str(tmp / "report.txt"),
        ]
        if stage_keys is not None:
            cmd.extend(["--stages", ",".join(stage_keys)])
        if not apply_fixes:
            cmd.append("--no-fixes")
        if inputs:
            cmd.extend(["--inputs", json.dumps(inputs)])
        if second is not None:
            second_path = tmp / "second" / "other.docx"
            second_path.parent.mkdir()
            _write_source(second, second_path)
            cmd.extend(["--second", str(second_path)])
        if ai:
            cmd.append("--ai")
        if usage_id:
            cmd.extend(["--usage-id", usage_id])
        if bundle is not None:
            bundle_path = tmp / "bundle.json"
            bundle_path.write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")
            cmd.extend(["--bundle", str(bundle_path)])
        if metadata is not None:
            metadata_path = tmp / "metadata.json"
            metadata_path.write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
            cmd.extend(["--metadata", str(metadata_path)])

        result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "format subprocess failed")

        out_bytes = docx_out.read_bytes()
        results = json.loads(results_out.read_text(encoding="utf-8"))
        gc.collect()
        return out_bytes, results


def run_summarize(target_source, prompt_name, target_filename="document.docx", progress_callback=None, model_mode=None,
                  usage_id=None):
    with tempfile.TemporaryDirectory(prefix="summary_") as tmp:
        tmp = Path(tmp)
        in_path = tmp / target_filename
        _write_source(target_source, in_path)
        release_upload(target_source)
        gc.collect()
        summary_out = tmp / "summary.txt"
        
        cmd = [
            _python(), "-m", "src.summary_cli",
            str(in_path),
            "--prompt-name", prompt_name,
            "--summary-out", str(summary_out),
        ]
        if model_mode is not None:
            cmd.extend(["--model-mode", model_mode])
        if usage_id is not None:
            cmd.extend(["--usage-id", usage_id])
        
        err_path = tmp / "stderr.txt"
        with open(err_path, "w", encoding="utf-8") as errf:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errf, text=True, bufsize=1)
            for line in proc.stdout:
                progress = _parse_progress(line.strip())
                if progress is not None and progress_callback is not None:
                    progress_callback(*progress)
            proc.wait()
        
        if proc.returncode != 0:
            err = err_path.read_text(encoding="utf-8", errors="replace").strip() or "summary subprocess failed"
            raise _classify_subprocess_failure(err)
        
        out_text = summary_out.read_text(encoding="utf-8")
        gc.collect()
        return out_text


def run_proofread(target_source, workflow_slug, source_source=None, target_filename="document.docx", max_iterations=3, progress_callback=None, model_mode=None,
                  usage_id=None, notes_language=None):
    with tempfile.TemporaryDirectory(prefix="proofread_") as tmp:
        tmp = Path(tmp)
        in_path = tmp / target_filename
        _write_source(target_source, in_path)
        release_upload(target_source)
        src_path = None
        if source_source is not None:
            src_path = tmp / f"source_{target_filename}"
            _write_source(source_source, src_path)
            release_upload(source_source)
        gc.collect()
        docx_out = tmp / "out.docx"
        changes_out = tmp / "changes.txt"
        
        cmd = [
            _python(), "-m", "src.proofread_cli",
            str(in_path),
            "--workflow-slug", workflow_slug,
            "--max-iterations", str(max_iterations),
            "--docx-out", str(docx_out),
            "--changes-out", str(changes_out),
        ]
        if src_path is not None:
            cmd.extend(["--source", str(src_path)])
        if notes_language is not None:
            cmd.extend(["--notes-language", notes_language])
        if model_mode is not None:
            cmd.extend(["--model-mode", model_mode])
        if usage_id is not None:
            cmd.extend(["--usage-id", usage_id])
        
        err_path = tmp / "stderr.txt"
        with open(err_path, "w", encoding="utf-8") as errf:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errf, text=True, bufsize=1)
            for line in proc.stdout:
                progress = _parse_progress(line.strip())
                if progress is not None and progress_callback is not None:
                    progress_callback(*progress)
            proc.wait()
        
        if proc.returncode != 0:
            err = err_path.read_text(encoding="utf-8", errors="replace").strip() or "proofread subprocess failed"
            raise _classify_subprocess_failure(err)
        
        out_bytes = docx_out.read_bytes()
        out_text = changes_out.read_text(encoding="utf-8")
        gc.collect()
        return out_bytes, out_text


def run_refine(target_bytes, workflow_slug, instruction, paragraph_numbers, source_bytes=None,
               progress_callback=None, model_mode=None, model_name=None, usage_id=None,
               notes_language=None):
    with tempfile.TemporaryDirectory(prefix="refine_") as tmp:
        tmp = Path(tmp)
        in_path = tmp / "target.docx"
        in_path.write_bytes(target_bytes)
        docx_out = tmp / "out.docx"
        changes_out = tmp / "changes.txt"
        
        cmd = [
            _python(), "-m", "src.refine_cli",
            str(in_path),
            "--workflow-slug", workflow_slug,
            "--instruction", instruction,
            "--paragraphs", paragraph_numbers,
            "--docx-out", str(docx_out),
            "--changes-out", str(changes_out),
        ]
        if source_bytes is not None:
            src_path = tmp / "source.docx"
            src_path.write_bytes(source_bytes)
            cmd.extend(["--source", str(src_path)])
        if model_name is not None:
            cmd.extend(["--model", model_name])
        if notes_language is not None:
            cmd.extend(["--notes-language", notes_language])
        if model_mode is not None:
            cmd.extend(["--model-mode", model_mode])
        if usage_id is not None:
            cmd.extend(["--usage-id", usage_id])
        
        err_path = tmp / "stderr.txt"
        with open(err_path, "w", encoding="utf-8") as errf:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errf, text=True, bufsize=1)
            for line in proc.stdout:
                progress = _parse_progress(line.strip())
                if progress is not None and progress_callback is not None:
                    progress_callback(*progress)
            proc.wait()
        
        if proc.returncode != 0:
            err = err_path.read_text(encoding="utf-8", errors="replace").strip() or "refine subprocess failed"
            raise _classify_subprocess_failure(err)
        
        out_bytes = docx_out.read_bytes()
        out_text = changes_out.read_text(encoding="utf-8")
        gc.collect()
        return out_bytes, out_text
