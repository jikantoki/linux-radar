"""オービス情報のインポート・エクスポート

対応形式
・JSON … レー探の形式（cameras.json と同じ）。ほかのレー探と丸ごとやり取りするとき用
         読み込みは、オブジェクトの配列や GeoJSON（Point の FeatureCollection）も可
・CSV  … Excel などで編集するとき用（UTF-8 BOM 付きで書き出し。読み込みは UTF-8 / Shift_JIS）
"""
import csv
import io
import json
import time
import uuid
from pathlib import Path

from .geo import distance_m
from .store import KINDS, new_camera

CSV_FIELDS = ["name", "lat", "lon", "kind", "direction", "limit", "memo", "enabled", "source", "osm_id", "edited"]

# CSV の見出しの別名（日本語・よくある英語表記）
ALIASES = {
    "name": ["name", "名前", "名称", "title"],
    "lat": ["lat", "latitude", "緯度", "y"],
    "lon": ["lon", "lng", "long", "longitude", "経度", "x"],
    "kind": ["kind", "type", "種類", "種別"],
    "direction": ["direction", "heading", "bearing", "向き", "方向", "取り締まる向き"],
    "limit": ["limit", "maxspeed", "speed_limit", "制限速度", "制限"],
    "memo": ["memo", "note", "notes", "description", "メモ", "備考"],
    "enabled": ["enabled", "有効"],
    "source": ["source", "出典"],
    "osm_id": ["osm_id", "osmid"],
    "edited": ["edited", "編集済み"],
}
KIND_FROM_TEXT = {**{v: k for k, v in KINDS.items()}, **{k: k for k in KINDS},
                  "オービス": "fixed", "固定": "fixed", "取締り": "spot", "取締": "spot",
                  "ネズミ捕り": "spot"}

ATTRIBUTION = ("source が osm のデータは © OpenStreetMap contributors "
               "（ODbL 1.0, https://www.openstreetmap.org/copyright）")
DUP_DISTANCE = 30  # m。これより近く、向きも同じなら同じオービスとみなす


class ImportError_(Exception):
    pass


# ====================================================================== 書き出し
def export(path, cameras, osm_timestamp=None):
    path = Path(path)
    if path.suffix.lower() == ".csv":
        _export_csv(path, cameras)
    else:
        _export_json(path, cameras, osm_timestamp)
    return len(cameras)


def _export_json(path, cameras, osm_timestamp):
    data = {
        "format": "linux-radar-cameras",
        "version": 1,
        "exported_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "license_note": ATTRIBUTION,
        "osm_timestamp": osm_timestamp,
        "cameras": [{k: c.get(k) for k in ["id"] + CSV_FIELDS + ["axis"]} for c in cameras],
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write("\n")


def _export_csv(path, cameras):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(CSV_FIELDS)
        for c in cameras:
            row = []
            for k in CSV_FIELDS:
                v = c.get(k)
                if k == "kind":
                    v = KINDS.get(v, v)
                elif k == "enabled":
                    v = 1 if v is None or v else 0
                elif k == "edited":
                    v = 1 if v else ""
                row.append("" if v is None else v)
            w.writerow(row)
        if any(c.get("source") == "osm" for c in cameras):
            w.writerow([])
            w.writerow(["# " + ATTRIBUTION])


# ====================================================================== 読み込み
def read(path):
    """ファイルを読み、カメラの dict のリストを返す（まだ保存はしない）"""
    path = Path(path)
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp932"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ImportError_("文字コードを判別できませんでした（UTF-8 か Shift_JIS で保存してください）")
    if path.suffix.lower() in (".json", ".geojson") or text.lstrip().startswith(("{", "[")):
        items = _from_json(text)
    else:
        items = _from_csv(text)
    cams = [c for c in (_normalize(i) for i in items) if c]
    if not cams:
        raise ImportError_("読み込めるオービス情報がありませんでした（緯度・経度が必要です）")
    return cams


def _from_json(text):
    try:
        data = json.loads(text)
    except ValueError as e:
        raise ImportError_(f"JSON として読めませんでした：{e}")
    if isinstance(data, dict) and data.get("type") == "FeatureCollection":
        out = []
        for f in data.get("features") or []:
            g = (f or {}).get("geometry") or {}
            if g.get("type") == "Point" and len(g.get("coordinates") or []) >= 2:
                p = dict(f.get("properties") or {})
                p["lon"], p["lat"] = g["coordinates"][0], g["coordinates"][1]
                out.append(p)
        return out
    if isinstance(data, dict):
        data = data.get("cameras") or []
    if not isinstance(data, list):
        raise ImportError_("オービス情報の一覧が見つかりませんでした")
    return [d for d in data if isinstance(d, dict)]


def _from_csv(text):
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    if not lines:
        return []
    rows = list(csv.reader(io.StringIO("\n".join(lines))))
    head = [h.strip().lower() for h in rows[0]]
    col = {}
    for key, names in ALIASES.items():
        for i, h in enumerate(head):
            if h in [n.lower() for n in names]:
                col[key] = i
                break
    if "lat" not in col or "lon" not in col:
        raise ImportError_("CSV の1行目に lat（緯度）と lon（経度）の見出しが必要です")
    out = []
    for r in rows[1:]:
        out.append({k: (r[i].strip() if i < len(r) else "") for k, i in col.items()})
    return out


def _num(v):
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _flag(v, default):
    if v is None or v == "":
        return default
    if isinstance(v, str):
        return v.strip().lower() not in ("0", "false", "no", "off", "いいえ", "無効")
    return bool(v)


def _normalize(d):
    lat, lon = _num(d.get("lat")), _num(d.get("lon") if d.get("lon") is not None else d.get("lng"))
    if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    kind = KIND_FROM_TEXT.get(str(d.get("kind") or "").strip(), "fixed")
    direction = _num(d.get("direction"))
    limit = _num(d.get("limit"))
    en = _flag(d.get("enabled", True), True)
    osm_id = d.get("osm_id")
    try:
        osm_id = int(osm_id) if osm_id not in (None, "") else None
    except (TypeError, ValueError):
        osm_id = None
    source = "osm" if (d.get("source") == "osm" and osm_id) else "user"
    return new_camera(
        id=f"osm-{osm_id}" if source == "osm" else "user-" + uuid.uuid4().hex[:12],
        source=source, osm_id=osm_id if source == "osm" else None,
        edited=_flag(d.get("edited"), False) if source == "osm" else False,
        name=str(d.get("name") or "").strip(), lat=round(lat, 7), lon=round(lon, 7), kind=kind,
        direction=None if direction is None else direction % 360,
        axis=_num(d.get("axis")), limit=int(limit) if limit else None,
        memo=str(d.get("memo") or "").strip(), enabled=bool(en))


# ====================================================================== 取り込み
def is_duplicate(a, b):
    if a.get("osm_id") and a.get("osm_id") == b.get("osm_id"):
        return True
    if distance_m(a["lat"], a["lon"], b["lat"], b["lon"]) > DUP_DISTANCE:
        return False
    da, db = a.get("direction"), b.get("direction")
    if da is not None and db is not None:
        d = abs((da - db) % 360)
        return min(d, 360 - d) <= 45
    return True


def merge(existing, incoming, replace=False):
    """取り込んだ後のカメラ一覧と (追加数, 重複でスキップした数) を返す"""
    base = [] if replace else list(existing)
    added = skipped = 0
    for c in incoming:
        if any(is_duplicate(c, e) for e in base):
            skipped += 1
            continue
        base.append(c)
        added += 1
    return base, added, skipped
