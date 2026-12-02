"""Network-free tests for observed BSE security and corporate-action fields."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from tremor.core.config import TremorConfig
from tremor.ingest.master import (
    CORPORATE_ACTION_COLUMNS,
    MASTER_COLUMNS,
    build_company_master,
    collect_corporate_actions,
)


def _fast_cfg(cfg: TremorConfig) -> TremorConfig:
    data = cfg.data.model_copy(
        update={
            "request_delay_seconds": 0.0,
            "max_retries": 0,
            "retry_initial_wait_seconds": 0.0,
            "retry_jitter_seconds": 0.0,
        }
    )
    return cfg.model_copy(
        update={
            "data": data,
            "master": cfg.master.model_copy(update={"statuses": ["active"]}),
        }
    )


def _security(code: str = "500002", **changes: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "SCRIP_CD": code,
        "Scrip_Name": "ABB India Ltd",
        "Status": "Active",
        "GROUP": "A",
        "ISIN_NUMBER": "INE117A01022",
        "INDUSTRY": None,
        "scrip_id": "ABB",
        "Segment": "Equity",
        "Issuer_Name": "ABB India Limited",
        "Mktcap": "154590.34",
    }
    row.update(changes)
    return row


def _action(**changes: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "scrip_code": 500002,
        "short_name": "ABB",
        "Ex_date": "01 Dec 2026",
        "Purpose": "Stock Split from Rs. 10 to Rs. 2",
        "RD_Date": "01 Dec 2026",
        "payment_date": "",
        "exdate": "20261201",
        "long_name": "ABB India Limited",
    }
    row.update(changes)
    return row


class FakeBSE:
    def __init__(
        self,
        securities: list[dict[str, Any]],
        actions: list[dict[str, Any]],
        calls: list[tuple[str, dict[str, Any]]],
    ) -> None:
        self.securities = securities
        self.action_rows = actions
        self.calls = calls

    def __enter__(self) -> FakeBSE:
        return self

    def __exit__(self, *args: object) -> bool:
        return False

    def announcements(self, **_: object) -> dict[str, Any]:
        raise AssertionError("announcement endpoint is not used by the master collector")

    def listSecurities(self, **kwargs: Any) -> list[dict[str, Any]]:  # noqa: N802
        self.calls.append(("listSecurities", kwargs))
        return self.securities

    def actions(self, **kwargs: Any) -> list[dict[str, Any]]:
        self.calls.append(("actions", kwargs))
        return self.action_rows

    def fetchIndexNames(self) -> dict[str, Any]:  # noqa: N802
        raise AssertionError("index endpoint is not used by the master collector")

    def fetchHistoricalIndexData(self, **_: Any) -> Path | None:  # noqa: N802
        raise AssertionError("index endpoint is not used by the master collector")


def test_company_master_maps_observed_fields_and_keeps_dated_snapshots(cfg) -> None:  # type: ignore[no-untyped-def]
    cfg = _fast_cfg(cfg)
    cfg = cfg.model_copy(update={"universe": cfg.universe.model_copy(update={"groups": ["B"]})})
    calls: list[tuple[str, dict[str, Any]]] = []

    first = build_company_master(
        cfg,
        snapshot_date=date(2026, 12, 1),
        client_factory=lambda **_: FakeBSE([_security(GROUP="B")], [], calls),
    )
    assert list(first.columns) == MASTER_COLUMNS
    assert first.iloc[0]["scrip_code"] == "500002"
    assert first.iloc[0]["symbol"] == "ABB"
    assert first.iloc[0]["company_name"] == "ABB India Limited"
    assert first.iloc[0]["industry"] is None
    assert first.iloc[0]["market_cap"] == 154590.34
    assert first.iloc[0]["snapshot_date"] == date(2026, 12, 1)
    assert calls[0] == (
        "listSecurities",
        {"group": "B", "status": "active", "segment": "Equity"},
    )

    raw_path = (
        Path(cfg.paths.data_raw)
        / "bse_master"
        / "snapshot_date=2026-12-01"
        / "status=active"
        / "group=B"
        / "securities.json"
    )
    raw = json.loads(raw_path.read_text(encoding="utf-8"))
    assert raw["response"] == [_security(GROUP="B")]
    assert raw["fetched_at"].endswith("+05:30")

    second = build_company_master(
        cfg,
        snapshot_date=date(2026, 12, 2),
        client_factory=lambda **_: FakeBSE([_security("500003", GROUP="B")], [], calls),
    )
    table_path = Path(cfg.paths.data_interim) / "master" / "securities.parquet"
    saved = pd.read_parquet(table_path)
    assert len(saved) == 2
    assert set(pd.to_datetime(saved["snapshot_date"]).dt.date) == {
        date(2026, 12, 1),
        date(2026, 12, 2),
    }
    assert second.iloc[0]["scrip_code"] == "500003"

    build_company_master(
        cfg,
        snapshot_date=date(2026, 12, 2),
        client_factory=lambda **_: (_ for _ in ()).throw(AssertionError("must reuse snapshot")),
    )
    assert len(calls) == 2


def test_missing_observed_security_field_is_not_guessed(cfg) -> None:  # type: ignore[no-untyped-def]
    cfg = _fast_cfg(cfg)
    incomplete = _security()
    incomplete.pop("INDUSTRY")
    with pytest.raises(ValueError, match="missing observed fields"):
        build_company_master(
            cfg,
            snapshot_date=date(2026, 12, 1),
            client_factory=lambda **_: FakeBSE([incomplete], [], []),
        )


def test_company_master_fetches_and_merges_each_configured_group(cfg) -> None:  # type: ignore[no-untyped-def]
    cfg = _fast_cfg(cfg)
    cfg = cfg.model_copy(
        update={
            "universe": cfg.universe.model_copy(update={"groups": ["A", "B"]}),
            "master": cfg.master.model_copy(update={"statuses": ["active"]}),
        }
    )
    calls: list[tuple[str, dict[str, Any]]] = []

    class GroupBSE(FakeBSE):
        def listSecurities(self, **kwargs: Any) -> list[dict[str, Any]]:  # noqa: N802
            self.calls.append(("listSecurities", kwargs))
            group = str(kwargs["group"])
            return [_security(f"50000{1 if group == 'A' else 2}", GROUP=group)]

    result = build_company_master(
        cfg,
        snapshot_date=date(2026, 12, 1),
        client_factory=lambda **_: GroupBSE([], [], calls),
    )

    assert set(result["group"]) == {"A", "B"}
    assert [call[1]["group"] for call in calls] == ["A", "B"]
    stored = pd.read_parquet(Path(cfg.paths.data_interim) / "master" / "securities.parquet")
    assert set(stored["group"]) == {"A", "B"}
    assert len(stored) == 2

    build_company_master(
        cfg,
        snapshot_date=date(2026, 12, 1),
        client_factory=lambda **_: (_ for _ in ()).throw(AssertionError("must reuse snapshot")),
    )
    assert len(calls) == 2


def test_company_master_snapshots_statuses_without_duplicate_securities(cfg) -> None:  # type: ignore[no-untyped-def]
    cfg = _fast_cfg(cfg)
    cfg = cfg.model_copy(
        update={
            "universe": cfg.universe.model_copy(update={"groups": ["A"]}),
            "master": cfg.master.model_copy(
                update={"statuses": ["active", "suspended", "delisted"]}
            ),
        }
    )
    calls: list[tuple[str, dict[str, Any]]] = []

    class StatusBSE(FakeBSE):
        def listSecurities(self, **kwargs: Any) -> list[dict[str, Any]]:  # noqa: N802
            self.calls.append(("listSecurities", kwargs))
            code = {"active": "500001", "suspended": "500002", "delisted": "500003"}[
                str(kwargs["status"])
            ]
            return [_security(code, Status=str(kwargs["status"]).title())]

    result = build_company_master(
        cfg,
        snapshot_date=date(2026, 12, 1),
        client_factory=lambda **_: StatusBSE([], [], calls),
    )

    assert set(result["status"].str.casefold()) == {"active", "suspended", "delisted"}
    assert [call[1]["status"] for call in calls] == ["active", "suspended", "delisted"]
    stored = pd.read_parquet(Path(cfg.paths.data_interim) / "master" / "securities.parquet")
    assert len(stored) == 3


def test_actions_map_ex_date_type_and_are_idempotent(cfg) -> None:  # type: ignore[no-untyped-def]
    cfg = _fast_cfg(cfg)
    calls: list[tuple[str, dict[str, Any]]] = []
    first = collect_corporate_actions(
        cfg,
        date(2025, 12, 1),
        date(2026, 12, 1),
        client_factory=lambda **_: FakeBSE([], [_action()], calls),
    )
    assert list(first.columns) == CORPORATE_ACTION_COLUMNS
    assert first.iloc[0]["scrip_code"] == "500002"
    assert first.iloc[0]["ex_date"] == date(2026, 12, 1)
    assert first.iloc[0]["action_type"] == "split"
    assert calls[0][0] == "actions"
    assert calls[0][1]["by_date"] == "ex"

    second = collect_corporate_actions(
        cfg,
        date(2025, 12, 1),
        date(2026, 12, 1),
        client_factory=lambda **_: (_ for _ in ()).throw(AssertionError("must reuse raw range")),
    )
    stored = pd.read_parquet(
        Path(cfg.paths.data_interim) / "corporate_actions" / "bse_actions.parquet"
    )
    assert len(second) == 1
    assert len(stored) == 1
    assert len(calls) == 1


def test_actions_reject_disagreeing_date_fields() -> None:
    from tremor.ingest.master import _normalize_actions

    with pytest.raises(ValueError, match="not consistent"):
        _normalize_actions(
            [_action(Ex_date="02 Dec 2026")],
            pd.Timestamp("2026-12-01", tz="Asia/Kolkata").to_pydatetime(),
            Path("raw.json"),
        )
