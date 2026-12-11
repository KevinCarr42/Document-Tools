import streamlit as st

from src.formatting.report import pick
from src.i18n import get_lang, t
from src.repositories import CombinationRepository
from src.views.format_check import combination_parts, offered_workflows
from src.views.formatting_versions import flash


# The combinations staff saved on the Format page. Saving is open to everyone
# there; renaming and deleting happen here.
def render_combinations(db_path):
    language = get_lang()
    st.caption(t("fmt.comb.caption"))
    combinations = CombinationRepository(db_path).list()
    if not combinations:
        st.info(t("fmt.comb.empty"))
        return
    workflows = offered_workflows(db_path, ("staff", "both"))
    for combination in combinations:
        with st.container(border=True):
            _render_combination(db_path, combination, workflows, language)


def _render_combination(db_path, combination, workflows, language):
    st.markdown(f"**{pick(combination.name, language)}**")
    names = [
        pick(workflows[slug].definition.get("name"), language) if slug in workflows else slug
        for slug in combination.workflows
    ]
    st.caption(t("format.combination_runs", names=", ".join(names)))
    if combination_parts(combination, workflows) is None:
        st.warning(t("fmt.comb.unavailable"))
    key = f"fmt_comb_{combination.id}"
    with st.form(f"{key}_form", border=False):
        name_en = st.text_input(t("fmt.wf.name_en"), value=combination.name.get("en") or "", key=f"{key}_en")
        name_fr = st.text_input(t("fmt.wf.name_fr"), value=combination.name.get("fr") or "", key=f"{key}_fr")
        renamed = st.form_submit_button(t("fmt.comb.rename"))
    if renamed and not (name_en.strip() or name_fr.strip()):
        st.error(t("fmt.new.need_a_name"))
    elif renamed:
        CombinationRepository(db_path).rename(combination.id, {"en": name_en.strip(), "fr": name_fr.strip()})
        flash("success", t("fmt.comb.renamed"))
        st.rerun()
    if st.button(t("fmt.comb.delete"), icon=":material/delete:", key=f"{key}_delete"):
        CombinationRepository(db_path).delete(combination.id)
        flash("success", t("fmt.comb.deleted"))
        st.rerun()
