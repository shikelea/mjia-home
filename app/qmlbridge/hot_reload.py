# SPDX-License-Identifier: GPL-3.0-or-later
# MiHome-Windows: 米家设备的 Windows 桌面控制端
# Copyright (C) 2026 MiHome-Windows contributors
"""主 QML 窗口的开发热重载，不包含独立桌面挂件。"""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, QUrl, Signal
from PySide6.QtQml import QQmlApplicationEngine, QQmlEngine, QQmlExpression

logger = logging.getLogger(__name__)


class HotReloader(QObject):
    """先成功创建新主窗口，再隐藏并延迟删除旧主窗口。

    监听主窗口目录及其同级 prototype、scene 目录。独立挂件有自己的窗口与
    context 生命周期，需要重启应用才能加载其 QML 修改。
    """

    rootReplaced = Signal(QObject)

    def __init__(self, engine: QQmlApplicationEngine, root_qml: Path) -> None:
        super().__init__(engine)
        self._engine = engine
        self._root = Path(root_qml).resolve()
        self._watch_roots = (
            self._root.parent,
            self._root.parent.parent / "prototype",
            self._root.parent.parent / "scene",
        )
        self._board_directory = self._root.parent.parent / "board"
        self._watcher = QFileSystemWatcher(self)
        self._pending = QTimer(self)
        self._pending.setSingleShot(True)
        self._pending.setInterval(180)
        self._pending.timeout.connect(self._reload)
        self._watcher.fileChanged.connect(self._on_changed)
        self._watcher.directoryChanged.connect(self._on_changed)
        self.refresh_paths()
        logger.info("[hot] 主窗口及 prototype/scene 依赖热重载已启用（不含独立挂件）")

    def _supports(self, path: Path) -> bool:
        path = path.resolve()
        if path == self._board_directory or self._board_directory in path.parents:
            return False
        return any(path == root or root in path.parents for root in self._watch_roots)

    def refresh_paths(self) -> None:
        """重新监听文件，以兼容编辑器的原子保存与新增组件。"""
        watched = self._watcher.files() + self._watcher.directories()
        if watched:
            self._watcher.removePaths(watched)
        directories: set[str] = set()
        files: set[str] = set()
        for root in self._watch_roots:
            if not root.is_dir() or not self._supports(root):
                continue
            directories.add(str(root))
            for path in root.rglob("*"):
                if not self._supports(path):
                    continue
                if path.is_dir():
                    directories.add(str(path))
                elif path.suffix.lower() in (".qml", ".js"):
                    files.add(str(path))
        if directories:
            self._watcher.addPaths(sorted(directories))
        if files:
            self._watcher.addPaths(sorted(files))

    def _on_changed(self, path: str) -> None:
        changed = Path(path)
        if self._supports(changed) and (
            changed.is_dir() or changed.suffix.lower() in (".qml", ".js")
        ):
            self._pending.start()

    def _main_roots(self) -> list[QObject]:
        """只替换来自主 QML 文件的根对象，保留其他独立窗口。"""
        roots: list[QObject] = []
        for root in self._engine.rootObjects():
            context = QQmlEngine.contextForObject(root)
            source = context.baseUrl().toLocalFile() if context is not None else ""
            if source and Path(source).resolve() == self._root:
                roots.append(root)
        return roots

    def _reload(self) -> None:
        self._pending.stop()
        self.refresh_paths()
        previous_roots = self._main_roots()
        for root in previous_roots:
            editor = root.findChild(QObject, "floorPlanEditor")
            if editor is not None:
                expression = QQmlExpression(QQmlEngine.contextForObject(editor), editor,
                                           "hasUnsavedChanges()")
                dirty, _ = expression.evaluate()
                if expression.hasError() or dirty:
                    logger.warning("[hot] 户型存在未保存草稿，本次保留主窗口；保存草稿后再触发重载")
                    return
        previous_objects = self._engine.rootObjects()
        self._engine.clearComponentCache()
        self._engine.load(QUrl.fromLocalFile(str(self._root)))
        new_roots = [root for root in self._engine.rootObjects()
                     if root not in previous_objects]
        if not new_roots:
            logger.warning("[hot] 主 QML 加载失败，保留现有窗口: %s", self._root)
            return

        # 新窗口已可用，旧窗口不走 close：主窗口的关闭处理可能退出应用。
        for root in previous_roots:
            root.setProperty("visible", False)
            root.deleteLater()
        self.rootReplaced.emit(new_roots[-1])
        logger.info("[hot] 主窗口已替换（不含独立挂件）")
