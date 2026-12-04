"""Prepare a local CC0 furniture kit for the Quick 3D scene, without network access.

Run ``python -m tools.import_scene_assets --source <kit> --output <assets>``.
The source contains GLB files and LICENSE.txt; an existing manifest retains its
provenance and verifies the originals before regenerated metadata is written.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from app import resource_path
from app.scene_assets import ASSET_RELATIVE_ROOT, FURNITURE_ASSETS
from tools.scene_glb import read_glb, recolor_glb, scene_bounds


def _linear_rgb(color: str) -> list[float]:
    channels = [int(color[offset:offset + 2], 16) / 255 for offset in (1, 3, 5)]
    return [round(value / 12.92 if value <= 0.04045
                  else ((value + 0.055) / 1.055) ** 2.4, 8) for value in channels]


MATERIAL_COLORS = {
    name: _linear_rgb(color) for name, color in {
        "wood": "#a8adc1", "woodDark": "#8d98ae", "woodLight": "#b6bdcb",
        "carpet": "#9caac1", "carpetBlue": "#98aac7",
        "carpetWhite": "#c6cbd8", "carpetDark": "#8e9bb2",
        "metal": "#9daec3", "metalDark": "#727f98", "metalLight": "#b4c0d2",
        "metalMedium": "#8c99af", "_defaultMat": "#c6cbd8",
        "glass": "#a5b9d4", "stone": "#aab8cd", "plastic": "#b2bed1",
    }.items()
}


def validate_glb(data: bytes, name: str = "model") -> dict:
    """Validate static geometry and measure the complete default scene."""
    try:
        lower, upper = scene_bounds(*read_glb(data))
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise ValueError(f"{name}: {error}") from error
    if any(high - low <= 0.00001 for low, high in zip(lower, upper)):
        raise ValueError(f"{name}: model must have three nondegenerate dimensions")
    return {"min": lower, "max": upper}


def import_assets(source: Path | str, output: Path | str,
                  furniture_types: tuple[str, ...] | None = None) -> dict:
    """Keep source GLBs intact and generate bounds plus selected color variants."""
    source, output = Path(source).resolve(), Path(output).resolve()
    selected = tuple(FURNITURE_ASSETS) if furniture_types is None else furniture_types
    unknown = set(selected) - FURNITURE_ASSETS.keys()
    if unknown:
        raise ValueError(f"Unknown furniture types: {', '.join(sorted(unknown))}")
    license_path = next((path for path in source.iterdir()
                         if path.name.lower() == "license.txt"), None)
    if license_path is None:
        raise ValueError("Source kit must include LICENSE.txt")
    license_text = license_path.read_text(encoding="utf-8")
    if "cc0" not in license_text.lower():
        raise ValueError("Source license must explicitly identify CC0")
    source_manifest = source / "manifest.json"
    provenance = json.loads(source_manifest.read_text(encoding="utf-8")) \
        if source_manifest.is_file() else {}
    if provenance.get("license", "CC0-1.0") != "CC0-1.0":
        raise ValueError("Source manifest must declare CC0-1.0")
    recorded = {entry["file"]: entry for entry in provenance.get("models", [])}
    originals = {path.name: path.read_bytes() for path in sorted(source.glob("*.glb"))}
    required = {FURNITURE_ASSETS[kind].filename for kind in selected}
    if not originals or required - originals.keys():
        raise ValueError(f"Source kit is missing models: {sorted(required - originals.keys())}")

    models = []
    variants = {}
    for name, data in originals.items():
        checksum = hashlib.sha256(data).hexdigest()
        previous = recorded.get(name)
        if previous and (previous["sha256"] != checksum or previous["bytes"] != len(data)):
            raise ValueError(f"Source checksum mismatch: {name}")
        model = {"file": name, "bytes": len(data), "sha256": checksum,
                 "bounds": validate_glb(data, name)}
        if name in required:
            themed = recolor_glb(*read_glb(data), MATERIAL_COLORS)
            variant_file = f"themed/{name}"
            variants[variant_file] = themed
            model["variant"] = {"file": variant_file, "bytes": len(themed),
                                "sha256": hashlib.sha256(themed).hexdigest()}
        models.append(model)

    manifest = {key: value for key, value in provenance.items()
                if key not in {"models", "furniture_types", "asset_count", "palette"}}
    manifest.setdefault("package", "Local CC0 furniture kit")
    manifest["license"] = "CC0-1.0"
    manifest["asset_count"] = len(models)
    manifest["model_format"] = "GLB (glTF 2.0 binary)"
    manifest["bounds_space"] = "default-scene world coordinates, before Qt transforms"
    manifest["palette"] = {"name": "MiHome blue grey", "linear_rgb": MATERIAL_COLORS}
    manifest["models"] = models
    manifest["furniture_types"] = {
        kind: {"file": FURNITURE_ASSETS[kind].filename,
               "runtime_file": f"themed/{FURNITURE_ASSETS[kind].filename}",
               "yaw_offset": FURNITURE_ASSETS[kind].yaw_offset}
        for kind in selected
    }
    output.mkdir(parents=True, exist_ok=True)
    for name, data in originals.items():
        if output != source:
            (output / name).write_bytes(data)
    for name, data in variants.items():
        target = output / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    if output != source or license_path.name != "LICENSE.txt":
        (output / "LICENSE.txt").write_bytes(license_path.read_bytes())
    temporary_manifest = output / "manifest.json.tmp"
    temporary_manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                  encoding="utf-8")
    temporary_manifest.replace(output / "manifest.json")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=resource_path(str(ASSET_RELATIVE_ROOT)))
    args = parser.parse_args()
    manifest = import_assets(args.source, args.output)
    print(f"Prepared {manifest['asset_count']} originals, "
          f"{len(manifest['furniture_types'])} furniture types: {args.output.resolve()}")


if __name__ == "__main__":
    main()
