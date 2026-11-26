"""Shared fixtures. Tests never touch the network or the real data/ folder."""

from __future__ import annotations

import socket
from pathlib import Path

import pytest
import yaml

from tremor.core.config import TremorConfig, load_config

FIXTURES = Path(__file__).parent / "fixtures"
CONFIG_FILE = Path(__file__).resolve().parents[1] / "config" / "config.yaml"


@pytest.fixture
def cfg(tmp_path: Path) -> TremorConfig:
    """A valid config whose every path points into tmp_path."""
    raw = yaml.safe_load(CONFIG_FILE.read_text(encoding="utf-8"))
    raw["paths"] = {k: str(tmp_path / k) for k in raw["paths"]}
    raw["logging"]["file"] = str(tmp_path / "logs" / "tremor.log")
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump(raw), encoding="utf-8")
    return load_config(p)


@pytest.fixture(autouse=True)
def _no_network(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Block sockets unless a test is explicitly marked `network` (N7, dashboard contract)."""
    if request.node.get_closest_marker("network"):
        return

    def guard(*_a: object, **_k: object) -> None:
        raise RuntimeError(
            "network access in tests is forbidden; mark the test @pytest.mark.network"
        )

    monkeypatch.setattr(socket.socket, "connect", guard)
