# SPDX-License-Identifier: GPL-3.0-or-later
# MiHome-Windows: 米家设备的 Windows 桌面控制端
# Copyright (C) 2026 MiHome-Windows contributors
"""GitHub Releases 新版本检查：取最新 release 版本号与当前版本对比。

检查走独立后台线程而非 JobExecutor 串行队列：这是与米家无关的第三方
请求，混进设备任务队列会让弱网下最长十几秒的超时连带阻塞设备加载与
用户操作。后台线程只把结果放进 Python 队列，从不碰 Qt 对象；主线程的
定时器取出结果再发信号，界面线程永不受网络等待影响。
"""

import queue
import re
import threading
from dataclasses import dataclass

import requests
from PySide6.QtCore import QObject, QTimer, Signal

_REPO = "shikelea/mjia-home"
LATEST_API = f"https://api.github.com/repos/{_REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{_REPO}/releases/latest"


@dataclass
class ReleaseInfo:
    tag: str
    url: str
    name: str
    # release 正文（GitHub Releases 里填的更新日志，Markdown 原文）
    body: str = ""
    # ISO 8601 发布时间，展示时只取日期
    published_at: str = ""


def fetch_latest_release() -> ReleaseInfo:
    """拉取仓库最新 release；网络失败/响应异常都抛异常由调用方处理。"""
    from app import __version__

    resp = requests.get(
        LATEST_API,
        timeout=(5, 8),
        headers={
            "User-Agent": f"mjia-home/{__version__}",
            "Accept": "application/vnd.github+json",
        },
    )
    resp.raise_for_status()
    data = resp.json()
    tag = str(data.get("tag_name") or "").strip()
    if not tag:
        raise RuntimeError("最新版本信息缺少版本号")
    return ReleaseInfo(
        tag=tag,
        url=str(data.get("html_url") or RELEASES_PAGE),
        name=str(data.get("name") or tag),
        body=str(data.get("body") or ""),
        published_at=str(data.get("published_at") or ""),
    )


def _version_parts(value: str) -> tuple[int, ...]:
    """版本号解析为数字段：容忍 v 前缀、预发布/构建后缀与非数字段。"""
    core = value.strip().lower().lstrip("v")
    core = re.split(r"[-+].*$", core)[0]
    parts: list[int] = []
    for seg in core.split("."):
        m = re.match(r"\d+", seg)
        parts.append(int(m.group()) if m else 0)
    return tuple(parts) or (0,)


def is_newer(latest: str, current: str) -> bool:
    """latest 是否比 current 新；位数不等时按 0 补齐再逐段比较。"""
    a = list(_version_parts(latest))
    b = list(_version_parts(current))
    n = max(len(a), len(b))
    a += [0] * (n - len(a))
    b += [0] * (n - len(b))
    return tuple(a) > tuple(b)


class UpdateChecker(QObject):
    """后台线程查一次最新版本；check_finished 回主线程（info, error）。

    请求最长约 13 秒。关于页关闭或程序退出时请求可能还在途，此时检查器
    已随父对象销毁：后台线程若直接对它 emit 会访问已释放的 C++ 对象。
    所以线程只写队列，由检查器自己（主线程）的定时器取结果，检查器
    销毁后定时器随之停止，迟到的结果被丢弃。
    """

    check_finished = Signal(object, object)
    _POLL_MS = 100

    def __init__(self, parent=None, fetch=None):
        super().__init__(parent)
        self._fetch = fetch or fetch_latest_release
        self._results: queue.SimpleQueue = queue.SimpleQueue()
        self._inflight = 0
        self._poll = QTimer(self)
        self._poll.setInterval(self._POLL_MS)
        self._poll.timeout.connect(self._deliver)

    def check(self) -> None:
        # 闭包只捕获队列和请求函数，不捕获 self
        results, fetch = self._results, self._fetch

        def run() -> None:
            try:
                info = fetch()
            except Exception as exc:  # 网络异常全部转回调，绝不打崩进程
                results.put((None, exc))
            else:
                results.put((info, None))

        self._inflight += 1
        threading.Thread(target=run, name="mihome-update-check", daemon=True).start()
        self._poll.start()

    def _deliver(self) -> None:
        while True:
            try:
                info, error = self._results.get_nowait()
            except queue.Empty:
                return
            self._inflight = max(0, self._inflight - 1)
            if not self._inflight:
                self._poll.stop()
            self.check_finished.emit(info, error)
