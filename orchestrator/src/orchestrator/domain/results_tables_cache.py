"""The last list of the event's results tables, kept in memory (LIVESTACK-77).

The Settings form asks for the event's results tables each time the page
opens; the results API lists them in evento.php, which changes only when
the organisers add a table. So the last good list is kept for a minute per
event and API address, and kept after that too: when the API then fails,
the form still gets the last good list (with the failure said beside it),
as a failed table fetch keeps its last good answer (design §32).

In memory only: after a restart the first page asks the API again. Kept
apart from results_tables_listing.py so OrchestratorContext can hold one
without importing the domain code that uses the context.
"""

import threading
from dataclasses import dataclass
from datetime import datetime

from orchestrator.clients.results_api import ApiResultsTable


@dataclass(frozen=True)
class CachedTablesList:
    """The tables evento.php listed, and when it answered."""

    tables: list[ApiResultsTable]
    fetched_at: datetime


class ResultsTablesCache:
    """One CachedTablesList per (API address, event id); safe across request threads."""

    def __init__(self) -> None:
        self._lists: dict[tuple[str, str], CachedTablesList] = {}
        self._lock = threading.Lock()

    def get(self, base_url: str, event_id: str) -> CachedTablesList | None:
        with self._lock:
            return self._lists.get((base_url, event_id))

    def put(self, base_url: str, event_id: str, cached: CachedTablesList) -> None:
        with self._lock:
            self._lists[(base_url, event_id)] = cached
