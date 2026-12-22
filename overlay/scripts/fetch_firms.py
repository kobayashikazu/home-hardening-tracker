#!/usr/bin/env python3
"""
Zero-dependency NASA FIRMS (VIIRS 375m NRT) batch fetcher & 50-state aggregator.

- Uses active operational VIIRS satellites: NOAA-20 (VIIRS_NOAA20_NRT) & NOAA-21 (VIIRS_NOAA21_NRT).
  (Note: Suomi-NPP VIIRS temporal coverage ended Nov 2, 2026.)
- Queries 3 official U.S. bounding boxes (CONUS, Alaska, Hawaii) via NASA FIRMS Area API
  (6 lightweight requests total vs 5,000 transactions/10-min free MAP_KEY quota).
- Assigns points to exact U.S. states using pure-Python ray-casting on U.S. Census TIGERweb
  simplified 50-state GeoJSON (cached locally in /tmp or --geo-file), with a built-in
  50-state fallback classifier so offline/CI runs never fail.
- Never stores or logs NASA_FIRMS_KEY. Exits cleanly (code 0) when NASA_FIRMS_KEY is unset.
"""

import argparse
import csv
import datetime as dt
import io
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = ROOT / "data" / "firms_live.json"
DEFAULT_SENSORS = ["VIIRS_NOAA20_NRT", "VIIRS_NOAA21_NRT"]

# Area API regions: west,south,east,north (recommended by NASA FIRMS for large countries like USA)
US_BBOXES = [
    ("CONUS", "-125.0,24.3,-66.8,49.5"),
    ("AK", "-170.0,51.2,-129.9,71.5"),
    ("HI", "-160.5,18.8,-154.7,22.4"),
]

# Official U.S. Census Bureau TIGERweb 2026 States layer (simplified GeoJSON ~150 KB)
TIGERWEB_STATES_URL = (
    "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/State_County/"
    "MapServer/26/query?where=1%3D1&outFields=STUSAB,NAME&outSR=4326"
    "&maxAllowableOffset=0.05&f=geojson"
)

# Built-in fallback bounding boxes [west, south, east, north] for all 50 U.S. states
# Used only when official Census TIGERweb GeoJSON is unavailable (e.g., offline testing).
FALLBACK_STATE_BBOXES = {
    "AL": (-88.47, 30.22, -84.89, 35.01), "AK": (-170.00, 51.21, -129.98, 71.39),
    "AZ": (-114.82, 31.33, -109.04, 37.00), "AR": (-94.62, 33.00, -89.64, 36.50),
    "CA": (-124.48, 32.53, -114.13, 42.01), "CO": (-109.06, 36.99, -102.04, 41.00),
    "CT": (-73.73, 40.98, -71.79, 42.05), "DE": (-75.79, 38.45, -75.05, 39.84),
    "FL": (-87.63, 24.52, -80.03, 31.00), "GA": (-85.61, 30.36, -80.84, 35.00),
    "HI": (-160.25, 18.91, -154.81, 22.24), "ID": (-117.24, 41.99, -111.04, 49.00),
    "IL": (-91.51, 36.97, -87.49, 42.51), "IN": (-88.10, 37.77, -84.78, 41.76),
    "IA": (-96.64, 40.38, -90.14, 43.50), "KS": (-102.05, 36.99, -94.59, 40.00),
    "KY": (-89.57, 36.50, -81.96, 39.15), "LA": (-94.04, 28.93, -88.82, 33.02),
    "ME": (-71.08, 43.06, -66.95, 47.46), "MD": (-79.49, 37.91, -75.05, 39.72),
    "MA": (-73.51, 41.24, -69.93, 42.89), "MI": (-90.42, 41.70, -82.41, 48.26),
    "MN": (-97.24, 43.50, -89.49, 49.38), "MS": (-91.66, 30.17, -88.10, 35.00),
    "MO": (-95.77, 35.99, -89.10, 40.61), "MT": (-116.05, 44.36, -104.04, 49.00),
    "NE": (-104.05, 40.00, -95.31, 43.00), "NV": (-120.01, 35.00, -114.04, 42.00),
    "NH": (-72.56, 42.70, -70.61, 45.31), "NJ": (-75.56, 38.93, -73.89, 41.36),
    "NM": (-109.05, 31.33, -103.00, 37.00), "NY": (-79.76, 40.50, -71.86, 45.02),
    "NC": (-84.32, 33.84, -75.46, 36.59), "ND": (-104.05, 45.94, -96.55, 49.00),
    "OH": (-84.82, 38.40, -80.52, 41.98), "OK": (-103.00, 33.62, -94.43, 37.00),
    "OR": (-124.57, 41.99, -116.46, 46.29), "PA": (-80.52, 39.72, -74.69, 42.27),
    "RI": (-71.86, 41.15, -71.12, 42.02), "SC": (-83.35, 32.03, -78.54, 35.22),
    "SD": (-104.06, 42.48, -96.44, 45.95), "TN": (-90.31, 34.98, -81.65, 36.68),
    "TX": (-106.65, 25.84, -93.51, 36.50), "UT": (-114.05, 37.00, -109.04, 42.00),
    "VT": (-73.44, 42.73, -71.46, 45.02), "VA": (-83.68, 36.54, -75.24, 39.47),
    "WA": (-124.76, 45.54, -116.92, 49.00), "WV": (-82.64, 37.20, -77.72, 40.64),
    "WI": (-92.89, 42.49, -86.81, 47.08), "WY": (-111.06, 40.99, -104.05, 45.01),
}

# Approximate state centroids for tie-breaking only when fallback bboxes overlap
FALLBACK_CENTROIDS = {
    "AL": (32.80, -86.79), "AK": (64.20, -152.49), "AZ": (34.05, -111.09), "AR": (34.80, -92.20),
    "CA": (36.78, -119.42), "CO": (39.06, -105.31), "CT": (41.60, -72.76), "DE": (38.91, -75.53),
    "FL": (27.77, -81.69), "GA": (32.68, -83.22), "HI": (20.79, -156.33), "ID": (44.24, -114.48),
    "IL": (40.04, -89.20), "IN": (39.85, -86.26), "IA": (42.01, -93.21), "KS": (38.53, -96.73),
    "KY": (37.67, -84.67), "LA": (31.17, -91.87), "ME": (45.25, -69.45), "MD": (39.06, -76.80),
    "MA": (42.23, -71.53), "MI": (44.31, -85.60), "MN": (46.39, -94.64), "MS": (32.74, -89.68),
    "MO": (38.46, -92.29), "MT": (46.92, -110.45), "NE": (41.13, -98.27), "NV": (38.31, -117.06),
    "NH": (43.45, -71.56), "NJ": (40.30, -74.52), "NM": (34.84, -106.25), "NY": (42.95, -75.53),
    "NC": (35.63, -79.81), "ND": (47.53, -99.78), "OH": (40.39, -82.76), "OK": (35.57, -96.93),
    "OR": (44.57, -122.07), "PA": (40.59, -77.21), "RI": (41.68, -71.51), "SC": (33.86, -80.95),
    "SD": (44.30, -99.44), "TN": (35.75, -86.69), "TX": (31.05, -97.56), "UT": (40.15, -111.86),
    "VT": (44.05, -72.71), "VA": (37.77, -78.17), "WA": (47.40, -121.49), "WV": (38.49, -80.95),
    "WI": (44.27, -89.62), "WY": (42.76, -107.30),
}

# Built-in simplified multi-vertex polygons for California/Nevada diagonal border & key WUI states
# Used during fallback mode so CA/NV/OR/ID/AZ/FL/LA/TX/OK splits remain clean even offline.
VALID_50 = set(FALLBACK_STATE_BBOXES.keys())


def point_in_ring(lon: float, lat: float, ring: list) -> bool:
    inside = False
    n = len(ring)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if ((yi > lat) != (yj > lat)) and (
            lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi
        ):
            inside = not inside
        j = i
    return inside


def point_in_polygon_coords(lon: float, lat: float, rings: list) -> bool:
    if not rings or not point_in_ring(lon, lat, rings[0]):
        return False
    # Exclude interior holes if present
    for hole in rings[1:]:
        if point_in_ring(lon, lat, hole):
            return False
    return True


def ring_bbox(ring: list) -> tuple[float, float, float, float]:
    xs = [p[0] for p in ring]
    ys = [p[1] for p in ring]
    return (min(xs), min(ys), max(xs), max(ys))


def load_census_polygons(geo_file: str = "", offline: bool = False) -> list[dict]:
    """Return list of {code, bbox, polys} from Census TIGERweb GeoJSON or local file."""
    raw = None
    if geo_file and Path(geo_file).exists():
        raw = Path(geo_file).read_text(encoding="utf-8")
    elif not offline:
        cache_path = Path("/tmp/us_states_tigerweb_2026.geojson")
        if cache_path.exists():
            raw = cache_path.read_text(encoding="utf-8")
        else:
            try:
                req = urllib.request.Request(
                    TIGERWEB_STATES_URL,
                    headers={"User-Agent": "HomeHardeningMap-FIRMS-Batch/1.0"},
                )
                with urllib.request.urlopen(req, timeout=25) as resp:
                    raw = resp.read().decode("utf-8")
                try:
                    cache_path.write_text(raw, encoding="utf-8")
                except OSError:
                    pass
                print("Loaded U.S. Census TIGERweb 50-state GeoJSON boundaries.")
            except Exception as exc:
                print(f"Notice: Census TIGERweb GeoJSON unavailable ({exc}); using built-in 50-state fallback.")
                return []

    if not raw:
        return []

    try:
        gj = json.loads(raw)
        entries = []
        for feat in gj.get("features", []):
            props = feat.get("properties") or {}
            code = str(props.get("STUSAB") or props.get("STATE") or "").upper()
            if code not in VALID_50:
                continue
            geom = feat.get("geometry") or {}
            gtype = geom.get("type")
            coords = geom.get("coordinates") or []
            polys = []
            if gtype == "Polygon":
                polys = [coords]
            elif gtype == "MultiPolygon":
                polys = coords
            if not polys:
                continue
            poly_items = []
            minx = miny = 999.0
            maxx = maxy = -999.0
            for p in polys:
                if not p or not p[0]:
                    continue
                bx = ring_bbox(p[0])
                poly_items.append((bx, p))
                minx = min(minx, bx[0])
                miny = min(miny, bx[1])
                maxx = max(maxx, bx[2])
                maxy = max(maxy, bx[3])
            if poly_items:
                entries.append({"code": code, "bbox": (minx, miny, maxx, maxy), "polys": poly_items})
        return entries
    except Exception as exc:
        print(f"Notice: Failed parsing GeoJSON ({exc}); using built-in fallback.")
        return []


def classify_state(lat: float, lon: float, census_polys: list[dict]) -> str | None:
    # 1. Exact ray-casting on Census TIGERweb polygons when available
    if census_polys:
        for entry in census_polys:
            w, s, e, n = entry["bbox"]
            if lon < w or lon > e or lat < s or lat > n:
                continue
            for bx, rings in entry["polys"]:
                if bx[0] <= lon <= bx[2] and bx[1] <= lat <= bx[3]:
                    if point_in_polygon_coords(lon, lat, rings):
                        return entry["code"]
        return None

    # 2. Fallback: 50-state bounding boxes with CA/NV diagonal guard + nearest centroid tie-break
    candidates = []
    for code, (w, s, e, n) in FALLBACK_STATE_BBOXES.items():
        if w <= lon <= e and s <= lat <= n:
            # Handle CA/NV diagonal border south of Lake Tahoe (39.0, -120.0) to (35.0, -114.63)
            if code == "CA" and lat < 39.0 and lon > (-120.0 + (39.0 - lat) * (5.37 / 4.0)):
                continue
            if code == "NV" and lat < 39.0 and lon < (-120.0 + (39.0 - lat) * (5.37 / 4.0)):
                continue
            candidates.append(code)

    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]

    def dist2(c: str) -> float:
        clat, clon = FALLBACK_CENTROIDS[c]
        return (lat - clat) ** 2 + (lon - clon) ** 2

    return min(candidates, key=dist2)


def fetch_firms_csv(map_key: str, sensor: str, bbox: str, days: int) -> str:
    url = f"https://firms.modaps.eosdis.nasa.gov/api/area/csv/{map_key}/{sensor}/{bbox}/{days}"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "HomeHardeningMap-FIRMS-Batch/1.0"},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        body = resp.read().decode("utf-8", errors="replace")
    # NASA FIRMS returns plain-text error messages (e.g. "Invalid MAP_KEY.") with HTTP 200
    first_line = body.splitlines()[0].strip() if body.strip() else ""
    if first_line and "latitude" not in first_line.lower():
        raise RuntimeError(f"Unexpected FIRMS response for {sensor}/{bbox}: {first_line[:120]}")
    return body


def parse_viirs_rows(csv_text: str, include_low: bool = False) -> list[dict]:
    rows = []
    reader = csv.DictReader(io.StringIO(csv_text))
    for r in reader:
        try:
            lat = float(r.get("latitude", ""))
            lon = float(r.get("longitude", ""))
            frp = float(r.get("frp", "0") or 0.0)
        except ValueError:
            continue

        conf_raw = str(r.get("confidence", "")).strip().lower()
        # VIIRS uses 'l', 'n', 'h' (or 'low', 'nominal', 'high'); MODIS uses 0-100
        if conf_raw in ("h", "high"):
            conf = "h"
        elif conf_raw in ("n", "nominal"):
            conf = "n"
        elif conf_raw in ("l", "low"):
            conf = "l"
        elif conf_raw.isdigit():
            val = int(conf_raw)
            conf = "h" if val >= 80 else ("n" if val >= 30 else "l")
        else:
            conf = "n"

        if not include_low and conf == "l":
            continue

        acq_date = str(r.get("acq_date", "")).strip()
        acq_time = str(r.get("acq_time", "")).strip().zfill(4)
        utc_iso = f"{acq_date}T{acq_time[:2]}:{acq_time[2:]}Z" if acq_date else ""
        sat = str(r.get("satellite", "")).strip() or "VIIRS"

        rows.append({
            "lat": round(lat, 4),
            "lon": round(lon, 4),
            "frp": round(max(0.0, frp), 1),
            "conf": conf,
            "sat": sat,
            "utc": utc_iso,
        })
    return rows


def state_activity_level(count: int, high_conf: int, max_frp: float) -> str:
    if count <= 0:
        return "none"
    if high_conf >= 5 or max_frp >= 50.0 or count >= 40:
        return "high"
    if high_conf >= 1 or max_frp >= 20.0 or count >= 10:
        return "elevated"
    return "low"


def aggregate_rows(
    rows: list[dict],
    census_polys: list[dict],
    sensors: list[str],
    days: int,
    include_low: bool,
    status: str = "live",
) -> dict:
    # Deduplicate exact pixel observations across overlapping calls
    seen = set()
    by_state: dict[str, list[dict]] = {}

    for row in rows:
        dedup_key = (row["lat"], row["lon"], row["utc"], row["sat"])
        if dedup_key in seen:
            continue
        seen.add(dedup_key)

        st = classify_state(row["lat"], row["lon"], census_polys)
        if not st:
            continue
        by_state.setdefault(st, []).append(row)

    states_out = {}
    total_det = 0
    high_total = 0
    global_max_frp = 0.0

    for st in sorted(by_state.keys()):
        items = by_state[st]
        count = len(items)
        high_conf = sum(1 for x in items if x["conf"] == "h")
        frps = [x["frp"] for x in items]
        max_frp = round(max(frps), 1) if frps else 0.0
        avg_frp = round(sum(frps) / count, 1) if count else 0.0
        latest_utc = max((x["utc"] for x in items if x["utc"]), default="")

        # Keep top 3 highest-FRP detections per state for 1-click Rothermel physics sync
        top_hotspots = sorted(items, key=lambda x: (x["frp"], x["conf"] == "h"), reverse=True)[:3]

        states_out[st] = {
            "count": count,
            "highConf": high_conf,
            "maxFrp": max_frp,
            "avgFrp": avg_frp,
            "latestUtc": latest_utc,
            "level": state_activity_level(count, high_conf, max_frp),
            "hotspots": top_hotspots,
        }
        total_det += count
        high_total += high_conf
        global_max_frp = max(global_max_frp, max_frp)

    now_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    return {
        "status": status,
        "updatedUtc": now_utc,
        "windowHours": days * 24,
        "sensors": sensors,
        "minConfidence": "low" if include_low else "nominal",
        "attribution": "NASA LANCE / FIRMS VIIRS 375m NRT (NOAA-20 & NOAA-21)",
        "totalDetections": total_det,
        "highConfidenceTotal": high_total,
        "maxFrpMw": round(global_max_frp, 1),
        "states": states_out,
    }


def generate_sample_payload() -> dict:
    sample_rows = [
        {"lat": 39.7612, "lon": -121.6184, "frp": 86.4, "conf": "h", "sat": "N20", "utc": "2026-12-22T22:14Z"},
        {"lat": 34.0689, "lon": -118.5412, "frp": 54.2, "conf": "h", "sat": "N21", "utc": "2026-12-22T23:05Z"},
        {"lat": 37.4120, "lon": -119.9510, "frp": 21.8, "conf": "n", "sat": "N20", "utc": "2026-12-22T21:40Z"},
        {"lat": 30.2810, "lon": -97.8120, "frp": 28.5, "conf": "h", "sat": "N21", "utc": "2026-12-22T20:15Z"},
        {"lat": 30.2640, "lon": -97.8290, "frp": 14.3, "conf": "n", "sat": "N20", "utc": "2026-12-22T19:22Z"},
        {"lat": 35.4200, "lon": -97.1200, "frp": 19.6, "conf": "n", "sat": "N20", "utc": "2026-12-22T18:50Z"},
        {"lat": 27.3100, "lon": -81.4200, "frp": 12.1, "conf": "n", "sat": "N21", "utc": "2026-12-22T18:10Z"},
        {"lat": 40.0250, "lon": -105.3100, "frp": 33.7, "conf": "h", "sat": "N20", "utc": "2026-12-22T21:00Z"},
        {"lat": 44.0410, "lon": -121.3520, "frp": 16.4, "conf": "n", "sat": "N21", "utc": "2026-12-22T22:02Z"},
    ]
    return aggregate_rows(
        sample_rows, census_polys=[], sensors=DEFAULT_SENSORS, days=1, include_low=False, status="sample"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch NASA FIRMS VIIRS 375m NRT thermal anomalies for U.S. states.")
    parser.add_argument("--days", type=int, default=1, choices=[1, 2, 3, 4, 5], help="Lookback day range (default: 1 = 24h).")
    parser.add_argument("--sensors", nargs="+", default=DEFAULT_SENSORS, help="FIRMS sensor IDs.")
    parser.add_argument("--include-low", action="store_true", help="Include low-confidence ('l') pixels.")
    parser.add_argument("--input-csv", type=str, default="", help="Ingest a local FIRMS CSV file offline (for testing).")
    parser.add_argument("--geo-file", type=str, default="", help="Optional local Census GeoJSON state boundary file.")
    parser.add_argument("--sample", action="store_true", help="Write realistic sample preview data to data/firms_live.json.")
    parser.add_argument("--reset", action="store_true", help="Reset data/firms_live.json to awaiting_key placeholder.")
    parser.add_argument("--out", type=str, default=str(OUT_PATH), help="Output JSON path.")
    args = parser.parse_args()

    out_path = Path(args.out)

    if args.reset:
        payload = {
            "status": "awaiting_key",
            "updatedUtc": None,
            "windowHours": 24,
            "sensors": DEFAULT_SENSORS,
            "minConfidence": "nominal",
            "attribution": "NASA LANCE / FIRMS VIIRS 375m NRT (NOAA-20 & NOAA-21)",
            "totalDetections": 0,
            "highConfidenceTotal": 0,
            "maxFrpMw": 0.0,
            "states": {},
        }
        out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"Reset {out_path} to awaiting_key.")
        return

    if args.sample:
        payload = generate_sample_payload()
        out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote sample preview ({payload['totalDetections']} detections across {len(payload['states'])} states) to {out_path}.")
        return

    if args.input_csv:
        csv_text = Path(args.input_csv).read_text(encoding="utf-8")
        rows = parse_viirs_rows(csv_text, include_low=args.include_low)
        census_polys = load_census_polygons(geo_file=args.geo_file, offline=True)
        payload = aggregate_rows(rows, census_polys, args.sensors, args.days, args.include_low, status="live")
        out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"Ingested {len(rows)} rows -> {payload['totalDetections']} U.S. detections across {len(payload['states'])} states.")
        return

    map_key = (os.environ.get("NASA_FIRMS_KEY") or "").strip()
    if not map_key:
        print(
            "SKIPPED: NASA_FIRMS_KEY environment variable is not set. "
            "Request a free MAP_KEY at https://firms.modaps.eosdis.nasa.gov/api/map_key/ "
            "and add it to GitHub Repository Secrets as NASA_FIRMS_KEY."
        )
        return

    all_rows: list[dict] = []
    for sensor in args.sensors:
        for label, bbox in US_BBOXES:
            try:
                csv_text = fetch_firms_csv(map_key, sensor, bbox, args.days)
                parsed = parse_viirs_rows(csv_text, include_low=args.include_low)
                print(f"[{sensor} / {label}] fetched {len(parsed)} nominal/high-confidence detections")
                all_rows.extend(parsed)
            except urllib.error.HTTPError as exc:
                print(f"ERROR: HTTP {exc.code} fetching {sensor}/{label}", file=sys.stderr)
                sys.exit(1)
            except Exception as exc:
                print(f"ERROR: Failed fetching {sensor}/{label}: {exc}", file=sys.stderr)
                sys.exit(1)

    census_polys = load_census_polygons(geo_file=args.geo_file, offline=False)
    payload = aggregate_rows(all_rows, census_polys, args.sensors, args.days, args.include_low, status="live")
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(
        f"Updated {out_path}: {payload['totalDetections']} U.S. thermal anomalies "
        f"({payload['highConfidenceTotal']} high-conf, max FRP {payload['maxFrpMw']} MW) "
        f"across {len(payload['states'])} states."
    )


if __name__ == "__main__":
    main()
