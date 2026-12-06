"""独自追加分の CSV → JSON 変換の確認:  python3 tests/test_presets.py"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = [sys.executable, str(ROOT / "tools" / "presets.py")]
tmp = Path(tempfile.mkdtemp())
csv_f, json_f = tmp / "p.csv", tmp / "p.json"


def run(*args):
    r = subprocess.run(TOOL + ["--csv", str(csv_f), "--json", str(json_f), *args],
                       capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def cams():
    return json.loads(json_f.read_text(encoding="utf-8"))["cameras"]


# 同梱の CSV がそのまま通ること
r = subprocess.run(TOOL + ["--check"], capture_output=True, text=True)
assert r.returncode == 0, r.stderr
print("同梱 CSV OK:", r.stdout.strip())

# Excel（Shift_JIS）で、Google マップの「緯度, 経度」をそのまま貼った CSV。ID は空欄
csv_f.write_bytes((
    'ID,名前,"緯度,経度",種類,向き,制限速度,メモ,有効\r\n'
    ',湾岸道路 下り,"35.66399637769746, 140.0206092426844",固定オービス,,60,,\r\n'
    ',逆に貼った,"140.0100639787024, 35.41201075466283",取締りスポット,南西,50km/h,朝,×\r\n'
    '\r\n').encode("cp932"))
code, out = run()
assert code == 0, out
c = cams()
assert [x["id"] for x in c] == ["preset-0001", "preset-0002"], c
assert c[0]["lat"] == 35.6639964 and c[0]["lon"] == 140.0206092 and c[0]["direction"] is None
assert c[1]["lat"] == 35.4120108 and c[1]["kind"] == "spot" and c[1]["direction"] == 225.0
assert c[1]["limit"] == 50 and c[1]["enabled"] is False and c[1]["memo"] == "朝"
back = csv_f.read_text(encoding="utf-8-sig")
assert back.startswith("ID,") and "preset-0001,湾岸道路 下り" in back, back
assert '"35.66399637769746, 140.0206092426844"' in back and ",南西,50km/h,朝,×" in back, back  # ID 以外は書いたまま
print("Shift_JIS・ID 付け・書き戻し OK")

# 1件消して1件足しても、消した ID は使い回さない。タブ区切りでも読める
csv_f.write_text("ID\t名前\t緯度,経度\t種類\t向き\t制限速度\tメモ\n"
                 "preset-0001\t湾岸道路 下り\t35.66399, 140.02060\t固定オービス\t95\t60\t\n"
                 "\t新しいもの\t35.70, 139.88\t\t北\t\t\n", encoding="utf-8")
code, out = run()
assert code == 0, out
c = cams()
assert [x["id"] for x in c] == ["preset-0001", "preset-0003"], c
assert c[0]["direction"] == 95.0 and c[1]["direction"] == 0.0 and c[1]["kind"] == "fixed"
assert json.loads(json_f.read_text(encoding="utf-8"))["last_id"] == 3
print("ID の使い回し防止・タブ区切り OK")

# 緯度と経度を別の列にしても読める
csv_f.write_text("ID,名前,緯度,経度\npreset-0001,別の列,35.5,139.5\n", encoding="utf-8")
code, out = run("--check")
assert code == 0, out

# 間違いは行番号つきでまとめて知らせ、何も書き込まない
before = json_f.read_text(encoding="utf-8")
csv_f.write_text('ID,名前,"緯度,経度",種類,向き\n'
                 'preset-0001,a,"35.6",固定オービス,\n'
                 'preset-0001,b,"10.0, 10.0",パトカー,\n'
                 'xyz,c,"35.6, 139.7",,東南東\n', encoding="utf-8")
code, out = run()
assert code == 1 and "2 行目" in out and "3 行目" in out and "4 行目" in out, out
assert json_f.read_text(encoding="utf-8") == before
print("間違いの知らせ OK:\n" + out.strip())

# deb 作成用（--out）：ID の無い行があれば失敗、CSV には書き込まない
csv_f.write_text('ID,名前,"緯度,経度"\n,a,"35.6, 139.7"\n', encoding="utf-8")
code, out = run("--out", str(tmp / "out.json"))
assert code == 1 and not (tmp / "out.json").exists() and csv_f.read_text(encoding="utf-8").startswith("ID,名前")
csv_f.write_text('ID,名前,"緯度,経度"\npreset-0001,a,"35.6, 139.7"\n', encoding="utf-8")
code, out = run("--out", str(tmp / "out.json"))
assert code == 0 and json.loads((tmp / "out.json").read_text(encoding="utf-8"))["cameras"][0]["name"] == "a"
print("deb 作成用 OK")

# 種類はキーワードからも判断する。ID の列が無い CSV には ID の列を足す
csv_f.write_text('名前,"緯度,経度",種類\n'
                 'a,"35.79, 139.68",信号無視取締重点スポット\n'
                 'b,"35.80, 139.65",光電管速度取締重点スポット\n'
                 'c,"35.66, 139.75",二輪車通行禁止取締重点スポット\n'
                 'd,"35.63, 139.65",一時停止取締重点スポット\n'
                 'e,"35.72, 139.71",歩行者妨害取締重点スポット\n'
                 'f,"35.72, 139.65",追尾式取締重点スポット\n', encoding="utf-8")
json_f.unlink()
code, out = run()
assert code == 0, out
assert [x["kind"] for x in cams()] == ["signal", "photo", "restriction", "stop", "pedestrian", "tracking"], cams()
back = csv_f.read_text(encoding="utf-8-sig").splitlines()
assert back[0] == 'ID,名前,"緯度,経度",種類' and back[1].startswith("preset-0001,a,"), back
assert back[1].endswith("信号無視取締重点スポット"), back
print("種類の判断・ID 列の追加 OK")
