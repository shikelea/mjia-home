"""Qt presentation error boundary; storage itself never swallows failed writes."""

from functools import wraps


def save_action(*notifications, error_signal="toastRequested"):
    def decorate(method):
        @wraps(method)
        def wrapped(self, *args, **kwargs):
            try:
                return method(self, *args, **kwargs)
            except OSError as exc:
                signal = getattr(self, error_signal)
                if error_signal == "toastRequested":
                    signal.emit(str(exc), "error")
                else:
                    signal.emit(str(exc))
                for name in notifications:
                    getattr(self, name).emit()
        return wrapped
    return decorate
