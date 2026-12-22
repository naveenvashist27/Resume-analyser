"""Smoke tests for the Streamlit UI, run headless with Streamlit's AppTest."""
from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "app.py")


def test_app_renders_without_error():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert at.title[0].value == "Resume Matcher"


def test_app_ranks_sample_resumes():
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.button[0].click().run()                       # load sample job + resumes
    at.button[1].click().run()                       # rank
    assert not at.exception
    table = at.dataframe[0].value
    assert list(table["Resume"])[:2] == ["1_strong_match.txt", "2_partial_match.txt"]
    assert any("5_empty_input.txt" in e.value for e in at.error)   # empty sample is reported, not ranked
