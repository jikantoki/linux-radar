#!/usr/bin/env python3
"""独自に調べたオービス情報（data/preset-cameras.csv）から、アプリに同梱する
data/preset-cameras.json を作る

  python3 tools/presets.py          … CSV を読んで JSON を作り直す（ID が空の行には ID を付けて CSV に書き戻す）
  python3 tools/presets.py --check  … 書き込まずに CSV の中身だけ確かめる
  python3 tools/presets.py --out X  … deb を作るとき用。CSV には書き込まず X に JSON を書く
                                       （ID が空の行があれば失敗する）

CSV の書き方
・Excel でもメモ帳でも編集できます（UTF-8 / Shift_JIS、カンマ区切り / タブ区切りのどれでも可）
・「緯度,経度」の列には、Google マップでコピーした「35.66399, 140.02060」をそのまま貼れます
  （緯度と経度の列を分けても読めます）
・ID は空欄のまま追加してください。このスクリプトが preset-0005 のような ID を付けます
  一度付いた ID は変えないこと（各端末で「取り込み済みか」の判定に使います）。
  消した ID は二度と使いません
・種類：固定オービス / 追尾式取締 / 光電管速度取締 / 速度取締スポット（ここまで速度の取締り）
        信号無視取締 / 歩行者妨害取締 / 一時停止取締 / 通行禁止取締（速度に関係ない取締り） / その他
        「信号無視取締重点スポット」のような書き方でも、キーワードから判断します（空欄なら固定オービス）
・向き：取り締まる車の進行方向。北=0・東=90・南=180・西=270 の数字か、「北東」などの8方位。空欄可
・制限速度：数字（「60km/h」も可）。空欄可
・有効：空欄か ○ で警告する、× で警告しない
・ID を付けて書き戻すときも、ID 以外のセルは書いたとおりに残します

各端末では、本人が編集・削除していない分だけ、この内容に合わせて追加・更新・削除されます。
"""
import argparse
import csv
import io
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from linux_radar.store import KINDS, kind_from_text  # noqa: E402
CSV_FILE = ROOT / "data" / "preset-cameras.csv"
JSON_FILE = ROOT / "data" / "preset-cameras.json"

HEADER = ["ID", "名前", "緯度,経度", "種類", "向き", "制限速度", "メモ", "有効"]
DIRS = {"北": 0, "北東": 45, "東": 90, "南東": 135, "南": 180, "南西": 225, "西": 270, "北西": 315}
ALIASES = {
    "id": ["id"],
    "name": ["名前", "名称", "name"],
    "latlon": ["緯度,経度", "緯度、経度", "緯度経度", "緯度・経度", "座標", "位置", "latlon", "lat,lon"],
    "lat": ["緯度", "lat", "latitude"],
    "lon": ["経度", "lon", "lng", "longitude"],
    "kind": ["種類", "種別", "kind"],
    "direction": ["向き", "方向", "取り締まる向き", "direction"],
    "limit": ["制限速度", "制限", "limit"],
    "memo": ["メモ", "備考", "memo"],
    "enabled": ["有効", "警告", "enabled"],
}
ID_RE = re.compile(r"^preset-(\d+)$")


class CsvError(Exception):
    pass


def _norm(s):
    return re.sub(r"\s+", "", (s or "").replace("﻿", "")).lower()


def read_text(path):
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp932"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    raise CsvError("文字コードが読めません（UTF-8 か Shift_JIS で保存してください）")


def parse_latlon(text):
    nums = re.findall(r"-?\d+(?:\.\d+)?", text or "")
    if len(nums) != 2:
        raise ValueError("「35.66399, 140.02060」の形で緯度と経度を入れてください")
    lat, lon = float(nums[0]), float(nums[1])
    if lat > 90 and lon <= 90:
        lat, lon = lon, lat  # 経度・緯度の順に貼っていた
    if not (20 <= lat <= 46 and 122 <= lon <= 154):
        raise ValueError(f"日本の外の位置です（{lat}, {lon}）")
    return round(lat, 7), round(lon, 7)


def parse_direction(text):
    t = (text or "").strip().replace("°", "").replace("度", "")
    if not t:
        return None
    if t in DIRS:
        return float(DIRS[t])
    t = t.removesuffix("向き")
    if t in DIRS:
        return float(DIRS[t])
    try:
        v = float(t)
    except ValueError:
        raise ValueError("向きは 0〜359 の数字か「北東」などの8方位で入れてください") from None
    return float(round(v, 1) % 360)


def parse_limit(text):
    t = (text or "").strip()
    if not t:
        return None
    m = re.match(r"^\s*(\d+)", t)
    if not m:
        raise ValueError("制限速度は数字で入れてください")
    return int(m.group(1))


def parse_enabled(text):
    t = (text or "").strip().lower()
    return t not in ("×", "x", "✕", "false", "0", "no", "off", "オフ", "無効", "いいえ")


def read_csv(path):
    """CSV を読んで (行の一覧, 区切り文字, 元の表, 列の位置) を返す。
    行は {"line": 行番号, "cells": {項目: 文字列}}"""
    text = read_text(path)
    first = text.splitlines()[0] if text else ""
    delim = "\t" if "\t" in first else ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    if not rows:
        raise CsvError("CSV が空です")
    head = [_norm(h) for h in rows[0]]
    col = {}
    for key, names in ALIASES.items():
        for i, h in enumerate(head):
            if h in [_norm(n) for n in names] and key not in col:
                col[key] = i
    if "latlon" not in col and not ("lat" in col and "lon" in col):
        raise CsvError("1行目に「緯度,経度」の列（または「緯度」と「経度」の列）が見つかりません")
    out = []
    for n, r in enumerate(rows[1:], start=2):
        cells = {k: (r[i].strip() if i < len(r) else "") for k, i in col.items()}
        if not any(cells.values()):
            continue
        out.append({"line": n, "cells": cells})
    return out, delim, rows, col


def convert(rows):
    """行の一覧 → カメラの一覧。問題があれば CsvError（すべての問題をまとめて）"""
    errors, cams, ids = [], [], set()
    for row in rows:
        c, n = row["cells"], row["line"]
        try:
            if c.get("latlon"):
                lat, lon = parse_latlon(c["latlon"])
            elif c.get("lat") and "," in c["lat"] and not c.get("lon"):
                lat, lon = parse_latlon(c["lat"])
            else:
                lat, lon = parse_latlon(f"{c.get('lat', '')} {c.get('lon', '')}")
            kind_text = c.get("kind", "")
            kind = kind_from_text(kind_text) or ("fixed" if not kind_text else None)
            if kind is None:
                raise ValueError(f"種類「{kind_text}」が分かりません（{' / '.join(KINDS.values())}）")
            cid = c.get("id", "")
            if cid and not ID_RE.match(cid):
                raise ValueError(f"ID「{cid}」の形が違います（preset-0001 の形。新しい行は空欄に）")
            if cid and cid in ids:
                raise ValueError(f"ID「{cid}」が重複しています")
            ids.add(cid)
            cams.append({"id": cid, "name": c.get("name", ""), "lat": lat, "lon": lon, "kind": kind,
                         "direction": parse_direction(c.get("direction")), "axis": None,
                         "limit": parse_limit(c.get("limit")), "memo": c.get("memo", ""),
                         "enabled": parse_enabled(c.get("enabled"))})
        except ValueError as e:
            errors.append(f"{n} 行目：{e}")
    if errors:
        raise CsvError("\n".join(errors))
    return cams


def assign_ids(cams, last_id):
    """ID が空のものに、使ったことのない番号を順に付ける。新しい last_id を返す"""
    used = [int(ID_RE.match(c["id"]).group(1)) for c in cams if c["id"]]
    nxt = max([last_id] + used) + 1
    for c in cams:
        if not c["id"]:
            c["id"] = f"preset-{nxt:04d}"
            nxt += 1
    return nxt - 1


def write_ids(path, rows, col, delim, cams, data_rows):
    """元の CSV に ID だけ書き込んで保存する（ほかのセルは書いたとおりに残す）"""
    if "id" not in col:
        rows = [["ID"] + rows[0]] + [[""] + r for r in rows[1:]]
        idx = 0
    else:
        idx = col["id"]
    for row, cam in zip(data_rows, cams):
        r = rows[row["line"] - 1]
        while len(r) <= idx:
            r.append("")
        r[idx] = cam["id"]
    buf = io.StringIO()
    csv.writer(buf, delimiter=delim, lineterminator="\r\n").writerows(rows)
    path.write_text(buf.getvalue(), encoding="utf-8-sig", newline="")


def write_csv(path, cams):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(HEADER)
    for c in cams:
        d = c["direction"]
        w.writerow([c["id"], c["name"], f"{c['lat']}, {c['lon']}", KINDS[c["kind"]],
                    "" if d is None else (int(d) if d == int(d) else d),
                    c["limit"] or "", c["memo"], "" if c["enabled"] else "×"])
    path.write_text(buf.getvalue(), encoding="utf-8-sig", newline="")


def build_json(cams, last_id):
    return {"source": "レー探（エノキ電気）が独自に調べて追加したオービス情報",
            "note": "data/preset-cameras.csv から tools/presets.py で作るファイル。直接編集しないこと",
            "updated_at": time.strftime("%Y-%m-%d"),
            "last_id": last_id,
            "cameras": cams}


def main():
    ap = argparse.ArgumentParser(description="data/preset-cameras.csv → data/preset-cameras.json")
    ap.add_argument("--check", action="store_true", help="書き込まずに CSV を確かめるだけ")
    ap.add_argument("--csv", type=Path, default=CSV_FILE)
    ap.add_argument("--json", type=Path, default=JSON_FILE)
    ap.add_argument("--out", type=Path, help="deb 作成用：CSV に書き込まず、この場所に JSON を書く")
    args = ap.parse_args()

    try:
        rows, delim, table, col = read_csv(args.csv)
        cams = convert(rows)
    except (CsvError, OSError) as e:
        print(f"{args.csv.name} に問題があります：\n{e}", file=sys.stderr)
        return 1
    old = {}
    if args.json.is_file():
        old = json.loads(args.json.read_text(encoding="utf-8"))
    old_ids = [int(m.group(1)) for c in old.get("cameras") or [] if (m := ID_RE.match(c.get("id", "")))]
    last_id = max([int(old.get("last_id") or 0)] + old_ids)
    missing = sum(1 for c in cams if not c["id"])
    if args.check:
        print(f"OK：{len(cams)} 件" + (f"（ID の無い新しい行 {missing} 件）" if missing else ""))
        return 0
    if args.out:
        if missing:
            print(f"{args.csv.name} に ID の無い行が {missing} 件あります。"
                  "先に python3 tools/presets.py を実行して ID を付け、コミットしてください", file=sys.stderr)
            return 1
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="\n") as f:
            json.dump(build_json(cams, last_id), f, ensure_ascii=False, indent=1)
            f.write("\n")
        print(f"同梱用の独自追加分：{len(cams)} 件")
        return 0

    last_id = assign_ids(cams, last_id)
    if missing:
        write_ids(args.csv, table, col, delim, cams, rows)
    new = build_json(cams, last_id)
    if old and {k: v for k, v in old.items() if k != "updated_at"} == \
            {k: v for k, v in new.items() if k != "updated_at"}:
        print(f"変更なし：{len(cams)} 件")
        return 0
    with open(args.json, "w", encoding="utf-8", newline="\n") as f:
        json.dump(new, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(f"{args.json.relative_to(ROOT) if args.json.is_relative_to(ROOT) else args.json} に {len(cams)} 件を書き出しました"
          + (f"（新しく ID を付けた行 {missing} 件。CSV にも書き戻しました）" if missing else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
