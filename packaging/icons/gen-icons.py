"""Linux Radar のアイコン生成（Motivnavi シリーズ共通の「M」と書体で作図）

Motivnavi OS（黒地に白い M）と並んでも一目で区別できるよう、
地色を警告の赤にし、M の上に黄色の「警告の波」を付けています。

  python3 packaging/icons/gen-icons.py [Inter-Regular.otf のパス]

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
LABEL_SIZE = 15.2
BG_TOP = "#ef3a3f"
BG_BOTTOM = "#c3141c"
WHITE = "#ffffff"
ACCENT = "#ffd23f"

# Motivnavi OS ロゴの「M」（Motivnavi Cast の gen-icons.py と同じ採寸）
M_POINTS = [(43.7, 31.3), (64, 47.3), (84.3, 31.3), (84.3, 68), (76.7, 70.7), (76.7, 48),
            (64, 58), (51.3, 48), (51.3, 70.7), (43.7, 68)]


def m_path(scale=1.0, cx=64, cy=51):
    pts = [((x - 64) * scale + cx, (y - 51) * scale + cy) for x, y in M_POINTS]
    return "M" + " L".join(f"{x:.2f},{y:.2f}" for x, y in pts) + " Z"


def text_path(text, font_file, size, cx, baseline):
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


def arcs(cx, cy, radii, spread, width, color):
    out = []
    a0, a1 = math.radians(-90 - spread), math.radians(-90 + spread)
    for r in radii:
        x0, y0 = cx + r * math.cos(a0), cy + r * math.sin(a0)
        x1, y1 = cx + r * math.cos(a1), cy + r * math.sin(a1)
        out.append(f'<path d="M{x0:.2f},{y0:.2f} A{r:.2f},{r:.2f} 0 0 1 {x1:.2f},{y1:.2f}" '
                   f'fill="none" stroke="{color}" stroke-width="{width:.2f}" stroke-linecap="round"/>')
    return "\n  ".join(out)


def svg(body):
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" width="128" height="128">\n'
            '  <defs><linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0" stop-color="{BG_TOP}"/><stop offset="1" stop-color="{BG_BOTTOM}"/>'
            '</linearGradient></defs>\n'
            '  <rect width="128" height="128" fill="url(#bg)"/>\n'
            f'  {body}\n</svg>\n')


def build(variant, font):
    if variant == "logo":
        body = [arcs(64, 46.5, [9, 16, 23], 36, 4.2, ACCENT),
                f'<path d="{m_path()}" fill="{WHITE}"/>',
                f'<path d="{text_path(LABEL, font, LABEL_SIZE, 64, 97.5)}" fill="{WHITE}"/>']
    else:  # 16〜48px 用：文字を省いて大きく
        k = 1.32
        cy = 64 + (47.3 - 51) * k - 1.5
        body = [arcs(64, cy, [9 * k, 16 * k, 23 * k], 36, 4.2 * k, ACCENT),
                f'<path d="{m_path(k, 64, 74)}" fill="{WHITE}"/>']
    return svg("\n  ".join(body))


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
    font = sys.argv[1] if len(sys.argv) > 1 else "/usr/share/fonts/opentype/inter/Inter-Regular.otf"
    logo, mark = build("logo", font), build("mark", font)
    (HERE / f"{NAME}.svg").write_text(logo)
    (HERE / f"{NAME}-mark.svg").write_text(mark)
    for s in (16, 22, 24, 32, 48, 64, 128, 256, 512):
        render_png(mark if s <= 48 else logo, s, HERE / f"{NAME}-{s}.png")
    print("アイコンを書き出しました:", HERE)
