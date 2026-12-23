import hashlib
import io

from docx import Document

from src.formatting.definitions import DefinitionRepository
from src.formatting.document_look import read_template
from src.formatting.elements import image_fingerprints
from src.formatting.methods import find_regions
from src.formatting.report import confirm_choices
from src.formatting.snapshot import build_snapshot
from src.repositories import TemplateRepository

# What a template can be for: the choices of the first value the layout asks
# the user to confirm, other than the language (the series, for secondary
# publications). Empty when the layout has no such value. A "template" fact
# that looks up a list adds that list's templates (the FSAR and FSRR).
def template_labels(layout, lists, language):
    keys = {}
    for fact in layout.get("facts") or []:
        if not keys and fact.get("confirm") and fact.get("key") != "language":
            keys = dict(confirm_choices(fact, lists, language))
        if fact.get("key") == "template" and fact.get("list"):
            extra = {"list": fact["list"], "returns": fact.get("column"), "columns": ["label"]}
            keys.update(confirm_choices(extra, lists, language))
    return keys


# What is read from an uploaded Word template and kept beside it: the text of
# each part of the document the layout can find, the styles its paragraphs
# use, and a fingerprint of each image.


def derive(docx_bytes, layout):
    snapshot = build_snapshot(docx_bytes)
    regions = find_regions(snapshot, layout)
    package = Document(io.BytesIO(docx_bytes)).part.package
    images = sorted(
        (str(part.partname), hashlib.sha256(part.blob).hexdigest())
        for part in package.iter_parts()
        if part.content_type.startswith("image/")
    )
    return {
        "regions": {
            key: "\n".join(block.text for block in region.blocks if block.text.strip())
            for key, region in regions.items() if region.found
        },
        # The pictures of each region, in order, which is what image_matches
        # compares a document's pictures with.
        "region_images": {
            key: image_fingerprints(snapshot.document, [block.element for block in region.blocks])
            for key, region in regions.items() if region.found
        },
        "styles": sorted({block.style for block in snapshot.blocks if block.style}),
        "images": [{"name": name.rsplit("/", 1)[-1], "sha256": digest} for name, digest in images],
        # The page setup and the look of each style, for matches_template.
        "formatting": read_template(snapshot.document),
    }


# What differs between the template in use (old) and a new upload (new), both
# as derive returns them: parts whose text changed, parts found in only one,
# styles added and removed, and pictures added and removed.
def compare_derived(old, new):
    old_regions = old.get("regions") or {}
    new_regions = new.get("regions") or {}
    old_styles = set(old.get("styles") or [])
    new_styles = set(new.get("styles") or [])
    old_images = {image["sha256"] for image in old.get("images") or []}
    new_images = {image["sha256"] for image in new.get("images") or []}
    return {
        "changed": [
            (key, old_regions[key], new_regions[key])
            for key in new_regions if key in old_regions and old_regions[key] != new_regions[key]
        ],
        "only_new": [key for key in new_regions if key not in old_regions],
        "only_old": [key for key in old_regions if key not in new_regions],
        "styles_added": sorted(new_styles - old_styles),
        "styles_removed": sorted(old_styles - new_styles),
        "images_added": len(new_images - old_images),
        "images_removed": len(old_images - new_images),
    }


# The templates of another kind of document that the user chose to apply, as
# {"publication type/template key": {language: derived}}.
def load_chosen_templates(db_path, values):
    chosen = {}
    known = {kind.slug for kind in DefinitionRepository(db_path).list_publication_types()}
    for value in values:
        publication_type, separator, template_key = str(value).partition("/")
        if not separator or publication_type not in known:
            continue
        found = load_templates(db_path, publication_type).get(template_key)
        if found:
            chosen[value] = found
    return chosen


# What the rules read: {template key: {language: derived}} for the templates
# in use for a publication type.
def load_templates(db_path, publication_type):
    templates = {}
    if not publication_type:
        return templates
    layout = DefinitionRepository(db_path).live("publication_type", publication_type)
    repository = TemplateRepository(db_path)
    for template in repository.list(publication_type):
        if not template.active:
            continue
        derived = template.derived
        # What is kept depends on the layout, so a template read under an
        # earlier one is read again from its stored file, once. So is one read
        # before its formatting was kept.
        if layout is not None and (derived.get("layout_version") != layout.version or "formatting" not in derived):
            derived = dict(derive(repository.get_docx(template.id), layout.body), layout_version=layout.version)
            repository.set_derived(template.id, derived)
        templates.setdefault(template.template_key, {})[template.language] = derived
    return templates
