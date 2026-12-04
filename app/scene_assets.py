"""Shared, Qt-independent selections for offline import and runtime lookup."""

from dataclasses import dataclass
from pathlib import Path

ASSET_RELATIVE_ROOT = Path("app/qml/assets/kenney_furniture")


@dataclass(frozen=True)
class AssetSpec:
    """One source model and the yaw needed to make its front face +Z."""

    filename: str
    yaw_offset: float = 0.0


FURNITURE_ASSETS: dict[str, AssetSpec] = {
    "sofa": AssetSpec("loungeDesignSofa.glb"),
    "bed": AssetSpec("bedDouble.glb"),
    "nightstand": AssetSpec("sideTableDrawers.glb"),
    "wardrobe": AssetSpec("bookcaseClosedDoors.glb"),
    "cabinet": AssetSpec("kitchenCabinetDrawer.glb"),
    "desk": AssetSpec("desk.glb"),
    "dining_table": AssetSpec("table.glb"),
    "chair": AssetSpec("chairModernCushion.glb"),
    "office_chair": AssetSpec("chairDesk.glb"),
    "coffee_table": AssetSpec("tableCoffee.glb"),
    "tv_stand": AssetSpec("cabinetTelevisionDoors.glb"),
    "kitchen_counter": AssetSpec("kitchenCabinet.glb"),
    "stove": AssetSpec("kitchenStoveElectric.glb"),
    "fridge": AssetSpec("kitchenFridge.glb"),
    "washing_machine": AssetSpec("washer.glb"),
    "toilet": AssetSpec("toilet.glb"),
}
