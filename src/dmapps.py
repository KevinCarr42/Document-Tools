import json
import os
import re
import urllib.error
import urllib.request
from datetime import date

from dotenv import load_dotenv

load_dotenv(override=True)

# Publication details from the CSAS DM Apps document record, by document ID.
# A process can hold several publications, so the numbers are looked up per
# document; the lead region comes from the document's process. This is the
# only module that knows the endpoint; the formatting engine sees a plain
# dict of values (see as_values) and works the same with none.
#
# DMAPPS_METADATA_URL is the address with {document_id} where the number goes,
# for example https://dmapps/api/documents/{document_id}/publication-metadata.
# DMAPPS_API_TOKEN, when set, is sent as "Authorization: Token <token>".

TIMEOUT_SECONDS = 10
_DOCUMENT_ID = re.compile(r"^\d{1,10}$")
_MONTHS = {
    "en": ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December"),
    "fr": ("Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet", "Août", "Septembre", "Octobre",
           "Novembre", "Décembre"),
}

# reason — "not_configured" | "bad_id" | "not_found" | "refused" | "unavailable"
class DmAppsError(RuntimeError):
    def __init__(self, reason, detail=""):
        super().__init__(detail or reason)
        self.reason = reason


def is_configured():
    return bool(os.getenv("DMAPPS_METADATA_URL"))


def _request(document_id):
    url = os.getenv("DMAPPS_METADATA_URL").replace("{document_id}", document_id)
    if not url.lower().startswith(("https://", "http://")):
        raise DmAppsError("not_configured", "DMAPPS_METADATA_URL is not a web address")
    headers = {"Accept": "application/json"}
    token = os.getenv("DMAPPS_API_TOKEN")
    if token:
        headers["Authorization"] = f"Token {token}"
    return urllib.request.Request(url, headers=headers)


# Returns the endpoint's JSON object. Raises DmAppsError, whose reason says
# what to tell the user.
def fetch_publication_metadata(document_id):
    document_id = str(document_id or "").strip()
    if not is_configured():
        raise DmAppsError("not_configured")
    if not _DOCUMENT_ID.match(document_id):
        raise DmAppsError("bad_id")
    request = _request(document_id)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        reason = "unavailable"
        if error.code == 404:
            reason = "not_found"
        if error.code in (401, 403):
            reason = "refused"
        raise DmAppsError(reason, f"HTTP {error.code}")
    except (OSError, ValueError) as error:
        raise DmAppsError("unavailable", f"{type(error).__name__}: {error}")
    if not isinstance(payload, dict):
        raise DmAppsError("unavailable", "the answer was not a JSON object")
    return payload


def _month_and_year(iso_date, language):
    try:
        day = date.fromisoformat(str(iso_date))
    except ValueError:
        return None
    return f"{_MONTHS[language][day.month - 1]} {day.year}"


# What the layout's "metadata" facts read: the endpoint's fields as text,
# empty ones left out, plus release_date_en and release_date_fr, the posting
# date written the way the cover footer shows it ("June 2026", "Juin 2026").
def as_values(payload):
    values = {key: str(value).strip() for key, value in payload.items() if value not in (None, "") and str(value).strip()}
    for language in _MONTHS:
        written = _month_and_year(payload.get("anticipated_posting_date"), language)
        if written:
            values[f"release_date_{language}"] = written
    return values
