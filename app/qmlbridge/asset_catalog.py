# SPDX-License-Identifier: GPL-3.0-or-later
"""Curated, licensed 3D scene assets exposed to the QML renderer."""

from __future__ import annotations

import json
import math
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Slot
from PySide6.QtGui import QVector3D

from app import resource_path
from app.scene_assets import ASSET_RELATIVE_ROOT, FURNITURE_ASSETS

ASSET_ROOT = resource_path(str(ASSET_RELATIVE_ROOT))


class AssetCatalog(QObject):
    """Small context bridge; returns empty metadata for safe procedural fallback."""

    def __init__(self, parent: QObject | None = None, *,
                 asset_root: Path | str = ASSET_ROOT) -> None:
        super().__init__(parent)
        self._asset_root = Path(asset_root).resolve()
        self._assets = self._read_manifest()

    def _local_file(self, filename: str) -> Path | None:
        path = (self._asset_root / filename).resolve()
        if (path.is_relative_to(self._asset_root) and path.suffix == ".glb"
                and path.is_file()):
            return path
        return None

    def _read_manifest(self) -> dict:
        try:
            manifest = json.loads((self._asset_root / "manifest.json").read_text(encoding="utf-8"))
            if (not isinstance(manifest, dict) or manifest.get("license") != "CC0-1.0"
                    or not isinstance(manifest.get("models"), list)
                    or not isinstance(manifest.get("furniture_types"), dict)):
                return {}
            models = {entry["file"]: entry for entry in manifest["models"]}
            assets = {}
            for kind, selection in manifest["furniture_types"].items():
                if kind not in FURNITURE_ASSETS:
                    continue
                try:
                    model = models[selection["file"]]
                    lower, upper = model["bounds"]["min"], model["bounds"]["max"]
                    yaw = float(selection.get("yaw_offset", 0))
                    if (len(lower) != 3 or len(upper) != 3 or not math.isfinite(yaw)
                            or not all(math.isfinite(value) for value in lower + upper)
                            or any(high - low <= 0.00001 for low, high in zip(lower, upper))):
                        continue
                    filename = selection.get("runtime_file", selection["file"])
                    if filename != model["file"] and filename != model.get("variant", {}).get("file"):
                        continue
                    path = self._local_file(filename)
                    if path is not None:
                        assets[kind] = {
                            "source": QUrl.fromLocalFile(str(path)),
                            "minimum": QVector3D(*lower), "maximum": QVector3D(*upper),
                            "yawOffset": yaw, "license": "CC0-1.0",
                        }
                except (AttributeError, KeyError, TypeError, ValueError, OSError):
                    continue
            return assets
        except (KeyError, TypeError, ValueError, OSError):
            return {}

    @Slot(str, result="QVariantMap")
    def assetFor(self, asset_type: str) -> dict:
        return dict(self._assets.get(str(asset_type), {}))
