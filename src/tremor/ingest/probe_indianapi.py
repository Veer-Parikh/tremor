"""Probe IndianAPI historical prices (Phase 1, F3, N3, N7).

Phase: 1 | Requirements: F3, N3, N7
In: Configured probe tickers and INDIANAPI_KEY in .env or the process environment.
Out: Immutable raw endpoint responses under data/raw/probe/.
Rule: Use only official endpoint fields and report unavailable credentials explicitly.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import typer

from tremor.core.config import TremorConfig
from tremor.core.logging import get_logger
from tremor.ingest.providers.indianapi_provider import IndianAPIProvider

log = get_logger(__name__)


def run_probe(cfg: TremorConfig) -> list[dict[str, Any]]:
    """Fetch maximum documented history for each configured probe ticker."""
    provider = IndianAPIProvider(
        cfg,
        raw_directory=Path(cfg.paths.data_raw) / "probe",
    )
    if not provider.is_configured:
        raise RuntimeError(
            "INDIANAPI_KEY is missing from .env and the process environment; probe made no requests"
        )
    end = datetime.now(ZoneInfo(cfg.market.timezone)).date()
    results: list[dict[str, Any]] = []
    for role, ticker in cfg.prices.indianapi_probe_tickers.model_dump().items():
        bars, raw_path, fetched_at, response_headers = provider.get_daily_prices_for_period(
            ticker, date.min, end, "max"
        )
        raw_payload = json.loads(raw_path.read_text(encoding="utf-8"))
        datasets = raw_payload.get("datasets", [])
        metrics = [
            str(dataset.get("metric"))
            for dataset in datasets
            if isinstance(dataset, dict) and dataset.get("metric") is not None
        ]
        result = {
            "role": role,
            "ticker": ticker,
            "rows": len(bars),
            "first_date": bars["date"].min().isoformat() if not bars.empty else None,
            "last_date": bars["date"].max().isoformat() if not bars.empty else None,
            "raw_file": str(raw_path),
            "fetched_at": fetched_at.isoformat(),
            "response_headers": response_headers,
            "response_metrics": metrics,
        }
        results.append(result)
        log.info("IndianAPI history probe completed", extra={"ctx": result})
    return results


def main() -> None:
    """Run the configured non-network testable probe entry point."""
    from tremor.cli import bootstrap

    try:
        results = run_probe(bootstrap(None))
    except RuntimeError as error:
        typer.echo(str(error), err=True)
        raise SystemExit(2) from None
    for result in results:
        typer.echo(
            f"{result['role']}: {result['ticker']} rows={result['rows']} "
            f"first={result['first_date']} last={result['last_date']} "
            f"metrics={result['response_metrics']} raw={result['raw_file']}"
        )
        frame_path = Path(str(result["raw_file"]))
        typer.echo(f"Response metadata: {frame_path.with_suffix('.meta.json')}")


if __name__ == "__main__":
    main()
