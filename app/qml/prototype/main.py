"""第 0 阶段 3D 户型原型启动器。

独立于主程序：不导入 app.core，不改 run.py 的任何行为，只为验证
「玻璃 + 3D + 热更新」这套视觉在这台机器上是否成立。

用法：
    .venv\\Scripts\\python.exe app/qml/prototype/main.py
    ... --shot <路径>        启动后延迟截图再退出
    ... --mag <倍数>         覆盖正交相机 magnification（标定用）
    ... --pitch <角度>       覆盖相机俯角
    ... --yaw <角度>         覆盖相机初始朝向

热更新：监听本目录下所有 .qml / .js，保存后自动重载。
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QTimer, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow, QSGRendererInterface

HERE = Path(__file__).resolve().parent


def _arg(name: str, default: str | None = None) -> str | None:
    if name in sys.argv:
        idx = sys.argv.index(name)
        if idx + 1 < len(sys.argv):
            return sys.argv[idx + 1]
    return default


def _watch_targets() -> list[str]:
    files: list[str] = []
    for pattern in ("*.qml", "*.js"):
        files.extend(str(p) for p in HERE.rglob(pattern))
    return files


class HotReloader:
    """QML 热重载：文件变化后清组件缓存并重设 source。

    clearComponentCache 必须调用，否则引擎会继续用旧版本的组件定义，
    表现为"保存了没反应"。
    """

    def __init__(self, engine: QQmlApplicationEngine, root_qml: Path) -> None:
        self._engine = engine
        self._root = root_qml
        self._watcher = QFileSystemWatcher()
        self._pending = QTimer()
        self._pending.setSingleShot(True)
        self._pending.setInterval(180)
        self._pending.timeout.connect(self._reload)

        self._watcher.fileChanged.connect(self._on_changed)
        self._watcher.directoryChanged.connect(self._on_changed)
        self.refresh_paths()

    def refresh_paths(self) -> None:
        watched = self._watcher.files() + self._watcher.directories()
        if watched:
            self._watcher.removePaths(watched)

        dirs = {str(HERE)}
        dirs.update(str(p) for p in HERE.rglob("*") if p.is_dir())
        existing = [d for d in dirs if Path(d).is_dir()]
        if existing:
            self._watcher.addPaths(existing)

        files = _watch_targets()
        if files:
            self._watcher.addPaths(files)

    def _on_changed(self, _path: str) -> None:
        self._pending.start()

    def _reload(self) -> None:
        print("[hot] reloading QML ...", flush=True)
        self._engine.clearComponentCache()
        self.refresh_paths()
        self._engine.load(QUrl.fromLocalFile(str(self._root)))


def main() -> int:
    shot_path: Path | None = None
    if "--shot" in sys.argv:
        idx = sys.argv.index("--shot")
        if idx + 1 < len(sys.argv):
            shot_path = Path(sys.argv[idx + 1]).resolve()

    mag = _arg("--mag")
    pitch = _arg("--pitch")
    yaw = _arg("--yaw")

    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Direct3D11)

    app = QGuiApplication(sys.argv)
    app.setApplicationName("MiHome-3D-Prototype")

    engine = QQmlApplicationEngine()
    root_qml = HERE / "main.qml"
    engine.load(QUrl.fromLocalFile(str(root_qml)))

    if not engine.rootObjects():
        print("[fatal] QML 加载失败", file=sys.stderr)
        return 1

    window = engine.rootObjects()[0]

    # 标定参数：写到 QML 根 Window 上，再由 main.qml 转发给场景
    props: dict[str, float] = {}
    if mag is not None:
        props["magOverride"] = float(mag)
    if pitch is not None:
        props["camPitchOverride"] = float(pitch)
    if yaw is not None:
        props["camYawOverride"] = float(yaw)
    for key, val in props.items():
        window.setProperty(key, val)
        print(f"[calib] {key} = {val}", flush=True)

    if shot_path is not None:
        def _grab() -> None:
            image = window.grabWindow()
            shot_path.parent.mkdir(parents=True, exist_ok=True)
            ok = image.save(str(shot_path))
            print(f"[shot] {shot_path} saved={ok} {image.width()}x{image.height()}",
                  flush=True)
            app.quit()

        QTimer.singleShot(2200, _grab)
    else:
        HotReloader(engine, root_qml)
        print("[hot] watching app/qml/prototype — 保存 .qml 即生效", flush=True)

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
