"""Bounded, per-process preparation of the existing authorized hybrid index."""

from collections import OrderedDict
from threading import Lock, Thread
from time import monotonic


class PilotIndexWarmup:
    def __init__(self, *, ready_limit=2, retry_seconds=10, clock=monotonic):
        self._lock = Lock()
        self._running = None
        self._ready = OrderedDict()
        self._failed = OrderedDict()
        self._ready_limit = ready_limit
        self._retry_seconds = retry_seconds
        self._clock = clock

    def prepare(self, scope, build):
        """Return immediately. One worker owns full corpus encoding at a time."""
        with self._lock:
            if scope in self._ready:
                self._ready.move_to_end(scope)
                return "ready", self._ready[scope]
            if self._failed.get(scope, 0) > self._clock():
                return "unavailable", None
            if self._running is None:
                self._running = scope
                try:
                    Thread(target=self._prepare, args=(scope, build),
                           daemon=True, name="pilot-index-warmup").start()
                except RuntimeError:
                    self._running = None
                    return "unavailable", None
            return "preparing", None

    def _prepare(self, scope, build):
        try:
            result = build()
        except Exception:
            # Background errors must not include user identities, access tokens
            # or source contents in logs, and must not hold a slot forever.
            with self._lock:
                self._failed[scope] = self._clock() + self._retry_seconds
                self._failed.move_to_end(scope)
                while len(self._failed) > self._ready_limit:
                    self._failed.popitem(last=False)
                self._running = None
            return
        with self._lock:
            self._failed.pop(scope, None)
            self._ready[scope] = result
            self._ready.move_to_end(scope)
            while len(self._ready) > self._ready_limit:
                self._ready.popitem(last=False)
            self._running = None
