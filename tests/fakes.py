"""Deterministic priority-aware executor; tests control task completion explicitly."""

from app.core.jobs import JobHandle


class FakeJobs:
    def __init__(self, *, pump_events=False):
        self._pump_events = pump_events
        self.tasks = []
        self._priorities = {}
        self._handles = []
        self.shutdown_calls = 0

    def submit(self, fn, on_success=None, on_error=None, priority=1, *, deadline=None):
        handle = JobHandle(deadline)

        def execute():
            if handle.cancelled:
                raise TimeoutError("任务已取消或过期")
            return fn()

        task = (execute, on_success, on_error)
        index = next((i for i, old in enumerate(self.tasks)
                      if self._priorities[id(old)] > priority), len(self.tasks))
        self._priorities[id(task)] = priority
        self.tasks.insert(index, task)
        self._handles.append(handle)
        return handle

    def drain(self):
        while self.tasks:
            fn, success, error = self.tasks.pop(0)
            try:
                result = fn()
            except Exception as exc:
                if error is None:
                    raise
                error(exc)
            else:
                if success is not None:
                    success(result)
        from PySide6.QtCore import QCoreApplication
        if self._pump_events and QCoreApplication.instance() is not None:
            QCoreApplication.processEvents()

    def shutdown(self, wait=0):
        self.shutdown_calls += 1
        for handle in self._handles:
            handle.cancel()
        self.tasks.clear()
