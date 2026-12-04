"""Cancellable, bounded cloud-history queries, one low-priority page at a time."""

import logging
import time

from PySide6.QtCore import QObject, Property, Signal, Slot

from app.core.climate_cloud import MAX_PAGES, merge_samples
from app.core.jobs import PRIORITY_IDLE

logger = logging.getLogger(__name__)


class ClimateHistoryVM(QObject):
    changed = Signal()

    def __init__(self, service, jobs, parent=None):
        super().__init__(parent)
        self._service, self._jobs = service, jobs
        self._did = ""
        self._generation = 0
        self._handle = None
        self._days = 1
        self._samples = []
        self._loading = False
        self._error = ""
        self._truncated = False
        self._start = self._end = 0
        self._metric_index = self._source = self._pages = 0
        self._errors = []

    days = Property(int, lambda self: self._days, notify=changed)
    samples = Property("QVariantList", lambda self: self._samples, notify=changed)
    loading = Property(bool, lambda self: self._loading, notify=changed)
    error = Property(str, lambda self: self._error, notify=changed)
    truncated = Property(bool, lambda self: self._truncated, notify=changed)
    timeStart = Property(float, lambda self: self._start * 1000, notify=changed)
    timeEnd = Property(float, lambda self: self._end * 1000, notify=changed)

    def open(self, did):
        self.close()
        self._did = did
        self.reload()

    def close(self):
        self._generation += 1
        if self._handle is not None:
            self._handle.cancel()
            self._handle = None
        self._did = ""
        self._samples = []
        self._loading = False
        self._error = ""
        self._truncated = False
        self._start = self._end = 0
        self.changed.emit()

    @Slot(int)
    def select_days(self, days):
        if days in (1, 7, 30) and days != self._days:
            self._days = days
            self.reload()

    @Slot()
    def reload(self):
        if not self._did:
            return
        self._generation += 1
        if self._handle is not None:
            self._handle.cancel()
            self._handle = None
        self._samples, self._errors = [], []
        self._error = ""
        self._truncated = False
        self._metric_index = self._source = self._pages = 0
        self._end = int(time.time())
        self._start = self._end - self._days * 86400
        self._loading = True
        self.changed.emit()
        self._enqueue(self._end)

    def _enqueue(self, end):
        generation, did = self._generation, self._did
        metric = ("temperature", "humidity")[self._metric_index]
        start, source = self._start, self._source
        query = getattr(self._service, "climate_history_page", None)
        if query is None:
            self._finish_error("当前服务不支持云端历史查询")
            return
        self._handle = self._jobs.submit(
            lambda: query(did, metric, start, end, source),
            on_success=lambda page: self._receive(page, generation, did, end),
            on_error=lambda exc: self._failed(exc, generation, did),
            priority=PRIORITY_IDLE)

    def _current(self, generation, did):
        return generation == self._generation and did == self._did

    def _receive(self, page, generation, did, previous_end):
        if not self._current(generation, did):
            return
        self._handle = None
        self._samples = merge_samples(self._samples, page["samples"])
        self._pages += 1
        next_end = page.get("nextEnd")
        next_source = page.get("nextSource")
        if next_end is not None and self._start <= next_end < previous_end:
            if self._pages < MAX_PAGES:
                self.changed.emit()
                self._enqueue(next_end)
                return
            self._truncated = True
        elif next_end is not None:
            self._truncated = True
        metric = ("temperature", "humidity")[self._metric_index]
        has_metric = any(metric in sample for sample in self._samples)
        if (not has_metric and next_source is not None and next_source > self._source
                and self._pages < MAX_PAGES):
            self._source = next_source
            self._enqueue(self._end)
            return
        self._next_metric()

    def _failed(self, exc, generation, did):
        if not self._current(generation, did):
            return
        self._handle = None
        metric = "温度" if self._metric_index == 0 else "湿度"
        self._errors.append(metric)
        logger.warning("读取%s云端历史失败: %s", metric, exc)
        self._next_metric()

    def _next_metric(self):
        self._metric_index += 1
        self._source = self._pages = 0
        if self._metric_index < 2:
            self.changed.emit()
            self._enqueue(self._end)
        else:
            self._loading = False
            self._error = ("、".join(self._errors) + "历史读取失败，请检查网络或账号权限后重试"
                           if self._errors else "")
            self.changed.emit()

    def _finish_error(self, message):
        self._loading = False
        self._error = message
        self.changed.emit()
