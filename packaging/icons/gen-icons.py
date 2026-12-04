"""Linux Radar（レー探）のアイコン生成

レーダー探知機（レー探）の本体をモチーフにしたデザイン。
黒い本体に赤い表示窓（「Radar」）、上から黄色い電波を受ける形です。
大きいサイズは Motivnavi シリーズにならって下に「Linux Radar」の文字を入れ、
48px 以下は文字を省いて本体を大きく描きます。

  python3 packaging/icons/gen-icons.py [Inter-Regular のパス] [Inter-Bold のパス]

必要なもの: fonttools, PyQt6（PNG の書き出しに使用）
"""
import math
import sys
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

HERE = Path(__file__).resolve().parent
NAME = "linux-radar"
LABEL = "Linux Radar"
DISPLAY = "Radar"
BG_TOP, BG_BOTTOM = "#2a3138", "#15191d"
BODY, BODY_EDGE = "#0b0d10", "#5b6670"
LCD_TOP, LCD_BOTTOM = "#ff4a3d", "#c3141c"
WAVE = "#ffd23f"
WHITE = "#ffffff"


def text_path(text, font_file, size, cx, baseline):
    """文字列をアウトライン化して SVG path を返す（中央揃え）"""
    font = TTFont(font_file)
    gs = font.getGlyphSet()
    cmap = font.getBestCmap()
    s = size / font["head"].unitsPerEm
    hmtx = font["hmtx"]
    names = [cmap[ord(c)] for c in text]
    widths = [hmtx[n][0] * s for n in names]
    x = cx - sum(widths) / 2
    d = []
    for n, w in zip(names, widths):
        pen = SVGPathPen(gs)
        gs[n].draw(TransformPen(pen, (s, 0, 0, -s, x, baseline)))
        d.append(pen.getCommands())
        x += w
    return " ".join(d)


def arc(cx, cy, r, a0, a1):
    x0, y0 = cx + r * math.cos(math.radians(a0)), cy + r * math.sin(math.radians(a0))
    x1, y1 = cx + r * math.cos(math.radians(a1)), cy + r * math.sin(math.radians(a1))
    return f"M{x0:.2f},{y0:.2f} A{r:.2f},{r:.2f} 0 0 1 {x1:.2f},{y1:.2f}"


def detector(k, cy, bold):
    """レー探の本体＋電波。k は大きさの倍率、cy は本体の中心の高さ"""
    w, h = 92 * k, 50 * k
    x, y = 64 - w / 2, cy - h / 2
    pad = 9 * k
    out = []
    # 電波（本体の上）
    for r, o in ((14, 1.0), (26, .75), (38, .5)):
        out.append(f'<path d="{arc(64, y, r * k, -150, -30)}" fill="none" stroke="{WAVE}" '
                   f'stroke-width="{5 * k:.2f}" stroke-linecap="round" stroke-opacity="{o}"/>')
    # 本体と表示窓
    out.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" rx="{12 * k:.2f}" '
               f'fill="{BODY}" stroke="{BODY_EDGE}" stroke-width="{2.5 * k:.2f}"/>')
    out.append(f'<rect x="{x + pad:.2f}" y="{y + pad:.2f}" width="{w - 2 * pad:.2f}" '
               f'height="{h - 2 * pad:.2f}" rx="{6 * k:.2f}" fill="url(#lcd)"/>')
    # 表示窓の文字「Radar」
    size = 21 * k
    out.append(f'<path d="{text_path(DISPLAY, bold, size, 64, cy + size * 0.36)}" fill="{WHITE}"/>')
    return out


def svg(body):
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" width="128" height="128">\n'
            '  <defs>\n'
            f'    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{BG_TOP}"/>'
            f'<stop offset="1" stop-color="{BG_BOTTOM}"/></linearGradient>\n'
            f'    <linearGradient id="lcd" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{LCD_TOP}"/>'
            f'<stop offset="1" stop-color="{LCD_BOTTOM}"/></linearGradient>\n'
            '  </defs>\n'
            '  <rect width="128" height="128" fill="url(#bg)"/>\n  '
            + "\n  ".join(body) + "\n</svg>\n")


def build(variant, regular, bold):
    if variant == "logo":  # 本体＋下に名前（Motivnavi シリーズと同じ構成）
        body = detector(0.82, 60, bold)
        body.append(f'<path d="{text_path(LABEL, regular, 15.2, 64, 104)}" fill="{WHITE}"/>')
    else:  # 48px 以下：文字を省いて本体を大きく
        body = detector(1.0, 77, bold)
    return svg(body)


def render_png(svg_text, size, out):
    from PyQt6.QtCore import QByteArray
    from PyQt6.QtGui import QGuiApplication, QImage, QPainter
    from PyQt6.QtSvg import QSvgRenderer
    QGuiApplication.instance() or QGuiApplication(["x", "-platform", "offscreen"])
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    QSvgRenderer(QByteArray(svg_text.encode())).render(p)
    p.end()
    img.save(str(out))


if __name__ == "__main__":
    regular = sys.argv[1] if len(sys.argv) > 1 else "/usr/share/fonts/opentype/inter/Inter-Regular.otf"
    bold = sys.argv[2] if len(sys.argv) > 2 else "/usr/share/fonts/opentype/inter/Inter-Bold.otf"
    logo, mark = build("logo", regular, bold), build("mark", regular, bold)
    (HERE / f"{NAME}.svg").write_text(logo)
    (HERE / f"{NAME}-mark.svg").write_text(mark)
    for s in (16, 22, 24, 32, 48, 64, 128, 256, 512):
        render_png(mark if s <= 48 else logo, s, HERE / f"{NAME}-{s}.png")
    print("アイコンを書き出しました:", HERE)
