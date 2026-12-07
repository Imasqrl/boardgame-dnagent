from pathlib import Path
import runpy

import streamlit as st

try:
    st.secrets.get("BGG_API_TOKEN")
except FileNotFoundError:
    pass

st.session_state["_dnagent_hosted_mode"] = True
runpy.run_path(str(Path(__file__).with_name("app.py")), run_name="__main__")
