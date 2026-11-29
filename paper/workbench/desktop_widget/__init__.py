"""Resolve the original paper import entry to the tool's package."""
from pathlib import Path

__path__ = [str(Path(__file__).resolve().parents[3] / "tools/desktop_widget/desktop_widget")]
