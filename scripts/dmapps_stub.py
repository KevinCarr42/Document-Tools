import json
import re
from http.server import BaseHTTPRequestHandler, HTTPServer

# A stand-in for the DM Apps publication-metadata endpoint, for trying the
# DM Apps box on the Format page before the real endpoint exists.
#
#   uv run python scripts/dmapps_stub.py
#
# then, in .env:
#
#   DMAPPS_METADATA_URL=http://127.0.0.1:8765/api/documents/{document_id}/publication-metadata
#
# Edit DOCUMENTS to match the document being tried.

PORT = 8765
DOCUMENTS = {
    "1407": {
        "document_id": 1407,
        "process_id": 512,
        "publication_number": "2025/026",
        "isbn_en": "978-0-660-77394-0",
        "isbn_fr": "978-0-660-77395-7",
        "catalog_number_en": "Fs70-6/2025-026E-PDF",
        "catalog_number_fr": "Fs70-6/2025-026F-PDF",
        "issn": "1919-5087",
        "publication_year": 2025,
        "anticipated_posting_date": "2025-06-15",
        "lead_region_en": "Pacific",
        "lead_region_fr": "Pacifique",
        "report_series": "Science Advisory Report",
        "document_type": "SAR",
        "title_en": "Yellowtail Rockfish (Sebastes flavidus) Stock Assessment for British Columbia in 2024",
        "title_fr": "Évaluation du stock de sébaste à queue jaune (Sebastes flavidus) en Colombie-Britannique en 2024",
    },
}
_PATH = re.compile(r"^/api/documents/(\d+)/publication-metadata/?$")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        match = _PATH.match(self.path)
        document = DOCUMENTS.get(match.group(1)) if match else None
        body = json.dumps(document or {"detail": "Not found."}).encode("utf-8")
        self.send_response(200 if document else 404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    print(f"DM Apps stub on http://127.0.0.1:{PORT} (documents: {', '.join(DOCUMENTS)})")
    HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
