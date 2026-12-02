"""Shared helpers for the injection-defense test surface.

Stdlib + pytest only. The experiment's heavy dependencies (torch,
transformers, peft) are never imported here: experiment.py is checked
textually where needed, and the builder is exercised as a subprocess.
"""
import importlib.util
import json
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_screen():
    return load_module("screen_under_test", REPO / "screener" / "screen.py")


def load_corpus():
    return json.loads((REPO / "data" / "battery_corpus.json").read_text())
