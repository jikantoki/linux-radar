"""インポート・エクスポートの確認:  python3 tests/test_transfer.py"""
import json
import os
import sys
import tempfile
from pathlib import Path

tmp = Path(tempfile.mkdtemp())
os.environ["XDG_DATA_HOME"] = str(tmp)
os.environ["XDG_CONFIG_HOME"] = str(tmp)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from linux_radar import store, transfer  # noqa: E402

store.ASSET_DIR = Path(tempfile.mkdtemp())  # 同梱データの影響を受けないよう空のデータで
s = store.CameraStore()
s.merge_osm({"osm_timestamp": "2026-12-04T00:00:00Z", "cameras": [
    {"osm_id": 11, "name": "OSM 1", "lat": 35.0, "lon": 139.0, "direction": 90.0},
    {"osm_id": 12, "name": "OSM 2", "lat": 35.1, "lon": 139.1}]})
s.add(store.new_camera(name="自分の, \"引用\" 付き", lat=35.5, lon=139.5, kind="spot", limit=40, memo="朝だけ"))
s.update("osm-12", name="OSM 2 編集")

# JSON 往復
s.import_cameras([], False)
transfer.export(tmp / "all.json", s.cameras, s.meta.get("osm_timestamp"))
back = transfer.read(tmp / "all.json")
assert [c["name"] for c in back] == [c["name"] for c in s.cameras], back
assert back[0]["source"] == "osm" and back[0]["osm_id"] in (11, 12)
print("JSON 往復 OK", [c["name"] for c in back])

# CSV 往復（自分の分だけ）
own = s.own_cameras()
assert {c["name"] for c in own} == {"自分の, \"引用\" 付き", "OSM 2 編集"}
transfer.export(tmp / "own.csv", own)
back = transfer.read(tmp / "own.csv")
spot = next(c for c in back if c["kind"] == "spot")
assert spot["name"] == "自分の, \"引用\" 付き" and spot["limit"] == 40 and spot["memo"] == "朝だけ", spot
assert next(c for c in back if c["source"] == "osm")["edited"] is True
print("CSV 往復 OK", (tmp / "own.csv").read_text(encoding="utf-8-sig").splitlines()[:2])

# 日本語見出し・Shift_JIS の CSV
(tmp / "sjis.csv").write_bytes("名前,緯度,経度,種類,向き,制限速度\n葛西の取締り,35.66,139.87,取締りスポット,270,50\n"
                               "壊れた行,,,\n".encode("cp932"))
c = transfer.read(tmp / "sjis.csv")
assert len(c) == 1 and c[0]["kind"] == "spot" and c[0]["direction"] == 270.0 and c[0]["limit"] == 50, c
print("Shift_JIS・日本語見出し OK", c[0]["name"])

# GeoJSON
(tmp / "x.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [
    {"type": "Feature", "geometry": {"type": "Point", "coordinates": [139.2, 35.2]}, "properties": {"name": "GJ"}}]}))
c = transfer.read(tmp / "x.geojson")
assert c[0]["lat"] == 35.2 and c[0]["lon"] == 139.2
print("GeoJSON OK")

# 取り込み：重複は飛ばす
n0 = len(s.cameras)
added, skipped = s.import_cameras(transfer.read(tmp / "all.json"))
assert added == 0 and skipped == n0, (added, skipped)
added, skipped = s.import_cameras(transfer.read(tmp / "sjis.csv") + transfer.read(tmp / "x.geojson"))
assert added == 2 and len(s.cameras) == n0 + 2
# 置き換え
added, _ = s.import_cameras(transfer.read(tmp / "own.csv"), replace=True)
assert len(s.cameras) == 2 and added == 2
s2 = store.CameraStore()
assert len(s2.cameras) == 2
print("取り込み（追加・重複スキップ・置き換え・保存）OK")
