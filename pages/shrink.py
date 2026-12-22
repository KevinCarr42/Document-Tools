import hashlib
import zipfile
from io import BytesIO
from pathlib import Path

import streamlit as st

from src.i18n import t
from src.page_state import PageState
from src.proofreader import DEFAULT_DB_PATH
from src.repositories import AppSettingRepository
from src.subprocess_helpers import run_shrink
from src.utils import mb
from src.views import page_header
from src.views.document_info import show_document


# One fingerprint per image in the document, to count the images the shrinker changed.
def _image_digests(source):
    digests = set()
    if not zipfile.is_zipfile(source):
        return digests
    with zipfile.ZipFile(source) as archive:
        for name in archive.namelist():
            if not name.startswith("word/media/"):
                continue
            digest = hashlib.sha256()
            with archive.open(name) as member:
                for chunk in iter(lambda: member.read(1024 * 1024), b""):
                    digest.update(chunk)
            digests.add(digest.hexdigest())
    return digests

_, col, _ = st.columns([1, 8, 1])
with col:
    page_header("shrink", "shrink")
    
    page_state = PageState("shrink")
    page_state.init()
    running = page_state.job_running()
    
    target_mb = st.number_input(
        t("shrink.target_label"),
        min_value=1,
        max_value=100,
        value=min(AppSettingRepository(str(DEFAULT_DB_PATH)).max_document_mb(), 100),
        step=1,
        disabled=running,
    )
    maintain_quality = st.checkbox(t("shrink.maintain_quality"), value=True, disabled=running)
    
    uploaded = st.file_uploader(
        t("shrink.uploader"),
        type=["docx"],
        key="shrink_uploader",
        disabled=running,
    )
    
    page_state.reset_if_new_upload(uploaded, "shrunk_file_id")
    
    if uploaded is not None:
        original_size = uploaded.size
        show_document(uploaded)
        
        if st.session_state.shrunk_bytes is None:
            if st.button(t("shrink.button"), type="primary", disabled=running):
                page_state.start_job()
        
        if running:
            target_bytes = int(target_mb) * 1024 * 1024
            with st.spinner(t("shrink.spinner"), show_time=True):
                # Read before shrinking, since shrinking frees the upload.
                original_images = _image_digests(uploaded)
                uploaded.seek(0)
                try:
                    shrunk = run_shrink(
                        uploaded,
                        uploaded.name,
                        target_bytes=target_bytes,
                        maintain_image_quality=maintain_quality,
                    )
                except Exception as e:
                    page_state.report("error", t("shrink.failed", error=str(e)))
                    shrunk = None
            
            if shrunk is not None:
                stem = Path(uploaded.name).stem
                st.session_state.shrunk_bytes = shrunk
                st.session_state.shrunk_name = f"{stem}_shrunk.docx"
                st.session_state.shrunk_file_id = uploaded.file_id
                st.session_state.shrunk_original_size = original_size
                st.session_state.shrunk_target_bytes = target_bytes
                st.session_state.shrunk_images_changed = len(original_images - _image_digests(BytesIO(shrunk)))
                st.session_state.pop("shrink_uploader", None)
            page_state.finish_job()
    
    page_state.show_job_messages()
    
    if st.session_state.shrunk_bytes is not None:
        new_size = len(st.session_state.shrunk_bytes)
        target = st.session_state.shrunk_target_bytes
        with st.container(border=True):
            if target is not None and new_size > target:
                st.error(t("shrink.over_target", before=mb(st.session_state.shrunk_original_size), after=mb(new_size)))
            else:
                st.success(t("shrink.complete", before=mb(st.session_state.shrunk_original_size), after=mb(new_size)))
            page_state.show_job_time()
            images_changed = st.session_state.get("shrunk_images_changed")
            if images_changed:
                st.caption(t("shrink.images_changed", count=images_changed))
            st.download_button(
                label=t("common.download", filename=st.session_state.shrunk_name),
                data=st.session_state.shrunk_bytes,
                file_name=st.session_state.shrunk_name,
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                type="primary",
                icon=":material/download:",
            )

page_state.finish_job()
