"""NMEA・OSM 変換・JSON マージの確認:  python3 tests/test_parts.py"""
import os
import sys
import tempfile
from pathlib import Path

tmp = tempfile.mkdtemp()
os.environ["XDG_DATA_HOME"] = tmp
os.environ["XDG_CONFIG_HOME"] = tmp
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from linux_radar import osm, store  # noqa: E402
from linux_radar.gps import NmeaParser  # noqa: E402

# --- NMEA（Motivnavi Link が送る形式）
def nmea(body):
    cs = 0
    for ch in body:
        cs ^= ord(ch)
    return f"${body}*{cs:02X}"


p = NmeaParser()
p.feed(nmea("GPGGA,123519.00,3539.0000,N,13951.0000,E,1,10,0.9,10.0,M,0.0,M,,"))
fx = p.feed(nmea("GPRMC,123519.00,A,3539.0000,N,13951.0000,E,32.40,87.5,051226,,,A"))
assert fx and abs(fx.lat - 35.65) < 1e-9 and abs(fx.lon - 139.85) < 1e-9, fx
assert abs(fx.speed * 3.6 - 60.0) < 0.1 and fx.course == 87.5, fx
assert p.feed("$GPRMC,123519.00,A,3539.0000,N,13951.0000,E,32.40,87.5,051226,,,A*00") is None
print("NMEA OK:", fx)

# --- OSM 変換（一方通行の道の上 → 向き、対面通行 → 軸）
raw = {"osm3s": {"timestamp_osm_base": "2026-12-04T12:00:00Z"}, "elements": [
    {"type": "node", "id": 1, "lat": 35.0, "lon": 139.0, "tags": {"highway": "speed_camera"}},
    {"type": "node", "id": 2, "lat": 35.1, "lon": 139.1, "tags": {"highway": "speed_camera", "maxspeed": "60"}},
    {"type": "way", "id": 10, "tags": {"highway": "motorway", "ref": "E1", "name": "東名高速道路"},
     "geometry": [{"lat": 34.999, "lon": 139.0}, {"lat": 35.001, "lon": 139.0}]},
    {"type": "way", "id": 11, "tags": {"highway": "primary", "name": "国道1号"},
     "geometry": [{"lat": 35.1, "lon": 139.099}, {"lat": 35.1, "lon": 139.101}]},
]}
d = osm.convert(raw)
c1, c2 = d["cameras"]
assert c1["direction"] == 0.0 and c1["axis"] is None and "東名" in c1["name"], c1
assert c2["direction"] is None and abs(c2["axis"] - 90) < 1 and c2["limit"] == 60, c2
print("OSM 変換 OK:", c1["name"], c1["direction"], "/", c2["name"], c2["axis"])

# --- 同梱データ：初回は同梱のオービス情報から作る
bundled = store.bundled_cameras()
s = store.CameraStore()
assert len(bundled["cameras"]) > 0 and len(s.cameras) == len(bundled["cameras"]), len(s.cameras)
assert s.meta.get("osm_timestamp") == bundled["osm_timestamp"]
print("同梱データ OK:", len(s.cameras), "件", bundled["osm_timestamp"])

# 同梱データが新しくなったら、自分の追加・編集・削除を保ったまま取り込む
first = s.cameras[0]["id"]
s.add(store.new_camera(name="同梱テスト", lat=35.0, lon=139.0))
s.delete(first)
s.meta["osm_timestamp"] = "2000-01-01T00:00:00Z"  # 古い版のアプリで作ったデータのつもり
s.meta.pop("bundled_timestamp", None)
s.save()
s = store.CameraStore()
assert s.meta["osm_timestamp"] == bundled["osm_timestamp"]
assert s.get(first) is None and any(c["name"] == "同梱テスト" for c in s.cameras)
assert len(s.cameras) == len(bundled["cameras"]), len(s.cameras)
s.meta["osm_timestamp"] = "2000-01-01T00:00:00Z"  # 一度取り込んだ版は、二度は取り込まない
s.save()
n = len(s.cameras)
s.delete(s.cameras[0]["id"])
assert len(store.CameraStore().cameras) == n - 1
print("同梱データの更新 OK")

# --- JSON の保存とマージ（ここからは同梱データの影響を受けないよう空のデータで）
store.CAMERAS_FILE.unlink()
store.ASSET_DIR = Path(tempfile.mkdtemp())
s = store.CameraStore()
assert s.cameras == []
s.merge_osm(d)
assert len(s.cameras) == 2
s.add(store.new_camera(name="自分で追加", lat=35.5, lon=139.5))
s.update("osm-2", name="名前を変えた")
s.delete("osm-1")
d2 = osm.convert(raw)
d2["cameras"].append({**c2, "osm_id": 3, "name": "新しいもの"})
added, removed = s.merge_osm(d2)
names = sorted(c["name"] for c in s.cameras)
assert names == ["名前を変えた", "新しいもの", "自分で追加"], names
s2 = store.CameraStore()
assert len(s2.cameras) == 3 and 1 in s2.deleted_osm_ids
print("JSON マージ OK:", names, "保存先:", store.CAMERAS_FILE)

# --- 設定：音量は 0〜200%、旧版の既定（90%）は 200% にする
import json  # noqa: E402
store.SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
store.SETTINGS_FILE.write_text(json.dumps({"volume": 90, "welcome_done": True}))
assert store.Settings()["volume"] == 200
store.SETTINGS_FILE.write_text(json.dumps({"volume": 60}))
assert store.Settings()["volume"] == 60
store.SETTINGS_FILE.write_text(json.dumps({"volume": 90, "settings_version": 2}))
assert store.Settings()["volume"] == 90
store.SETTINGS_FILE.write_text(json.dumps({"volume": 999, "settings_version": 2}))
assert store.Settings()["volume"] == 200
store.SETTINGS_FILE.unlink()
assert store.Settings()["volume"] == 200
print("音量の設定 OK")
