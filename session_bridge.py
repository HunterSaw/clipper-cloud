"""A stable, acknowledged browser-cookie component; never use URL tokens."""
from pathlib import Path
import streamlit.components.v1 as components

_bridge = components.declare_component("clipper_session_v2", path=str(Path(__file__).parent / "browser_session"))


def browser_session(command=None):
    return _bridge(command=command, key="clipper_session_bridge", default={"ready": False})
