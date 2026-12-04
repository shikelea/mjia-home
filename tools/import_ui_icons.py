"""Vendor the pinned Ant Design SVG paths used by QML (explicit maintenance tool)."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import requests

REVISION = "7f2516ac91226d2b41f93b35cb5197c8d94f7189"
BASE = f"https://raw.githubusercontent.com/ant-design/ant-design-icons/{REVISION}"
NAMES = (
    "setting lock unlock pushpin up down left right close poweroff home appstore "
    "user menu search edit plus minus delete export rollback reload redo undo bulb "
    "clock-circle play-circle pause-circle drag check skin sound muted sun moon "
    "wifi disconnect database expand compress border-outer build control"
).split()
DESTINATION = Path(__file__).resolve().parents[1] / "app/qml/icons"


def fetch(path: str) -> str:
    response = requests.get(f"{BASE}/{path}", timeout=30)
    response.raise_for_status()
    return response.text


def fetch_icon(name: str) -> tuple[str, str]:
    root = ET.fromstring(fetch(f"packages/icons-svg/svg/outlined/{name}.svg"))
    if root.get("viewBox") != "0 0 1024 1024":
        raise ValueError(f"Unsupported icon viewBox: {name}")
    paths = [element.attrib["d"] for element in root.iter()
             if element.tag.rsplit("}", 1)[-1] == "path"]
    if not paths:
        raise ValueError(f"No vector paths: {name}")
    return name, " ".join(paths)


def main() -> None:
    license_text = fetch("LICENSE")
    if "Permission is hereby granted, free of charge" not in license_text:
        raise ValueError("Unexpected upstream license")
    with ThreadPoolExecutor(max_workers=6) as pool:
        paths = dict(pool.map(fetch_icon, NAMES))
    DESTINATION.mkdir(parents=True, exist_ok=True)
    (DESTINATION / "AntDesignPaths.js").write_text(
        ".pragma library\n// Ant Design Icons, MIT. See LICENSE.txt and SOURCE.txt.\n"
        "var paths = " + json.dumps(paths, ensure_ascii=False, indent=2) + ";\n"
        "function path(name) { return paths[name] || \"\" }\n", encoding="utf-8")
    (DESTINATION / "LICENSE.txt").write_text(license_text, encoding="utf-8")
    (DESTINATION / "SOURCE.txt").write_text(
        "Ant Design Icons — outlined SVG paths\n"
        f"https://github.com/ant-design/ant-design-icons/tree/{REVISION}\n"
        "Original SVG viewBox: 0 0 1024 1024; paths are unmodified.\n"
        "Bundled offline; no icon service is contacted at runtime.\n"
        "Regenerate: python tools/import_ui_icons.py\n", encoding="utf-8")
    print(f"Vendored {len(paths)} Ant Design icons with MIT attribution.")


if __name__ == "__main__":
    main()
