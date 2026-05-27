import streamlit as st


def back_to_settings():
    st.query_params.pop("view", None)
    st.rerun()


def open_view(view):
    st.query_params["view"] = view
    st.rerun()
