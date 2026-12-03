"""Polite, paginated wrapper for the BSE India API.

Phase: 1 | Requirements: F1, N3, N7
In: one trading day and BSE announcement page numbers.
Out: unmodified API response dictionaries, including every page for that day.
Rule: Never parallelize BSE calls; retry only timeouts and connection failures.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import date, datetime
from datetime import time as datetime_time
from pathlib import Path
from types import TracebackType
from typing import Any, Protocol, TypeVar, cast
from zoneinfo import ZoneInfo

from tenacity import (
    RetryCallState,
    Retrying,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)

from tremor.core.config import TremorConfig
from tremor.core.http_retry import is_transient_http_error, track_request_retries
from tremor.core.logging import get_logger

log = get_logger(__name__)
_BSE_REQUEST_LOCK = threading.Lock()
_LAST_REQUEST_STARTED: float | None = None
_T = TypeVar("_T")


class BSEAPI(Protocol):
    """Subset of the BSE package contract used by this wrapper."""

    def __enter__(self) -> BSEAPI: ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool | None: ...

    def announcements(
        self,
        page_no: int = 1,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
        segment: str = "equity",
    ) -> dict[str, Any]: ...

    def listSecurities(  # noqa: N802
        self,
        industry: str = "",
        scripcode: str = "",
        group: str = "A",
        segment: str = "Equity",
        status: str = "Active",
    ) -> list[dict[str, Any]]: ...

    def actions(
        self,
        segment: str = "equity",
        from_date: datetime | None = None,
        to_date: datetime | None = None,
        by_date: str = "ex",
    ) -> list[dict[str, Any]]: ...

    def fetchIndexNames(self) -> dict[str, Any]: ...  # noqa: N802

    def fetchHistoricalIndexData(  # noqa: N802
        self,
        index: str,
        from_date: date,
        to_date: date,
        period: str = "D",
        folder: str | Path | None = None,
    ) -> Path | None: ...

    def bhavcopyReport(  # noqa: N802
        self, date: datetime, folder: str | Path | None = None
    ) -> Path: ...


BSEFactory = Callable[..., BSEAPI]


def response_total_rows(response: dict[str, Any]) -> int:
    """Read the documented total row count and validate its response shape."""
    table1 = response.get("Table1")
    if not isinstance(table1, list) or not table1 or not isinstance(table1[0], dict):
        raise ValueError("BSE response is missing Table1[0]")
    total = table1[0].get("ROWCNT")
    if isinstance(total, bool) or not isinstance(total, int) or total < 0:
        raise ValueError("BSE Table1[0]['ROWCNT'] must be a non-negative integer")
    return total


def response_rows(response: dict[str, Any]) -> list[dict[str, Any]]:
    """Read the documented Table list without mapping or altering announcement fields."""
    table = response.get("Table")
    if not isinstance(table, list) or any(not isinstance(row, dict) for row in table):
        raise ValueError("BSE response Table must be a list of announcement dictionaries")
    return table


class BSEClient:
    """Open and call the BSE client with configured delay, retries and page handling."""

    def __init__(
        self,
        cfg: TremorConfig,
        client_factory: BSEFactory | None = None,
    ) -> None:
        self.download_folder = Path(cfg.paths.bse_downloads)
        self.delay_seconds = cfg.data.request_delay_seconds
        self.max_retries = cfg.data.max_retries
        self.retry_initial_wait_seconds = cfg.data.retry_initial_wait_seconds
        self.retry_max_wait_seconds = cfg.data.retry_max_wait_seconds
        self.retry_jitter_seconds = cfg.data.retry_jitter_seconds
        self.timezone = ZoneInfo(cfg.market.timezone)
        self._client_factory = client_factory
        self._context: BSEAPI | None = None
        self._api: BSEAPI | None = None
        self.retry_count = 0
        self.session_restarts = 0

    def __enter__(self) -> BSEClient:
        """Create and enter the underlying ``bse.BSE`` context manager."""
        if self._api is not None:
            raise RuntimeError("BSEClient is already open")
        self.download_folder.mkdir(parents=True, exist_ok=True)
        factory = self._client_factory or self._default_factory
        self._context = factory(download_folder=str(self.download_folder))
        self._api = self._context.__enter__()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool | None:
        """Close the underlying BSE HTTP session."""
        if self._context is None:
            return None
        context = self._context
        self._api = None
        self._context = None
        return context.__exit__(exc_type, exc_value, traceback)

    @staticmethod
    def _default_factory(*, download_folder: str) -> BSEAPI:
        from bse import BSE

        return cast(BSEAPI, BSE(download_folder=download_folder))

    def _restart_session(self) -> None:
        if self._context is not None:
            self._context.__exit__(None, None, None)
        factory = self._client_factory or self._default_factory
        self._context = factory(download_folder=str(self.download_folder))
        self._api = self._context.__enter__()
        self.session_restarts += 1
        log.warning(
            "Restarted BSE client session", extra={"ctx": {"restarts": self.session_restarts}}
        )

    @track_request_retries
    def _request(
        self,
        operation: Callable[[BSEAPI], _T],
        *,
        announcement_page: tuple[date, int] | None = None,
    ) -> _T:
        if self._api is None:
            raise RuntimeError("BSEClient must be used inside a with block")
        global _LAST_REQUEST_STARTED

        with _BSE_REQUEST_LOCK:

            def wait_for_rate_limit(state: RetryCallState) -> None:
                global _LAST_REQUEST_STARTED
                if state.attempt_number > 1:
                    self.retry_count += 1
                    if announcement_page is not None:
                        day, page = announcement_page
                        log.warning("Retrying BSE announcement request for %s page %s", day, page)
                    self._restart_session()
                now = time.monotonic()
                if _LAST_REQUEST_STARTED is not None:
                    remaining = self.delay_seconds - (now - _LAST_REQUEST_STARTED)
                    if remaining > 0:
                        time.sleep(remaining)
                _LAST_REQUEST_STARTED = time.monotonic()

            attempts = Retrying(
                retry=retry_if_exception(is_transient_http_error),
                wait=wait_exponential_jitter(
                    initial=self.retry_initial_wait_seconds,
                    max=self.retry_max_wait_seconds,
                    jitter=self.retry_jitter_seconds,
                ),
                stop=stop_after_attempt(self.max_retries + 1),
                before=wait_for_rate_limit,
                reraise=True,
            )
            for attempt in attempts:
                with attempt:
                    api = self._api
                    if api is None:
                        raise RuntimeError("BSEClient session ended during a request")
                    return operation(api)
        raise RuntimeError("BSE retry loop exited without a response")

    def announcements_page(self, page_no: int, trading_day: date) -> dict[str, Any]:
        """Fetch one raw announcements page for exactly one trading day."""
        if page_no < 1:
            raise ValueError("page_no must be >= 1")

        request_from = datetime.combine(trading_day, datetime_time.min, tzinfo=self.timezone)
        request_to = datetime.combine(trading_day, datetime_time(23, 59, 59), tzinfo=self.timezone)
        result = self._request(
            lambda api: api.announcements(
                page_no=page_no,
                from_date=request_from,
                to_date=request_to,
                segment="equity",
            ),
            announcement_page=(trading_day, page_no),
        )
        log.info(
            "Fetched BSE announcement page",
            extra={"ctx": {"page_no": page_no, "rows": len(result.get("Table", []))}},
        )
        return result

    def list_securities(
        self, *, group: str, status: str, segment: str = "Equity"
    ) -> list[dict[str, Any]]:
        """Fetch BSE securities using the configured group, status, and segment."""
        return self._request(
            lambda api: api.listSecurities(group=group, status=status, segment=segment)
        )

    def corporate_actions(
        self, from_date: date, to_date: date, *, by_date: str = "ex"
    ) -> list[dict[str, Any]]:
        """Fetch corporate actions by their configured date field."""
        if to_date < from_date:
            raise ValueError("to_date must not be before from_date")
        request_from = datetime.combine(from_date, datetime_time.min, tzinfo=self.timezone)
        request_to = datetime.combine(to_date, datetime_time(23, 59, 59), tzinfo=self.timezone)
        return self._request(
            lambda api: api.actions(
                segment="equity",
                from_date=request_from,
                to_date=request_to,
                by_date=by_date,
            )
        )

    def index_names(self) -> dict[str, Any]:
        """Fetch valid BSE index identifiers and display names."""
        return self._request(lambda api: api.fetchIndexNames())

    def historical_index_data(
        self, index: str, from_date: date, to_date: date, folder: Path
    ) -> Path | None:
        """Fetch daily history for one BSE index into the raw-data folder."""
        if to_date < from_date:
            raise ValueError("to_date must not be before from_date")
        return self._request(
            lambda api: api.fetchHistoricalIndexData(
                index,
                from_date,
                to_date,
                period="D",
                folder=folder,
            )
        )

    def bhavcopy_report(self, trading_day: date, folder: Path) -> Path:
        """Fetch one BSE equity bhavcopy through the rate-limited BSE session."""
        folder.mkdir(parents=True, exist_ok=True)
        report_date = datetime.combine(trading_day, datetime_time.min)
        result = self._request(lambda api: api.bhavcopyReport(report_date, folder=folder))
        if not isinstance(result, Path):
            raise RuntimeError(f"BSE bhavcopy report is unavailable for {trading_day}")
        return result

    @staticmethod
    def total_rows(response: dict[str, Any]) -> int:
        """Read the documented total row count and validate its response shape."""
        return response_total_rows(response)

    @staticmethod
    def rows(response: dict[str, Any]) -> list[dict[str, Any]]:
        """Read the documented Table list without mapping or altering announcement fields."""
        return response_rows(response)

    def fetch_announcements(self, trading_day: date) -> tuple[list[dict[str, Any]], int]:
        """Fetch every page for one trading day, stopping at the reported total row count."""
        first_response = self.announcements_page(page_no=1, trading_day=trading_day)
        rows = self.rows(first_response)
        total = self.total_rows(first_response)
        page_no = 1

        while len(rows) < total:
            page_no += 1
            response = self.announcements_page(page_no=page_no, trading_day=trading_day)
            page_rows = self.rows(response)
            page_total = self.total_rows(response)
            if page_total != total:
                raise ValueError("BSE ROWCNT changed while paging one trading day")
            if not page_rows:
                raise ValueError(
                    f"BSE returned no rows on page {page_no} before reaching ROWCNT={total}"
                )
            rows.extend(page_rows)

        return rows, total
