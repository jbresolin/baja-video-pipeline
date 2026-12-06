"""Everything a request handler or background task needs, in one object.

Built once by app.create_app() and stored on app.state. Tests build it
with fakes (a ManualClock, httpx clients on MockTransports, a temp data
dir), which is how the whole service runs without a network.
"""

import threading
from collections import defaultdict
from dataclasses import dataclass, field

import httpx

from orchestrator.clients.results_api import ResultsApiClient
from orchestrator.clients.tailscale import TailscaleClient
from orchestrator.clients.whatsapp import WhatsAppClient
from orchestrator.clock import Clock
from orchestrator.config import Settings
from orchestrator.counters import TaskCounters
from orchestrator.db.database import Database
from orchestrator.domain.app_settings import AdminSettingsStore
from orchestrator.domain.presence import PresenceBoard
from orchestrator.domain.results_tables_cache import ResultsTablesCache
from orchestrator.security import SlidingWindowRateLimiter
from orchestrator.storage import VpsLayout


class KeyedLocks:
    """One lock per key (e.g. per upload file), created on first use."""

    def __init__(self) -> None:
        self._locks: defaultdict[str, threading.Lock] = defaultdict(threading.Lock)
        self._guard = threading.Lock()

    def lock_for(self, key: str) -> threading.Lock:
        with self._guard:
            return self._locks[key]


@dataclass
class OrchestratorContext:
    settings: Settings
    database: Database
    clock: Clock
    layout: VpsLayout
    # Intake mode, inbox soft cap, proxy eviction threshold, installer URL:
    # edited on the admin Settings page (domain/app_settings.py).
    admin_settings: AdminSettingsStore
    # Downloads WhatsApp media from the CDN (only URLs under BVP_WHATSAPP_MEDIA_BASE_URL).
    media_http_client: httpx.Client
    # Bot replies and the WhatsApp status: the gateway's client, or Evolution's
    # in direct mode (clients/whatsapp.py, design §52).
    whatsapp: WhatsAppClient
    tailscale: TailscaleClient
    # The Baja results API: the configured event's provas and teams.
    results_api: ResultsApiClient
    enroll_rate_limiter: SlidingWindowRateLimiter
    login_rate_limiter: SlidingWindowRateLimiter
    upload_locks: KeyedLocks = field(default_factory=KeyedLocks)
    # One pass-preview fetch at a time per results table (LIVESTACK-53).
    table_fetch_locks: KeyedLocks = field(default_factory=KeyedLocks)
    # Offers, claims and failures since start, for GET /metrics.
    task_counters: TaskCounters = field(default_factory=TaskCounters)
    # Who has which job page open (LIVESTACK-51), in memory only.
    presence: PresenceBoard = field(default_factory=PresenceBoard)
    # The event's results tables for the Settings form (LIVESTACK-77), in memory only.
    results_tables_cache: ResultsTablesCache = field(default_factory=ResultsTablesCache)
