"""Network-free tests for PDF status handling, extraction, fallback, and idempotency."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from datetime import datetime
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import pymupdf
import pytest
from PIL import Image

from tremor.core.config import TremorConfig
from tremor.ingest import pdfs
from tremor.ingest.pdfs import collect_announcement_pdfs


class FixtureResponse:
    def __init__(
        self,
        payload: bytes = b"",
        *,
        status_code: int = 200,
        content_type: str = "application/pdf",
    ) -> None:
        self.payload = payload
        self.status_code = status_code
        self.headers = {
            "Content-Type": content_type,
            "Content-Length": str(len(payload)),
        }
        self.closed = False

    def iter_content(self, chunk_size: int = 1) -> Iterator[bytes]:
        del chunk_size
        yield self.payload

    def close(self) -> None:
        self.closed = True


def _pdf(text: str | None = None, *, image_only: bool = False, encrypted: bool = False) -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    if text is not None:
        page.insert_text((72, 72), text)
    if image_only:
        image = Image.new("RGB", (40, 40), color="white")
        stream = BytesIO()
        image.save(stream, format="PNG")
        page.insert_image(pymupdf.Rect(72, 72, 112, 112), stream=stream.getvalue())
    output = BytesIO()
    if encrypted:
        document.save(
            output,
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            owner_pw="owner-secret",
            user_pw="user-secret",
        )
    else:
        document.save(output)
    document.close()
    return output.getvalue()


def _announcement(code: str, ann_id: str, attachment: str | None) -> dict[str, object]:
    url = (
        f"https://www.bseindia.com/xml-data/corpfiling/AttachLive/{attachment}"
        if attachment
        else None
    )
    return {
        "ann_id": ann_id,
        "scrip_code": code,
        "category": "Company Update",
        "subcategory": "General",
        "headline": f"Headline {ann_id}",
        "attachment_name": attachment,
        "pdf_url": url,
        "dissemination_time_ist": pd.Timestamp("2026-11-27T10:00:00+05:30"),
    }


def _cfg(cfg: TremorConfig, *, keep_pdfs: bool = True, keep_sample_n: int = 0) -> TremorConfig:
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
            "universe": cfg.universe.model_copy(
                update={"groups": ["A"], "require_nse_listing": True}
            ),
            "pdf": cfg.pdf.model_copy(
                update={
                    "keep_pdfs": keep_pdfs,
                    "keep_sample_n": keep_sample_n,
                    "min_alpha_chars": 1,
                }
            ),
        }
    )


def _inputs(cfg: TremorConfig) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    announcements = pd.DataFrame(
        [
            _announcement("100", "text", "text.pdf"),
            _announcement("100", "image", "image.pdf"),
            _announcement("100", "corrupt", "corrupt.pdf"),
            _announcement("100", "encrypted", "encrypted.pdf"),
            _announcement("100", "history", "history.pdf"),
            _announcement("100", "none", None),
        ]
    )
    master = pd.DataFrame({"scrip_code": ["100"], "group": ["A"]})
    ticker_map = pd.DataFrame({"scrip_code": ["100"], "nse_symbol": ["TEST"]})
    return announcements, master, ticker_map


def test_pdf_tiers_are_disjoint_and_preserve_other_tier_artifacts(
    cfg: TremorConfig, monkeypatch
) -> None:
    cfg = _cfg(cfg)
    pdf = cfg.pdf.model_copy(
        update={
            "tier1a_categories": ["Credit Rating"],
            "tier1b_categories": ["Integrated Filing - Financial"],
            "exclude_categories": ["Routine"],
        }
    )
    cfg = cfg.model_copy(update={"pdf": pdf})
    _, master, ticker_map = _inputs(cfg)
    monkeypatch.setattr("tremor.ingest.universe._read_latest_master", lambda _: master)
    monkeypatch.setattr("tremor.ingest.universe._read_ticker_map", lambda _: ticker_map)
    announcements = pd.DataFrame(
        [
            dict(_announcement("100", "one", None), subcategory="  CREDIT   RATING "),
            dict(_announcement("100", "seasonal", None), category="Integrated Filing - Financial"),
            _announcement("100", "two", None),
            dict(
                _announcement("100", "excluded", None),
                category="Routine",
                subcategory="Credit Rating",
            ),
        ]
    )

    first = collect_announcement_pdfs(cfg, announcements, tier="1a")
    assert set(first.manifest["ann_id"]) == {"one", "excluded"}

    seasonal = collect_announcement_pdfs(cfg, announcements, tier="1b")
    assert set(seasonal.manifest["ann_id"]) == {"one", "seasonal", "excluded"}

    second = collect_announcement_pdfs(cfg, announcements, tier="2")
    assert second.manifest.set_index("ann_id")["status"].to_dict() == {
        "one": "no_attachment",
        "seasonal": "no_attachment",
        "two": "no_attachment",
        "excluded": "skipped_by_scope",
    }

    combined = collect_announcement_pdfs(cfg, announcements, tier="all")
    pd.testing.assert_frame_equal(combined.manifest, second.manifest)


def test_pdf_statuses_attachhis_fallback_and_rerun_idempotency(
    cfg: TremorConfig, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    cfg = _cfg(cfg)
    monkeypatch.setattr(
        "tremor.ingest.pdfs._aware_now",
        lambda: datetime(2026, 12, 2, tzinfo=ZoneInfo("Asia/Kolkata")),
    )
    announcements, master, ticker_map = _inputs(cfg)
    monkeypatch.setattr(
        "tremor.ingest.universe._read_latest_master",
        lambda _cfg: master,
    )
    monkeypatch.setattr(
        "tremor.ingest.universe._read_ticker_map",
        lambda _cfg: ticker_map,
    )
    payloads = {
        "text.pdf": _pdf("Execution of purchase order"),
        "image.pdf": _pdf(image_only=True),
        "corrupt.pdf": b"not a PDF",
        "encrypted.pdf": _pdf("secret filing", encrypted=True),
        "history.pdf": _pdf("Historical filing"),
    }
    calls: list[str] = []

    def getter(url: str, **_: object) -> FixtureResponse:
        calls.append(url)
        name = url.rsplit("/", 1)[-1]
        if "AttachLive" in url and name == "history.pdf":
            return FixtureResponse(status_code=404, content_type="text/html")
        return FixtureResponse(payloads[name])

    from tremor.ingest.universe import build_in_universe_announcements

    def build_view(
        _cfg: TremorConfig,
        announcements: pd.DataFrame | None = None,
        **kwargs: object,
    ) -> pd.DataFrame:
        return build_in_universe_announcements(
            _cfg,
            announcements=announcements,
            master=master,
            ticker_map=ticker_map,
            **kwargs,
        )

    monkeypatch.setattr("tremor.ingest.pdfs.build_in_universe_announcements", build_view)
    result = collect_announcement_pdfs(cfg, announcements, getter=getter)

    extracted = result.extracted_text.set_index("ann_id")
    assert extracted.loc["text", "status"] == "ok"
    assert "Execution of purchase order" in extracted.loc["text", "text"]
    assert extracted.loc["image", "status"] == "no_text"
    assert extracted.loc["corrupt", "status"] == "corrupt"
    assert extracted.loc["encrypted", "status"] == "encrypted"
    assert extracted.loc["history", "status"] == "ok"
    assert "Historical filing" in extracted.loc["history", "text"]
    assert extracted.loc["text", "body_text"] == "Execution of purchase order"
    assert extracted.loc["text", "readable"]
    assert extracted.loc["text", "n_alpha_chars"] >= cfg.pdf.min_alpha_chars
    assert "none" not in set(extracted.index)
    assert "no_attachment" in set(result.manifest["status"])
    assert "http_error" in set(result.manifest["status"])
    history_rows = result.manifest.loc[result.manifest["ann_id"] == "history"]
    assert history_rows["url_used"].tolist() == [
        "https://www.bseindia.com/xml-data/corpfiling/AttachLive/history.pdf",
        "https://www.bseindia.com/xml-data/corpfiling/AttachHis/history.pdf",
    ]
    raw_pdf = Path(cfg.paths.data_raw) / "pdfs" / "2026" / "11" / "text.pdf"
    assert raw_pdf.exists()
    request_count = len(calls)

    rerun = collect_announcement_pdfs(cfg, announcements, getter=getter)
    assert len(calls) == request_count
    assert len(rerun.manifest) == len(result.manifest)


def test_pdf_uses_archive_first_strictly_after_cutoff(cfg: TremorConfig, monkeypatch) -> None:
    cfg = _cfg(cfg)
    _, master, ticker_map = _inputs(cfg)
    monkeypatch.setattr("tremor.ingest.universe._read_latest_master", lambda _: master)
    monkeypatch.setattr("tremor.ingest.universe._read_ticker_map", lambda _: ticker_map)
    monkeypatch.setattr(
        "tremor.ingest.pdfs._aware_now",
        lambda: datetime(2026, 12, 2, tzinfo=ZoneInfo("Asia/Kolkata")),
    )
    boundary = _announcement("100", "boundary", "boundary.pdf")
    boundary["dissemination_time_ist"] = pd.Timestamp("2026-11-02T10:00:00+05:30")
    older = _announcement("100", "older", "older.pdf")
    older["dissemination_time_ist"] = pd.Timestamp("2026-11-01T10:00:00+05:30")

    def getter(url: str, **_: object) -> FixtureResponse:
        if "AttachHis/older.pdf" in url:
            return FixtureResponse(status_code=404, content_type="text/html")
        return FixtureResponse(_pdf("Filing text"))

    result = collect_announcement_pdfs(cfg, pd.DataFrame([boundary, older]), getter=getter)
    assert result.manifest["url_used"].str.split("/").str[-2:].tolist() == [
        ["AttachHis", "older.pdf"],
        ["AttachLive", "older.pdf"],
        ["AttachLive", "boundary.pdf"],
    ]
    assert set(result.extracted_text["status"]) == {"ok"}


def test_keep_pdfs_false_removes_only_successfully_extracted_pdf(
    cfg: TremorConfig, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    cfg = _cfg(cfg, keep_pdfs=False)
    announcements = pd.DataFrame([_announcement("100", "text", "text.pdf")])
    master = pd.DataFrame({"scrip_code": ["100"], "group": ["A"]})
    ticker_map = pd.DataFrame({"scrip_code": ["100"], "nse_symbol": ["TEST"]})

    def build_view(
        _cfg: TremorConfig,
        announcements: pd.DataFrame | None = None,
        **kwargs: object,
    ) -> pd.DataFrame:
        from tremor.ingest.universe import build_in_universe_announcements

        return build_in_universe_announcements(
            _cfg,
            announcements=announcements,
            master=master,
            ticker_map=ticker_map,
            **kwargs,
        )

    monkeypatch.setattr("tremor.ingest.pdfs.build_in_universe_announcements", build_view)
    collect_announcement_pdfs(
        cfg,
        announcements,
        getter=lambda _url, **_: FixtureResponse(_pdf("Body text")),
    )
    assert not (Path(cfg.paths.data_raw) / "pdfs" / "2026" / "11" / "text.pdf").exists()
    assert Path(cfg.paths.data_interim, "announcement_text", "manifest.parquet").exists()


def test_existing_raw_pdf_is_adopted_after_interrupted_manifest_write(
    cfg: TremorConfig, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    cfg = _cfg(cfg)
    announcements = pd.DataFrame([_announcement("100", "text", "text.pdf")])
    master = pd.DataFrame({"scrip_code": ["100"], "group": ["A"]})
    ticker_map = pd.DataFrame({"scrip_code": ["100"], "nse_symbol": ["TEST"]})
    raw_pdf = Path(cfg.paths.data_raw) / "pdfs" / "2026" / "11" / "text.pdf"
    raw_pdf.parent.mkdir(parents=True, exist_ok=True)
    payload = _pdf("Recovered from the immutable raw file")
    raw_pdf.write_bytes(payload)

    def build_view(
        _cfg: TremorConfig,
        announcements: pd.DataFrame | None = None,
        **kwargs: object,
    ) -> pd.DataFrame:
        from tremor.ingest.universe import build_in_universe_announcements

        return build_in_universe_announcements(
            _cfg,
            announcements=announcements,
            master=master,
            ticker_map=ticker_map,
            **kwargs,
        )

    monkeypatch.setattr("tremor.ingest.pdfs.build_in_universe_announcements", build_view)
    result = collect_announcement_pdfs(
        cfg,
        announcements,
        getter=lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError("must reuse raw PDF")),
    )

    assert result.extracted_text.iloc[0]["status"] == "ok"
    assert result.extracted_text.iloc[0]["sha256"] == hashlib.sha256(payload).hexdigest()
    assert result.manifest.iloc[0]["http_status"] is None


def test_excluded_subcategory_is_manifested_without_downloading(
    cfg: TremorConfig, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    cfg = _cfg(cfg)
    announcement = _announcement("100", "routine", "routine.pdf")
    announcement["subcategory"] = "Newspaper Publication"
    announcements = pd.DataFrame([announcement])
    master = pd.DataFrame({"scrip_code": ["100"], "group": ["A"]})
    ticker_map = pd.DataFrame({"scrip_code": ["100"], "nse_symbol": ["TEST"]})
    calls: list[str] = []

    def build_view(
        _cfg: TremorConfig,
        announcements: pd.DataFrame | None = None,
        **kwargs: object,
    ) -> pd.DataFrame:
        from tremor.ingest.universe import build_in_universe_announcements

        return build_in_universe_announcements(
            _cfg,
            announcements=announcements,
            master=master,
            ticker_map=ticker_map,
            **kwargs,
        )

    monkeypatch.setattr("tremor.ingest.pdfs.build_in_universe_announcements", build_view)

    def forbidden_getter(url: str, **_: object) -> FixtureResponse:
        calls.append(url)
        raise AssertionError("excluded category must not be downloaded")

    result = collect_announcement_pdfs(
        cfg,
        announcements,
        getter=forbidden_getter,
    )

    assert calls == []
    assert result.extracted_text.empty
    assert result.manifest.iloc[-1]["status"] == "skipped_by_scope"


def test_random_sample_pdf_is_kept_with_text_only_retention(cfg: TremorConfig, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    cfg = _cfg(cfg, keep_pdfs=False, keep_sample_n=1)
    announcements = pd.DataFrame([_announcement("100", "sample", "sample.pdf")])
    master = pd.DataFrame({"scrip_code": ["100"], "group": ["A"]})
    ticker_map = pd.DataFrame({"scrip_code": ["100"], "nse_symbol": ["TEST"]})

    def build_view(
        _cfg: TremorConfig,
        announcements: pd.DataFrame | None = None,
        **kwargs: object,
    ) -> pd.DataFrame:
        from tremor.ingest.universe import build_in_universe_announcements

        return build_in_universe_announcements(
            _cfg,
            announcements=announcements,
            master=master,
            ticker_map=ticker_map,
            **kwargs,
        )

    monkeypatch.setattr("tremor.ingest.pdfs.build_in_universe_announcements", build_view)
    collect_announcement_pdfs(
        cfg,
        announcements,
        getter=lambda _url, **_: FixtureResponse(_pdf("Sample text")),
    )
    assert (Path(cfg.paths.data_raw) / "pdfs" / "2026" / "11" / "sample.pdf").exists()


def test_text_quality_and_boilerplate_stripping(cfg: TremorConfig) -> None:  # type: ignore[no-untyped-def]
    from tremor.ingest.pdfs import _strip_boilerplate, _text_quality

    text = (
        "Company address\nExchange address\nDear Sir/Madam,\n"
        "Sub: Contract award\nOrder value (cid:123) confirmed.\n"
    )
    quality = _text_quality(text, cfg)

    assert quality["body_text"].startswith("Sub: Contract award")
    assert quality["cid_ratio"] > 0
    assert not quality["readable"]
    assert "Company address" not in _strip_boilerplate(text)
    assert quality["n_alpha_chars"] == sum(character.isalpha() for character in text)


def test_checkpoint_batches_writes_and_flushes_on_interruption(cfg, monkeypatch) -> None:
    cfg = _cfg(cfg, keep_pdfs=False)
    cfg = cfg.model_copy(update={"data": cfg.data.model_copy(update={"batch_size": 2})})
    announcements = pd.DataFrame([_announcement("100", str(i), f"{i}.pdf") for i in range(4)])
    monkeypatch.setattr(pdfs, "build_in_universe_announcements", lambda *_a, **_k: announcements)
    body = _pdf("A checkpointed exchange filing")
    writes = []
    quality_checks = []
    write = pdfs._atomic_parquet
    quality = pdfs._text_quality

    def record_write(frame, path):
        if path.name == "part.parquet":
            writes.append(len(frame))
        write(frame, path)

    def record_quality(text, config):
        quality_checks.append(text)
        return quality(text, config)

    def stop_at_fourth(url, **_):
        if url.endswith("/3.pdf"):
            raise RuntimeError("interrupted")
        return FixtureResponse(body)

    monkeypatch.setattr(pdfs, "_atomic_parquet", record_write)
    monkeypatch.setattr(pdfs, "_text_quality", record_quality)
    with pytest.raises(RuntimeError, match="interrupted"):
        collect_announcement_pdfs(cfg, announcements, getter=stop_at_fourth)
    assert writes == [2, 3]
    assert len(quality_checks) == 3

    requests = []

    def resume(url, **_):
        requests.append(url.rsplit("/", 1)[-1])
        return FixtureResponse(body)

    result = collect_announcement_pdfs(cfg, announcements, getter=resume)
    assert requests == ["3.pdf"]
    assert len(quality_checks) == 4
    assert result.extracted_text["ann_id"].tolist() == ["0", "1", "2", "3"]
    assert len(result.manifest) == 4


def test_failed_text_checkpoint_keeps_pdf_for_resume(cfg, monkeypatch) -> None:
    cfg = _cfg(cfg, keep_pdfs=False)
    announcements = pd.DataFrame([_announcement("100", "sample", "sample.pdf")])
    monkeypatch.setattr(pdfs, "build_in_universe_announcements", lambda *_a, **_k: announcements)
    raw_pdf = cfg.paths.data_raw / "pdfs" / "2026" / "11" / "sample.pdf"
    write = pdfs._atomic_parquet

    def fail_text(frame, path):
        if path.name == "part.parquet":
            raise OSError("simulated storage error")
        write(frame, path)

    monkeypatch.setattr(pdfs, "_atomic_parquet", fail_text)
    with pytest.raises(OSError, match="simulated storage error"):
        collect_announcement_pdfs(
            cfg, announcements, getter=lambda *_a, **_k: FixtureResponse(_pdf("Recoverable PDF"))
        )
    assert raw_pdf.exists()
    monkeypatch.setattr(pdfs, "_atomic_parquet", write)

    def fail_http(*_args, **_kwargs):
        raise AssertionError("resume should use the raw PDF")

    result = collect_announcement_pdfs(cfg, announcements, getter=fail_http)
    assert result.extracted_text["status"].tolist() == ["ok"]
    assert len(result.manifest) == 1
    assert not raw_pdf.exists()
