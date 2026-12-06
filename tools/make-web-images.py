#!/usr/bin/env python3
"""Web ページの OGP 画像（1920×1080）と PWA のスクリーンショットを作る

  docker compose up -d
  pip install playwright && playwright install chromium   # 初回だけ
  python3 tools/make-web-images.py

作るもの
  web/assets/og.jpg                       … OGP 画像（1920×1080、SNS でリンクを貼ったときの画像）
  web/assets/screenshots/wide-map.jpg     … PWA のインストール画面用（パソコン・地図）
  web/assets/screenshots/wide-about.jpg   … 同（パソコン・説明）
  web/assets/screenshots/narrow-map.jpg   … 同（スマホ・地図）
  web/assets/screenshots/narrow-list.jpg  … 同（スマホ・一覧）
地図の画像は © OpenStreetMap contributors（画像の中に表記を入れている）
"""
import argparse
import asyncio
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
TEMPLATE = Path(__file__).resolve().parent / "web-images" / "og.html"

# OGP の背景にする範囲（ズーム/緯度/経度）と、スクリーンショットで開く場所
OG_VIEW = "13/35.6740/139.6930"
WIDE_SPOT = "preset-0033"     # 環二通り 勝どき陸橋交差点（信号無視）
NARROW_SPOT = "preset-0040"   # 笹目橋交差点（一時停止）
HIDE_UI = ".topbar, .side, .leaflet-control-container, .list-toggle { display: none !important; }"


async def settle(page, ms=2500):
    try:
        await page.wait_for_load_state("networkidle", timeout=20000)
    except Exception:  # noqa: BLE001
        pass
    await page.wait_for_timeout(ms)


async def main(url, chrome):
    from playwright.async_api import async_playwright

    out_shots = WEB / "assets" / "screenshots"
    out_shots.mkdir(parents=True, exist_ok=True)
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    async with async_playwright() as p:
        kw = {}
        if chrome:
            kw["executable_path"] = chrome
        if proxy:
            kw["proxy"] = {"server": proxy, "bypass": "localhost,127.0.0.1"}
        browser = await p.chromium.launch(**kw)

        # ---- OGP：地図の背景を撮って、ひな形に重ねる
        page = await browser.new_page(viewport={"width": 1920, "height": 1080})
        await page.goto(f"{url}/#map={OG_VIEW}")
        await page.add_style_tag(content=HIDE_UI)
        await page.evaluate("window.dispatchEvent(new Event('resize'))")
        await settle(page, 3500)
        tmp = Path(tempfile.mkdtemp())
        await page.screenshot(path=str(tmp / "map.png"))
        shutil.copy(TEMPLATE, tmp / "og.html")
        shutil.copy(WEB / "assets" / "icons" / "icon-512.png", tmp / "icon.png")
        for k in ("signal", "pedestrian", "stop"):
            shutil.copy(ROOT / "data" / "ui" / f"kind-{k}.svg", tmp)
        await page.goto((tmp / "og.html").as_uri())
        await page.wait_for_timeout(800)
        await page.screenshot(path=str(WEB / "assets" / "og.jpg"), type="jpeg", quality=88)
        await page.close()
        print("web/assets/og.jpg")

        # ---- パソコン
        page = await browser.new_page(viewport={"width": 1920, "height": 1080})
        await page.goto(f"{url}/#spot={WIDE_SPOT}")
        await settle(page, 3500)
        await page.screenshot(path=str(out_shots / "wide-map.jpg"), type="jpeg", quality=85)
        await page.goto(f"{url}/about.html")
        await settle(page, 800)
        await page.screenshot(path=str(out_shots / "wide-about.jpg"), type="jpeg", quality=85)
        await page.close()

        # ---- スマホ（390×844 を 3 倍で撮る → 1170×2532）
        ctx = await browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=3,
                                        is_mobile=True, has_touch=True)
        page = await ctx.new_page()
        await page.goto(f"{url}/#spot={NARROW_SPOT}")
        await settle(page, 3500)
        await page.screenshot(path=str(out_shots / "narrow-map.jpg"), type="jpeg", quality=85)
        await page.evaluate("document.querySelector('.leaflet-popup-close-button')?.click()")
        await page.click("#list-toggle")
        await page.wait_for_timeout(800)
        await page.screenshot(path=str(out_shots / "narrow-list.jpg"), type="jpeg", quality=85)
        await ctx.close()
        await browser.close()
    for f in sorted(out_shots.iterdir()):
        print(f.relative_to(ROOT))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="OGP 画像と PWA のスクリーンショットを作る")
    ap.add_argument("--url", default="http://localhost:16060", help="docker compose で動かしているページ")
    ap.add_argument("--chrome", help="Chrome / Chromium の実行ファイル（省略時は playwright の Chromium）")
    args = ap.parse_args()
    try:
        asyncio.run(main(args.url.rstrip("/"), args.chrome))
    except ImportError:
        sys.exit("playwright が必要です：pip install playwright && playwright install chromium")
