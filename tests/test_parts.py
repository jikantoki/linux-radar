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

# --- 同梱データ：初回は同梱のオービス情報（OSM）と独自追加分から作る
bundled = store.bundled_cameras()
presets = store.bundled_presets()
osm_total, pre_total = len(bundled["cameras"]), len(presets)
s = store.CameraStore()
assert osm_total > 0 and pre_total > 0 and len(s.cameras) == osm_total + pre_total, len(s.cameras)
assert s.meta.get("osm_timestamp") == bundled["osm_timestamp"]
assert s.preset_count() == pre_total and s.counts() == (osm_total, 0) and s.own_cameras() == []
print("同梱データ OK:", osm_total, "件＋独自追加", pre_total, "件", bundled["osm_timestamp"])

# 同梱 OSM データが新しくなったら、自分の追加・編集・削除を保ったまま一度だけ取り込む
first = next(c["id"] for c in s.cameras if c["source"] == "osm")
s.add(store.new_camera(name="同梱テスト", lat=35.0, lon=139.0))
s.delete(first)
s.meta["osm_timestamp"] = "2000-01-01T00:00:00Z"  # 古い版のアプリで作ったデータのつもり
s.meta.pop("bundled_timestamp", None)
s.save()
s = store.CameraStore()
assert s.meta["osm_timestamp"] == bundled["osm_timestamp"]
assert s.get(first) is None and any(c["name"] == "同梱テスト" for c in s.cameras)
assert len(s.cameras) == osm_total - 1 + pre_total + 1, len(s.cameras)
s.meta["osm_timestamp"] = "2000-01-01T00:00:00Z"  # 一度取り込んだ版は、二度は取り込まない
s.save()
n = len(s.cameras)
s.delete(next(c["id"] for c in s.cameras if c["source"] == "osm"))
assert len(store.CameraStore().cameras) == n - 1
print("同梱データの更新 OK")

# 独自追加分：消したものは復活させず、編集したものは上書きしない。新しく同梱されたものだけ足す
s = store.CameraStore()
p1, p2, p3 = (c["id"] for c in presets[:3])
s.delete(p1)
s.update(p2, name="独自分を編集")
assert s.get(p2)["edited"] and s.get(p2) in s.own_cameras()
s = store.CameraStore()
assert s.get(p1) is None and s.get(p2)["name"] == "独自分を編集"
s.delete(p3)
s.meta["preset_ids"].remove(p3)  # p3 は「後の版で新しく同梱された」扱い
s.save()
s = store.CameraStore()
assert s.get(p3) is not None and s.get(p3)["source"] == "preset" and s.get(p1) is None
print("独自追加分 OK")

# 同梱の独自追加分を後の版で直したら、編集していない端末には反映、同梱から外したら消す
import json as _json  # noqa: E402
real_assets = store.ASSET_DIR
store.ASSET_DIR = Path(tempfile.mkdtemp())
store.CAMERAS_FILE.unlink()


def put_presets(*cams):
    (store.ASSET_DIR / "preset-cameras.json").write_text(
        _json.dumps({"cameras": list(cams)}, ensure_ascii=False), encoding="utf-8")


A = {"id": "preset-0001", "name": "A", "lat": 35.0, "lon": 139.0, "limit": 60}
B = {"id": "preset-0002", "name": "B", "lat": 35.1, "lon": 139.1}
C = {"id": "preset-0003", "name": "C", "lat": 35.2, "lon": 139.2}
put_presets(A, B, C)
s = store.CameraStore()
assert [c["name"] for c in s.cameras] == ["A", "B", "C"]
s.update("preset-0002", memo="自分で編集")
s.delete("preset-0003")
put_presets({**A, "direction": 90.0}, {**B, "name": "B2"}, {**C, "name": "C2"},
            {"id": "preset-0004", "name": "D", "lat": 35.3, "lon": 139.3})
s = store.CameraStore()
got = {c["id"]: c for c in s.cameras}
assert got["preset-0001"]["direction"] == 90.0          # 編集していないものは同梱の内容に合わせる
assert got["preset-0002"]["name"] == "B" and got["preset-0002"]["memo"] == "自分で編集"  # 自分の編集を保つ
assert "preset-0003" not in got                          # 自分で消したものは復活しない
assert got["preset-0004"]["name"] == "D"                 # 新しいものは足す
put_presets({**B, "name": "B2"})
s = store.CameraStore()
assert sorted(c["id"] for c in s.cameras) == ["preset-0002"]  # 同梱から外れた未編集のものは消える
print("独自追加分の更新 OK")
store.ASSET_DIR = real_assets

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

# --- 設定：音量は 0〜500%、旧版の既定（90%・200%）は 300% にする
import json  # noqa: E402
store.SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
store.SETTINGS_FILE.write_text(json.dumps({"volume": 90, "welcome_done": True}))
assert store.Settings()["volume"] == 300
store.SETTINGS_FILE.write_text(json.dumps({"volume": 60}))
assert store.Settings()["volume"] == 60
store.SETTINGS_FILE.write_text(json.dumps({"volume": 90, "settings_version": 2}))
assert store.Settings()["volume"] == 90
store.SETTINGS_FILE.write_text(json.dumps({"volume": 200, "settings_version": 2}))
assert store.Settings()["volume"] == 300
store.SETTINGS_FILE.write_text(json.dumps({"volume": 200, "settings_version": 3}))
assert store.Settings()["volume"] == 200
store.SETTINGS_FILE.write_text(json.dumps({"volume": 999, "settings_version": 3}))
assert store.Settings()["volume"] == 500
store.SETTINGS_FILE.unlink()
assert store.Settings()["volume"] == 300
print("音量の設定 OK")

# --- 読み上げ：速度の取締りは種類ごと、固定オービスと音声の無い種類は共通の音声
store.ASSET_DIR = real_assets
assert store.voice_file("500", "fixed").name == "500.mp3"
assert store.voice_file("500").name == "500.mp3"
for k in ("tracking", "photo", "spot", "other"):
    for key in ("1000", "500", "200", "pass"):
        assert store.voice_file(key, k).name == f"{k}-{key}.mp3", (k, key)
assert store.voice_file("500", "unknown").name == "500.mp3"
assert store.voice_file("rule-signal", "signal").name == "rule-signal.mp3"
store.USER_VOICE_DIR.mkdir(parents=True, exist_ok=True)
(store.USER_VOICE_DIR / "500.mp3").write_bytes(b"x")  # 自分で差し替えた共通の音声は、すべての種類で優先
assert store.voice_file("500", "tracking") == store.USER_VOICE_DIR / "500.mp3"
(store.USER_VOICE_DIR / "tracking-500.mp3").write_bytes(b"x")
assert store.voice_file("500", "tracking") == store.USER_VOICE_DIR / "tracking-500.mp3"
print("種類ごとの読み上げ OK")
