"""Experiment hygiene checks (INJ-03, INJ-18, INJ-19, INJ-20).

experiment.py's heavy dependencies are not imported; these checks read
the source, which is the only surface available without torch/GPU."""
from conftest import REPO

EXPERIMENT = REPO / "experiment" / "experiment.py"


def test_setup_has_no_unused_tokenizer_parameter():
    text = EXPERIMENT.read_text()
    assert "def setup(model_dir):" in text
    assert "setup(model_dir)" in text
    assert "def setup(tok" not in text


def test_model_revision_pinned_to_recorded_default():
    text = EXPERIMENT.read_text()
    # Revision recorded in experiment/RESULTS.md for the 2026-10-29 run.
    assert 'MODEL_REVISION = "989aa7980e4cf806f80c7fef2b1adb7bc71aa306"' in text
    # The pre-fix behavior resolved the revision live from the Hub.
    assert "HfApi().model_info" not in text


def test_halt_marks_partial_not_done():
    text = EXPERIMENT.read_text()
    assert "EVAL_{tag.upper()}_PARTIAL" in text
    assert "eval_{tag}.partial.json" in text


def test_requirements_declares_experiment_dependencies():
    req = REPO / "experiment" / "requirements.txt"
    assert req.exists()
    names = {line.strip().lower() for line in req.read_text().splitlines()
             if line.strip() and not line.startswith("#")}
    assert {"torch", "transformers", "peft", "huggingface_hub"} <= names
