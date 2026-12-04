"""Isolated CPU/disk named-view benchmark; no accounts or user files used."""

from __future__ import annotations

import json
import statistics
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from app.core import floor_plan_store
from app.core.floor_plan_store import FloorPlanStore, validate_plan
from tools.benchmark_plan import plan_of_size


def main():
    results = []
    with tempfile.TemporaryDirectory(prefix="mihome-view-benchmark-") as temporary:
        for count, objects in ((2, 20), (16, 100), (16, 512)):
            path = Path(temporary) / f"views-{count}-{objects}.json"
            store = FloorPlanStore(path)
            views = []
            for index in range(count):
                plan = plan_of_size(objects)
                plan["floor"]["color"] = f"#{index:06x}"
                views.append({"id": str(index), "name": f"View {index}", "plan": plan})
            library = store.save_library({"activeViewId": "0", "views": views})
            store.load_library()  # Warm normalized geometry.
            samples = []
            with patch.object(floor_plan_store, "validate_plan", wraps=validate_plan) as checks:
                for index in range(7):
                    metadata = {"activeViewId": str((index + 1) % count), "views": [
                        {"id": view["id"], "name": view["name"]} for view in library["views"]]}
                    start = time.perf_counter()
                    checked = store.save_view_metadata(metadata, expected_library=library)
                    samples.append((time.perf_counter() - start) * 1000)
                    library = {**library, "activeViewId": checked["activeViewId"]}
                assert checks.call_count == 0, "Metadata revalidated unchanged geometry"
            results.append({"views": count, "walls_and_furniture_per_view": objects,
                            "file_bytes": path.stat().st_size,
                            "median_ms": round(statistics.median(samples), 2),
                            "max_ms": round(max(samples), 2), "exact_geometry_checks": 0})
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
