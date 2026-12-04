"""Shared command/read ordering. Pure Python; presenters own UI and rollback."""

import threading


class DeviceCommandCoordinator:
    def __init__(self):
        self._lock = threading.RLock()
        self._revisions: dict[tuple[str, str], int] = {}

    def revision(self, did: str, prop: str = "*") -> int:
        with self._lock:
            return self._revisions.get((did, prop), 0)

    def advance(self, did: str, prop: str = "on") -> int:
        # At enqueue AND completion: polls queued while a write was in flight
        # must also be discarded. All command entry points share this clock.
        with self._lock:
            for key in {(did, prop), (did, "*")}:
                self._revisions[key] = self._revisions.get(key, 0) + 1
            return self._revisions[(did, "*")]

    def snapshot(self):
        with self._lock:
            return {did: revision for (did, prop), revision in self._revisions.items() if prop == "*"}
