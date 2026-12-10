FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_SYSTEM_PYTHON=1 \
    UV_LINK_MODE=copy

RUN pip install --no-cache-dir uv

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY src ./src
COPY pages ./pages
COPY author_pages ./author_pages
COPY .streamlit ./.streamlit
COPY streamlit_app.py author_app.py schema.sql ./
COPY docs/user_guide ./docs/user_guide
COPY data/format_seeds ./data/format_seeds
COPY data/format_specs ./data/format_specs
COPY data/translation_issues.json ./data/
COPY data/lexical_constraints ./data/lexical_constraints
COPY scripts/seed_prompts.py scripts/seed_formatting.py scripts/import_lexical_constraints.py ./scripts/

# One image for both apps. The staff app is the default; run the author app
# from the same image with:
#   -e APP=author_app.py -e STREAMLIT_SERVER_PORT=8502 -e STREAMLIT_SERVER_MAX_UPLOAD_SIZE=200
# Streamlit reads these over .streamlit/config.toml.
# The database is in /app/db, apart from the shipped files in /app/data, so
# both apps can share one volume that keeps it: -v document-tools-db:/app/db
ENV APP=streamlit_app.py \
    DOCUMENT_TOOLS_DB=/app/db/document_tools.db \
    STREAMLIT_SERVER_ADDRESS=0.0.0.0 \
    STREAMLIT_SERVER_PORT=8501 \
    STREAMLIT_SERVER_HEADLESS=true \
    STREAMLIT_SERVER_RUN_ON_SAVE=false \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false

EXPOSE 8501 8502

# The seed scripts are safe to re-run, so every start brings the database's
# prompts and shipped checklists up to date. The glossary is loaded into a
# new database only; to reload it from the source files later, run
# import_lexical_constraints.py without --if-empty, which replaces it.
CMD ["sh", "-c", "uv run --no-dev python scripts/seed_prompts.py && uv run --no-dev python scripts/seed_formatting.py && uv run --no-dev python scripts/import_lexical_constraints.py --if-empty && exec uv run --no-dev streamlit run \"$APP\""]
