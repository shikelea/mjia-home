"""Schedule execution shared by Widgets and QML, independent of Qt/UI types."""

from datetime import datetime, timedelta
import threading
import time

from app.core import schedule_store
from app.core.jobs import PRIORITY_CONTROL
from app.core.scheduler import Scheduler


# 到点规则排队后最多可以晚执行多久。控制队列里只要有一个在途请求跨过
# 分钟边界（读超时 30 秒，上游每次请求后还要 sleep），按「必须还在那一分钟」
# 复核就会把规则丢掉、只报「错过」。超过这个时长才算真的错过。
LATE_GRACE = timedelta(minutes=3)


def _rule_start(rule, day: datetime) -> datetime | None:
    try:
        hour, minute = (int(part) for part in str(rule.get("time", "")).split(":"))
        return day.replace(hour=hour, minute=minute, second=0, microsecond=0)
    except (TypeError, ValueError):
        return None


def _identity(rule):
    return tuple(rule.get(key) for key in ("id", "did", "time", "action", "enabled", "revision"))


class ScheduleCoordinator(Scheduler):
    def __init__(self, jobs, service, available, commands, rules=None, clock=None):
        super().__init__(rules)
        self._jobs = jobs
        self._service = service
        self._available = available
        self._commands = commands
        self._clock = clock or datetime.now
        self.pending: set[str] = set()
        self._handles = {}
        self._tokens = {}
        self._done: set[tuple[str, str]] = set()
        self._guard = threading.RLock()
        self._closed = False

    def set_rules(self, rules):
        with self._guard:
            valid = {str(r["id"]): _identity(r) for r in rules if r.get("enabled", True)}
            for rid, token in list(self._tokens.items()):
                if valid.get(rid) != token[0]:
                    handle = self._handles.pop(rid, None)
                    if handle is not None:
                        handle.cancel()
                    self._tokens.pop(rid, None)
                    self.pending.discard(rid)
            super().set_rules(rules)

    def reload(self):
        self.set_rules(schedule_store.load())

    def submit(self, rule, on_success, on_error):
        rid, did = str(rule["id"]), rule["did"]
        queued = self._clock()
        today = queued.strftime("%Y-%m-%d")
        token = (_identity(rule), object())
        with self._guard:
            self._done = {key for key in self._done if key[1] == today}
            if self._closed or rid in self.pending or (rid, today) in self._done:
                return
            if not self._available(did):
                return
            start = _rule_start(rule, queued)
            if start is None:
                return
            self.pending.add(rid)
            self._tokens[rid] = token
        # 排队太久没轮到就由执行器直接取消（回调收到 TimeoutError，静默），
        # 之后的 tick 把它当作错过报出来
        remaining = (start + LATE_GRACE - queued).total_seconds()
        deadline = time.monotonic() + max(0.0, remaining)

        def execute():
            moment = self._clock()
            current = next((r for r in schedule_store.load() if r["id"] == rid), None)
            with self._guard:
                valid = (not self._closed and self._tokens.get(rid) == token
                         and (rid, today) not in self._done)
            if (not valid or current is None or _identity(current) != token[0]
                    or current.get("last_fired") == today
                    or not current.get("enabled", True)
                    or not start <= moment < start + LATE_GRACE
                    or not self._available(did)):
                return False, None
            self._commands.advance(did)
            try:
                self._service().set_power_state(did, rule["action"] == "on")
            finally:
                self._commands.advance(did)
            with self._guard:
                self._done.add((rid, today))
            try:
                schedule_store.mark_fired(rid, today, revision=rule.get("revision", ""))
            except OSError as exc:
                # Device command succeeded. Never retry it merely because disk
                # failed; report persistence separately from device failure.
                return True, exc
            return True, None

        def cleanup():
            with self._guard:
                if self._tokens.get(rid) == token:
                    self._tokens.pop(rid, None)
                    self._handles.pop(rid, None)
                    self.pending.discard(rid)

        def success(result):
            cleanup()
            executed, error = result
            if executed:
                self.mark_fired(rid, queued)
                on_success(error)

        def failure(error):
            cleanup()
            if not isinstance(error, TimeoutError):
                on_error(error)

        handle = self._jobs.submit(execute, on_success=success, on_error=failure,
                                   priority=PRIORITY_CONTROL, deadline=deadline)
        self._handles[rid] = handle

    def tick(self, now=None):
        # 还在队列里的规则不算错过：它可能马上就会执行
        with self._guard:
            pending = set(self.pending)
        return super().tick(now or self._clock(), skip=pending)

    def shutdown(self):
        with self._guard:
            self._closed = True
            for handle in self._handles.values():
                if handle is not None:
                    handle.cancel()
            self.pending.clear()
            self._tokens.clear()
            self._handles.clear()
