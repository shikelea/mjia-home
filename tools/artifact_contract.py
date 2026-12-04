"""Shared source inputs and privacy rules for local distribution checks."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PERSONAL = frozenset({
    "auth.json", "devices_cache.json", "board.json", "schedules.json",
    "settings.json", "tray.json", "workbench.json", "device_icons.json",
    "device_names.json", "product_names.json", "floor_plan.json", "orchestrations.json",
})


def runtime_resources(source_root=ROOT):
    source_root = Path(source_root)
    resources = [p for p in (source_root / "app/qml").rglob("*")
                 if p.is_file() and p.suffix.lower() in {".qml", ".js", ".glb", ".json", ".txt"}]
    resources += list((source_root / "app/ui").glob("*.png"))
    resources += list((source_root / "app/ui").glob("*.ico"))
    resources += list((source_root / "app/data").glob("*.json"))
    resources += list((source_root / "app/data").glob("*.txt"))
    return sorted(resources)
