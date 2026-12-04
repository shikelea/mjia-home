"""Capability-aware polling policy shared by both frontends."""

import time


# While every window is hidden, power states are read this often instead of on
# every 3 s tick.
HIDDEN_POLL_INTERVAL_S = 30.0


def any_window_shown() -> bool:
    """Whether any top-level window is on screen (visible and not minimized)."""
    from PySide6.QtGui import QGuiApplication, QWindow
    return any(window.isVisible() and window.visibility() != QWindow.Visibility.Minimized
               for window in QGuiApplication.topLevelWindows())


class HiddenPollGate:
    """Pass every poll tick while a window is shown, one per 30 s otherwise.

    Both frontends poll power states every 3 s. With every window hidden in
    the tray nothing shows those states, yet the control queue and the cloud
    still got a request every 3 s around the clock. The next tick after a
    window comes back polls again, so the shown state is at most one tick old.
    """

    def __init__(self, shown=any_window_shown, clock=time.monotonic,
                 interval=HIDDEN_POLL_INTERVAL_S):
        self._shown = shown
        self._clock = clock
        self._interval = interval
        self._last = None

    def due(self) -> bool:
        now = self._clock()
        if self._last is None or self._shown() or now - self._last >= self._interval:
            self._last = now
            return True
        return False


class PowerPollPolicy:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._next: dict[str, float] = {}
        self._attempts: dict[str, int] = {}

    def reset(self, dids=None):
        if dids is None:
            self._next.clear()
            self._attempts.clear()
        else:
            for did in dids:
                self._next.pop(did, None)
                self._attempts.pop(did, None)

    def select(self, candidates):
        now = self._clock()
        return [did for did in candidates if now >= self._next.get(did, 0)]

    def record(self, requested, states):
        now = self._clock()
        for did in requested:
            if did in states:
                self._attempts.pop(did, None)
                # Confirmed unsupported is a capability, not a transport error.
                # Recheck eventually: firmware/specs and online state can change.
                self._next[did] = now + (300 if states[did] is None else 0)
            else:
                attempts = min(self._attempts.get(did, 0) + 1, 6)
                self._attempts[did] = attempts
                self._next[did] = now + min(3 * 2 ** (attempts - 1), 60)


def _needs_preparation(service, batch):
    """Whether a batch must go through the resource queue to fetch specs first.

    The resource queue also carries icon downloads, weather and product page
    scraping (up to 15 s each). When every spec is already in memory the read
    goes straight to the control queue instead of waiting behind them.
    """
    if not hasattr(service, "prepare_specs"):
        return False
    ready = getattr(service, "specs_ready", None)
    return ready is None or not ready(batch)


def submit_power_poll(jobs, service, dids, on_success, on_error, batch_size=20,
                      preparation_jobs=None):
    """Yield queue priority between bounded batches, aggregate once on GUI thread."""
    batches = [dids[i:i + batch_size] for i in range(0, len(dids), batch_size)]
    remaining = len(batches)
    states, errors = {}, []

    def finish(result=None, error=None):
        nonlocal remaining
        if result:
            states.update(result)
        if error is not None:
            errors.append(error)
        remaining -= 1
        if remaining == 0:
            if states or not errors:
                on_success(states)
            else:
                on_error(errors[0])

    def enqueue(batch):
        jobs.submit(lambda ids=batch: service.power_states(ids),
                    on_success=lambda result: finish(result=result),
                    on_error=lambda error: finish(error=error))

    for batch in batches:
        if preparation_jobs is not None and _needs_preparation(service, batch):
            preparation_jobs.submit(lambda ids=batch: service.prepare_specs(ids),
                                    on_success=lambda _, ids=batch: enqueue(ids),
                                    on_error=lambda error: finish(error=error))
        else:
            enqueue(batch)


def submit_metrics(jobs, resources, service, dids, selections, candidates, success, error):
    ids = list(dict.fromkeys(list(dids) + list(candidates)))
    batches = [ids[i:i + 20] for i in range(0, len(ids), 20)]
    remaining = len(batches)
    metrics, climate = {}, {}
    wanted = set(dids)
    failures = []

    def finish(result=None, failure=None):
        nonlocal remaining
        if result is not None:
            metrics.update(result[0])
            climate.update(result[1])
        if failure is not None:
            failures.append(failure)
        remaining -= 1
        if not remaining:
            if not metrics and not climate and failures:
                error(failures[0])
            else:
                success((metrics, climate))

    def enqueue(batch):
        def read():
            readings = {}
            result = service.read_metrics([d for d in batch if d in wanted], selections,
                                          readings, batch)
            return result, readings
        jobs.submit(read, on_success=lambda result: finish(result=result),
                    on_error=lambda exc: finish(failure=exc))

    for batch in batches:
        if _needs_preparation(service, batch):
            resources.submit(lambda ids=batch: service.prepare_specs(ids),
                             on_success=lambda _, ids=batch: enqueue(ids),
                             on_error=lambda exc: finish(failure=exc))
        else:
            enqueue(batch)
