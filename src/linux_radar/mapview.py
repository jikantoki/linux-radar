"""オービスの地図表示（OpenStreetMap のタイルを使う、外部ライブラリなしの地図）

・指（マウス）でなぞって移動、2本指でつまんで拡大・縮小、ダブルタップで拡大
・オービスの位置・取り締まる向き・制限速度、現在地と進行方向を表示
・編集モードでは、画面中央の十字と、選んだオービスのドラッグ移動が使える
タイルは ~/.cache/linux-radar/tiles に保存し、一度見た場所はオフラインでも表示できる。
地図データ © OpenStreetMap contributors
"""
import math
import os
import time
from collections import OrderedDict
from pathlib import Path

from PyQt6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QEventPoint, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkDiskCache, QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import QPushButton, QWidget

from .store import ASSET_DIR, is_rule_kind

TILE = 256
TILE_URL = os.environ.get("LINUX_RADAR_TILE_URL") or "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
USER_AGENT = b"LinuxRadar/1.0 (+https://enoki.xyz)"
CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "linux-radar" / "tiles"
MIN_ZOOM, MAX_ZOOM = 4.0, 19.0
MAX_PENDING = 4          # 同時に取りに行くタイル数（OSM のタイル利用規約に合わせて控えめに）
MEM_TILES = 400          # メモリに置いておくタイル数
RETRY_SEC = 30           # 取れなかったタイルを取り直すまでの秒数
HIT_RADIUS = 30          # タップでオービスを選べる範囲（px）
JAPAN = (36.2, 137.6, 5.0)

ACCENT = "#e3262f"
OWN = "#ff9f1a"          # 自分で追加・編集したもの
PRESET = "#c77dff"       # レー探が独自に追加して同梱しているもの
OFF = "#7b848c"          # 警告オフのもの
ME = "#2f8cff"
# 速度に関係ない取締りは四角いマーカーにして、中に種類の1文字を出す
RULE_CHAR = {"signal": "信", "pedestrian": "歩", "stop": "停", "restriction": "禁"}
# 絵で表す種類（信号機・横断歩道・止まれ）。data/ui/kind-<種類>.svg
_ICONS = {}


def kind_icon(kind, size):
    """種類の絵（無ければ None）。大きさごとに作って使い回す"""
    key = (kind, size)
    if key not in _ICONS:
        f = ASSET_DIR / "ui" / f"kind-{kind}.svg"
        pm = QIcon(str(f)).pixmap(size, size) if f.is_file() else None
        _ICONS[key] = pm if pm is not None and not pm.isNull() else None
    return _ICONS[key]


def world_px(lat, lon, z):
    """緯度経度 → ズーム z（小数可）での世界座標 (px)"""
    n = TILE * 2.0 ** z
    lat = max(-85.05112878, min(85.05112878, lat))
    s = math.sin(math.radians(lat))
    return (lon + 180.0) / 360.0 * n, (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n


def to_latlon(x, y, z):
    n = TILE * 2.0 ** z
    lon = x / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    lon = (lon + 180.0) % 360.0 - 180.0
    return max(-85.0, min(85.0, lat)), lon


class MapWidget(QWidget):
    camera_tapped = pyqtSignal(object)           # オービスの id（何もない所なら None）
    camera_moved = pyqtSignal(str, float, float)  # 編集モードでドラッグして動かした
    view_changed = pyqtSignal()

    def __init__(self, cameras_fn, parent=None):
        super().__init__(parent)
        self.cameras_fn = cameras_fn
        self.lat, self.lon, self.zoom = JAPAN
        self.selected = None
        self.position = None      # (lat, lon, heading or None)
        self.follow = False
        self.edit_mode = False
        self.setMinimumSize(320, 240)
        self.setAttribute(Qt.WidgetAttribute.WA_AcceptTouchEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        # タイル
        self.tiles = OrderedDict()
        self.pending = {}
        self.failed = {}
        self.want = []
        self.nam = QNetworkAccessManager(self)
        try:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            cache = QNetworkDiskCache(self)
            cache.setCacheDirectory(str(CACHE_DIR))
            cache.setMaximumCacheSize(300 * 1024 * 1024)
            self.nam.setCache(cache)
        except OSError:
            pass
        self._fetch_timer = QTimer(self, singleShot=True, interval=0, timeout=self._fetch)

        # 操作の状態
        self._down = None
        self._last = None
        self._moved = False
        self._drag_cam = None
        self._drag_pos = None
        self._pinch = None
        self._touching = False
        self._last_tap = (0.0, QPointF())

        # ＋／－ ボタン
        self.btn_in = QPushButton("＋", self)
        self.btn_out = QPushButton("－", self)
        for b, dz in ((self.btn_in, 1), (self.btn_out, -1)):
            b.setFixedSize(64, 64)
            b.setStyleSheet("QPushButton{background:rgba(31,37,43,230);color:#fff;font-size:30px;"
                            "border-radius:14px;padding:0;} QPushButton:pressed{background:#3a444e;}")
            b.clicked.connect(lambda _=False, d=dz: self.zoom_at(self._center_pt(), d))

    # ------------------------------------------------------------ 座標
    def _center_pt(self):
        return QPointF(self.width() / 2, self.height() / 2)

    def to_screen(self, lat, lon):
        x, y = world_px(lat, lon, self.zoom)
        cx, cy = world_px(self.lat, self.lon, self.zoom)
        n = TILE * 2.0 ** self.zoom
        dx = x - cx
        if dx > n / 2:
            dx -= n
        elif dx < -n / 2:
            dx += n
        return QPointF(self.width() / 2 + dx, self.height() / 2 + y - cy)

    def to_latlon(self, pt):
        cx, cy = world_px(self.lat, self.lon, self.zoom)
        return to_latlon(cx + pt.x() - self.width() / 2, cy + pt.y() - self.height() / 2, self.zoom)

    def center_latlon(self):
        return self.lat, self.lon

    # ------------------------------------------------------------ 表示位置
    def set_view(self, lat, lon, zoom=None):
        self.lat, self.lon = max(-85.0, min(85.0, lat)), (lon + 180.0) % 360.0 - 180.0
        if zoom is not None:
            self.zoom = max(MIN_ZOOM, min(MAX_ZOOM, zoom))
        self.update()
        self.view_changed.emit()

    def pan(self, dx, dy):
        cx, cy = world_px(self.lat, self.lon, self.zoom)
        self.lat, self.lon = to_latlon(cx - dx, cy - dy, self.zoom)
        self.update()

    def zoom_at(self, pt, dz):
        self.set_zoom_at(pt, self.zoom + dz)

    def set_zoom_at(self, pt, zoom, anchor=None):
        """pt の位置にある地点（anchor があればその緯度経度）を pt に保ったまま拡大・縮小"""
        zoom = max(MIN_ZOOM, min(MAX_ZOOM, zoom))
        lat, lon = anchor or self.to_latlon(pt)
        if self.follow and anchor is None and self.position:
            lat, lon = self.position[0], self.position[1]
            pt = self._center_pt()
        self.zoom = zoom
        x, y = world_px(lat, lon, zoom)
        self.lat, self.lon = to_latlon(x - (pt.x() - self.width() / 2), y - (pt.y() - self.height() / 2), zoom)
        self.update()
        self.view_changed.emit()

    def fit(self, points, max_zoom=15.0):
        """points [(lat, lon)] がすべて入るように表示"""
        if not points:
            self.set_view(*JAPAN)
            return
        lats = [p[0] for p in points]
        lons = [p[1] for p in points]
        lat, lon = (min(lats) + max(lats)) / 2, (min(lons) + max(lons)) / 2
        w, h = max(200, self.width() - 80), max(150, self.height() - 80)
        z = max_zoom
        while z > MIN_ZOOM:
            x1, y1 = world_px(max(lats), min(lons), z)
            x2, y2 = world_px(min(lats), max(lons), z)
            if x2 - x1 <= w and y2 - y1 <= h:
                break
            z -= 0.5
        self.set_view(lat, lon, z)

    def set_position(self, pos):
        """pos: (lat, lon, heading) か None"""
        self.position = pos
        if self.follow and pos:
            self.lat, self.lon = pos[0], pos[1]
        self.update()

    def set_follow(self, on):
        self.follow = bool(on)
        if self.follow and self.position:
            self.set_view(self.position[0], self.position[1], max(self.zoom, 15.0))
        self.view_changed.emit()

    def set_edit_mode(self, on):
        self.edit_mode = bool(on)
        self.update()

    def select(self, cam_id):
        self.selected = cam_id
        self.update()

    # ------------------------------------------------------------ タイル
    def _tile(self, z, x, y):
        key = (z, x, y)
        pm = self.tiles.get(key)
        if pm is not None:
            self.tiles.move_to_end(key)
            return pm
        if key not in self.pending and time.monotonic() - self.failed.get(key, -1e9) > RETRY_SEC \
                and key not in self.want:
            self.want.append(key)
        return None

    def _fetch(self):
        while self.want and len(self.pending) < MAX_PENDING:
            key = self.want.pop(0)
            if key in self.tiles or key in self.pending:
                continue
            z, x, y = key
            req = QNetworkRequest(QUrl(TILE_URL.format(z=z, x=x, y=y)))
            req.setRawHeader(b"User-Agent", USER_AGENT)
            req.setAttribute(QNetworkRequest.Attribute.CacheLoadControlAttribute,
                             QNetworkRequest.CacheLoadControl.PreferCache)
            reply = self.nam.get(req)
            self.pending[key] = reply
            reply.finished.connect(lambda r=reply, k=key: self._tile_done(k, r))

    def _tile_done(self, key, reply):
        self.pending.pop(key, None)
        ok = False
        if reply.error() == QNetworkReply.NetworkError.NoError:
            pm = QPixmap()
            if pm.loadFromData(bytes(reply.readAll())):
                self.tiles[key] = pm
                while len(self.tiles) > MEM_TILES:
                    self.tiles.popitem(last=False)
                ok = True
        if not ok:
            self.failed[key] = time.monotonic()
        reply.deleteLater()
        self.update()
        if self.want:
            self._fetch_timer.start()

    def _draw_tiles(self, p):
        w, h = self.width(), self.height()
        tz = int(max(0, min(MAX_ZOOM, math.floor(self.zoom + 0.4))))
        scale = 2.0 ** (self.zoom - tz)
        ts = TILE * scale
        n = 2 ** tz
        cx, cy = world_px(self.lat, self.lon, self.zoom)
        left, top = cx - w / 2, cy - h / 2
        x0, x1 = int(math.floor(left / ts)), int(math.floor((left + w) / ts))
        y0, y1 = max(0, int(math.floor(top / ts))), min(n - 1, int(math.floor((top + h) / ts)))
        # 画面の中心に近いタイルから取りに行く
        order = sorted(((tx, ty) for tx in range(x0, x1 + 1) for ty in range(y0, y1 + 1)),
                       key=lambda t: (t[0] + 0.5 - (left + w / 2) / ts) ** 2 + (t[1] + 0.5 - (top + h / 2) / ts) ** 2)
        self.want = []
        for tx, ty in order:
            rect = QRectF(tx * ts - left, ty * ts - top, ts + 0.5, ts + 0.5)
            pm = self._tile(tz, tx % n, ty)
            if pm is not None:
                p.drawPixmap(rect, pm, QRectF(0, 0, pm.width(), pm.height()))
                continue
            # まだ無ければ、手元にある粗いタイルを引き伸ばして仮に表示
            for d in range(1, 6):
                pz = tz - d
                if pz < 0:
                    break
                pm = self.tiles.get((pz, (tx % n) >> d, ty >> d))
                if pm is not None:
                    sub = pm.width() / (1 << d)
                    src = QRectF((tx % n) % (1 << d) * sub, ty % (1 << d) * sub, sub, sub)
                    p.drawPixmap(rect, pm, src)
                    break
        if self.want:
            self._fetch_timer.start()
        # 夜でもまぶしくないよう少し暗くする
        p.fillRect(self.rect(), QColor(8, 12, 16, 60))

    # ------------------------------------------------------------ 描画
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#20262c"))
        self._draw_tiles(p)
        self._draw_cameras(p)
        self._draw_position(p)
        if self.edit_mode:
            self._draw_crosshair(p)
        self._draw_attribution(p)
        p.end()

    def _cam_pt(self, c):
        if self._drag_cam == c["id"] and self._drag_pos is not None:
            return self._drag_pos
        return self.to_screen(c["lat"], c["lon"])

    def _draw_cameras(self, p):
        w, h = self.width(), self.height()
        big = self.zoom >= 12
        r = 15 if big else (10 if self.zoom >= 8 else 6)
        sel = None
        font = QFont(self.font())
        font.setPixelSize(14)
        font.setBold(True)
        p.setFont(font)
        for c in self.cameras_fn():
            pt = self._cam_pt(c)
            if not (-60 < pt.x() < w + 60 and -60 < pt.y() < h + 60):
                continue
            if c["id"] == self.selected:
                sel = (c, pt)
                continue
            self._draw_marker(p, c, pt, r, big, False)
        if sel:
            self._draw_marker(p, sel[0], sel[1], r + 4, True, True)

    def _draw_marker(self, p, c, pt, r, big, selected):
        if not c.get("enabled", True):
            color = QColor(OFF)
        elif c.get("source") == "user" or c.get("edited"):
            color = QColor(OWN)
        elif c.get("source") == "preset":
            color = QColor(PRESET)
        else:
            color = QColor(ACCENT)
        if self.zoom >= 10 or selected:
            # 取り締まる向き（進行方向）を矢印で、向きが分からず道路の軸だけ分かるものは線で
            d = c.get("direction")
            if d is not None:
                a = math.radians(d)
                ux, uy = math.sin(a), -math.cos(a)
                tip = QPointF(pt.x() + ux * (r + 18), pt.y() + uy * (r + 18))
                base = QPointF(pt.x() + ux * (r + 4), pt.y() + uy * (r + 4))
                px, py = -uy * 8, ux * 8
                poly = QPolygonF([tip, QPointF(base.x() + px, base.y() + py),
                                  QPointF(base.x() - px, base.y() - py)])
                p.setPen(QPen(QColor("#ffffff"), 2))
                p.setBrush(color)
                p.drawPolygon(poly)
            elif c.get("axis") is not None:
                a = math.radians(c["axis"])
                ux, uy = math.sin(a) * (r + 14), -math.cos(a) * (r + 14)
                p.setPen(QPen(color, 5, cap=Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(pt.x() - ux, pt.y() - uy), QPointF(pt.x() + ux, pt.y() + uy))
        if selected:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 90))
            p.drawEllipse(pt, r + 9, r + 9)
        p.setPen(QPen(QColor("#ffffff"), 3 if selected else 2))
        p.setBrush(color)
        rule = is_rule_kind(c.get("kind"))
        size = int(round(r * 2.3))
        icon = kind_icon(c.get("kind"), size) if rule and r >= 10 else None
        if icon is not None:
            # 絵の下に出典の色（OSM 赤・独自追加 紫など）の縁を付ける
            p.drawRoundedRect(QRectF(pt.x() - size / 2 - 3, pt.y() - size / 2 - 3, size + 6, size + 6), 8, 8)
            p.drawPixmap(int(pt.x() - size / 2), int(pt.y() - size / 2), icon)
            if not c.get("enabled", True):
                p.fillRect(QRectF(pt.x() - size / 2, pt.y() - size / 2, size, size), QColor(30, 30, 30, 140))
        elif rule:
            p.drawRoundedRect(QRectF(pt.x() - r, pt.y() - r, 2 * r, 2 * r), r * 0.3, r * 0.3)
        else:
            p.drawEllipse(pt, r, r)
        if icon is not None:
            pass
        elif rule and big:
            p.setPen(QColor("#ffffff"))
            p.drawText(QRectF(pt.x() - r, pt.y() - r, 2 * r, 2 * r), Qt.AlignmentFlag.AlignCenter,
                       RULE_CHAR.get(c["kind"], ""))
        elif big and c.get("limit"):
            p.setPen(QColor("#ffffff"))
            p.drawText(QRectF(pt.x() - r, pt.y() - r, 2 * r, 2 * r), Qt.AlignmentFlag.AlignCenter, str(c["limit"]))
        elif r >= 10:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#ffffff"))
            p.drawEllipse(pt, r * 0.3, r * 0.3)
        if selected:
            name = c.get("name") or "（名前なし）"
            fm = p.fontMetrics()
            tw = fm.horizontalAdvance(name) + 20
            box = QRectF(pt.x() - tw / 2, pt.y() - r - 46, tw, 32)
            path = QPainterPath()
            path.addRoundedRect(box, 10, 10)
            p.fillPath(path, QColor(21, 25, 29, 235))
            p.setPen(QColor("#ffffff"))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, name)

    def _draw_position(self, p):
        if not self.position:
            return
        lat, lon, heading = self.position
        pt = self.to_screen(lat, lon)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(47, 140, 255, 60))
        p.drawEllipse(pt, 26, 26)
        if heading is not None:
            a = math.radians(heading)
            ux, uy = math.sin(a), -math.cos(a)
            px, py = -uy, ux
            poly = QPolygonF([QPointF(pt.x() + ux * 30, pt.y() + uy * 30),
                              QPointF(pt.x() + px * 12 + ux * 6, pt.y() + py * 12 + uy * 6),
                              QPointF(pt.x() - px * 12 + ux * 6, pt.y() - py * 12 + uy * 6)])
            p.setBrush(QColor(ME))
            p.setPen(QPen(QColor("#ffffff"), 2))
            p.drawPolygon(poly)
        p.setPen(QPen(QColor("#ffffff"), 3))
        p.setBrush(QColor(ME))
        p.drawEllipse(pt, 11, 11)

    def _draw_crosshair(self, p):
        c = self._center_pt()
        for col, wdt in ((QColor(0, 0, 0, 160), 6), (QColor("#ffd23f"), 3)):
            p.setPen(QPen(col, wdt, cap=Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(c.x() - 26, c.y()), QPointF(c.x() - 8, c.y()))
            p.drawLine(QPointF(c.x() + 8, c.y()), QPointF(c.x() + 26, c.y()))
            p.drawLine(QPointF(c.x(), c.y() - 26), QPointF(c.x(), c.y() - 8))
            p.drawLine(QPointF(c.x(), c.y() + 8), QPointF(c.x(), c.y() + 26))

    def _draw_attribution(self, p):
        text = "© OpenStreetMap contributors"
        font = QFont(self.font())
        font.setPixelSize(12)
        font.setBold(False)
        p.setFont(font)
        tw = p.fontMetrics().horizontalAdvance(text) + 12
        box = QRectF(self.width() - tw, self.height() - 20, tw, 20)
        p.fillRect(box, QColor(255, 255, 255, 190))
        p.setPen(QColor("#222"))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def resizeEvent(self, e):
        m = 14
        self.btn_in.move(self.width() - 64 - m, m)
        self.btn_out.move(self.width() - 64 - m, m + 72)
        super().resizeEvent(e)

    # ------------------------------------------------------------ 操作（マウス・タッチ共通）
    def hit(self, pt):
        best = None
        for c in self.cameras_fn():
            q = self._cam_pt(c)
            d = math.hypot(q.x() - pt.x(), q.y() - pt.y())
            if c["id"] == self.selected:
                d -= 8  # 選んでいるものを優先
            if d <= HIT_RADIUS and (best is None or d < best[0]):
                best = (d, c["id"])
        return best[1] if best else None

    def _press(self, pt):
        self._down = self._last = QPointF(pt)
        self._moved = False
        self._drag_cam = None
        self._drag_pos = None
        if self.edit_mode and self.selected and self.hit(pt) == self.selected:
            self._drag_cam = self.selected

    def _move(self, pt):
        if self._down is None:
            return
        if not self._moved and abs(pt.x() - self._down.x()) + abs(pt.y() - self._down.y()) > 14:
            self._moved = True
            if not self._drag_cam and self.follow:
                self.follow = False
                self.view_changed.emit()
        if self._moved:
            if self._drag_cam:
                self._drag_pos = QPointF(pt)
                self.update()
            else:
                self.pan(pt.x() - self._last.x(), pt.y() - self._last.y())
        self._last = QPointF(pt)

    def _release(self, pt):
        if self._down is None:
            return
        if self._drag_cam and self._moved:
            lat, lon = self.to_latlon(pt)
            cid = self._drag_cam
            self._drag_cam = self._drag_pos = None
            self.camera_moved.emit(cid, round(lat, 7), round(lon, 7))
        elif not self._moved:
            now = time.monotonic()
            cid = self.hit(pt)
            t0, p0 = self._last_tap
            if cid is None and now - t0 < 0.4 and abs(pt.x() - p0.x()) + abs(pt.y() - p0.y()) < 50:
                self.zoom_at(pt, 1)  # ダブルタップで拡大
                now = 0.0
            else:
                self.select(cid)
                self.camera_tapped.emit(cid)
            self._last_tap = (now, QPointF(pt))
        self._down = None
        self._drag_cam = self._drag_pos = None
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and not self._touching:
            self._press(e.position())

    def mouseDoubleClickEvent(self, e):
        self.mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if not self._touching:
            self._move(e.position())

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and not self._touching:
            self._release(e.position())

    def wheelEvent(self, e):
        steps = e.angleDelta().y() / 120.0
        if steps:
            self.zoom_at(e.position(), steps * 0.5)

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.zoom_at(self._center_pt(), 1)
        elif k == Qt.Key.Key_Minus:
            self.zoom_at(self._center_pt(), -1)
        else:
            super().keyPressEvent(e)

    def event(self, e):
        t = e.type()
        if t in (QEvent.Type.TouchBegin, QEvent.Type.TouchUpdate, QEvent.Type.TouchEnd,
                 QEvent.Type.TouchCancel):
            self._touch(e)
            e.accept()
            return True
        return super().event(e)

    def _touch(self, e):
        t = e.type()
        pts = [q for q in e.points() if q.state() != QEventPoint.State.Released] if t != QEvent.Type.TouchEnd else []
        self._touching = t not in (QEvent.Type.TouchEnd, QEvent.Type.TouchCancel)
        if t == QEvent.Type.TouchCancel:
            self._down = self._pinch = None
            self._drag_cam = self._drag_pos = None
            self.update()
            return
        if len(pts) >= 2:
            a, b = pts[0].position(), pts[1].position()
            dist = max(1.0, math.hypot(a.x() - b.x(), a.y() - b.y()))
            mid = QPointF((a.x() + b.x()) / 2, (a.y() + b.y()) / 2)
            if self._pinch is None:
                self._pinch = (dist, self.zoom, self.to_latlon(mid))
                self._down = None  # 1本指の操作は取り消す
                self._drag_cam = self._drag_pos = None
                if self.follow:
                    self.follow = False
                    self.view_changed.emit()
            else:
                d0, z0, anchor = self._pinch
                self.set_zoom_at(mid, z0 + math.log2(dist / d0), anchor)
            return
        if self._pinch is not None:
            # つまむ操作のあとは、指がすべて離れるまで何もしない
            if t == QEvent.Type.TouchEnd:
                self._pinch = None
            return
        if t == QEvent.Type.TouchBegin and e.points():
            self._press(e.points()[0].position())
        elif t == QEvent.Type.TouchUpdate and pts:
            self._move(pts[0].position())
        elif t == QEvent.Type.TouchEnd and e.points():
            self._release(e.points()[0].position())
