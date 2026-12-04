"""Unauthenticated HTTP resources, independent of the control session."""

import json
import logging
import re
import threading
import os
import tempfile
from pathlib import Path
from app.core import icon_store, name_store

logger = logging.getLogger(__name__)

class ExternalResourceClient:
    def __init__(self):
        self._product_page_names = dict(name_store.load())
        self._lock = threading.RLock()
        self._resource_locks = {}

    def _key_lock(self, key):
        with self._lock:
            return self._resource_locks.setdefault(key, threading.RLock())

    def has_product_name(self, model):
        with self._lock:
            return model in self._product_page_names

    def cached_product_names(self, models):
        with self._lock:
            return {model: self._product_page_names[model] for model in models
                    if self._product_page_names.get(model)
                    and any("\u4e00" <= ch <= "\u9fff" for ch in self._product_page_names[model])}

    def icon_file(self, model: str, url: str) -> Path | None:
        with self._key_lock(("icon", model)):
            return self._download_icon(model, url)

    def _download_icon(self, model: str, url: str) -> Path | None:
        """下载图标到本地缓存并返回文件路径；已存在直接返回，失败返回 None。"""
        path = icon_store.icon_path(model)
        if path.exists():
            return path
        import requests

        try:
            r = requests.get(url, timeout=15)
            if r.status_code != 200 or not r.content:
                logger.warning("下载设备图标失败 %s: HTTP %s", model, r.status_code)
                return None
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(r.content)
            try:
                os.replace(temporary, path)
            finally:
                temporary.unlink(missing_ok=True)
            return path
        except Exception as exc:
            logger.warning("下载设备图标失败 %s: %s", model, exc)
            return None

    def product_page_name(self, model: str) -> str | None:
        with self._key_lock(("name", model)):
            return self._fetch_product_name(model)

    def _fetch_product_name(self, model: str) -> str | None:
        """抓取 miot-spec 产品页（/p/<model>）的中文商品名。

        用于无公开 spec 的设备（如仅蓝牙类）：这类设备在 /spec/ 路径
        404、specSummary.available=False，没有 spec 产品名可读，只有
        产品页里有本地化商品名。任何失败都缓存 None（含网络超时）：
        该功能只是显示名锦上添花，而 jobs 是单线程串行队列，若失败不
        记忆，秒级的轮询会把超时请求反复排进队列，堵死后续设备控制。
        老站已基本不可用（响应超时或 404），失败记忆让每型号一个会
        话只踩一次坑。阻塞，须后台线程调用。
        """
        if model in self._product_page_names:
            return self._product_page_names[model]
        import requests

        def _fetch(path: str) -> str | None:
            """取某个详情页里的商品名，任何异常都当没有。"""
            try:
                resp = requests.get(
                    f"https://home.miot-spec.com/{path}/{model}", timeout=3,
                    headers={"User-Agent": "Mozilla/5.0"})
                if resp.status_code != 200:
                    return None
                matched = re.search(
                    r'<script data-page="app" type="application/json">(.*?)</script>',
                    resp.text, re.S)
                if not matched:
                    return None
                product = json.loads(matched.group(1)).get("props", {}).get("product", {})
                return product.get("name") or None
            except Exception as exc:
                logger.warning("产品页名称查询失败 %s/%s: %s", path, model, exc)
                return None

        name = None
        # 两个路径登记的信息并不一致：有的型号 /p/ 是 404 或超时，
        # 但 /spec/ 里有商品名，所以前一个拿不到时补查一次
        for path in ("p", "spec"):
            candidate = _fetch(path)
            if candidate and any("一" <= ch <= "鿿" for ch in candidate):
                name = candidate
                break
        with self._lock:
            self._product_page_names[model] = name
            if name:
                try:
                    name_store.save({m: n for m, n in self._product_page_names.items() if n})
                except OSError:
                    logger.warning("产品名称缓存保存失败", exc_info=True)
        return name
