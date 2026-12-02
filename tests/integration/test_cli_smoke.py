"""Phase 0 exit criterion: `tremor data|train|eval` exist and run on the skeleton (F14)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from typer.testing import CliRunner

from tremor import cli
from tremor.cli import app

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("command", ["data", "train", "eval", "info"])
def test_command_runs(command: str, cfg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    config_file = tmp_path / "config.yaml"
    if command == "data":
        monkeypatch.setattr(cli.data_stage, "run", lambda *_args, **_kwargs: "fixture DQ output")
    result = CliRunner().invoke(app, [command, "--config", str(config_file)])
    assert result.exit_code == 0, result.output
    assert (tmp_path / "logs" / "tremor.log").exists()


def test_ingest_announcements_cli_dispatches(
    cfg, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_file = tmp_path / "config.yaml"
    calls: list[tuple[str, bool, str]] = []
    monkeypatch.setattr(
        cli,
        "run_announcements",
        lambda _cfg, mode, force, end: calls.append((mode, force, end.isoformat())),
    )

    result = CliRunner().invoke(
        app,
        [
            "ingest",
            "announcements",
            "--mode",
            "backfill",
            "--force",
            "--end-date",
            cfg.data.end_date.isoformat(),
            "--config",
            str(config_file),
        ],
    )

    assert result.exit_code == 0, result.output
    assert calls == [("backfill", True, cfg.data.end_date.isoformat())]


def test_ingest_master_cli_reports_snapshot_rows(cfg, tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    config_file = tmp_path / "config.yaml"
    monkeypatch.setattr(cli, "build_company_master", lambda _cfg: pd.DataFrame({"scrip_code": [1]}))
    monkeypatch.setattr(cli, "collect_corporate_actions", lambda *_args: pd.DataFrame())

    result = CliRunner().invoke(app, ["ingest", "master", "--config", str(config_file)])

    assert result.exit_code == 0, result.output
    assert "Master snapshot rows: 1; corporate actions: 0" in result.output


def test_ingest_prices_cli_passes_mode_and_limit(cfg, tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    config_file = tmp_path / "config.yaml"
    calls: list[tuple[str, int | None]] = []
    monkeypatch.setattr(
        cli,
        "collect_prices",
        lambda _cfg, **kwargs: (
            calls.append((kwargs["mode"], kwargs["limit"])) or pd.DataFrame({"ticker": ["111111"]})
        ),
    )

    result = CliRunner().invoke(
        app,
        ["ingest", "prices", "--mode", "backfill", "--limit", "1", "--config", str(config_file)],
    )

    assert result.exit_code == 0, result.output
    assert calls == [("backfill", 1)]
    assert "Price collection complete: 1 rows, 1 tickers" in result.output


def test_data_cli_passes_limit_and_end_date(cfg, tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    config_file = tmp_path / "config.yaml"
    calls: list[tuple[int | None, str | None]] = []
    monkeypatch.setattr(
        cli.data_stage,
        "run",
        lambda _cfg, limit, end_date: (
            calls.append((limit, end_date.isoformat() if end_date else None)) or "fixture report"
        ),
    )

    result = CliRunner().invoke(
        app,
        [
            "data",
            "--limit",
            "20",
            "--end-date",
            "2026-11-30",
            "--config",
            str(config_file),
        ],
    )

    assert result.exit_code == 0, result.output
    assert calls == [(20, "2026-11-30")]
    assert "fixture report" in result.output


def test_master_map_cli_prints_coverage(cfg, tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    config_file = tmp_path / "config.yaml"
    mapping = pd.DataFrame(
        {
            "scrip_code": ["111111", "222222"],
            "mapping_method": ["isin_nse", "none"],
            "no_price_source_reason": [None, "No unique ISIN match"],
        }
    )
    monkeypatch.setattr(cli, "build_latest_ticker_map", lambda _cfg: mapping)

    result = CliRunner().invoke(app, ["master", "map", "--config", str(config_file)])

    assert result.exit_code == 0, result.output
    assert "Companies mapped: 2" in result.output
    assert "Companies with no price source: 1 (50.00%)" in result.output
    assert "No unique ISIN match: 1" in result.output


def test_dq_commands_print_report_and_flags(cfg, tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    config_file = tmp_path / "config.yaml"
    monkeypatch.setattr(cli, "render_dq_report", lambda _cfg: "fixture DQ report")
    monkeypatch.setattr(cli, "render_price_event_flags", lambda _cfg: "fixture flags")

    report = CliRunner().invoke(app, ["dq", "report", "--config", str(config_file)])
    flags = CliRunner().invoke(app, ["dq", "flags", "--config", str(config_file)])

    assert report.exit_code == 0, report.output
    assert report.output.rstrip().endswith("fixture DQ report")
    assert flags.exit_code == 0, flags.output
    assert flags.output.rstrip().endswith("fixture flags")
