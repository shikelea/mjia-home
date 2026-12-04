# SPDX-License-Identifier: GPL-3.0-or-later
# MiHome-Windows: 米家设备的 Windows 桌面控制端
# Copyright (C) 2026 MiHome-Windows contributors
"""mijiaAPI 适配层——全项目唯一允许 import mijiaAPI 的模块。

上游库只从 PyPI 安装升级（版本锁 5.x，见 pyproject.toml），接口一旦变化
只需要修改这里；界面层与线程层完全不感知第三方类型的存亡。

依赖的上游半公开方法说明：扫码登录拆成 _get_qr_login_data 与
_complete_qr_login 两步使用，是因为上游的 login() 会把二维码打印到
终端，图形界面拿不到；官方 MCP server 也采用同样的两步组合。

设备规格自上游 5.x 起按 spec_type（云端下发的规格 URN）获取，
取代旧版按 model 在 home.miot-spec.com 抓页解析的方式。
"""

import functools
import json
import logging
import re
import threading
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import requests

import mijiaAPI as _mijia_api_pkg
from mijiaAPI import (
    APIError,
    GetDeviceInfoError,
    get_device_info,
    mijiaAPI,
    mijiaDevice,
)
from mijiaAPI.devices import DevAction, DevProp
from mijiaAPI.miutils import generate_enc_params, gen_nonce, get_signed_nonce

from . import icon_store, spec_zh
from .external_resources import ExternalResourceClient
from .climate_cloud import PAGE_SIZE, decode_records, history_sources, record_time
from .models import ActionInfo, DeviceDetail, DeviceInfo, PropInfo, SceneInfo
from .room_bindings import account_scope, make_catalog
from .net_guard import install_default_timeout

# 上游多处 HTTP 调用没有 timeout（登录取二维码、刷新 token、设备列表），
# 网络不通时会无限等待、界面永远转圈。在所有网络调用发生前补上默认超时。
install_default_timeout()

logger = logging.getLogger(__name__)

# 单次批量属性读取的设备数上限，防止请求体过大被网关拒绝。
# 32 台在线设备时：15 → 3 次请求，20 → 2 次请求；每次往返约 150~600ms，
# 少一次就少几百毫秒的显示延迟。
_BATCH_SIZE = 20
# 虚拟子设备的 did 后缀：<父did>.sN，N 为该路对应的 siid
_SUB_DEVICE_SUFFIX = re.compile(r"\.s(\d+)$")

# 云端对「规格里有、设备实际不支持」的属性返回的错误码。这类响应属于
# 规格与实际能力不符，按调试信息记录即可，不必当成读取故障
_UNSUPPORTED_PROP_CODES = {-704002000}
# spec 并发拉取线程数；目标是 miot-spec.org 的独立请求，无会话竞争
_SPEC_WORKERS = 8


class ServiceError(Exception):
    """携带用户可直接阅读的中文信息，界面层直接展示 message 即可。"""


_NO_SPEC_MESSAGE = ("该设备无公开的功能规格（常见于仅蓝牙连接的产品），"
                    "无法提供控制面板")


# 上游生成的 UA 形如 ``…-<40 位标识>-<国家码>-<32 位>-<32 位>-SmartHome-…``，
# 国家码取自 locale 的下划线后半段
_UA_COUNTRY = re.compile(
    r"^(?P<head>.*?-[0-9A-F]{40})-(?P<country>[^-|]+)-(?P<tail>[0-9A-F]{32}-.*)$")


def _normalize_api_locale(api) -> None:
    """把系统 locale 规范成上游认识的语言标记，并同步到已建立的会话。

    Windows 的 locale.getlocale() 返回 "Chinese (Simplified)_China"
    这类显示名，上游只校验是否含下划线就拼进 User-Agent 和会话
    Cookie，服务端认不出语言，设备列表的 name 会退回英文商品名。
    这里统一映射成标准的 zh_CN / en_US / zh_TW，然后：

    - UA 只替换国家码一段，随机标识保持不变。每次启动重新随机会让
      设备指纹反复变化，下次刷新 token 时还会落盘，可能触发风控；
    - 上游构造时如果已经读到凭据，会话请求头已按旧值拼好，这里原地
      改写 User-Agent 和 Cookie 里的 countryCode / locale；
    - 认不出格式的 UA 原样保留，不去猜。
    """
    raw = str(getattr(api, "locale", "") or "").strip()
    lowered = raw.lower()
    if "chinese" in lowered or lowered.startswith("zh"):
        # 繁体系统要保留 zh_TW，不能一律当简体
        if ("traditional" in lowered or "taiwan" in lowered
                or lowered.endswith("_tw") or lowered.endswith("_hk")):
            normalized = "zh_TW"
        else:
            normalized = "zh_CN"
    elif "english" in lowered or lowered.startswith("en"):
        normalized = "en_US"
    else:
        normalized = "zh_CN"
    api.locale = normalized
    country = normalized.split("_", 1)[1]
    url = getattr(api, "service_login_url", None)
    if isinstance(url, str):
        api.service_login_url = re.sub(r"_locale=[^&]*", lambda _m: f"_locale={normalized}", url)
    auth = getattr(api, "auth_data", None)
    if not isinstance(auth, dict):
        return
    try:
        ua = auth.get("ua")
        if isinstance(ua, str) and ua:
            match = _UA_COUNTRY.match(ua)
            if match and match["country"] != country:
                auth["ua"] = f"{match['head']}-{country}-{match['tail']}"
        else:
            # available 和 login_status 都要求 auth_data 里有 ua 字段；
            # 缺了就按规范化后的 locale 生成一个
            _ = api.user_agent
    except Exception:
        logger.debug("规范化 UA 失败，沿用上游的值", exc_info=True)
    _sync_session_locale(api, normalized, country)


def _sync_session_locale(api, locale_tag: str, country: str) -> None:
    """把规范化后的 UA 和语言写进上游构造时已建好的会话请求头。"""
    headers = getattr(getattr(api, "session", None), "headers", None)
    if headers is None:
        return  # 未登录：会话在扫码成功后才建立，届时上游已按新值拼装
    try:
        ua = api.auth_data.get("ua")
        if isinstance(ua, str) and ua:
            headers["User-Agent"] = ua
        cookie = headers.get("Cookie")
        if isinstance(cookie, str):
            # 以分号或开头为界，避免把 uLocale= 之类的字段一起改掉
            cookie = re.sub(r"(^|;)(\s*)countryCode=[^;]*",
                            lambda m: f"{m[1]}{m[2]}countryCode={country}", cookie)
            cookie = re.sub(r"(^|;)(\s*)locale=[^;]*",
                            lambda m: f"{m[1]}{m[2]}locale={locale_tag}", cookie)
            headers["Cookie"] = cookie
    except Exception:
        logger.debug("同步会话请求头的语言失败", exc_info=True)


def _wrap_error(exc: Exception, context: str) -> ServiceError:
    # 上游异常的 args 结构各不相同，原样拼接足够定位问题又不至于暴露噪音；
    # 调用方统一用 raise ... from exc 保持原始堆栈链
    detail = "; ".join(str(a) for a in exc.args)
    return ServiceError(f"{context}: {detail}")


def _serialized(method):
    """把服务方法串到实例锁上，避免多线程同时碰上游客户端。"""
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        lock = getattr(self, "_lock", None)
        if lock is None:
            # 少数调用方会绕过 __init__ 直接建实例（测试替身、将来的
            # 反序列化构造），这里补一把，保证装饰器永远可用
            lock = threading.RLock()
            self._lock = lock
        started = time.monotonic()
        with lock:
            acquired = time.monotonic()
            try:
                return method(self, *args, **kwargs)
            finally:
                logger.debug("服务 %s lock=%.1fms run=%.1fms", method.__name__,
                             (acquired - started) * 1000,
                             (time.monotonic() - acquired) * 1000)

    return wrapper


class MijiaService:
    def __init__(self, *, auth_path: str | Path | None = None):
        # 服务实例被多个后台队列共享（控制队列与网络队列各一个线程），
        # 内部的 mijiaAPI 客户端与各类缓存都不是线程安全的：requests 的
        # 连接池与 SSL 上下文并发使用会导致 C 层访问越界，表现为进程
        # 直接闪退。这里用一把可重入锁把会发网络请求的方法串起来，
        # 重入是因为部分方法内部会互相调用。
        # 只读缓存的方法不加锁：它们被主线程高频调用，一旦排队到慢
        # 请求后面会把界面卡住，而字典读取本身有 GIL 保护。
        self._lock = threading.RLock()
        # 认证文件沿用上游默认位置 ~/.config/mijia-api/auth.json，
        # 这样 CLI 里扫过的码在 GUI 直接生效，反之亦然
        self._auth_path = auth_path or os.environ.get("MIHOME_AUTH_PATH")
        if self._auth_path and Path(self._auth_path).is_dir():
            self._auth_path = Path(self._auth_path) / "auth.json"
        # 家庭 ID -> 家庭所属用户 uid，替上游 _get_home_owner 记住家庭列表
        self._home_owners: dict[str, int] = {}
        self._api = self._init_api()
        self._device_cache: dict[str, mijiaDevice] = {}
        # did -> (model, spec_type, name) 索引，批量读状态与共享设备组装时
        # 避免反复拉设备列表；自有与共享设备都在其中
        self._device_index: dict[str, tuple[str, str, str]] = {}
        # spec_type -> spec 内存缓存，轮询命中后不再读文件/打网络
        self._spec_cache: dict[str, dict | None] = {}
        self._spec_retry_after: dict[str, float] = {}
        self._spec_fetch_locks: dict[str, threading.RLock] = {}
        self._spec_guard = threading.RLock()
        # 产品页中文名缓存：model -> 中文名或 None（已确认无中文名，不再重查）。
        # 成功解析的名字从磁盘恢复，跨会话复用；失败项只在本会话记忆
        self._resources = ExternalResourceClient()
        # model -> 图标 URL 或 None（拉取失败，会话内不再重试）；
        # 启动即从磁盘加载，此后只增不删（见 icon_store）
        self._icon_cache: dict[str, str | None] = icon_store.load_urls()
        # 家庭 ID -> 显示名，保留同名家庭；随设备列表刷新，场景查询可懒加载
        self._home_names: dict[str, str] | None = None
        self._room_catalog: dict = {"account": "", "rooms": []}

    def _init_api(self) -> mijiaAPI:
        """构造上游客户端；认证文件不可用时降级为未登录，绝不让构造失败。

        上游构造函数同步读取并解析 auth.json 且写入非原子，进程被杀
        可能留下半截文件；不在这里接住，异常会穿透到 QApplication
        之前，用户只会看到进程无声退出。

        两类失败分开处理：
        - 内容损坏（解析失败、字段缺失）：隔离为 auth.json.corrupt，需重新扫码；
        - 读不了（权限不足、被其它程序占用）：凭据可能完好，原样保留，
          本次按未登录启动，问题排除后下次启动即可恢复。
        """
        auth_path = (Path(self._auth_path) if self._auth_path
                     else Path.home() / ".config" / "mijia-api" / "auth.json")
        try:
            api = mijiaAPI(self._auth_path)
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            try:
                auth_path.replace(auth_path.with_name("auth.json.corrupt"))
                logger.warning("认证文件损坏已隔离为 auth.json.corrupt，请重新扫码登录: %s", exc)
            except OSError:
                logger.warning("认证文件损坏且隔离失败，本次按未登录启动: %s", exc,
                               exc_info=True)
            api = self._unauthenticated_api(auth_path)
        except OSError as exc:
            logger.warning("认证文件暂时无法读取，凭据保留不动，本次按未登录启动: %s", exc)
            api = self._unauthenticated_api(auth_path)
        _normalize_api_locale(api)
        self._install_home_owner_cache(api)
        return api

    def _install_home_owner_cache(self, api) -> None:
        """让上游查家庭所属 uid 时用缓存，而不是每次重拉家庭列表。

        上游 ``_get_home_owner`` 每次调用都完整拉一遍家庭列表：设备列表
        每个家庭每一页一次、场景列表每个家庭一次、每次执行场景再一次。
        带缓存启动时两个家庭约 24 次请求里有 14 次是家庭列表。家庭的
        所属 uid 不会变，列表在 list_devices 等处本来就要拉，顺手记下即可。
        上游改名或去掉这个方法时什么都不做，保持上游行为。
        """
        if not callable(getattr(type(api), "_get_home_owner", None)):
            return
        api._get_home_owner = lambda home_id: self._home_owner(api, home_id)

    def _home_owner(self, api, home_id) -> int:
        owner = self._home_owners.get(str(home_id))
        if owner is None:
            # 新家庭或缓存还没建：与上游一样拉一次家庭列表
            self._remember_home_owners(api.get_homes_list())
            owner = self._home_owners.get(str(home_id))
        if owner is None:
            raise APIError(-1, f"未找到 home_id={home_id} 的家庭信息")
        return owner

    def _remember_home_owners(self, homes) -> None:
        # 每次拿到完整家庭列表都整体替换，已删除的家庭随之失效
        owners: dict[str, int] = {}
        for home in homes or []:
            if not isinstance(home, dict) or home.get("id") is None:
                continue
            try:
                owners[str(home["id"])] = int(home["uid"])
            except (KeyError, TypeError, ValueError):
                continue
        self._home_owners = owners

    @staticmethod
    def _unauthenticated_api(auth_path: Path) -> mijiaAPI:
        """构造一个不读取认证文件的上游客户端，扫码后仍写回原路径。

        上游构造函数只要目标文件存在就会去读；文件读不了或隔离失败时，
        再用原路径构造只会再次抛出同一个异常。这里先指向一个不存在的
        临时路径完成构造，再把保存位置改回真实路径。
        """
        import tempfile

        with tempfile.TemporaryDirectory(prefix="mihome-auth-") as empty:
            api = mijiaAPI(str(Path(empty) / "auth.json"))
        api.auth_data_path = auth_path
        return api

    @staticmethod
    def api_version() -> str:
        """上游 mijiaAPI 的实际安装版本（关于页展示）。

        运行时从包元信息读取而非从依赖清单抄写，包升级/降级后
        界面展示自动跟随；取不到时返回空串由调用方决定是否展示。
        """
        return getattr(_mijia_api_pkg, "__version__", "")

    # ---------- 登录 ----------

    @_serialized
    def login_status(self) -> bool:
        """凭据是否可用。断网不算未登录。

        上游 `available` 吞掉所有异常，网络不通与凭据失效都返回 False；
        开机自启时网络常常还没就绪，照此判断就会把已登录的用户赶去扫码。
        这里按同样的条件自行校验：凭据字段不全 → 未登录；服务端拒绝 →
        未登录；连不上或超时 → 按已登录继续，由后续加载失败给出重试入口。
        """
        api = self._api
        auth = getattr(api, "auth_data", None)
        required = ("ua", "ssecurity", "userId", "cUserId", "serviceToken")
        if not isinstance(auth, dict) or any(key not in auth for key in required):
            return False
        try:
            api.check_new_msg(refresh_token=False)
        except (requests.ConnectionError, requests.Timeout) as exc:
            logger.warning("登录检查时网络不可用，凭据保留，按已登录继续: %s", exc)
            return True
        except Exception as exc:
            logger.info("登录凭据校验未通过: %s", exc)
            return False
        return True

    @_serialized
    def qr_login_begin(self) -> dict | None:
        """获取扫码登录数据。

        返回 None 表示本地凭据已自动刷新、无需扫码；
        否则返回含 loginUrl 的 dict，交由界面渲染二维码。
        """
        try:
            data = self._api._get_qr_login_data()
        except Exception as exc:
            # 不只捕 LoginError：断网时 requests 连接异常也要转成
            # 界面可直接展示的中文信息
            raise _wrap_error(exc, "获取登录二维码失败") from exc
        if data.get("refreshed"):
            return None
        return data

    @_serialized
    def qr_login_wait(self, login_data: dict) -> None:
        """长轮询等待用户扫码，阻塞可达两分钟，必须放在后台线程调用。"""
        try:
            self._api._complete_qr_login(login_data)
        except Exception as exc:
            raise _wrap_error(exc, "扫码登录未完成") from exc

    # ---------- 设备列表 ----------

    @_serialized
    def list_devices(self) -> list[DeviceInfo]:
        """拉取全部家庭和共享设备并补齐房间归属。

        设备信息本身不含房间字段，参照 CLI 的实现思路：
        遍历每个家庭的 roomlist[].dids[] 反查出 did -> (家庭, 房间)。
        """
        try:
            homes = self._api.get_homes_list()
            self._remember_home_owners(homes)
            devices = self._api.get_devices_list() + self._api.get_shared_devices_list()
        except Exception as exc:
            raise _wrap_error(exc, "获取设备列表失败") from exc

        self._home_names = self._names_by_home_id(homes)
        self._room_catalog = make_catalog(
            account_scope(getattr(self._api, "auth_data", {}).get("userId")), homes)
        user_id = str(getattr(self._api, "auth_data", {}).get("userId") or "").strip()
        # Expose only a masked label with the live catalogue. Neither raw IDs
        # nor authentication dictionaries cross into the presentation layer.
        self._room_catalog["profile"] = {
            "accountLabel": "小米账号 · " + ("****" + user_id[-4:] if len(user_id) > 4 else "****")
        } if user_id else {}
        location: dict[str, tuple[str, str, str, str]] = {}
        for home in homes:
            for room in home.get("roomlist", []):
                for did in room.get("dids", []) or []:
                    location[str(did)] = (home.get("name", "未知"), room.get("name", "未知"),
                                          str(home.get("id") or home.get("home_id") or ""),
                                          str(room.get("id") or room.get("room_id") or ""))

        result = []
        for d in devices:
            did = str(d["did"])
            self._device_index[did] = (d.get("model", ""), d.get("spec_type") or "", d.get("name", ""))
            home_name, room_name, home_id, room_id = location.get(did, ("未知", "未知", "", ""))
            result.append(DeviceInfo(
                did=did,
                name=d.get("name", did),
                model=d.get("model", ""),
                home_name=home_name,
                room_name=room_name,
                online=bool(d.get("isOnline", False)),
                # 云端对无公开规格的设备（手表、第三方牙刷等）不下发该字段
                spec_type=d.get("spec_type") or "",
                cloud_name=d.get("name", did), home_id=home_id, room_id=room_id,
            ))
        return sorted(result, key=lambda x: (x.home_name, x.room_name, x.name))

    @_serialized
    def device_snapshot(self) -> tuple[list[DeviceInfo], dict]:
        """Read devices and their account/room catalog under one session lock."""
        devices = self.list_devices()
        return devices, self._room_catalog

    # ---------- 设备控制 ----------

    @_serialized
    def device_detail(self, did: str) -> DeviceDetail:
        dev = self._get_device(did)
        # prop_list 对属性名里的 '-' 额外注册了一份 '_' 别名键，
        # 两者指向同一对象，按对象身份去重避免面板出现重复控件
        seen: set[int] = set()
        props: list[PropInfo] = []
        for prop in dev.prop_list.values():
            if id(prop) in seen:
                continue
            seen.add(id(prop))
            props.append(PropInfo(
                name=prop.name,
                desc=prop.desc or prop.name,
                type=prop.type,
                readable="r" in prop.rw,
                writable="w" in prop.rw,
                range=tuple(prop.range) if prop.range else None,
                value_list=prop.value_list,
            ))
        actions = [
            ActionInfo(name=a.name, desc=a.desc or a.name)
            for a in dev.action_list.values()
        ]
        return DeviceDetail(did=dev.did, name=dev.name, model=dev.model,
                            props=props, actions=actions,
                            spec_type=self._device_index.get(did, ("", "", ""))[1])

    @_serialized
    def read_prop(self, did: str, name: str):
        dev = self._get_device(did)
        try:
            return dev.get(name)
        except Exception as exc:
            raise _wrap_error(exc, f"读取属性 {name} 失败") from exc

    @_serialized
    def read_props(self, did: str, names: list[str]) -> dict[str, Any | None]:
        """批量读取同一台设备的多个属性，一次请求替代逐个轮询。

        逐个读取时上游每个属性固定 sleep 0.5 秒，详情面板十几项
        属性要等近十秒；合并为批量请求后整面板一次往返即可完成。
        """
        dev = self._get_device(did)
        queries: list[dict] = []
        key_to_name: dict[tuple, str] = {}
        for name in names:
            prop = dev.prop_list.get(name)
            if prop is None or "r" not in prop.rw:
                continue
            method = prop.method.copy()
            method["did"] = dev.did
            queries.append(method)
            key_to_name[(method["siid"], method["piid"])] = name

        result: dict[str, Any | None] = {name: None for name in key_to_name.values()}
        for start in range(0, len(queries), _BATCH_SIZE):
            batch = queries[start:start + _BATCH_SIZE]
            try:
                rets = self._api.get_devices_prop(batch)
            except Exception as exc:
                raise _wrap_error(exc, "批量读取属性失败") from exc
            for item in rets:
                key = (item.get("siid"), item.get("piid"))
                name = key_to_name.get(key)
                if name is None:
                    continue
                result[name] = item["value"] if item.get("code") == 0 else None
        return result

    @_serialized
    def climate_history_page(self, did: str, metric: str, start: int, end: int,
                             source: int = 0) -> dict:
        """Read one SDS page using the existing authenticated session.

        Official plugin SDK: service/smarthome.js, getDeviceData. A MIoT key
        is siid.piid; legacy Bluetooth records use decimal BLE object IDs.
        The caller releases the service lock between pages so controls can
        take priority. This method never changes device or cloud data.
        """
        if metric not in ("temperature", "humidity") or not 0 <= source <= 2:
            raise ServiceError("无效的历史查询参数")
        if not 0 <= start < end or end - start > 31 * 86400:
            raise ServiceError("历史查询范围应在 31 天以内")
        dev = self._get_device(did)
        prop = dev.prop_list.get(metric)
        if prop is None and metric == "humidity":
            prop = dev.prop_list.get("relative-humidity")
        sources = history_sources(did, metric, prop.method if prop is not None else {})
        if source >= len(sources):
            return {"samples": [], "nextEnd": None, "nextSource": None}
        kind, key, codec = sources[source]
        try:
            records = self._api._request("/user/get_user_device_data", {
                "did": str(dev.did), "type": kind, "key": key,
                "time_start": int(start), "time_end": int(end),
                "limit": PAGE_SIZE, "group": "raw"})
        except Exception as exc:
            raise ServiceError("读取云端历史失败，请检查网络或账号权限") from exc
        if not isinstance(records, list):
            raise ServiceError("云端历史返回格式暂不支持")
        samples = decode_records(records, metric, codec, start, end)
        moments = [moment for record in records if (moment := record_time(record)) is not None
                   and start <= moment <= end]
        if records and not samples:
            raise ServiceError("云端历史不包含可解析的传感器读数")
        next_end = (int(min(moments)) - 1
                    if len(records) >= PAGE_SIZE and moments and min(moments) > start else None)
        next_source = source + 1 if not records and source + 1 < len(sources) else None
        return {"samples": samples, "nextEnd": next_end, "nextSource": next_source}

    @_serialized
    def write_prop(self, did: str, name: str, value) -> None:
        dev = self._get_device(did)
        try:
            dev.set(name, value)
        except Exception as exc:
            raise _wrap_error(exc, f"设置属性 {name} 失败") from exc

    @_serialized
    def run_action(self, did: str, name: str, params=None) -> None:
        dev = self._get_device(did)
        try:
            if params is not None:
                # 小爱类文本指令需走 _in 通道（见 mijiaAPI __main__.py:523
                # wifispeaker.run_action('execute-text-directive', _in=[prompt, quiet])）
                if name in ("execute-text-directive", "play-text", "play-music", "play-radio"):
                    # 统一按 _in 传递，兼容单字符串与列表
                    in_val = params if isinstance(params, (list, tuple)) else [params]
                    # execute-text-directive 为 [文本, 是否静默](0/1)，缺省按非静默补齐
                    if name == "execute-text-directive" and len(in_val) == 1:
                        in_val = [in_val[0], 0]
                    dev.run_action(name, _in=in_val)
                elif isinstance(params, (list, tuple)):
                    dev.run_action(name, params)
                else:
                    dev.run_action(name, [params])
            else:
                # 文本类动作无参必报 -704220025，这里直接引导上层弹输入
                if name in ("execute-text-directive", "play-text"):
                    raise ServiceError(f"动作 {name} 需要文本参数")
                dev.run_action(name)
        except ServiceError:
            raise
        except Exception as exc:
            raise _wrap_error(exc, f"执行动作 {name} 失败") from exc

    def _get_device(self, did: str) -> mijiaDevice:
        # 按 did 缓存实例，面板切换时不再重复组装
        dev = self._device_cache.get(did)
        if dev is None:
            dev = self._build_device(did)
            self._patch_device_zh(dev)
            self._device_cache[did] = dev
        return dev

    @staticmethod
    def _patch_device_zh(dev: mijiaDevice) -> None:
        """给 mijiaDevice 的属性/动作描述补齐中文兜底。

        上游构造从磁盘缓存读原始 spec，部分品类（音箱、温湿度计等）
        缺中文 comment 会退化为纯英文；缓存文件不归适配层管、无法在
        源头补，只能在对象组装后按名补一条，与 _fetch_spec 的内存
        dict 路径保持同源逻辑（见 spec_zh）。
        """
        seen: set[int] = set()
        for prop in dev.prop_list.values():
            if id(prop) in seen:
                continue  # 连字符与下划线两个键指向同一对象，去重防双写
            seen.add(id(prop))
            prop.desc = spec_zh.prop_desc_zh(prop.name, prop.desc)
        for act in dev.action_list.values():
            act.desc = spec_zh.action_desc_zh(act.name, act.desc)

    def _build_device(self, did: str) -> mijiaDevice:
        """按设备索引和规格缓存组装 mijiaDevice，自有与共享设备同一条路径。

        上游构造器要把所有家庭的设备列表重新拉一遍（约 1+2H 次请求）才
        找到这台设备，共享设备还必然找不到、请求白发；读规格时又绕过
        _fetch_spec_once 的锁直接读写缓存文件。这里改用 list_devices 已建
        好的索引，规格与开关轮询共用内存缓存和同一把规格锁。
        """
        if did not in self._device_index:
            self._refresh_device_index()
        entry = self._device_index.get(did)
        if entry is None:
            raise ServiceError(f"未找到设备 {did}")
        model, spec_type, name = entry
        if not spec_type:
            # 云端未下发 spec_type（手表、第三方牙刷等无公开规格的
            # 设备），上游 5.x 会拿空值拉规格抛 ValueError；这里提前
            # 拦截给出用户可读提示
            raise ServiceError(_NO_SPEC_MESSAGE)
        dev_info = self._device_spec(spec_type)

        dev = mijiaDevice.__new__(mijiaDevice)
        dev.api = self._api
        dev.did = did
        dev.model = model
        dev.name = name or dev_info.get("name", did)
        # 上游每次 get/set/run_action 之后 sleep 0.5 秒，而且发生在服务锁
        # 内、唯一的控制线程上：每调一次音量、亮度或执行一个动作，整个
        # 控制队列都多停半秒。界面层写入是乐观更新，回读本来就延后，
        # 用不着这段等待
        dev.sleep_time = 0
        # prop_list/action_list 必须最后赋值：上游 __setattr__ 在
        # prop_list 存在后会拦截同名属性写入并转发为设备控制
        prop_list: dict[str, DevProp] = {}
        for prop in dev_info.get("properties", []):
            prop_obj = DevProp(prop)
            prop_list[prop["name"]] = prop_obj
            if "-" in prop["name"]:
                prop_list[prop["name"].replace("-", "_")] = prop_obj
        dev.prop_list = prop_list
        dev.action_list = {
            act["name"]: DevAction(act) for act in dev_info.get("actions", [])
        }
        return dev

    def _device_spec(self, spec_type: str) -> dict:
        """控制面板用的规格：命中内存缓存直接用，否则在规格锁内加载。

        与 _fetch_spec_once 共用锁和缓存，但保留失败原因：没有公开
        规格和网络失败给用户的提示不同。打开面板是用户操作，不受
        轮询的 30 秒重试退避限制。
        """
        with self._spec_guard:
            lock = self._spec_fetch_locks.setdefault(spec_type, threading.RLock())
        with lock:
            spec = self._spec_cache.get(spec_type)
            if spec is not None:
                return spec
            try:
                spec = self._load_spec(spec_type, self._api.auth_data_path.parent)
            except GetDeviceInfoError as exc:
                # 无公开功能规格的设备（常见于仅蓝牙连接的产品）
                raise ServiceError(_NO_SPEC_MESSAGE) from exc
            except Exception as exc:
                raise _wrap_error(exc, "加载设备信息失败") from exc
            self._spec_cache[spec_type] = spec
            self._spec_retry_after.pop(spec_type, None)
            return spec

    # ---------- 开关状态（卡片快速控制用） ----------

    @_serialized
    def power_state(self, did: str) -> bool | None:
        """读取单台设备开关状态；无可写开关属性的设备返回 None。

        走 power_states 的 spec 批量路径：model/spec 全部命中缓存时
        只剩一次属性请求，避免为单个开关构造 mijiaDevice（两次请求）。
        """
        return self.power_states([did]).get(did)

    @_serialized
    def toggle_power(self, did: str, current: bool | None = None) -> bool:
        """切换到开关的反面，返回新状态。

        `current` 是调用方已知的当前状态（界面层的开关记忆）：给了就
        直接写反值，**省掉一次读往返**——米家云端单次往返 0.3~0.8 秒，
        少一次就能让点击明显更跟手。

        不给 `current` 时退回"先读后写"，读与写串在同一任务里完成
        （调用方经单线程队列提交），否则两次轮询之间会出现读后写的竞态。
        """
        if current is None:
            current = self.power_state(did)
        if current is None:
            raise ServiceError("设备不支持开关控制或已离线")
        new_state = not current
        self.set_power_state(did, new_state)
        return new_state

    @staticmethod
    def _parent_did(did: str) -> str | None:
        """虚拟子设备 did → 父设备 did；不是子设备返回 None。

        `1234567890.s3` → `1234567890`；普通 did 原样返回 None。
        """
        m = _SUB_DEVICE_SUFFIX.search(str(did))
        return str(did)[:m.start()] if m else None

    @_serialized
    def set_power_state(self, did: str, state: bool) -> None:
        """写入开关状态：spec method 直接构造批量写请求。

        不经 mijiaDevice.set——那条路要构造设备对象并逐属性写入，
        首次点击要等两三次网络往返；直写批量接口一次请求完成。
        子设备的请求实际发往父 did（见 `_switch_target`），且不再试探
        子 did：那样每次都会白等约 6 秒才拿到拒绝。
        """
        info = self._specs_for([did]).get(did)
        if info is None and self._device_index.get(did, ("", "", ""))[1]:
            raise ServiceError("设备规格暂不可用，请稍后重试")
        method = self._find_on_method(info, did) if info else None
        if method is None:
            raise ServiceError("设备不支持开关控制")
        self._write_power(self._switch_target(did), method, state)

    def _write_power(self, did: str, method: dict, state: bool) -> None:
        try:
            rets = self._api.set_devices_prop(
                [{"did": did, **method, "value": state}]
            )
        except Exception as exc:
            raise _wrap_error(exc, "设置开关状态失败") from exc
        # 写接口的 code 语义与读不同：上游把 code∈(0,1) 的响应统一
        # 改写为「成功」（apis.py set_devices_prop 出口），其余一律失败
        items = rets if isinstance(rets, list) else [rets]
        for item in items:
            if not isinstance(item, dict):
                continue
            code = item.get("code")
            if code in (0, 1):
                continue
            raise ServiceError(
                f"设置失败（{item.get('message', '未知错误')}，错误码 {code}）"
            )

    @_serialized
    def power_states(self, dids: list[str]) -> dict[str, bool | None]:
        """批量读取多台设备的开关状态。

        三段式压缩网络开销：did->model 映射增量补齐（一次设备列表）、
        spec 线程池并发拉取（本地文件缓存后零开销）、属性按批合并
        读取。全部命中缓存时整批设备只剩一两次属性请求。

        虚拟子设备（`<父did>.sN`）的请求目标见 `_switch_target`：
        实测米家云端**只认父 did + 该路 siid**，子 did 一律返回
        -704083036，所以学到之后直接用父 did，不再每次白跑一次失败请求。
        """
        spec_map = self._specs_for(dids)

        queries: list[dict] = []
        owners: list[str] = []          # 与 queries 一一对应：发起请求的设备 did
        result: dict[str, bool | None] = {}
        method_of: dict[str, dict] = {}
        target_of: dict[str, str] = {}
        for did in dids:
            info = spec_map.get(did)
            entry = self._device_index.get(did, ("", "", ""))
            if info is None and len(entry) > 1 and entry[1]:
                # A published URN with no fetched spec is UNKNOWN, not an
                # authoritative absence of power capability. Retry later.
                continue
            method = self._find_on_method(info, did) if info else None
            if method is None:
                # spec 缺失或无开关属性，直接记为无能力。
                # 这是常态（温度计、门磁、摄像头），按 debug 记：
                # 按 WARNING 会在 debug.log 里造出一堆假故障
                result[did] = None
                entry = self._device_index.get(did, ("", "", ""))
                self._log_switch_failure(
                    did, None, None,
                    "规格无 on 属性或规格未取到（spec_type=%r）"
                    % (entry[1] if len(entry) > 1 else ""),
                    level=logging.DEBUG)
                continue
            method_of[did] = method
            target = self._switch_target(did)
            target_of[did] = target
            queries.append({"did": target, **method})
            owners.append(did)

        # 记录失败项及其原始响应：响应为空通常意味着 spec 声称有该属性、
        # 云端实际不认（路由器这类），按调试信息记即可；有明确错误码的
        # 才是真正需要关注的读取失败
        failed: list[tuple[str, dict | None]] = []
        for start in range(0, len(queries), _BATCH_SIZE):
            batch = queries[start:start + _BATCH_SIZE]
            batch_owners = owners[start:start + _BATCH_SIZE]
            try:
                rets = self._api.get_devices_prop(batch)
            except Exception as exc:
                raise _wrap_error(exc, "批量读取设备状态失败") from exc
            # 响应按 (did, siid) 回填：同一父设备的多路共用一个 did，
            # 只按 did 匹配会把三路结果全算到最后一路
            by_key = {(str(item.get("did")), item.get("siid")): item
                      for item in rets if isinstance(item, dict)}
            for index, owner in enumerate(batch_owners):
                method = method_of[owner]
                item = by_key.get((target_of[owner], method.get("siid")))
                if item is None and index < len(rets) and isinstance(rets[index], dict):
                    item = rets[index]          # 响应缺 siid 时按顺序对齐
                if item is not None and item.get("code") == 0:
                    result[owner] = bool(item["value"])
                else:
                    # 读失败（离线 / 该路被拒）不能记成 None——None 的语义是
                    # "确认没有开关能力"，一旦落进记忆，这台设备就再也不会
                    # 被轮询（force=True 会跳过 None），按钮永久消失。
                    # 这里只把它列进待兜底清单，兜底仍失败就不写进结果。
                    failed.append((owner, item))

        # 读不到的逐台留一次线索（不按轮询刷屏）
        for did, item in failed:
            if result.get(did) is None:
                # 规格声明了但设备实际不支持的属性不算故障，按调试级别记：
                # 响应缺 code、或返回「属性不存在」这类明确表示不支持的错误码。
                # 其余错误码（离线、鉴权、限流）才值得按警告记。
                code = item.get("code") if isinstance(item, dict) else None
                unsupported = code in (None, 0) or code in _UNSUPPORTED_PROP_CODES
                level = logging.DEBUG if unsupported else logging.WARNING
                self._log_switch_failure(
                    did, method_of.get(did), item, "读取失败", level=level)
        return result

    # ---------- 虚拟子设备的请求目标 ----------

    def _switch_target(self, did: str) -> str:
        """这条开关请求实际发给谁：子设备一律发给父设备。

        实测（2026-10-18，真实账号）：云端对子 did（`<父did>.sN`）的读取
        **不是快速报错，而是拖到 ~6 秒才返回 -704083036**；而父 did + 该路
        siid 只要 ~50ms。所以"先试子 did、失败再退回父 did"的做法会让
        每次启动后的首轮轮询白等 6 秒——这是子设备状态显示延迟的主因。

        既然父 did 才是唯一可用入口，就直接走父 did，不再试探。
        若将来某厂商云端只认子 did，只需把这里改成返回 `did`。
        """
        parent = self._parent_did(did)
        return parent if parent is not None else did

    def _log_switch_failure(self, did: str, method: dict | None,
                            item: dict | None, stage: str,
                            level: int = logging.WARNING) -> None:
        """同一台设备只记一次失败详情，避免 5 秒轮询把日志刷满。

        `level` 供"本来就没有开关属性"用：温度计、门磁这类设备不是失败，
        按 WARNING 记会让 debug.log 里全是假故障，真正的问题反而被淹掉。
        """
        logged = getattr(self, "_switch_diag_logged", None)
        if logged is None:
            logged = set()
            self._switch_diag_logged = logged
        if did in logged:
            return
        logged.add(did)
        entry = self._device_index.get(did, ("", "", ""))
        method = method or {}
        code = item.get("code") if isinstance(item, dict) else None
        message = item.get("message") if isinstance(item, dict) else None
        logger.log(
            level,
            "开关状态读取失败 did=%s name=%r model=%r spec_type=%r "
            "siid=%s piid=%s 阶段=%s code=%s message=%s",
            did, entry[2] if len(entry) > 2 else "", entry[0] if entry else "",
            entry[1] if len(entry) > 1 else "",
            method.get("siid"), method.get("piid"), stage, code, message)

    def _fetch_spec(self, spec_type: str, cache_dir) -> dict | None:
        if not spec_type:
            return None
        try:
            return self._load_spec(spec_type, cache_dir)
        except Exception:
            # 个别规格在 miot-spec.org 不存在（如第三方牙刷），按无能力处理
            return None

    @staticmethod
    def _load_spec(spec_type: str, cache_dir) -> dict:
        """读一份规格（上游文件缓存或 miot-spec.org），失败时抛出原异常。"""
        try:
            info = get_device_info(spec_type, cache_path=cache_dir)
        except (json.JSONDecodeError, UnicodeDecodeError):
            # 上游缓存文件损坏（多见于并发写坏）。不删掉重拉的话，
            # 该规格的能力信息将永久缺失，开关与温湿度控件随之消失；
            # 缓存文件按 spec_type 命名，冒号替换为下划线（与上游一致）
            (Path(cache_dir) / f"{spec_type.replace(':', '_')}.json").unlink(missing_ok=True)
            info = get_device_info(spec_type, cache_path=cache_dir)
        # 部分品类（音箱、温湿度计等）官方数据缺中文 comment，
        # 按属性/动作名兜底补齐，避免界面退化为纯英文（见 spec_zh）
        spec_zh.apply_fallback(info)
        return info

    @staticmethod
    def _gang_from_did(did: str) -> int | None:
        """从虚拟子设备的 did 里取出它对应的通道号（siid）。

        多键面板在云端会派生出虚拟设备，did 形如 `<父did>.s2`、`.s3`、
        `.s4`——后缀的 N 就是这一路在规格里对应的 siid。单键设备与父
        设备本身没有后缀，返回 None（按第一条 on 属性处理）。
        """
        m = _SUB_DEVICE_SUFFIX.search(str(did))
        return int(m.group(1)) if m else None

    @classmethod
    def _find_on_method(cls, info: dict, did: str | None = None) -> dict | None:
        """挑出该设备可写的 on 属性，返回其 method(siid/piid)。

        多键面板的规格里有 `on-2`(siid 2)、`on-3`(siid 3)、`on-4`(siid 4)
        等多路属性。**必须按 did 后缀选对应的那一路**：三个虚拟设备都
        取第一条的话，后两路永远在控制第一路（用户表现为"虚拟设备点不
        动/开关错灯"）。
        """
        props = [
            prop for prop in info.get("properties", [])
            if prop.get("type") == "bool" and "w" in prop.get("rw", "")
            and (prop.get("name") == "on"
                 or prop["name"].replace("_", "-").startswith("on-"))
        ]
        if not props:
            return None
        gang = cls._gang_from_did(did) if did else None
        if gang is not None:
            for prop in props:
                if prop.get("method", {}).get("siid") == gang:
                    return prop["method"]
            # 后缀编号与 siid 对不上时按顺序兜底：s2→第 1 路、s3→第 2 路…
            index = gang - 2
            if 0 <= index < len(props):
                return props[index]["method"]
        return props[0]["method"]

    # ---------- 环境读数（卡片副标题展示用） ----------

    @_serialized
    def read_metrics(self, dids: list[str],
                     selections: dict[str, list[str]] | None = None,
                     climate_out: dict[str, dict[str, float]] | None = None,
                     climate_candidates: list[str] | None = None
                     ) -> dict[str, str | None]:
        """批量读取卡片副标题要显示的属性，拼成展示文案。

        默认读 temperature 与 relative-humidity（个别型号叫 humidity），
        插座这类设备更关心功率，可由 selections 指定每个 did 要显示的
        属性名（最多两个）。读不到的设备返回 None，副标题维持纯房间名。
        多通道设备的同名属性取第一个通道。

        climate_out 传入字典时，会把每台设备读到的温湿度原始值一并
        写进去：顶部环境胶囊固定展示温湿度，不能从用户自定义过的
        副标题文案里反推。climate_candidates 是没有副标题需求、但仍要
        为胶囊读温湿度的设备（比如用户把外显改成不外显或换成功率），
        规格里没有温湿度属性的会被自动跳过。
        """
        selections = selections or {}
        # 温湿度候选设备也一起取 spec：同一批请求内完成，不额外发网络请求。
        # 先按原顺序去重再排除已有副标题需求的设备，避免重复查询同一 did
        base = set(dids)
        extra = [d for d in dict.fromkeys(climate_candidates or [])
                 if d not in base]
        spec_map = self._specs_for(list(dids) + extra)
        queries: list[dict] = []
        # (did, siid, piid) -> (did, 属性名)
        key_to_metric: dict[tuple, tuple[str, str]] = {}
        result: dict[str, str | None] = {}
        for did in dids:
            if did in selections:
                # 键存在就用它的值：空列表代表用户明确选了不外显，
                # 不能拿真假值判断，否则会退回默认温湿度
                wanted = list(selections[did])
            else:
                wanted = list(_DEFAULT_METRICS)
            # 温湿度始终顺带读一次：顶部环境胶囊要固定展示它们，
            # 而卡片的副标题可能被用户改成别的属性
            for name in _DEFAULT_METRICS:
                if name not in wanted:
                    wanted.append(name)
            info = spec_map.get(did)
            # 属性名按优先级排序：用户选择顺序即显示顺序
            found: dict[str, dict] = {}
            if info:
                by_name = {p.get("name"): p for p in info.get("properties", [])
                           if "r" in p.get("rw", "")}
                for name in wanted:
                    prop = by_name.get(name)
                    if prop is None and name in ("humidity", "relative-humidity"):
                        # 两种写法在规格里叫法不一，互相兜底
                        prop = by_name.get("relative-humidity") or by_name.get("humidity")
                    if prop is not None and name not in found:
                        found[name] = prop["method"]
            if not found:
                result[did] = None
                continue
            for metric, method in found.items():
                queries.append({"did": did, **method})
                key_to_metric[(did, method["siid"], method["piid"])] = (did, metric)

        # 只为胶囊读温湿度的设备：规格里没有这两项的直接跳过。
        # 必须在下面发请求之前补齐查询，否则这些读数永远不会被读取
        for did in extra:
            info = spec_map.get(did)
            if not info:
                continue
            by_name = {p.get("name"): p for p in info.get("properties", [])
                       if "r" in p.get("rw", "")}
            picked: dict[str, dict] = {}
            temp_prop = by_name.get("temperature")
            if temp_prop is not None:
                picked["temperature"] = temp_prop["method"]
            # 湿度在规格里有 relative-humidity 与 humidity 两种写法
            hum_prop = by_name.get("relative-humidity") or by_name.get("humidity")
            if hum_prop is not None:
                picked["relative-humidity"] = hum_prop["method"]
            for name, method in picked.items():
                queries.append({"did": did, **method})
                key_to_metric[(did, method["siid"], method["piid"])] = (did, name)

        # did -> 属性名 -> 数值，最终按选择顺序拼成文案
        values: dict[str, dict[str, float]] = {}
        # 所在批次请求失败的设备：不出现在结果里，调用方保留上一份读数。
        # 曾经任一批失败就整体返回全 None，前端把它当成「确实没有读数」，
        # 一次网络抖动就清空所有副标题并写进缓存
        failed: set[str] = set()
        last_error: Exception | None = None
        for start in range(0, len(queries), _BATCH_SIZE):
            batch = queries[start:start + _BATCH_SIZE]
            try:
                rets = self._api.get_devices_prop(batch)
            except Exception as exc:
                last_error = exc
                failed.update(str(query["did"]) for query in batch)
                continue
            for item in rets:
                entry = key_to_metric.get(
                    (str(item.get("did")), item.get("siid"), item.get("piid"))
                )
                if entry is None or item.get("code") != 0:
                    continue
                did, metric = entry
                try:
                    value = float(item["value"])
                except (KeyError, TypeError, ValueError):
                    continue
                values.setdefault(did, {})[metric] = value
        if last_error is not None and all(
                str(query["did"]) in failed for query in queries):
            # 一批都没成功：交给调用方的失败分支，而不是伪装成「没有读数」
            raise _wrap_error(last_error, "读取设备读数失败") from last_error

        for did in dids:
            if did in failed:
                continue
            got = values.get(did, {})
            # 副标题只拼用户要的那几项；温湿度是顺带读的，不进文案
            wanted = (selections[did] if did in selections
                      else list(_DEFAULT_METRICS))
            shown = {name: got[name] for name in wanted if name in got}
            result[did] = format_metrics_text(shown)

        if climate_out is not None:
            # 胶囊数据要覆盖两类设备：有副标题需求的，以及只为胶囊读的
            for did in list(dids) + extra:
                if did in failed:
                    continue
                got = values.get(did, {})
                climate_out[did] = {name: got[name]
                                    for name in _DEFAULT_METRICS if name in got}
        return result

    @_serialized
    def consumable_items(self) -> list[dict]:
        """耗材明细：设备名、耗材描述、当前值、不足阈值与更新时间。

        不足判定与米家 App 一致：details.value 低于 details.inadeq.val。
        接口异常返回空列表，顶栏隐藏该项即可，不影响主流程。
        """
        try:
            raw_items = self._api.get_consumable_items()
        except Exception as exc:
            raise _wrap_error(exc, "读取耗材列表失败") from exc
        result: list[dict] = []
        for item in raw_items or []:
            if item.get("is_ignore"):
                continue
            detail = item.get("details") or {}
            try:
                value = float(detail.get("value"))
            except (TypeError, ValueError):
                continue
            try:
                threshold = float(json.loads(detail.get("inadeq") or "{}").get("val"))
            except (TypeError, ValueError):
                threshold = None
            result.append({
                "did": str(item.get("did") or ""),
                "name": str(item.get("name") or ""),
                "model": str(item.get("model") or ""),
                "description": str(detail.get("description") or ""),
                "type": str(detail.get("type_name") or ""),
                "value": value,
                "threshold": threshold,
                "low": threshold is not None and value < threshold,
                "updated": int(detail.get("update_time") or 0),
            })
        return result

    @_serialized
    def consumable_low_count(self) -> tuple[int, int]:
        """耗材统计：返回 (耗材项数, 不足项数)。"""
        items = self.consumable_items()
        return len(items), sum(1 for item in items if item["low"])

    def _specs_for(self, dids: list[str]) -> dict[str, dict | None]:
        """did -> spec 映射，spec_type 增量补齐 + spec 并发拉取。

        与 power_states 共用设备索引、内存 spec 缓存与上游文件缓存，
        轮询同时刷开关和读数时不会产生额外请求。同一规格多台设备只拉
        一次：上游把 spec 缓存在按规格命名的同一个文件里，并发拉取
        同规格会互相覆盖写坏缓存。
        """
        if any(d not in self._device_index for d in dids):
            self._refresh_device_index()

        result: dict[str, dict | None] = {}
        to_fetch: list[str] = []
        for did in dids:
            spec_type = self._device_index.get(did, ("", "", ""))[1]
            if not spec_type:
                result[did] = None
            elif self._spec_cache.get(spec_type) is not None:
                result[did] = self._spec_cache[spec_type]
            elif time.monotonic() < getattr(self, "_spec_retry_after", {}).get(spec_type, 0):
                result[did] = None
            else:
                to_fetch.append(spec_type)
        # 保序去重：同上循环里内存缓存未命中时会把同规格多台设备重复
        # 入列，并发线程拉同一规格会同时写同一个缓存文件互相覆盖
        to_fetch = list(dict.fromkeys(to_fetch))

        if to_fetch:
            cache_dir = self._api.auth_data_path.parent
            with ThreadPoolExecutor(max_workers=min(_SPEC_WORKERS, len(to_fetch))) as pool:
                fetched = pool.map(
                    lambda st: self._fetch_spec_once(st, cache_dir), to_fetch
                )
                for spec_type, spec in zip(to_fetch, fetched):
                    if spec is not None:
                        self._spec_cache[spec_type] = spec
            for did in dids:
                if did not in result:
                    result[did] = self._spec_cache.get(
                        self._device_index.get(did, ("", "", ""))[1]
                    )
        return result

    def _fetch_spec_once(self, spec_type, cache_dir):
        # Separate locks protect public-spec files, without owning the Xiaomi
        # authenticated Session lock during independent HTTP downloads.
        with self._spec_guard:
            lock = self._spec_fetch_locks.setdefault(spec_type, threading.RLock())
        with lock:
            if self._spec_cache.get(spec_type) is not None:
                return self._spec_cache[spec_type]
            if time.monotonic() < self._spec_retry_after.get(spec_type, 0):
                return None
            spec = self._fetch_spec(spec_type, cache_dir)
            if spec is None:
                self._spec_retry_after[spec_type] = time.monotonic() + 30
            else:
                self._spec_cache[spec_type] = spec
                self._spec_retry_after.pop(spec_type, None)
            return spec

    def prepare_specs(self, dids):
        """在资源队列上预取规格，排在控制队列读取之前；不占会话锁。

        只处理索引里已有的设备。以前遇到索引里没有的 did（带缓存启动时
        索引是空的）会走 @_serialized 的 _refresh_device_index，在资源线程
        上拿会话锁再完整拉一遍设备列表，和控制线程的刷新重复。没进索引的
        设备留给控制队列上的 power_states 补齐。
        """
        known = [did for did in dids if did in self._device_index]
        if known:
            self._specs_for(known)

    def specs_ready(self, dids) -> bool:
        """这些设备的规格是否都已就绪，不必再排资源队列预取。

        资源队列上还有图标下载、天气、产品页抓取，单个任务最长 15 秒；
        规格全在内存里时开关轮询直接进控制队列，不在后面排队。
        """
        now = time.monotonic()
        for did in dids:
            entry = self._device_index.get(did)
            if entry is None:
                return False
            spec_type = entry[1]
            if (spec_type and self._spec_cache.get(spec_type) is None
                    and now >= self._spec_retry_after.get(spec_type, 0)):
                return False
        return True

    def seed_device_index(self, devices) -> None:
        """用本地缓存的设备列表预填设备索引，启动缓存命中时调用。

        带缓存启动时索引是空的，第一轮开关轮询会为补索引再完整拉一遍
        设备列表。缓存里已有 model、spec_type 和云端名称；实时条目不覆盖。
        """
        for device in devices:
            did = str(getattr(device, "did", "") or "")
            if did and did not in self._device_index:
                self._device_index[did] = (
                    getattr(device, "model", "") or "",
                    getattr(device, "spec_type", "") or "",
                    getattr(device, "cloud_name", "") or getattr(device, "name", "") or "")

    def reset_capability_retries(self):
        self._spec_retry_after.clear()

    @_serialized
    def _refresh_device_index(self) -> None:
        """重建 did -> (model, spec_type, name) 索引，自有与共享设备合并。

        采用 upsert 而非整体清空重建：列表接口偶发返回空（尤其共享
        列表）时，旧条目仍在才能继续组装共享设备；已移除设备的残留
        条目无害，UI 不会再给出入口。
        """
        try:
            all_devices = (
                self._api.get_devices_list()
                + self._api.get_shared_devices_list()
            )
        except Exception as exc:
            raise _wrap_error(exc, "获取设备列表失败") from exc
        for d in all_devices:
            self._device_index[str(d["did"])] = (
                d.get("model", ""), d.get("spec_type") or "", d.get("name", ""))

    # ---------- 场景（手动控制） ----------

    @staticmethod
    def _names_by_home_id(homes: list[dict]) -> dict[str, str]:
        # Names are presentation only: two homes may share the same name.
        return {str(home.get("id") or home.get("home_id")): str(home.get("name") or "")
                for home in homes if home.get("id") or home.get("home_id")}

    def _home_names_map(self) -> dict[str, str]:
        """ID -> display name; refreshed together with the device list."""
        if self._home_names is None:
            try:
                homes = self._api.get_homes_list()
            except Exception as exc:
                raise _wrap_error(exc, "获取家庭列表失败") from exc
            self._remember_home_owners(homes)
            self._home_names = self._names_by_home_id(homes)
        return self._home_names

    @_serialized
    def scene_list(self, home_name: str | None = None, *, home_id: str | None = None) -> list[SceneInfo]:
        """获取手动场景列表；home_name 为 None 时返回全部家庭的场景。"""
        if home_name is not None:
            try:
                homes = self._api.get_homes_list()
            except Exception as exc:
                raise _wrap_error(exc, "获取家庭列表失败") from exc
            self._remember_home_owners(homes)
            self._home_names = self._names_by_home_id(homes)
            matches = [key for key, name in self._home_names.items() if name == home_name]
            home_id = matches[0] if len(matches) == 1 else None
            if home_id is None:
                # 界面家庭名在映射里不存在（如「未知」），视为无场景
                return []
        try:
            scenes = self._api.get_scenes_list(home_id)
        except Exception as exc:
            raise _wrap_error(exc, "获取场景列表失败") from exc
        id_to_name = self._home_names_map()
        return [
            SceneInfo(
                scene_id=str(s.get("scene_id") or ""),
                name=str(s.get("name") or "未命名场景"),
                # 上游返回的 home_id 与请求一致，兜底用请求时的家庭 ID
                home_id=str(s.get("home_id") or home_id or ""),
                # 家庭显示名反查映射（「全部」路径下跨家庭场景各自归属）
                home_name=id_to_name.get(
                    str(s.get("home_id") or home_id or ""), ""),
            )
            for s in scenes
        ]

    @_serialized
    def run_scene(self, scene: SceneInfo) -> None:
        """执行手动场景；上游返回值为假视为失败。"""
        try:
            ok = self._api.run_scene(scene.scene_id, scene.home_id)
        except Exception as exc:
            raise _wrap_error(exc, f"执行场景「{scene.name}」失败") from exc
        if not ok:
            raise ServiceError(f"执行场景「{scene.name}」失败")

    # ---------- 设备图标 ----------

    @_serialized
    def icon_urls(self, models: list[str]) -> dict[str, str | None]:
        """model -> 图标 URL，增量拉取：只对缓存里没有的型号调接口。

        成功结果写入内存与磁盘缓存；失败仅记内存 None（本次会话不再
        重试，下次启动重新尝试），避免网络抖动时每轮刷新重复打接口。
        """
        if not models:
            return {}
        missing = [m for m in models if m not in self._icon_cache]
        if missing:
            for model in missing:
                self._icon_cache[model] = self._fetch_icon_url(model)
            icon_store.save_urls(
                {k: v for k, v in self._icon_cache.items() if v})
        return {m: self._icon_cache[m] for m in models if self._icon_cache.get(m)}

    def _fetch_icon_url(self, model: str) -> str | None:
        """调 productconfig/get_icon 取图标 CDN 地址（302 重定向的 Location）。

        与 _request 的差异：这个接口靠重定向返回图片地址而非 JSON 响应体，
        必须关闭自动跟随重定向自己读 Location；签名与刷新逻辑保持一致。
        """
        uri = "/v2/productconfig/get_icon"
        try:
            self._api._refresh_token()
            params = {"data": json.dumps(
                {"icon_name": "icon_real", "model": model},
                separators=(",", ":"))}
            nonce = gen_nonce()
            signed_nonce = get_signed_nonce(self._api.auth_data["ssecurity"], nonce)
            params = generate_enc_params(
                uri, "POST", signed_nonce, nonce, params,
                self._api.auth_data["ssecurity"])
            ret = self._api.session.post(
                self._api.api_base_url + uri, data=params,
                allow_redirects=False, timeout=30)
        except Exception as exc:
            logger.warning("获取设备图标失败 %s: %s", model, exc)
            return None
        if ret.status_code != 302:
            logger.info("获取设备图标未重定向 %s: HTTP %s", model, ret.status_code)
            return None
        return ret.headers.get("Location")

    def icon_file(self, model: str, url: str) -> Path | None:
        return self._resources.icon_file(model, url)

    def has_product_page_name(self, model: str) -> bool:
        """该型号的产品页中文名是否已解析过（含“确认无”的情况）。"""
        return self._resources.has_product_name(model)

    def cached_product_page_names(self, models: list[str]) -> dict[str, str]:
        """已解析且含中文的产品页名称（model -> name）。"""
        return self._resources.cached_product_names(models)

    def product_page_name(self, model: str) -> str | None:
        return self._resources.product_page_name(model)

    def spec_has_published_functions(self, spec_type: str) -> bool | None:
        """该规格是否发布过含属性的功能 spec。

        True=有属性；False=无公开规格（云端未下发 spec_type）或无属性
        （无可控制功能）；None=spec 尚未拉取（未知，调用方应视为有并
        等待轮询证实）。
        """
        if not spec_type:
            # 云端不下发 spec_type 即官方确认无公开规格，无需等待轮询
            return False
        if spec_type not in self._spec_cache:
            return None
        spec = self._spec_cache[spec_type]
        return bool(spec and spec.get("properties"))

    def localized_product_names(self, dids: list[str], names: dict[str, str]) -> dict[str, str]:
        """did -> 中文产品名，用于替换未改名的英文默认设备名。

        米家 APP 对未改名设备显示的是产品库本地化商品名，而第三方
        设备列表接口的 name 字段只有英文默认名（国际版产品尤甚）。
        spec 数据里带有中文产品名，本方法从**已缓存的 spec**（不发起
        网络请求）读取：仅当云端名为纯 ASCII（未改名）且 spec 产品名
        含中文时返回，否则该 did 不在结果中（保持云端原名）。
        """
        def has_cjk(s: str) -> bool:
            return any("\u4e00" <= ch <= "\u9fff" for ch in s)

        result: dict[str, str] = {}
        for did in dids:
            name = names.get(did, "")
            if not name or has_cjk(name):
                continue  # 已是中文（用户改名或国内默认名），不替换
            spec_type = self._device_index.get(did, ("", "", ""))[1]
            spec = self._spec_cache.get(spec_type) if spec_type else None
            if not spec:
                continue
            spec_name = str(spec.get("name") or "")
            if spec_name and has_cjk(spec_name) and spec_name != name:
                result[did] = spec_name
        return result


# 卡片副标题默认显示的两项；插座的功率这类需求由用户自选覆盖
_DEFAULT_METRICS = ("temperature", "relative-humidity")

# 属性名 -> 展示单位。规格里的 unit 字段大量为 null，不能依赖，
# 这里按 SI 标准属性名兜底；未收录的属性只显示数值不带单位
_UNIT_BY_PROP = {
    "temperature": "°C",
    "relative-humidity": "%",
    "humidity": "%",
    "battery-level": "%",
    "power": "W",
    "electric-power": "W",
    "voltage": "V",
    "electric-current": "A",
    "power-consumption": "kWh",
    "pm2.5-density": "μg/m³",
    "co2-density": "ppm",
    "illumination": "lx",
}


def format_metrics_text(values: dict[str, float]) -> str | None:
    """把若干属性读数拼成卡片副标题文案；全无效时返回 None。

    values 的键是属性名，插入顺序即展示顺序。卡片副标题与详情面板
    回读共用，避免量纲启发式两处漂移。
    """
    parts: list[str] = []
    for name, value in values.items():
        try:
            parts.append(format_metric(name, float(value)))
        except (TypeError, ValueError):
            continue
    return " ".join(parts) if parts else None


def format_metric(name: str, value: float) -> str:
    """按属性名决定量纲换算与小数位。

    SI 规范里温度、湿度常用 0.1 步进的整数存储（283 = 28.3°C、
    683 = 68.3%），超出合理范围时按十分之一还原；功率这类量级
    差异大的直接保留一位小数。
    """
    if name == "temperature":
        if abs(value) > 60:
            value /= 10
        return f"{value:.1f}°C"
    if name in ("relative-humidity", "humidity"):
        if value > 100:
            value /= 10
        return f"{value:.0f}%"
    if name == "battery-level":
        return f"{round(value)}%"
    if name in ("power", "electric-power"):
        return f"{value:.1f}W"
    if name == "power-consumption":
        return f"{value:.2f}kWh"
    unit = _UNIT_BY_PROP.get(name, "")
    if not unit:
        return f"{value:g}"
    # 带单位的整数量纲（电压、电流等）保留一位小数足够
    return f"{value:.1f}{unit}"
