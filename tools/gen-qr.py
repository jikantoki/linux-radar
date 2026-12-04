#!/usr/bin/env python3
"""GPS 未接続時の画面に出す「Motivnavi Link の入手先」QR コードを作る

  python3 tools/gen-qr.py [URL]

既定の URL は Motivnavi Link の APK（GitHub の直接ダウンロード）。
入手先を変えるときは URL を渡して作り直し、
src/linux_radar/ui.py の LINK_DOWNLOAD_URL も同じ URL に変えてください。
必要なもの: pip install segno
"""
import sys
from pathlib import Path

import segno

url = sys.argv[1] if len(sys.argv) > 1 else "https://github.com/jikantoki/motivnavi-link/raw/main/app-release.apk"
out = Path(__file__).resolve().parents[1] / "data" / "ui" / "link-qr.png"
segno.make(url, error="m").save(out, scale=8, border=3, dark="#15191d", light="#ffffff")
print(f"{out} を作りました（{url}）")
