#!/usr/bin/env python3
"""同梱用のオービス情報（data/osm-cameras.json）を OpenStreetMap から作り直す

  python3 tools/fetch-osm.py

取得したデータは © OpenStreetMap contributors / ODbL 1.0 です。
リポジトリで公開すれば ODbL の「同じ条件で共有」の条件も満たせます。
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from linux_radar import osm  # noqa: E402

data = osm.fetch(lambda m: print(m, file=sys.stderr))
out = ROOT / "data" / "osm-cameras.json"
with open(out, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=1)
    f.write("\n")
n = len(data["cameras"])
d = sum(1 for c in data["cameras"] if c["direction"] is not None)
a = sum(1 for c in data["cameras"] if c["axis"] is not None)
print(f"{out} に {n} 件を書き出しました（向きが分かったもの {d} 件・道路の軸だけ {a} 件）"
      f"／データ時点 {data['osm_timestamp']}")
