"""Build the bundled region index from the licensed City Geo source snapshot.

Usage: python -m tools.import_china_locations .tmp/china-location-source
Input data: https://github.com/88250/city-geo (MulanPSL-2.0).
No account, geolocation, API key or runtime network dependency is involved.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import sys

SOURCE_SHA256 = "b58b44590804554698eedcc3f0542c11b3fe8461b7aadd0e360a51be67004dcc"
LICENSE_SHA256 = "d7136cebc1c0c2a50e02013928fc283b8d69cb805a994e21e6a8cc3983f45131"


def wgs84(latitude: float, longitude: float) -> tuple[float, float]:
    """Approximate BD-09 -> GCJ-02 -> WGS-84 for regional weather centres."""
    x, y = longitude - 0.0065, latitude - 0.006
    radius = math.hypot(x, y) - 0.00002 * math.sin(y * math.pi * 3000 / 180)
    theta = math.atan2(y, x) - 0.000003 * math.cos(x * math.pi * 3000 / 180)
    lon, lat = radius * math.cos(theta), radius * math.sin(theta)
    if not (72.004 <= lon <= 137.8347 and 0.8293 <= lat <= 55.8271):
        return lat, lon
    x, y = lon - 105, lat - 35
    dlat = -100 + 2*x + 3*y + 0.2*y*y + 0.1*x*y + 0.2*math.sqrt(abs(x))
    dlon = 300 + x + 2*y + 0.1*x*x + 0.1*x*y + 0.1*math.sqrt(abs(x))
    wave = (20*math.sin(6*x*math.pi) + 20*math.sin(2*x*math.pi))*2/3
    dlat += wave + (20*math.sin(y*math.pi) + 40*math.sin(y/3*math.pi))*2/3
    dlat += (160*math.sin(y/12*math.pi) + 320*math.sin(y*math.pi/30))*2/3
    dlon += wave + (20*math.sin(x*math.pi) + 40*math.sin(x/3*math.pi))*2/3
    dlon += (150*math.sin(x/12*math.pi) + 300*math.sin(x/30*math.pi))*2/3
    rad = math.radians(lat)
    magic = 1 - 0.00669342162296594323 * math.sin(rad)**2
    dlat = dlat * 180 / ((6378245*(1-0.00669342162296594323))/(magic**1.5)*math.pi)
    dlon = dlon * 180 / (6378245/math.sqrt(magic)*math.cos(rad)*math.pi)
    return lat-dlat, lon-dlon


def main() -> None:
    folder = Path(sys.argv[1])
    data, license_text = (folder/"data.json").read_bytes(), (folder/"LICENSE").read_bytes()
    if (hashlib.sha256(data).hexdigest() != SOURCE_SHA256
            or hashlib.sha256(license_text).hexdigest() != LICENSE_SHA256):
        raise ValueError("Source snapshot changed; review data and license before updating the pinned checksums")
    rows, seen = [], set()
    for item in json.loads(data):
        labels = list(dict.fromkeys(str(item[k]) for k in ("province", "city", "area")
            if item.get(k) and item[k] not in ("市辖区", "县", "省直辖县级行政区划", "自治区直辖县级行政区划")))
        try:
            latitude, longitude = wgs84(float(item["lat"]), float(item["lng"]))
        except (TypeError, ValueError):
            continue
        label = " · ".join(labels)
        if label in seen or not (0 < latitude < 60 and 70 < longitude < 140):
            continue
        seen.add(label)
        rows.append([label, round(latitude, 4), round(longitude, 4)])
    target = Path(__file__).resolve().parents[1]/"app/data"
    target.mkdir(exist_ok=True)
    value = {"version": 1, "source": "https://github.com/88250/city-geo",
        "license": "MulanPSL-2.0", "sourceSha256": SOURCE_SHA256,
        "notice": "City Geo / B3log contributors; regional centres, approximate WGS-84; bundled snapshot, not a live administrative registry.",
        "locations": rows}
    (target/"china_locations.json").write_text(json.dumps(value,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")
    (target/"city-geo-LICENSE.txt").write_bytes(license_text)
    print(f"Built {len(rows)} Chinese city/county locations")


if __name__ == "__main__":
    main()
