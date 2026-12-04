"""One process owns both frontends and their shared configuration files."""

import hashlib
import os
import tempfile

from PySide6.QtCore import QLockFile, QObject, Qt, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


class SingleInstance(QObject):
    activationRequested = Signal()

    def __init__(self, parent=None, *, name=None):
        super().__init__(parent)
        # Per OS user, shared across frontend and installation directories.
        user = os.environ.get("USERNAME") or os.environ.get("USER") or "default"
        self.name = name or "MiHome-Windows-" + hashlib.sha256(user.encode()).hexdigest()[:12]
        self.lock = QLockFile(os.path.join(tempfile.gettempdir(), self.name + ".lock"))
        self.server = QLocalServer(self)
        self.server.newConnection.connect(self._receive)
        self._owned = False

    def acquire(self, *, restarting=False):
        # A restarted child must acquire ownership after the parent releases it.
        # It must never permanently bypass the lock or delete a live server.
        if not self.lock.tryLock(15_000 if restarting else 0):
            if not restarting:
                socket = QLocalSocket(self)
                socket.connectToServer(self.name)
                if socket.waitForConnected(800):
                    socket.write(b"show")
                    socket.waitForBytesWritten(300)
                    socket.disconnectFromServer()
            return False
        self._owned = True
        QLocalServer.removeServer(self.name)
        if not self.server.listen(self.name):
            self.release()
            raise RuntimeError("无法创建单实例唤起服务：" + self.server.errorString())
        return True

    def _receive(self):
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            if socket is not None:
                socket.disconnectFromServer()
                socket.deleteLater()
        self.activationRequested.emit()

    def release(self):
        if self._owned:
            self.server.close()
            self.lock.unlock()
            self._owned = False


def install_single_instance(app):
    instance = SingleInstance(app)
    if not instance.acquire(restarting=os.environ.pop("MIHOME_RESTARTED", "") == "1"):
        return None
    app._single_instance = instance
    return instance


def activate_window(window):
    # QWidget and QWindow share windowState(), unlike QWidget.isMinimized().
    if window.windowState() & Qt.WindowState.WindowMinimized:
        window.showNormal()
    window.show()
    window.raise_()
    if hasattr(window, "requestActivate"):
        window.requestActivate()
    else:
        window.activateWindow()
