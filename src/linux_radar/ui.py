"""画面（ようこそ・状態・オービス一覧と編集・設定・このアプリについて）"""
import os
import time
import webbrowser
from pathlib import Path

from PyQt6.QtCore import QObject, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtWidgets import (QAbstractItemView, QScroller, QScrollerProperties, QCheckBox, QComboBox, QDialog,
                             QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
                             QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                             QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
                             QPushButton, QScrollArea, QSpinBox, QStackedWidget,
                             QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import osm, store, transfer
from .overlay import fmt_distance
from .store import KINDS, PASS_KEY, STAGES

APP_NAME = "レー探"
ACCENT = "#e3262f"
CHECK = (store.ASSET_DIR / "ui" / "check.svg").as_posix()
# Motivnavi Link の入手先（APK の直接ダウンロード）。変えるときは tools/gen-qr.py で QR も作り直す
LINK_DOWNLOAD_URL = "https://github.com/jikantoki/motivnavi-link/raw/main/app-release.apk"
LINK_QR = store.ASSET_DIR / "ui" / "link-qr.png"

STYLE = f"""
QWidget {{ background:#15191d; color:#eef1f4; font-size:17px; }}
QLabel, QCheckBox {{ background:transparent; }}
QScrollBar:vertical {{ background:#15191d; width:14px; }}
QScrollBar::handle:vertical {{ background:#39424b; border-radius:7px; min-height:40px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height:0; width:0; }}
QLabel#h1 {{ font-size:30px; font-weight:800; }}
QLabel#h2 {{ font-size:21px; font-weight:700; margin-top:6px; }}
QLabel#muted, QLabel.muted {{ color:#9aa4ae; }}
QLabel#big {{ font-size:64px; font-weight:800; }}
QFrame#card {{ background:#1f252b; border-radius:16px; }}
QFrame#warn {{ background:#3a1d1f; border:2px solid {ACCENT}; border-radius:16px; }}
QPushButton {{ background:#2b333b; border:none; border-radius:12px; padding:12px 18px;
               min-height:28px; font-weight:600; }}
QPushButton:pressed {{ background:#3a444e; }}
QPushButton:disabled {{ color:#6b747c; }}
QPushButton#primary {{ background:{ACCENT}; color:#fff; }}
QPushButton#primary:pressed {{ background:#b81d25; }}
QPushButton#danger {{ background:#4a2326; color:#ffb3b6; }}
QListWidget#nav {{ background:#101316; border:none; font-size:19px; outline:0; }}
QListWidget#nav::item {{ padding:18px 16px; border-left:5px solid transparent; }}
QListWidget#nav::item:selected {{ background:#1f252b; color:#fff; border-left:5px solid {ACCENT}; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background:#232a31; border:1px solid #39424b;
               border-radius:10px; padding:8px 10px; min-height:30px; }}
QCheckBox {{ spacing:12px; padding:6px 0; }}
QCheckBox::indicator {{ width:30px; height:30px; border-radius:8px; border:2px solid #5b6670;
               background:#232a31; }}
QCheckBox::indicator:checked {{ background:{ACCENT}; border-color:{ACCENT}; image:url({CHECK}); }}
QTableWidget {{ background:#1a1f24; gridline-color:#2b333b; border:none; border-radius:10px;
               selection-background-color:#5a2226; }}
QHeaderView::section {{ background:#232a31; color:#9aa4ae; border:none; padding:8px; }}
QScrollArea {{ border:none; }}
QSlider::groove:horizontal {{ height:8px; background:#2b333b; border-radius:4px; }}
QSlider::handle:horizontal {{ background:{ACCENT}; width:30px; height:30px; margin:-11px 0;
               border-radius:15px; }}
"""


def label(text, name=None, wrap=True):
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    lb.setTextFormat(Qt.TextFormat.RichText)
    lb.setOpenExternalLinks(True)
    return lb


def button(text, name=None, slot=None):
    b = QPushButton(text)
    if name:
        b.setObjectName(name)
    if slot:
        b.clicked.connect(slot)
    return b


def card(name="card"):
    f = QFrame()
    f.setObjectName(name)
    lay = QVBoxLayout(f)
    lay.setContentsMargins(22, 18, 22, 18)
    lay.setSpacing(8)
    return f, lay


def touch_scroll(area):
    """指（とマウスのドラッグ）でなぞってスクロールできるようにする"""
    vp = area.viewport()
    QScroller.grabGesture(vp, QScroller.ScrollerGestureType.LeftMouseButtonGesture)
    sc = QScroller.scroller(vp)
    props = sc.scrollerProperties()
    off = QScrollerProperties.OvershootPolicy.OvershootAlwaysOff
    props.setScrollMetric(QScrollerProperties.ScrollMetric.HorizontalOvershootPolicy, off)
    props.setScrollMetric(QScrollerProperties.ScrollMetric.VerticalOvershootPolicy, off)
    props.setScrollMetric(QScrollerProperties.ScrollMetric.DragStartDistance, 0.004)
    sc.setScrollerProperties(props)
    return area


def scroll_page(inner):
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    sa.setWidget(inner)
    return touch_scroll(sa)


def no_gps_help_html(link_error=""):
    extra = f"<br><span style='color:#ffb3b6'>※ {link_error}</span>" if link_error else ""
    return (
        "<b>現在地が取得できていません。</b>次のどちらかで GPS をつないでください。"
        "<ol style='margin-top:6px'>"
        "<li><b>GPS 受信機をつなぐ</b>：USB の GPS 受信機を挿すと自動で使います"
        "（gpsd が必要です）。</li>"
        "<li><b>Android スマホとつなぐ</b>：スマホに <b>Motivnavi Link</b> を入れて"
        "この端末を登録し、Bluetooth で接続すると自動で位置が届きます。"
        "Motivnavi Link は右の QR コードから入手できます。</li>"
        f"</ol>{extra}")


# ====================================================================== ようこそ
class WelcomePage(QWidget):
    finished = pyqtSignal()
    download = pyqtSignal()

    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(36, 30, 36, 30)
        v.setSpacing(14)
        head = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(QIcon.fromTheme("linux-radar", ctl.app_icon).pixmap(96, 96))
        head.addWidget(icon)
        t = QVBoxLayout()
        t.addWidget(label(f"{APP_NAME} へようこそ", "h1"))
        t.addWidget(label("オービス（自動速度取締機）と取締りスポットに近づくと、"
                          "音と画面でお知らせするアプリです。", "muted"))
        head.addLayout(t, 1)
        v.addLayout(head)

        c, cl = card()
        cl.addWidget(label("できること", "h2"))
        cl.addWidget(label(
            "<ul style='margin:0'>"
            "<li><b>アプリを開いていなくても見張ります</b>：Motivnavi OS の起動と同時に裏で動き、"
            "Android Auto などを全画面で使っていても警告を上に表示します。</li>"
            "<li><b>1.5km 手前から判定</b>し、<b>1km・500m・200m・通過時</b>に音と画面でお知らせ。"
            "画面には GPS から求めた<b>今の速度</b>も大きく表示します。</li>"
            "<li><b>進行方向の前にあるものだけ</b>を対象にするので、"
            "反対車線や横道のオービスでの誤報を減らせます。</li>"
            "<li><b>オービス情報は自分で追加・編集・削除</b>できます（この端末内の JSON に保存）。"
            "最初の情報は OpenStreetMap から無料で取得します。</li>"
            "<li><b>警告音は好きな mp3 に変更</b>でき、距離ごとにオン・オフできます。</li>"
            "</ul>"))
        v.addWidget(c)

        c, cl = card()
        cl.addWidget(label("GPS のつなぎ方", "h2"))
        cl.addWidget(label(
            "この端末に GPS が無くても使えます。次のどちらかを用意してください。"
            "<ul style='margin:0'>"
            "<li><b>USB の GPS 受信機</b>：挿すだけ（gpsd 経由で自動認識）。</li>"
            "<li><b>Android スマホ＋Motivnavi Link</b>：スマホで一度設定すれば、"
            "この端末と Bluetooth でつながるたびに自動で位置を送ってくれます。</li></ul>"))
        v.addWidget(c)

        c, cl = card()
        cl.addWidget(label("オービス情報を用意する", "h2"))
        self.data_label = label("", "muted")
        cl.addWidget(self.data_label)
        row = QHBoxLayout()
        self.dl_btn = button("OpenStreetMap から取得する", None, self.download.emit)
        row.addWidget(self.dl_btn)
        row.addStretch(1)
        cl.addLayout(row)
        v.addWidget(c)

        v.addWidget(label("※ 登録されていないオービスや、撤去済みのものが含まれることがあります。"
                          "警告はあくまで補助です。制限速度を守って安全運転してください。", "muted"))
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("はじめる", "primary", self.finished.emit))
        v.addLayout(row)
        v.addStretch(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))
        self.refresh()

    def refresh(self):
        osm_n, user_n = self.ctl.store.counts()
        ts = self.ctl.store.meta.get("osm_timestamp")
        if osm_n:
            self.data_label.setText(f"取得済み：OpenStreetMap から {osm_n} 件"
                                    + (f"（{ts[:10]} 時点）" if ts else "")
                                    + (f"、自分で追加 {user_n} 件" if user_n else "")
                                    + "。あとから「オービス」画面で更新もできます。")
        else:
            self.data_label.setText("まだオービス情報がありません。インターネットにつながった状態で"
                                    "下のボタンを押すと、日本国内の固定オービスの位置を取得します。")


# ====================================================================== 状態
class StatusPage(QWidget):
    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(30, 26, 30, 26)
        v.setSpacing(14)
        v.addWidget(label("状態", "h1"))

        self.help_card, hl = card("warn")
        hrow = QHBoxLayout()
        hrow.setSpacing(20)
        self.help_label = label("")
        hrow.addWidget(self.help_label, 1)
        if LINK_QR.is_file():
            qbox = QVBoxLayout()
            qbox.setSpacing(4)
            qr = QLabel()
            qr.setPixmap(QPixmap(str(LINK_QR)).scaled(
                170, 170, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.FastTransformation))
            qr.setStyleSheet("background:#ffffff; border-radius:10px; padding:6px;")
            qbox.addWidget(qr, 0, Qt.AlignmentFlag.AlignHCenter)
            cap = label("スマホで読み取って<br>Motivnavi Link を入手", "muted")
            cap.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            qbox.addWidget(cap)
            qbox.addStretch(1)
            hrow.addLayout(qbox)
        hl.addLayout(hrow)
        v.addWidget(self.help_card)

        grid = QGridLayout()
        grid.setSpacing(14)
        c, cl = card()
        cl.addWidget(label("現在の速度", "muted"))
        self.speed = label("--", "big")
        cl.addWidget(self.speed)
        cl.addWidget(label("km/h", "muted"))
        grid.addWidget(c, 0, 0)
        c, cl = card()
        cl.addWidget(label("GPS", "muted"))
        self.gps = label("")
        cl.addWidget(self.gps)
        cl.addStretch(1)
        grid.addWidget(c, 0, 1)
        c, cl = card()
        cl.addWidget(label("前方のオービス", "muted"))
        self.ahead = label("")
        cl.addWidget(self.ahead)
        grid.addWidget(c, 1, 0, 1, 2)
        v.addLayout(grid)

        c, cl = card()
        cl.addWidget(label("見張り", "muted"))
        self.watch = label("")
        cl.addWidget(self.watch)
        row = QHBoxLayout()
        row.addWidget(button("テスト警告を表示", None, ctl.test_alert))
        row.addStretch(1)
        cl.addLayout(row)
        v.addWidget(c)
        v.addStretch(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))
        self.refresh()

    def refresh(self):
        ctl = self.ctl
        has = ctl.gps.has_fix()
        self.help_card.setVisible(not has)
        self.help_label.setText(no_gps_help_html(ctl.gps.link.error))
        links = ctl.gps.link_devices()
        if has:
            fx = ctl.gps.last_fix
            self.gps.setText(f"<b>受信中</b><br>{ctl.gps.source_label()}<br>"
                             f"<span style='color:#9aa4ae'>{fx.lat:.5f}, {fx.lon:.5f}</span>")
            sp = ctl.engine.speed
            self.speed.setText("--" if sp is None else f"{sp * 3.6:.0f}")
            na = ctl.engine.nearest_ahead(fx)
            if na:
                cam, d = na
                self.ahead.setText(f"<b>{fmt_distance(d)}</b>　{cam.get('name') or KINDS.get(cam.get('kind'), '')}")
            else:
                self.ahead.setText("5km 以内にはありません")
        else:
            self.gps.setText("<b style='color:#ff8a8f'>未接続</b>"
                             + (f"<br>Bluetooth 接続中：{', '.join(links)}（位置待ち）" if links else ""))
            self.speed.setText("--")
            self.ahead.setText("現在地が分かると表示します")
        n = len(ctl.engine.cameras)
        on = [t for k, _, t in STAGES if ctl.settings.alert_on(k)]
        if ctl.settings.alert_on(PASS_KEY):
            on.append("通過時")
        self.watch.setText(f"登録 {n} 件を見張っています（ウィンドウを閉じても裏で動き続けます）<br>"
                           f"警告：{'・'.join(on) if on else 'すべてオフ'}")


# ====================================================================== オービス編集
class CameraDialog(QDialog):
    def __init__(self, ctl, cam, parent=None):
        super().__init__(parent)
        self.ctl = ctl
        self.setWindowTitle("オービスを編集" if cam.get("lat") else "オービスを追加")
        self.setMinimumWidth(560)
        f = QFormLayout(self)
        f.setVerticalSpacing(12)
        self.name = QLineEdit(cam.get("name") or "")
        self.name.setPlaceholderText("例：首都高 湾岸線 上り 有明付近")
        f.addRow("名前", self.name)
        self.kind = QComboBox()
        for k, t in KINDS.items():
            self.kind.addItem(t, k)
        self.kind.setCurrentIndex(max(0, self.kind.findData(cam.get("kind") or "fixed")))
        f.addRow("種類", self.kind)
        self.lat = QDoubleSpinBox(decimals=6, minimum=20, maximum=46, value=cam.get("lat") or 35.68)
        self.lon = QDoubleSpinBox(decimals=6, minimum=122, maximum=154, value=cam.get("lon") or 139.76)
        here = button("現在地を入れる", None, self.use_here)
        row = QHBoxLayout()
        row.addWidget(self.lat)
        row.addWidget(self.lon)
        row.addWidget(here)
        f.addRow("緯度・経度", row)
        self.direction = QSpinBox(minimum=-1, maximum=359, suffix="°")
        self.direction.setSpecialValueText("指定しない")
        d = cam.get("direction")
        self.direction.setValue(-1 if d is None else int(round(d)) % 360)
        heading = button("今の進行方向", None, self.use_heading)
        row = QHBoxLayout()
        row.addWidget(self.direction, 1)
        row.addWidget(heading)
        f.addRow("取り締まる向き", row)
        f.addRow("", label("北=0°・東=90°・南=180°・西=270°。指定すると反対向きでは鳴りません。", "muted"))
        self.limit = QSpinBox(minimum=0, maximum=200, singleStep=10, suffix=" km/h")
        self.limit.setSpecialValueText("不明")
        self.limit.setValue(int(cam.get("limit") or 0))
        f.addRow("制限速度", self.limit)
        self.memo = QLineEdit(cam.get("memo") or "")
        f.addRow("メモ", self.memo)
        self.enabled = QCheckBox("このオービスで警告する")
        self.enabled.setChecked(cam.get("enabled", True))
        f.addRow("", self.enabled)
        if cam.get("source") == "osm":
            f.addRow("", label("OpenStreetMap から取得したデータです。編集すると、"
                               "次に OSM から更新しても上書きされなくなります。", "muted"))
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save |
                              QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Save).setText("保存")
        bb.button(QDialogButtonBox.StandardButton.Save).setObjectName("primary")
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("キャンセル")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def use_here(self):
        if not self.ctl.gps.has_fix():
            QMessageBox.information(self, APP_NAME, "現在地が取得できていません。")
            return
        fx = self.ctl.gps.last_fix
        self.lat.setValue(fx.lat)
        self.lon.setValue(fx.lon)

    def use_heading(self):
        h = self.ctl.engine.heading
        if h is None:
            QMessageBox.information(self, APP_NAME, "進行方向は走行中（約10km/h 以上）に分かります。")
            return
        self.direction.setValue(int(round(h)) % 360)

    def values(self):
        return {
            "name": self.name.text().strip(),
            "kind": self.kind.currentData(),
            "lat": round(self.lat.value(), 7),
            "lon": round(self.lon.value(), 7),
            "direction": None if self.direction.value() < 0 else float(self.direction.value()),
            "limit": self.limit.value() or None,
            "memo": self.memo.text().strip(),
            "enabled": self.enabled.isChecked(),
        }


class OsmWorker(QObject):
    progress = pyqtSignal(str)
    done = pyqtSignal(object, str)

    def run(self):
        try:
            self.done.emit(osm.fetch(self.progress.emit), "")
        except Exception as e:  # noqa: BLE001
            self.done.emit(None, str(e))


def dir_text(cam):
    if cam.get("direction") is not None:
        names = ["北", "北東", "東", "南東", "南", "南西", "西", "北西"]
        return names[int((cam["direction"] + 22.5) % 360 // 45)] + "向き"
    if cam.get("axis") is not None:
        return "道路沿い"
    return "—"


class CamerasPage(QWidget):
    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        v = QVBoxLayout(self)
        v.setContentsMargins(30, 26, 30, 20)
        v.setSpacing(10)
        top = QHBoxLayout()
        top.addWidget(label("オービス", "h1"), 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("名前・メモで検索")
        self.search.textChanged.connect(self.refresh)
        top.addWidget(self.search, 1)
        v.addLayout(top)
        self.info = label("", "muted")
        v.addWidget(self.info)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["名前", "種類", "向き", "制限", "出典"])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(48)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for i in range(1, 5):
            hh.setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.doubleClicked.connect(self.edit)
        touch_scroll(self.table)
        v.addWidget(self.table, 1)

        row = QHBoxLayout()
        row.addWidget(button("＋ 追加", "primary", self.add))
        row.addWidget(button("現在地で追加", None, self.add_here))
        row.addWidget(button("編集", None, self.edit))
        row.addWidget(button("削除", "danger", self.delete))
        row.addWidget(button("地図で見る", None, self.open_map))
        row.addStretch(1)
        v.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(button("インポート", None, self.import_file))
        row.addWidget(button("エクスポート", None, self.export_file))
        row.addStretch(1)
        self.osm_btn = button("OSM から更新", None, self.update_osm)
        row.addWidget(self.osm_btn)
        v.addLayout(row)
        v.addWidget(label("OSM 由来のデータ：© <a style='color:#9ad' href='https://www.openstreetmap.org/copyright'>"
                          "OpenStreetMap contributors</a>（ODbL）", "muted"))
        self.thread = None
        self.refresh()

    def _selected(self):
        r = self.table.currentRow()
        if r < 0:
            return None
        it = self.table.item(r, 0)
        return self.ctl.store.get(it.data(Qt.ItemDataRole.UserRole)) if it else None

    def refresh(self):
        q = self.search.text().strip().lower()
        cams = [c for c in self.ctl.store.cameras
                if not q or q in (c.get("name") or "").lower() or q in (c.get("memo") or "").lower()]
        cams.sort(key=lambda c: (c.get("source") != "user", c.get("name") or "~"))
        self.table.setRowCount(len(cams))
        for r, c in enumerate(cams):
            name = c.get("name") or f"（名前なし）{c['lat']:.4f}, {c['lon']:.4f}"
            if not c.get("enabled", True):
                name = "［オフ］" + name
            vals = [name, KINDS.get(c.get("kind"), ""), dir_text(c),
                    f"{c['limit']}" if c.get("limit") else "—",
                    {"osm": "OSM", "user": "自分"}.get(c.get("source"), "") +
                    ("（編集済）" if c.get("edited") else "")]
            for i, val in enumerate(vals):
                it = QTableWidgetItem(val)
                if i == 0:
                    it.setData(Qt.ItemDataRole.UserRole, c["id"])
                self.table.setItem(r, i, it)
        osm_n, user_n = self.ctl.store.counts()
        ts = self.ctl.store.meta.get("osm_timestamp")
        self.info.setText(f"全 {osm_n + user_n} 件（OSM {osm_n} 件・自分で追加 {user_n} 件）"
                          + (f"　OSM データ時点：{ts[:10]}" if ts else "")
                          + "　ダブルタップで編集")

    def _changed(self):
        self.ctl.cameras_changed()
        self.refresh()

    def add(self, here=False):
        cam = store.new_camera(lat=0, lon=0)
        if here and self.ctl.gps.has_fix():
            fx = self.ctl.gps.last_fix
            cam.update(lat=fx.lat, lon=fx.lon)
            if self.ctl.engine.heading is not None:
                cam["direction"] = round(self.ctl.engine.heading)
        elif here:
            QMessageBox.information(self, APP_NAME, "現在地が取得できていません。")
            return
        dlg = CameraDialog(self.ctl, cam, self)
        if dlg.exec():
            cam.update(dlg.values())
            self.ctl.store.add(cam)
            self._changed()

    def add_here(self):
        self.add(here=True)

    def edit(self, *_):
        cam = self._selected()
        if not cam:
            return
        dlg = CameraDialog(self.ctl, cam, self)
        if dlg.exec():
            self.ctl.store.update(cam["id"], **dlg.values())
            self._changed()

    def delete(self):
        cam = self._selected()
        if not cam:
            return
        name = cam.get("name") or "このオービス"
        if QMessageBox.question(self, APP_NAME, f"「{name}」を削除しますか？") \
                == QMessageBox.StandardButton.Yes:
            self.ctl.store.delete(cam["id"])
            self._changed()

    def open_map(self):
        cam = self._selected()
        if cam:
            webbrowser.open(f"https://www.openstreetmap.org/?mlat={cam['lat']}&mlon={cam['lon']}"
                            f"#map=18/{cam['lat']}/{cam['lon']}")

    # -- インポート・エクスポート
    def _ask(self, title, text, choices):
        """choices: [(ボタンの文字, 値)]。キャンセルなら None"""
        box = QMessageBox(self)
        box.setWindowTitle(APP_NAME)
        box.setText(title)
        box.setInformativeText(text)
        btns = {}
        for label_text, value in choices:
            btns[box.addButton(label_text, QMessageBox.ButtonRole.AcceptRole)] = value
        box.addButton("キャンセル", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return btns.get(box.clickedButton())

    def _start_dir(self):
        for d in ("Documents", "ドキュメント"):
            if (Path.home() / d).is_dir():
                return Path.home() / d
        return Path.home()

    def import_file(self):
        f, _ = QFileDialog.getOpenFileName(
            self, "オービス情報を読み込む", str(self._start_dir()),
            "オービス情報 (*.json *.geojson *.csv);;すべてのファイル (*)")
        if not f:
            return
        try:
            cams = transfer.read(f)
        except (transfer.ImportError_, OSError) as e:
            QMessageBox.warning(self, APP_NAME, f"読み込めませんでした。\n{e}")
            return
        mode = self._ask(
            f"{Path(f).name} から {len(cams)} 件を読み込みます。",
            "「追加」は今の情報に足します（同じ場所・同じ向きのものは飛ばします）。\n"
            "「置き換え」は今の情報をすべて消して、読み込んだ内容だけにします。",
            [("追加する", "add"), ("置き換える", "replace")])
        if not mode:
            return
        if mode == "replace" and QMessageBox.question(
                self, APP_NAME, f"今登録されている {len(self.ctl.store.cameras)} 件をすべて置き換えます。よろしいですか？") \
                != QMessageBox.StandardButton.Yes:
            return
        added, skipped = self.ctl.store.import_cameras(cams, replace=(mode == "replace"))
        self._changed()
        QMessageBox.information(self, APP_NAME, f"{added} 件を取り込みました。"
                                + (f"\n（すでにある {skipped} 件は飛ばしました）" if skipped else ""))

    def export_file(self):
        s = self.ctl.store
        own = s.own_cameras()
        if not s.cameras:
            QMessageBox.information(self, APP_NAME, "書き出すオービス情報がありません。")
            return
        scope = self._ask("どのオービス情報を書き出しますか？",
                          "「自分の分だけ」は、自分で追加・編集したものだけを書き出します。\n"
                          "ほかの Motivnavi OS 端末に渡すときに便利です。",
                          [(f"すべて（{len(s.cameras)} 件）", "all"),
                           (f"自分の分だけ（{len(own)} 件）", "own")])
        if not scope:
            return
        cams = s.cameras if scope == "all" else own
        if not cams:
            QMessageBox.information(self, APP_NAME, "自分で追加・編集したものはまだありません。")
            return
        name = f"レー探_オービス_{time.strftime('%Y%m%d')}.json"
        f, flt = QFileDialog.getSaveFileName(
            self, "オービス情報を書き出す", str(self._start_dir() / name),
            "JSON（レー探どうしでやり取り） (*.json);;CSV（Excel などで編集） (*.csv)")
        if not f:
            return
        p = Path(f)
        want = ".csv" if flt.startswith("CSV") else ".json"
        if p.suffix.lower() not in (".json", ".csv"):
            p = p.with_suffix(want)
        try:
            n = transfer.export(p, cams, s.meta.get("osm_timestamp"))
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"書き出せませんでした。\n{e}")
            return
        QMessageBox.information(self, APP_NAME, f"{n} 件を書き出しました。\n{p}"
                                + ("\n\nOSM 由来のデータを含むため、配るときは"
                                   "「© OpenStreetMap contributors（ODbL）」の表記を残してください。"
                                   if any(c.get("source") == "osm" for c in cams) else ""))

    # -- OSM
    def update_osm(self):
        if self.thread:
            return
        self.osm_btn.setEnabled(False)
        self.ctl.osm_busy(True)
        self.thread = QThread(self)
        self.worker = OsmWorker()
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.progress.connect(self.info.setText)
        self.worker.done.connect(self._osm_done)
        self.thread.start()

    def _osm_done(self, data, err):
        self.thread.quit()
        self.thread.wait()
        self.thread = None
        self.osm_btn.setEnabled(True)
        self.ctl.osm_busy(False)
        if data is None:
            QMessageBox.warning(self, APP_NAME, "OpenStreetMap から取得できませんでした。\n"
                                "インターネット接続を確認して、少し時間をおいて試してください。\n\n" + err)
            self.refresh()
            return
        added, removed = self.ctl.store.merge_osm(data)
        self._changed()
        QMessageBox.information(self, APP_NAME, f"OpenStreetMap から {len(data['cameras'])} 件を取得しました。\n"
                                f"新規 {added} 件・消えたもの {removed} 件"
                                "（自分で追加・編集したものはそのまま残しています）")


# ====================================================================== 設定
AUTOSTART_NAME = "xyz.enoki.motivnavi.radar-autostart.desktop"


def autostart_enabled():
    user = Path.home() / ".config/autostart" / AUTOSTART_NAME
    if user.exists():
        return "Hidden=true" not in user.read_text(errors="ignore")
    return Path("/etc/xdg/autostart", AUTOSTART_NAME).exists()


def set_autostart(on):
    d = Path.home() / ".config/autostart"
    d.mkdir(parents=True, exist_ok=True)
    f = d / AUTOSTART_NAME
    system = Path("/etc/xdg/autostart", AUTOSTART_NAME)
    if on and system.exists():
        f.unlink(missing_ok=True)
        return
    f.write_text("[Desktop Entry]\nType=Application\nName=Linux Radar\nName[ja]=レー探\n"
                 "Exec=linux-radar --background\nIcon=linux-radar\n"
                 "X-KDE-autostart-phase=2\n" + ("" if on else "Hidden=true\n"))


class SettingsPage(QWidget):
    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        s = ctl.settings
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(30, 26, 30, 26)
        v.setSpacing(14)
        v.addWidget(label("設定", "h1"))

        c, cl = card()
        cl.addWidget(label("警告するタイミング", "h2"))
        cl.addWidget(label(f"オービスの {s['start_distance'] / 1000:.1f}km 手前から判定を始めます。"
                           "オフにした距離では、音も画面も出しません。", "muted"))
        for key, _, text in STAGES + [(PASS_KEY, 0, "通過したとき")]:
            cb = QCheckBox(text if key == PASS_KEY else f"{text}（残り {text[:-1]}）")
            cb.setChecked(s.alert_on(key))
            cb.toggled.connect(lambda on, k=key: (s.set_alert(k, on), ctl.refresh_window()))
            cl.addWidget(cb)
        v.addWidget(c)

        c, cl = card()
        cl.addWidget(label("警告音", "h2"))
        cl.addWidget(label("すべての警告で、最初にこの音を鳴らし、続けて残り距離を読み上げます。", "muted"))
        self.sound_label = label("")
        cl.addWidget(self.sound_label)
        row = QHBoxLayout()
        row.addWidget(button("mp3 を選ぶ", None, self.pick_sound))
        row.addWidget(button("既定の音に戻す", None, self.reset_sound))
        row.addWidget(button("▶ 試聴", None, lambda: ctl.player.play_alert("500")))
        row.addStretch(1)
        cl.addLayout(row)
        cb = QCheckBox("残り距離を読み上げる")
        cb.setChecked(s["voice_enabled"])
        cb.toggled.connect(lambda on: s.__setitem__("voice_enabled", on))
        cl.addWidget(cb)
        row = QHBoxLayout()
        # スクロールの中でも指で確実に操作できるよう、スライダーではなく −／＋ ボタンにする
        row.addWidget(QLabel("音量"))
        self.vol_label = QLabel(f"{int(s['volume'])}%")
        self.vol_label.setMinimumWidth(70)
        self.vol_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.vol_label.setObjectName("h2")

        def step(d):
            s["volume"] = max(0, min(100, int(s["volume"]) + d))
            self.vol_label.setText(f"{s['volume']}%")
        minus = button("－", None, lambda: step(-10))
        plus = button("＋", None, lambda: step(10))
        for b in (minus, plus):
            b.setFixedWidth(72)
        row.addWidget(minus)
        row.addWidget(self.vol_label)
        row.addWidget(plus)
        row.addStretch(1)
        cl.addLayout(row)
        v.addWidget(c)

        c, cl = card()
        cl.addWidget(label("誤報を減らす", "h2"))
        cb = QCheckBox("進行方向の前方にあるオービスだけ警告する（おすすめ）")
        cb.setChecked(s["front_filter"])
        cb.toggled.connect(lambda on: s.__setitem__("front_filter", on))
        cl.addWidget(cb)
        cl.addWidget(label("オフにすると、近づいているものはすべて対象になります。"
                           "取り締まる向きが登録されたオービスは、向きが合うときだけ鳴ります。", "muted"))
        v.addWidget(c)

        c, cl = card()
        cl.addWidget(label("起動", "h2"))
        cb = QCheckBox("ログインしたら自動で見張りを始める")
        cb.setChecked(autostart_enabled())
        cb.toggled.connect(set_autostart)
        cl.addWidget(cb)
        v.addWidget(c)
        v.addStretch(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))
        self.refresh()

    def refresh(self):
        p = self.ctl.settings["prefix_sound"]
        if p and Path(p).is_file():
            self.sound_label.setText(f"いまの音：<b>{Path(p).name}</b>")
        else:
            self.sound_label.setText("いまの音：<b>既定の音</b>")

    def pick_sound(self):
        start = str(Path.home() / "Music") if (Path.home() / "Music").is_dir() else str(Path.home())
        f, _ = QFileDialog.getOpenFileName(self, "警告音（mp3）を選ぶ", start, "MP3 (*.mp3)")
        if f:
            self.ctl.settings["prefix_sound"] = f
            self.refresh()
            self.ctl.player.play_files([f])

    def reset_sound(self):
        self.ctl.settings["prefix_sound"] = ""
        self.refresh()


# ====================================================================== このアプリについて
class AboutPage(QWidget):
    def __init__(self, ctl, show_welcome):
        super().__init__()
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(30, 26, 30, 26)
        v.setSpacing(12)
        v.addWidget(label(APP_NAME, "h1"))
        v.addWidget(label(f"Linux Radar（xyz.enoki.motivnavi.radar）　バージョン {ctl.version}", "muted"))
        v.addWidget(label("Motivnavi OS 用のオービス・取締りスポット警報アプリ。<br>"
                          "製作：エノキ電気 ENOKI ELECTRONICS（<a style='color:#9ad' href='https://enoki.xyz'>"
                          "https://enoki.xyz</a>）"))
        c, cl = card()
        cl.addWidget(label("データと素材", "h2"))
        cl.addWidget(label(
            "・オービスの位置：© <a style='color:#9ad' href='https://www.openstreetmap.org/copyright'>"
            "OpenStreetMap contributors</a>（Open Database License 1.0）。"
            "この端末の ~/.local/share/linux-radar/cameras.json に保存しています。<br>"
            "・距離の読み上げ音声：Open JTalk と HTS voice “Mei”"
            "（© 名古屋工業大学, MMDAgent Project Team, CC BY 3.0）で作成。<br>"
            "・残り距離の音声は ~/.local/share/linux-radar/voice/ に 1000.mp3・500.mp3・"
            "200.mp3・pass.mp3 を置くと差し替えられます。"))
        v.addWidget(c)
        v.addWidget(label("※ 警告はあくまで補助です。制限速度を守って安全運転してください。", "muted"))
        row = QHBoxLayout()
        row.addWidget(button("ようこそ画面をもう一度見る", None, show_welcome))
        row.addStretch(1)
        v.addLayout(row)
        v.addStretch(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))


# ====================================================================== メインウィンドウ
class MainWindow(QMainWindow):
    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(ctl.app_icon)
        self.resize(1100, 720)
        self.setStyleSheet(STYLE)

        self.stack = QStackedWidget()
        self.welcome = WelcomePage(ctl)
        self.welcome.finished.connect(self.finish_welcome)
        self.welcome.download.connect(self.download_from_welcome)
        self.status = StatusPage(ctl)
        self.cameras = CamerasPage(ctl)
        self.settings_page = SettingsPage(ctl)
        self.about = AboutPage(ctl, self.show_welcome)

        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setFixedWidth(200)
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.pages = [("状態", self.status), ("オービス", self.cameras),
                      ("設定", self.settings_page), ("アプリ情報", self.about)]
        for title, page in self.pages:
            self.nav.addItem(QListWidgetItem(title))
            self.stack.addWidget(page)
        self.stack.addWidget(self.welcome)
        self.nav.currentRowChanged.connect(self._go)

        body = QWidget()
        h = QHBoxLayout(body)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addWidget(self.nav)
        h.addWidget(self.stack, 1)
        self.setCentralWidget(body)

        if ctl.settings["welcome_done"]:
            self.nav.setCurrentRow(0)
        else:
            self.show_welcome()
        self.timer = QTimer(self, interval=1000, timeout=self.refresh_live)
        self.timer.start()

    def _go(self, row):
        if row >= 0:
            self.nav.show()
            self.stack.setCurrentWidget(self.pages[row][1])
            self.refresh()

    def show_welcome(self):
        self.welcome.refresh()
        self.nav.hide()
        self.stack.setCurrentWidget(self.welcome)

    def finish_welcome(self):
        self.ctl.settings["welcome_done"] = True
        self.nav.setCurrentRow(-1)
        self.nav.setCurrentRow(0)

    def download_from_welcome(self):
        self.welcome.dl_btn.setEnabled(False)
        self.welcome.data_label.setText("取得しています…（1分ほどかかることがあります）")
        self.cameras.update_osm()
        self.cameras.worker.progress.connect(self.welcome.data_label.setText)
        self.cameras.worker.done.connect(lambda *_: (self.welcome.dl_btn.setEnabled(True),
                                                     self.welcome.refresh()))

    def refresh(self):
        self.status.refresh()
        self.cameras.refresh()
        self.settings_page.refresh()

    def refresh_live(self):
        if self.isVisible() and self.stack.currentWidget() is self.status:
            self.status.refresh()

    def closeEvent(self, e):
        # ウィンドウを閉じても見張りは続ける
        e.ignore()
        self.hide()
