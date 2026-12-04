# SPDX-License-Identifier: GPL-3.0-or-later
# MiHome-Windows: 米家设备的 Windows 桌面控制端
# Copyright (C) 2026 MiHome-Windows contributors
"""JSON 持久化公共基础：数据目录解析、旧位置迁移、原子写入。

打包形态曾把配置写在 exe 同目录，装进 Program Files 等受保护位置后
写入失败且被静默吞掉，表现为设置每次启动重置；现统一写入
%LOCALAPPDATA%\\MiHome-Windows\\，并把旧位置的已有文件一次性迁移过来。
开发形态仍为仓库根目录（文件均已 gitignore）。
"""

import json
import logging
import os
import sys
import copy
import functools
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

_logger = logging.getLogger(__name__)

_APP_DIR_NAME = "MiHome-Windows"
# 旧版写在 exe 同目录的全部数据文件，发现即迁移
_KNOWN_FILES = ("settings.json", "tray.json", "workbench.json", "devices_cache.json",
                "board.json", "schedules.json", "device_names.json", "product_names.json",
                "device_icons.json", "floor_plan.json", "orchestrations.json")
_migrated = False
_locks: dict[Path, threading.RLock] = {}
_guard = threading.RLock()
_cache: dict[Path, tuple[tuple[int, int], dict]] = {}


class PersistenceError(OSError):
    """A durable user change failed; callers must not announce success."""


@contextmanager
def transaction(path: Path):
    """Serialize a complete read/modify/write, including nested store calls."""
    key = path.resolve()
    with _guard:
        lock = _locks.setdefault(key, threading.RLock())
    with lock:
        yield


def synchronized(filename: str):
    def decorate(fn):
        @functools.wraps(fn)
        def wrapped(*args, **kwargs):
            with transaction(data_file(filename)):
                return fn(*args, **kwargs)
        return wrapped
    return decorate


def data_dir() -> Path:
    """配置与缓存的存放目录。

    优先级：环境变量 `MIHOME_DATA_DIR` > 构建版数据目录 > 项目根。
    环境变量是给**测试**用的：测试会反复写空配置，若落到真实数据目录
    就会把用户的挂件设备、定时规则、托盘配置全部清空（曾真实发生过）。
    """
    from app import is_packaged

    override = os.environ.get("MIHOME_DATA_DIR")
    if override:
        return Path(override)
    if is_packaged():
        return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / _APP_DIR_NAME
    return Path(__file__).resolve().parents[2]


def data_file(filename: str) -> Path:
    """数据文件完整路径，首次访问时尝试从旧的 exe 同目录迁移。"""
    global _migrated
    from app import is_packaged
    if is_packaged() and not os.environ.get("MIHOME_DATA_DIR") and not _migrated:
        _migrated = True
        _migrate_legacy_files()
    return data_dir() / filename


def _migrate_legacy_files() -> None:
    legacy_dir = Path(sys.argv[0]).resolve().parent
    target_dir = data_dir()
    if legacy_dir == target_dir:
        return
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        for name in _KNOWN_FILES:
            legacy = legacy_dir / name
            target = target_dir / name
            if legacy.exists() and not target.exists():
                # copyfile 保留旧文件，新位置写坏时下次启动还能再迁
                target.write_bytes(legacy.read_bytes())
    except OSError:
        _logger.exception("旧配置迁移失败")


def quarantine(path: Path, reason: str) -> Path | None:
    """把无法使用的配置文件改名留底，返回备份路径。

    读到损坏、版本不认识或结构不对的文件时，调用方会退回默认值；
    若原文件留在原地，下一次任意保存就会用默认值把它整份覆盖，
    用户的定时、挂件、设置随之消失且无从找回。改名后原内容完整保留，
    日志里写明备份位置，之后的读写都从空白文件开始。
    """
    with transaction(path):
        _cache.pop(path.resolve(), None)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup = path.with_name(f"{path.name}.{stamp}.corrupt")
        index = 1
        while backup.exists():
            backup = path.with_name(f"{path.name}.{stamp}-{index}.corrupt")
            index += 1
        try:
            os.replace(path, backup)
        except FileNotFoundError:
            return None
        except OSError:
            _logger.error("配置文件 %s 无法使用（%s），且留底改名失败", path, reason,
                          exc_info=True)
            return None
        _logger.warning("配置文件 %s 无法使用（%s），已改名留底为 %s，本次按默认值启动",
                        path.name, reason, backup.name)
        return backup


def read_json(path: Path, default: dict) -> dict:
    """读取 JSON dict；文件缺失时返回 default。

    文件存在但解析失败或顶层不是对象时，先改名留底再返回 default，
    避免下一次保存把用户原有内容覆盖掉。兼容带 BOM 的 UTF-8
    （记事本另存为「UTF-8 带 BOM」是常见的手工编辑结果）。
    """
    key = path.resolve()
    with transaction(path):
        try:
            stat = path.stat()
            stamp = (stat.st_mtime_ns, stat.st_size)
            cached = _cache.get(key)
            if cached is not None and cached[0] == stamp:
                return copy.deepcopy(cached[1])
            raw = json.loads(path.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            _cache.pop(key, None)
            return copy.deepcopy(default)
        except OSError:
            # 读不了（权限、被占用）不代表内容坏了，不能改名留底
            _cache.pop(key, None)
            _logger.warning("读取配置失败 %s，本次按默认值处理", path, exc_info=True)
            return copy.deepcopy(default)
        except ValueError as exc:
            quarantine(path, f"JSON 解析失败：{exc}")
            return copy.deepcopy(default)
        if not isinstance(raw, dict):
            quarantine(path, "顶层不是 JSON 对象")
            return copy.deepcopy(default)
        _cache[key] = (stamp, copy.deepcopy(raw))
        return raw


def write_json(path: Path, data: dict) -> None:
    """原子写入：先写同目录临时文件再 os.replace，进程被杀不会留半截文件。

    失败不再静默：写不进去意味着用户刚做的设置会凭空消失（曾表现为
    "每次启动都丢配置"），必须留下日志线索。
    """
    tmp = None
    with transaction(path):
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                             prefix=path.name + ".", suffix=".tmp",
                                             delete=False) as stream:
                tmp = Path(stream.name)
                json.dump(data, stream, ensure_ascii=False, indent=1)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(tmp, path)
            _cache.pop(path.resolve(), None)
        except OSError as exc:
            _logger.error("写入配置失败 %s: %s", path, exc)
            raise PersistenceError(f"无法保存 {path.name}：{exc}") from exc
        finally:
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    # Cleanup must not hide the actual save failure or turn a
                    # successful atomic replacement into an apparent failure.
                    _logger.warning("清理配置临时文件失败 %s", tmp, exc_info=True)
