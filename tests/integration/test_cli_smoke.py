"""Phase 0 exit criterion: `tremor data|train|eval` exist and run on the skeleton (F14)."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from tremor.cli import app

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("command", ["data", "train", "eval", "info"])
def test_command_runs(command: str, cfg, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    config_file = tmp_path / "config.yaml"
    result = CliRunner().invoke(app, [command, "--config", str(config_file)])
    assert result.exit_code == 0, result.output
    assert (tmp_path / "logs" / "tremor.log").exists()
