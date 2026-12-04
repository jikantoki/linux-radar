"""OpenStreetMap（Overpass API）から日本のオービス位置を取得する

highway=speed_camera の点に加えて、その近くの道路も取得し、
・一方通行の道の上にあれば「取り締まる進行方向」(direction)
・対面通行の道なら「道路の向き」(axis)
を推定してデータに付けます（誤報を減らすため）。

データは © OpenStreetMap contributors / ODbL 1.0
"""
import json
import math
import re
import urllib.parse
import urllib.request

from .geo import bearing_deg

ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

ROAD_RE = ("^(motorway|trunk|primary|secondary|tertiary|unclassified|residential|"
           "motorway_link|trunk_link|primary_link|secondary_link|tertiary_link)$")

QUERY = f"""[out:json][timeout:150];
area["ISO3166-1"="JP"][admin_level=2]->.jp;
node["highway"="speed_camera"](area.jp)->.c;
.c out body;
way(around.c:25)["highway"~"{ROAD_RE}"];
out geom;"""

USER_AGENT = "LinuxRadar/1.0 (+https://enoki.xyz)"


def fetch(log=print, timeout=180):
    """Overpass から取得して、アプリ用の dict を返す"""
    body = urllib.parse.urlencode({"data": QUERY}).encode()
    errors = []
    for url in ENDPOINTS:
        host = urllib.parse.urlparse(url).netloc
        log(f"{host} から取得しています…")
        try:
            req = urllib.request.Request(url, data=body, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as res:
                raw = json.load(res)
            if raw.get("remark") and re.search(r"runtime error|timed out", raw["remark"], re.I):
                raise RuntimeError("サーバー側でタイムアウトしました")
            return convert(raw)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{host}: {e}")
            log(f"{host} は失敗しました（{e}）")
    raise RuntimeError(" / ".join(errors))


def _seg_dist_m(lat, lon, a, b):
    """点と線分 a-b の距離 (m)（局所的な平面近似）"""
    k = math.cos(math.radians(lat))
    ax, ay = (a["lon"] - lon) * 111320 * k, (a["lat"] - lat) * 110540
    bx, by = (b["lon"] - lon) * 111320 * k, (b["lat"] - lat) * 110540
    dx, dy = bx - ax, by - ay
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / (dx * dx + dy * dy)))
    px, py = ax + t * dx, ay + t * dy
    return math.hypot(px, py)


def _oneway(tags):
    ow = tags.get("oneway", "")
    if ow in ("yes", "1", "true"):
        return 1
    if ow == "-1":
        return -1
    if ow == "no":
        return 0
    if tags.get("highway") == "motorway" or tags.get("junction") == "roundabout":
        return 1
    return 0


def _limit(tags):
    m = re.match(r"^\s*(\d+)", tags.get("maxspeed", ""))
    return int(m.group(1)) if m else None


def convert(raw):
    elements = raw.get("elements") or []
    nodes = [e for e in elements if e.get("type") == "node"]
    ways = [e for e in elements if e.get("type") == "way" and e.get("geometry")]
    cams = []
    for n in nodes:
        lat, lon, tags = n["lat"], n["lon"], n.get("tags") or {}
        best = None  # (距離, 区間の方位, 一方通行, way のタグ)
        for w in ways:
            g = w["geometry"]
            # だいたいの範囲外は飛ばす
            if not (min(p["lat"] for p in g) - 0.001 <= lat <= max(p["lat"] for p in g) + 0.001):
                continue
            for a, b in zip(g, g[1:]):
                d = _seg_dist_m(lat, lon, a, b)
                if best is None or d < best[0]:
                    best = (d, bearing_deg(a["lat"], a["lon"], b["lat"], b["lon"]),
                            _oneway(w.get("tags") or {}), w.get("tags") or {})
        direction = axis = None
        road = {}
        if best and best[0] <= 25:
            _, brg, ow, road = best
            if ow == 1:
                direction = round(brg, 1)
            elif ow == -1:
                direction = round((brg + 180) % 360, 1)
            else:
                axis = round(brg % 180, 1)
        name = tags.get("name") or road.get("name") or road.get("ref") or ""
        if road.get("ref") and road.get("name") and road["ref"] not in name:
            name = f"{name}（{road['ref']}）"
        cams.append({
            "osm_id": n["id"],
            "name": name,
            "lat": round(lat, 7),
            "lon": round(lon, 7),
            "kind": "fixed",
            "direction": direction,
            "axis": axis,
            "limit": _limit(tags) or _limit(road),
            "memo": "",
            "enabled": True,
        })
    return {
        "source": "OpenStreetMap (highway=speed_camera)",
        "license": "ODbL-1.0",
        "attribution": "© OpenStreetMap contributors",
        "osm_timestamp": (raw.get("osm3s") or {}).get("timestamp_osm_base"),
        "cameras": cams,
    }
