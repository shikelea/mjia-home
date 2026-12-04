# SPDX-License-Identifier: GPL-3.0-or-later
# MiHome-Windows: 米家设备的 Windows 桌面控制端
# Copyright (C) 2026 MiHome-Windows contributors
"""Expose the editable floor plan to QML without coupling it to a service."""

from __future__ import annotations

import copy
import logging
import uuid

from PySide6.QtCore import QObject, Property, Signal, Slot

from app.core.floor_plan_store import MAX_FLOORS, MAX_VIEWS, FloorPlanError, FloorPlanStore, validate_plan

logger = logging.getLogger(__name__)
_LAST_LOADED = object()


class FloorPlanController(QObject):
    """Present named local views, independent of accounts and scene rendering."""

    planChanged = Signal()
    statusChanged = Signal()
    hasSavedPlanChanged = Signal()
    viewsChanged = Signal()
    currentViewChanged = Signal()

    def __init__(self, default_plan: dict | None = None,
                 parent: QObject | None = None, *,
                 store: FloorPlanStore | None = None) -> None:
        super().__init__(parent)
        self._store = store or FloorPlanStore()
        self._default_plan: dict | None = None
        self._library: dict = {"activeViewId": "", "views": []}
        self._persisted: dict | None = None
        self._status = "等待载入户型"
        self._has_saved_plan = False
        self._initialized = False
        if default_plan is not None:
            self.initialize(default_plan)

    plan = Property("QVariantMap", lambda self: copy.deepcopy(self._active_view().get("plan", {})),
                    notify=planChanged)
    views = Property("QVariantList", lambda self: [
        {"id": view["id"], "name": view["name"]} for view in self._library["views"]],
        notify=viewsChanged)
    currentViewId = Property(str, lambda self: self._library["activeViewId"],
                             notify=currentViewChanged)
    currentViewName = Property(str, lambda self: self._active_view().get("name", ""),
                               notify=currentViewChanged)
    maximumViews = Property(int, lambda self: MAX_VIEWS, constant=True)
    maximumFloors = Property(int, lambda self: MAX_FLOORS, constant=True)
    status = Property(str, lambda self: self._status, notify=statusChanged)
    hasSavedPlan = Property(bool, lambda self: self._has_saved_plan,
                            notify=hasSavedPlanChanged)

    @Slot("QVariantMap")
    def initialize(self, default_plan: dict) -> None:
        """Load named views or use QML's sample on first application startup."""
        if self._initialized:
            return
        self._initialized = True
        try:
            self._default_plan = validate_plan(default_plan)
        except (FloorPlanError, TypeError) as error:
            self._set_status(f"默认户型无效：{error}")
            return
        self.reload()

    @Slot("QVariantMap", result=bool)
    def save(self, plan: dict) -> bool:
        """Validate a full editor snapshot and atomically persist it."""
        try:
            saved = self._store.save(plan, expected_library=self._persisted)
        except (FloorPlanError, OSError, TypeError, ValueError) as error:
            logger.warning("户型保存失败：%s", error)
            self._set_status(f"保存失败：{error}")
            return False
        except Exception:
            logger.exception("保存户型时发生异常")
            self._set_status("保存失败，请查看日志")
            return False
        library = self._copy_library()
        if not library["views"]:
            library = self._default_library(saved)
        else:
            next(view for view in library["views"]
                 if view["id"] == library["activeViewId"])["plan"] = saved
        self._apply_library(library)
        self._set_status("户型已保存")
        return True

    @Slot(str, result=bool)
    def selectView(self, view_id: str) -> bool:
        if not any(view["id"] == view_id for view in self._library["views"]):
            self._set_status("切换失败：视图不存在")
            return False
        if view_id == self.currentViewId:
            return True
        library = self._copy_library()
        library["activeViewId"] = view_id
        return self._commit(library, "已切换视图", metadata_only=True)

    @Slot(str, result=bool)
    def createView(self, name: str) -> bool:
        """Explicit Save As: copy geometry/bindings without sharing mutable data."""
        if not self._library["views"]:
            self._set_status("创建失败：请先初始化默认户型")
            return False
        if len(self._library["views"]) >= MAX_VIEWS:
            self._set_status(f"创建失败：最多保存 {MAX_VIEWS} 个视图")
            return False
        library = self._copy_library()
        identifier = uuid.uuid4().hex
        library["views"].append({"id": identifier, "name": name, "plan": self.plan})
        library["activeViewId"] = identifier
        return self._commit(library, "已另存为新视图")

    @Slot(str, "QVariantMap", result=bool)
    def createViewFromPlan(self, name: str, plan: dict) -> bool:
        """Save As for an editor draft, which createView would replace with the saved plan.

        It only appends a view, so it compares against the file as it is now:
        after another window changed it (when Save is rejected as stale), the
        draft can still be kept without overwriting that window's views.
        """
        try:
            latest = self._store.load_library()
        except (FloorPlanError, OSError) as error:
            logger.warning("另存视图前读取户型失败：%s", error)
            self._set_status(f"创建失败：{error}")
            return False
        if latest and latest["views"]:
            base = latest
        elif self._default_plan is not None:
            base = self._default_library(self._default_plan)
        else:
            self._set_status("创建失败：请先初始化默认户型")
            return False
        if len(base["views"]) >= MAX_VIEWS:
            self._set_status(f"创建失败：最多保存 {MAX_VIEWS} 个视图")
            return False
        identifier = uuid.uuid4().hex
        library = {"activeViewId": identifier,
                   "views": [dict(view) for view in base["views"]]
                   + [{"id": identifier, "name": name, "plan": copy.deepcopy(plan)}]}
        return self._commit(library, "已将草稿另存为新视图", expected=latest)

    @Slot(str, str, result=bool)
    def renameView(self, view_id: str, name: str) -> bool:
        library = self._copy_library()
        view = next((entry for entry in library["views"] if entry["id"] == view_id), None)
        if view is None:
            self._set_status("改名失败：视图不存在")
            return False
        view["name"] = name
        return self._commit(library, "视图已改名", metadata_only=True)

    @Slot(str, result=bool)
    def deleteView(self, view_id: str) -> bool:
        library = self._copy_library()
        index = next((i for i, view in enumerate(library["views"])
                      if view["id"] == view_id), None)
        if index is None or not self._has_saved_plan:
            self._set_status("删除失败：视图不存在或尚未保存")
            return False
        del library["views"][index]
        if library["activeViewId"] == view_id:
            library["activeViewId"] = (library["views"][min(index, len(library["views"]) - 1)]["id"]
                                       if library["views"] else "")
        message = "视图已删除" if library["views"] else "视图已删除，已返回未保存的示例户型"
        return self._commit(library, message, metadata_only=True)

    def _commit(self, library: dict, message: str, *, metadata_only: bool = False,
                expected: object = _LAST_LOADED) -> bool:
        expected_library = self._persisted if expected is _LAST_LOADED else expected
        try:
            if metadata_only and self._has_saved_plan:
                metadata = {"activeViewId": library["activeViewId"], "views": [
                    {"id": view["id"], "name": view["name"]} for view in library["views"]]}
                checked = self._store.save_view_metadata(metadata, expected_library=expected_library)
                plans = {view["id"]: view["plan"] for view in self._library["views"]}
                saved = {"activeViewId": checked["activeViewId"], "views": [
                    {**view, "plan": plans[view["id"]]} for view in checked["views"]]}
            else:
                saved = self._store.save_library(library, expected_library=expected_library)
        except (FloorPlanError, OSError, TypeError, ValueError) as error:
            logger.warning("视图操作失败：%s", error)
            self._set_status(f"操作失败：{error}")
            return False
        except Exception:
            logger.exception("保存视图库时发生异常")
            self._set_status("操作失败，请查看日志")
            return False
        self._apply_library(saved)
        self._set_status(message)
        return True

    @Slot("QVariantMap", result=str)
    def validationError(self, plan: dict) -> str:
        """Return the storage-contract error without changing saved state."""
        try:
            validate_plan(plan)
        except (FloorPlanError, OverflowError, TypeError, ValueError) as error:
            return str(error)
        return ""

    @Slot(result=bool)
    def reload(self) -> bool:
        """Reload the valid disk snapshot, or restore the untouched default."""
        if not self._initialized:
            self._set_status("请先初始化默认户型")
            return False
        try:
            saved = self._store.load_library()
        except (FloorPlanError, OSError) as error:
            logger.warning("户型读取失败，保留原文件：%s", error)
            if not self._library["views"] and self._default_plan is not None:
                self._apply_library(None)
            self._set_saved(False)
            self._set_status(str(error))
            return False
        except Exception:
            logger.exception("读取户型时发生异常")
            if not self._library["views"] and self._default_plan is not None:
                self._apply_library(None)
            self._set_saved(False)
            self._set_status("户型读取失败，请查看日志")
            return False
        self._apply_library(saved)
        if saved is not None and saved["views"]:
            self._set_status("已载入本地户型")
            return True
        self._set_status("默认户型（尚未保存）")
        return False

    @staticmethod
    def _default_library(plan: dict) -> dict:
        return {"activeViewId": "default", "views": [
            {"id": "default", "name": "我的户型", "plan": copy.deepcopy(plan)}]}

    def _active_view(self) -> dict:
        return next((view for view in self._library["views"]
                     if view["id"] == self._library["activeViewId"]), {})

    def _copy_library(self) -> dict:
        # Private plan snapshots are immutable by ownership. Copy records for
        # metadata edits; replace a plan as a whole on Save. QML getters detach.
        return {"activeViewId": self._library["activeViewId"],
                "views": [dict(view) for view in self._library["views"]]}

    def _apply_library(self, saved: dict | None) -> None:
        previous_plan, previous_views = self._active_view().get("plan", {}), self.views
        previous_current = self.currentViewId, self.currentViewName
        previous_saved = self._has_saved_plan
        self._persisted = saved
        self._library = (saved if saved and saved["views"] else
                         self._default_library(self._default_plan) if self._default_plan else
                         {"activeViewId": "", "views": []})
        self._has_saved_plan = bool(saved and saved["views"])
        # Publish after the complete snapshot has changed, so each signal's
        # observers see consistent geometry, metadata and current selection.
        if previous_plan != self._active_view().get("plan", {}) or previous_current[0] != self.currentViewId:
            self.planChanged.emit()
        if previous_views != self.views:
            self.viewsChanged.emit()
        if previous_current != (self.currentViewId, self.currentViewName):
            self.currentViewChanged.emit()
        if previous_saved != self._has_saved_plan:
            self.hasSavedPlanChanged.emit()

    def _set_status(self, value: str) -> None:
        if self._status != value:
            self._status = value
            self.statusChanged.emit()

    def _set_saved(self, value: bool) -> None:
        if self._has_saved_plan != value:
            self._has_saved_plan = value
            self.hasSavedPlanChanged.emit()
