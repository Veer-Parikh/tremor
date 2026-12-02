"""Fetch and display one recent BSE announcements page for schema discovery.

Phase: 1 | Requirements: F1, N3, N7
In: config/config.yaml and the most recent prior weekday.
Out: an immutable raw sample and observed API field names/values.
Rule: Do not infer announcement fields until a real response has been inspected.
"""

from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import typer

from tremor.cli import bootstrap
from tremor.common.io import write_raw_json
from tremor.core.config import TremorConfig
from tremor.core.logging import get_logger
from tremor.ingest.bse_client import BSEClient, response_rows, response_total_rows

log = get_logger(__name__)


def recent_weekday(today: date) -> date:
    """Return the previous weekday; exchange holidays require an explicit probe date."""
    candidate = today - timedelta(days=1)
    while candidate.weekday() >= 5:
        candidate -= timedelta(days=1)
    return candidate


def _saved_response(path: Path) -> tuple[dict[str, Any], dict[str, Any]] | None:
    if not path.exists():
        return None
    saved = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(saved, dict) or not isinstance(saved.get("response"), dict):
        raise ValueError(f"Existing BSE sample has an invalid envelope: {path}")
    request_params = saved.get("request_params", {})
    if not isinstance(request_params, dict):
        raise ValueError(f"Existing BSE sample has invalid request parameters: {path}")
    return saved["response"], request_params


def inspect_bse_sample(cfg: TremorConfig, trading_day: date | None = None) -> Path:
    """Fetch one page unless the immutable sample already exists, then print its observed schema."""
    selected_day = trading_day or recent_weekday(datetime.now(ZoneInfo(cfg.market.timezone)).date())
    output_path = Path(cfg.paths.data_raw) / "probe" / "bse_announcements_sample.json"
    saved = _saved_response(output_path)

    if saved is None:
        with BSEClient(cfg) as client:
            response = client.announcements_page(page_no=1, trading_day=selected_day)
        request_params = {
            "page_no": 1,
            "from_date": selected_day.isoformat(),
            "to_date": selected_day.isoformat(),
            "segment": "equity",
        }
        write_raw_json(
            output_path,
            response,
            request_params,
            fetched_at=datetime.now(ZoneInfo(cfg.market.timezone)),
        )
    else:
        response, request_params = saved
        typer.echo(f"Using existing immutable sample: {output_path}")

    rows = response_rows(response)
    total = response_total_rows(response)
    page_size = len(rows)
    pages_needed = math.ceil(total / page_size) if page_size else 0

    typer.echo(f"Request parameters: {json.dumps(request_params, ensure_ascii=False)}")
    typer.echo(f"ROWCNT: {total}")
    typer.echo(f"Pages needed (estimated from page 1 size): {pages_needed}")
    if not rows:
        typer.echo("No announcement rows in the response; field mapping cannot be confirmed.")
        return output_path

    example = rows[0]
    typer.echo("Field list:")
    for key in example:
        typer.echo(f"- {key}")
    typer.echo("Full example row:")
    typer.echo(json.dumps(example, ensure_ascii=False, default=str, indent=2))

    attachment_keys = [
        key
        for key in example
        if any(term in key.casefold() for term in ("pdf", "attach", "document", "file"))
    ]
    typer.echo("Observed attachment/PDF-like fields:")
    if attachment_keys:
        for key in attachment_keys:
            typer.echo(f"- {key}: {json.dumps(example[key], ensure_ascii=False, default=str)}")
    else:
        typer.echo("None identified by field name; attachment mapping remains unresolved.")

    log.info(
        "Inspected BSE sample",
        extra={"ctx": {"path": str(output_path), "rowcnt": total, "pages_needed": pages_needed}},
    )
    return output_path


def main() -> None:
    """Load project configuration and inspect the BSE response sample."""
    inspect_bse_sample(bootstrap(None))


if __name__ == "__main__":
    main()
