"""Repeatable CPU-only geometry validation benchmark; no devices/files modified."""

import json
import statistics
import time

from app.core.floor_plan_store import validate_plan


def plan_of_size(count):
    return {
        "wallHeight": 2.5, "wallThickness": 0.02,
        "floor": {"w": 30, "d": 30, "color": "#ffffff", "regions": [],
                  "outline": [{"x": 0, "z": 0}, {"x": 30, "z": 0},
                              {"x": 30, "z": 30}, {"x": 0, "z": 30}]},
        "walls": [{"x1": 1, "z1": 1 + i * .05, "x2": 12, "z2": 1 + i * .05,
                   "kind": "interior", "openings": []} for i in range(count)],
        "furniture": [{"type": "sofa", "cx": 16 + (i % 16) * .75, "cz": 1 + (i // 16) * .8,
                       "w": .3, "d": .3, "h": .5, "rot": 0, "color": "#ffffff"}
                      for i in range(count)]}


def main():
    result = {}
    for count in (20, 100, 256, 512):
        plan = plan_of_size(count)
        validate_plan(plan)
        samples = []
        for _ in range(7):
            start = time.perf_counter()
            validate_plan(plan)
            samples.append((time.perf_counter() - start) * 1000)
        result[count] = {"walls": count, "furniture": count,
                         "median_ms": round(statistics.median(samples), 2),
                         "max_ms": round(max(samples), 2)}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
