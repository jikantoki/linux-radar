"""画面（ようこそ・状態・オービス一覧と編集・地図・設定・このアプリについて）"""
import os
import time
from pathlib import Path

from PyQt6.QtCore import (QAbstractTableModel, QModelIndex, QObject, QProcess, Qt, QThread, QTimer, QUrl,
                          pyqtSignal)
from PyQt6.QtGui import QDesktopServices, QIcon, QPixmap
from PyQt6.QtWidgets import (QAbstractItemView, QButtonGroup, QScroller, QScrollerProperties, QCheckBox, QComboBox, QDialog,
                             QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
                             QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                             QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
                             QPushButton, QScrollArea, QSpinBox, QStackedWidget, QTableView,
                             QVBoxLayout, QWidget)

from . import bt, osm, store, transfer
from .mapview import MapWidget
from .overlay import fmt_distance
from .store import KINDS, PASS_KEY, RULE_KINDS, RULE_MODES, STAGES, is_rule_kind

APP_NAME = "レー探"
ACCENT = "#e3262f"
CHECK = (store.ASSET_DIR / "ui" / "check.svg").as_posix()
# Motivnavi Link の入手先（APK の直接ダウンロード）。変えるときは tools/gen-qr.py で QR も作り直す
LINK_DOWNLOAD_URL = "https://github.com/jikantoki/motivnavi-link/raw/main/app-release.apk"
LINK_QR = store.ASSET_DIR / "ui" / "link-qr.png"
# 取締スポット一覧の Web 版（このリポジトリの web/ を公開したもの）
WEB_URL = "https://speed.enoki.xyz"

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
QFrame#wait {{ background:#33301c; border:2px solid #ffd23f; border-radius:16px; }}
QPushButton {{ background:#2b333b; border:none; border-radius:12px; padding:12px 18px;
               min-height:28px; font-weight:600; }}
QPushButton:pressed {{ background:#3a444e; }}
QPushButton:disabled {{ color:#6b747c; }}
QPushButton#primary {{ background:{ACCENT}; color:#fff; }}
QPushButton#primary:pressed {{ background:#b81d25; }}
QPushButton#danger {{ background:#4a2326; color:#ffb3b6; }}
QPushButton:checked {{ background:{ACCENT}; color:#fff; }}
QListWidget#nav {{ background:#101316; border:none; font-size:19px; outline:0; }}
QListWidget#nav::item {{ padding:18px 16px; border-left:5px solid transparent; }}
QListWidget#nav::item:selected {{ background:#1f252b; color:#fff; border-left:5px solid {ACCENT}; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background:#232a31; border:1px solid #39424b;
               border-radius:10px; padding:8px 10px; min-height:30px; }}
QCheckBox {{ spacing:12px; padding:6px 0; }}
QCheckBox::indicator {{ width:30px; height:30px; border-radius:8px; border:2px solid #5b6670;
               background:#232a31; }}
QCheckBox::indicator:checked {{ background:{ACCENT}; border-color:{ACCENT}; image:url({CHECK}); }}
QTableView {{ background:#1a1f24; gridline-color:#2b333b; border:none; border-radius:10px;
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


def link_waiting_html(names):
    """スマホと Bluetooth でつながっているが、まだ位置が届いていないとき"""
    return (
        f"<b>スマホ（{'・'.join(names)}）と通信できています。位置情報を取得中です。</b>"
        "<p style='margin-top:6px'>スマホが現在地をつかむと、自動で見張りを始めます。"
        "屋内や屋根の下、走り出した直後は、つかむまでに時間がかかることがあります。</p>"
        "<p style='color:#c9c3a0'>しばらく待っても変わらないときは、スマホの位置情報がオンになっているか、"
        "Motivnavi Link の位置情報の権限が「常に許可」になっているかを確かめてください。</p>")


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
            "<li><b>オービス情報は最初から入っています</b>（OpenStreetMap のデータを同梱）。"
            "一覧や地図から自分で追加・編集・削除もできます（この端末内の JSON に保存）。</li>"
            "<li><b>警告音は好きな mp3 に変更</b>でき、距離ごとにオン・オフできます。</li>"
            "<li><b>信号無視・一時停止などの取締り</b>も 200m 手前でお知らせ。"
            "種類ごとに 警報／表示のみ／オフ を選べます。</li>"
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
        cl.addWidget(label("オービス情報", "h2"))
        self.data_label = label("", "muted")
        cl.addWidget(self.data_label)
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
            pre_n = self.ctl.store.preset_count()
            self.data_label.setText(f"日本国内のオービス {osm_n + pre_n} 件を登録済みです"
                                    + (f"（OpenStreetMap {ts[:10]} 時点"
                                       + (f"・独自に調べた {pre_n} 件を含む" if pre_n else "") + "）" if ts else "")
                                    + (f"。自分で追加したもの {user_n} 件" if user_n else "")
                                    + "。そのまま使えます。")
        else:
            self.data_label.setText("オービス情報がありません。「設定」画面の"
                                    "「OpenStreetMap から取り直す」で取得できます。")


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
        self.help_qr = []
        hrow = QHBoxLayout()
        hrow.setSpacing(20)
        hcol = QVBoxLayout()
        self.help_label = label("")
        hcol.addWidget(self.help_label)
        brow = QHBoxLayout()
        brow.addWidget(button("スマホ連携の設定を開く", "primary", lambda: ctl.open_page("スマホ連携")))
        brow.addStretch(1)
        hcol.addLayout(brow)
        hrow.addLayout(hcol, 1)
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
            self.help_qr = [qr, cap]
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
        links = ctl.gps.link_devices()
        self.help_card.setVisible(not has)
        # スマホとつながっていれば「通信できている・位置を取得中」、つながっていなければつなぎ方を出す
        waiting = bool(links)
        name = "wait" if waiting else "warn"
        if self.help_card.objectName() != name:
            self.help_card.setObjectName(name)
            self.help_card.style().unpolish(self.help_card)
            self.help_card.style().polish(self.help_card)
        for w in self.help_qr:
            w.setVisible(not waiting)
        self.help_label.setText(link_waiting_html(links) if waiting else no_gps_help_html(ctl.gps.link.error))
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
            if links:
                self.gps.setText("<b style='color:#ffd23f'>位置情報を取得中</b>"
                                 f"<br>Bluetooth で通信中：{', '.join(links)}"
                                 "<br><span style='color:#9aa4ae'>スマホが現在地をつかむのを待っています</span>")
            else:
                self.gps.setText("<b style='color:#ff8a8f'>未接続</b>")
            self.speed.setText("--")
            self.ahead.setText("現在地が分かると表示します")
        n = len(ctl.engine.cameras)
        on = [t for k, _, t in STAGES if ctl.settings.alert_on(k)]
        if ctl.settings.alert_on(PASS_KEY):
            on.append("通過時")
        rules = [f"{KINDS[k].removesuffix('取締')}（{RULE_MODES[ctl.settings.rule_mode(k)]}）" for k in RULE_KINDS]
        self.watch.setText(f"登録 {n} 件を見張っています（ウィンドウを閉じても裏で動き続けます）<br>"
                           f"速度の取締り：{'・'.join(on) if on else 'すべてオフ'}<br>"
                           f"速度に関係ない取締り（{int(ctl.settings['rule_distance'])}m 手前）：{'・'.join(rules)}")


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


class CameraTableModel(QAbstractTableModel):
    """オービス一覧の表のデータ。

    QTableWidget でセルを1つずつ作ると、列幅の自動調整がセルを足すたびに全行を測り直すため、
    250 件ほどでも Atom の端末では数十秒固まっていた。モデルなら表示する行だけを描くので軽い。"""
    HEADERS = ["名前", "種類", "向き", "制限", "出典"]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.ids = []
        self.rows = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.HEADERS)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and index.isValid():
            return self.rows[index.row()][index.column()]
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.HEADERS[section]
        return None

    def set_rows(self, ids, rows):
        """中身が変わったときだけ入れ替える（変わっていなければ選択もスクロール位置もそのまま）"""
        if ids == self.ids and rows == self.rows:
            return False
        self.beginResetModel()
        self.ids, self.rows = ids, rows
        self.endResetModel()
        return True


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
        # 1文字ごとに作り直さず、入力が止まってから絞り込む
        self._search_timer = QTimer(self, singleShot=True, interval=250, timeout=self.refresh)
        self.search.textChanged.connect(lambda *_: self._search_timer.start())
        top.addWidget(self.search, 1)
        v.addLayout(top)
        self.info = label("", "muted")
        v.addWidget(self.info)

        self.model = CameraTableModel(self)
        self.table = QTableView()
        self.table.setModel(self.model)
        vh = self.table.verticalHeader()
        vh.setVisible(False)
        vh.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)   # 行の高さは固定（測らない）
        vh.setDefaultSectionSize(48)
        self.table.setWordWrap(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for i in range(1, 5):
            hh.setSectionResizeMode(i, QHeaderView.ResizeMode.Fixed)  # 幅は中身が変わったときに1回だけ計算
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
        v.addLayout(row)
        v.addWidget(label("OSM 由来のデータ：© <a style='color:#9ad' href='https://www.openstreetmap.org/copyright'>"
                          "OpenStreetMap contributors</a>（ODbL）　"
                          f"Web 版の取締スポット一覧：<a style='color:#9ad' href='{WEB_URL}'>{WEB_URL.split('//')[1]}</a>",
                          "muted"))
        self.refresh()

    def _selected(self):
        idx = self.table.currentIndex()
        if not idx.isValid() or idx.row() >= len(self.model.ids):
            return None
        return self.ctl.store.get(self.model.ids[idx.row()])

    def _fit_columns(self):
        """種類・向き・制限・出典の列幅を、表示する文字から1回だけ計算する"""
        fm = self.table.fontMetrics()
        hfm = self.table.horizontalHeader().fontMetrics()
        for col in range(1, 5):
            texts = {r[col] for r in self.model.rows}
            w = max([hfm.horizontalAdvance(CameraTableModel.HEADERS[col])] +
                    [fm.horizontalAdvance(t) for t in texts])
            self.table.setColumnWidth(col, w + 36)

    def refresh(self):
        q = self.search.text().strip().lower()
        cams = [c for c in self.ctl.store.cameras
                if not q or q in (c.get("name") or "").lower() or q in (c.get("memo") or "").lower()]
        cams.sort(key=lambda c: (c.get("source") != "user", c.get("name") or "~"))
        ids, rows = [], []
        for c in cams:
            name = c.get("name") or f"（名前なし）{c['lat']:.4f}, {c['lon']:.4f}"
            if not c.get("enabled", True):
                name = "［オフ］" + name
            ids.append(c["id"])
            rows.append((name, KINDS.get(c.get("kind"), ""), dir_text(c),
                         f"{c['limit']}" if c.get("limit") else "—",
                         {"osm": "OSM", "user": "自分", "preset": "レー探"}.get(c.get("source"), "") +
                         ("（編集済）" if c.get("edited") else "")))
        selected = self._selected()
        if self.model.set_rows(ids, rows):
            self._fit_columns()
            # 選んでいたものがまだあれば、選んだままにする
            if selected and selected["id"] in ids:
                r = ids.index(selected["id"])
                self.table.selectRow(r)
                self.table.scrollTo(self.model.index(r, 0))
        osm_n, user_n = self.ctl.store.counts()
        ts = self.ctl.store.meta.get("osm_timestamp")
        pre_n = self.ctl.store.preset_count()
        self.info.setText(f"全 {len(self.ctl.store.cameras)} 件（OSM {osm_n} 件"
                          + (f"・レー探の独自追加 {pre_n} 件" if pre_n else "")
                          + f"・自分で追加 {user_n} 件）"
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
        self.ctl.open_page("地図")
        if cam and self.ctl.window is not None:
            self.ctl.window.map_page.focus(cam["id"])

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



# ====================================================================== 地図
class MapPage(QWidget):
    """オービスの位置と現在地を地図で表示。「編集」から追加・編集・移動・削除"""

    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self._placed = False
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 16, 20, 14)
        v.setSpacing(10)
        top = QHBoxLayout()
        top.addWidget(label("地図", "h1", wrap=False))
        self.info = label("", "muted")
        top.addWidget(self.info, 1)
        self.here_btn = button("◎ 現在地", None, self.go_here)
        self.here_btn.setCheckable(True)
        top.addWidget(self.here_btn)
        top.addWidget(button("全体を表示", None, self.show_all))
        self.edit_btn = button("✎ 編集", None, self.toggle_edit)
        self.edit_btn.setCheckable(True)
        top.addWidget(self.edit_btn)
        v.addLayout(top)

        self.map = MapWidget(lambda: self.ctl.store.cameras)
        self.map.camera_tapped.connect(lambda *_: self.update_panel())
        self.map.camera_moved.connect(self._dragged)
        self.map.view_changed.connect(lambda: self.here_btn.setChecked(self.map.follow))
        v.addWidget(self.map, 1)

        # 下のパネル：選んだオービスの情報と、編集の操作
        self.panel, pl = card()
        self.sel_label = label("")
        pl.addWidget(self.sel_label)
        row = QHBoxLayout()
        self.add_center_btn = button("＋ 十字の位置に追加", "primary", self.add_center)
        self.add_here_btn = button("現在地に追加", None, self.add_here)
        self.edit_cam_btn = button("編集", None, self.edit_selected)
        self.move_btn = button("十字の位置へ移動", None, self.move_selected)
        self.del_btn = button("削除", "danger", self.delete_selected)
        for b in (self.add_center_btn, self.add_here_btn, self.edit_cam_btn, self.move_btn, self.del_btn):
            row.addWidget(b)
        row.addStretch(1)
        pl.addLayout(row)
        v.addWidget(self.panel)
        self.refresh()

    # -------------------------------------------------- 表示
    def selected_cam(self):
        cam = self.ctl.store.get(self.map.selected) if self.map.selected else None
        if self.map.selected and not cam:
            self.map.select(None)
        return cam

    @staticmethod
    def cam_html(cam):
        name = cam.get("name") or f"（名前なし）{cam['lat']:.5f}, {cam['lon']:.5f}"
        rule = is_rule_kind(cam.get("kind"))
        parts = [KINDS.get(cam.get("kind"), ""), dir_text(cam),
                 "" if rule else (f"制限 {cam['limit']}km/h" if cam.get("limit") else "制限速度 不明"),
                 {"osm": "OpenStreetMap", "user": "自分で追加", "preset": "レー探の独自追加"}.get(cam.get("source"), "")
                 + ("（編集済）" if cam.get("edited") else "")]
        if not cam.get("enabled", True):
            parts.append("<span style='color:#ffd23f'>警告オフ</span>")
        memo = f"<br><span style='color:#9aa4ae'>{cam['memo']}</span>" if cam.get("memo") else ""
        return f"<b>{name}</b>　<span style='color:#9aa4ae'>{'・'.join(p for p in parts if p)}</span>{memo}"

    def update_panel(self):
        cam = self.selected_cam()
        edit = self.edit_btn.isChecked()
        for b in (self.add_center_btn, self.add_here_btn):
            b.setVisible(edit)
        for b in (self.edit_cam_btn, self.move_btn, self.del_btn):
            b.setVisible(edit and cam is not None)
        if edit:
            self.panel.setVisible(True)
            if cam:
                self.sel_label.setText(self.cam_html(cam) + "<br><span style='color:#9aa4ae'>"
                                       "選んだオービスは、指でドラッグしても動かせます。</span>")
            else:
                self.sel_label.setText("<b>編集中</b>　<span style='color:#9aa4ae'>地図を動かして黄色い十字を"
                                       "置きたい場所に合わせ、「十字の位置に追加」を押します。"
                                       "オービスをタップすると、編集・移動・削除できます。</span>")
        else:
            self.panel.setVisible(cam is not None)
            if cam:
                self.sel_label.setText(self.cam_html(cam) + "<br><span style='color:#9aa4ae'>"
                                       "「✎ 編集」を押すと、編集・移動・削除できます。</span>")

    def refresh(self):
        cams = self.ctl.store.cameras
        off = sum(1 for c in cams if not c.get("enabled", True))
        self.info.setText(f"全 {len(cams)} 件" + (f"（警告オフ {off} 件）" if off else "")
                          + "　<span style='color:#e3262f'>●</span>OSM"
                          + "　<span style='color:#c77dff'>●</span>独自追加"
                          + "　<span style='color:#ff9f1a'>●</span>自分"
                          + "　<span style='color:#2f8cff'>●</span>現在地"
                          + "　■ 速度以外")
        self.update_panel()
        self.map.update()

    def live(self):
        gps = self.ctl.gps
        if gps.has_fix():
            fx = gps.last_fix
            self.map.set_position((fx.lat, fx.lon, self.ctl.engine.heading))
        else:
            self.map.set_position(None)

    def showEvent(self, e):
        super().showEvent(e)
        self.live()
        if not self._placed:
            self._placed = True
            QTimer.singleShot(0, self._initial_view)

    def _initial_view(self):
        if self.ctl.gps.has_fix():
            self.map.set_follow(True)
        else:
            self.show_all()

    def focus(self, cam_id):
        """一覧の「地図で見る」から：そのオービスを中心に表示して選ぶ"""
        cam = self.ctl.store.get(cam_id)
        if not cam:
            return
        self._placed = True
        self.map.set_follow(False)
        self.map.set_view(cam["lat"], cam["lon"], max(self.map.zoom, 16.0))
        self.map.select(cam_id)
        self.update_panel()

    # -------------------------------------------------- 操作
    def go_here(self):
        if not self.ctl.gps.has_fix():
            self.here_btn.setChecked(False)
            QMessageBox.information(self, APP_NAME, "現在地が取得できていません。\n"
                                    "GPS 受信機をつなぐか、スマホの Motivnavi Link とつないでください。")
            return
        self.live()
        self.map.set_follow(self.here_btn.isChecked())

    def show_all(self):
        self.map.set_follow(False)
        self.map.fit([(c["lat"], c["lon"]) for c in self.ctl.store.cameras], max_zoom=14.0)

    def toggle_edit(self):
        on = self.edit_btn.isChecked()
        self.edit_btn.setText("✔ 編集を終える" if on else "✎ 編集")
        self.map.set_edit_mode(on)
        self.update_panel()

    def _changed(self, select=None):
        if select is not None:
            self.map.select(select)
        self.ctl.cameras_changed()
        self.refresh()

    def _add(self, cam):
        dlg = CameraDialog(self.ctl, cam, self)
        if dlg.exec():
            cam.update(dlg.values())
            self.ctl.store.add(cam)
            self._changed(select=cam["id"])

    def add_center(self):
        lat, lon = self.map.center_latlon()
        self._add(store.new_camera(lat=round(lat, 7), lon=round(lon, 7)))

    def add_here(self):
        if not self.ctl.gps.has_fix():
            QMessageBox.information(self, APP_NAME, "現在地が取得できていません。")
            return
        fx = self.ctl.gps.last_fix
        cam = store.new_camera(lat=round(fx.lat, 7), lon=round(fx.lon, 7))
        if self.ctl.engine.heading is not None:
            cam["direction"] = float(round(self.ctl.engine.heading))
        self._add(cam)

    def edit_selected(self):
        cam = self.selected_cam()
        if not cam:
            return
        dlg = CameraDialog(self.ctl, cam, self)
        if dlg.exec():
            self.ctl.store.update(cam["id"], **dlg.values())
            self._changed()

    def move_selected(self):
        cam = self.selected_cam()
        if not cam:
            return
        lat, lon = self.map.center_latlon()
        self.ctl.store.update(cam["id"], lat=round(lat, 7), lon=round(lon, 7))
        self._changed()

    def _dragged(self, cam_id, lat, lon):
        self.ctl.store.update(cam_id, lat=lat, lon=lon)
        self._changed()

    def delete_selected(self):
        cam = self.selected_cam()
        if not cam:
            return
        name = cam.get("name") or "このオービス"
        if QMessageBox.question(self, APP_NAME, f"「{name}」を削除しますか？") \
                == QMessageBox.StandardButton.Yes:
            self.ctl.store.delete(cam["id"])
            self.map.select(None)
            self._changed()


# ====================================================================== スマホ連携（Bluetooth）
class LinkPage(QWidget):
    """Motivnavi Link（Android）とつなぐための Bluetooth の状態確認・ワンクリック準備・ペアリング"""
    PAIR_SECONDS = 180

    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.doc = bt.BluetoothDoctor(ctl.gps.link)
        self.proc = None
        self.pair_left = 0
        self.known_paired = set()
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(30, 26, 30, 26)
        v.setSpacing(14)
        v.addWidget(label("スマホ連携", "h1"))
        v.addWidget(label("Android スマホの Motivnavi Link から、Bluetooth で位置を受け取るための設定です。", "muted"))

        c, cl = card()
        cl.addWidget(label("いまの状態", "h2"))
        self.state_label = label("")
        cl.addWidget(self.state_label)
        v.addWidget(c)

        c, cl = card()
        cl.addWidget(label("1. Bluetooth を準備する（ワンクリック）", "h2"))
        cl.addWidget(label(
            "Bluetooth のオン、ブロックの解除、サービスの起動、受信の準備、ペアリング済みの端末の「信頼」、"
            "高速再接続と起動時に自動でオンにする設定を、まとめて行います。"
            "システムの設定を変えるときだけパスワードを聞かれます"
            "（設定を変えたときは Bluetooth が一度再起動し、音楽などの接続が数秒切れます）。", "muted"))
        row = QHBoxLayout()
        self.fix_btn = button("Bluetooth を準備する", "primary", self.run_fix)
        row.addWidget(self.fix_btn)
        row.addStretch(1)
        cl.addLayout(row)
        self.log = label("", "muted")
        cl.addWidget(self.log)
        v.addWidget(c)

        c, cl = card()
        cl.addWidget(label("2. スマホとペアリングする", "h2"))
        cl.addWidget(label(
            "<ol style='margin:0'>"
            "<li>下のボタンを押すと、3分間この端末がスマホから見つけられるようになります。</li>"
            "<li>スマホの「設定 → Bluetooth → 新しいデバイスとペア設定」で、下に出る名前を選びます。"
            "両方の画面に同じ数字が出たら、両方で「ペア設定する」を押します。</li>"
            "<li>スマホの Motivnavi Link で「接続先を選ぶ」から、この端末を選びます。</li>"
            "</ol>"))
        row = QHBoxLayout()
        self.pair_btn = button("スマホとペアリングする（3分間）", None, self.start_pairing)
        row.addWidget(self.pair_btn)
        row.addStretch(1)
        cl.addLayout(row)
        self.pair_label = label("", "muted")
        cl.addWidget(self.pair_label)
        v.addWidget(c)

        c, cl = card()
        cl.addWidget(label("ペアリング済みの端末", "h2"))
        self.dev_label = label("")
        cl.addWidget(self.dev_label)
        v.addWidget(c)
        v.addStretch(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))
        self.timer = QTimer(self, interval=1000, timeout=self._tick)
        self.timer.start()
        self.refresh()

    # -------------------------------------------------- 表示
    @staticmethod
    def _mark(ok, text, bad=""):
        return (f"<span style='color:#4cd38a'>✔</span> {text}" if ok
                else f"<span style='color:#ff8a8f'>✖</span> {bad or text}")

    def refresh(self):
        st = self.doc.state()
        link = self.ctl.gps.link
        rows = []
        if not st["dbus"]:
            rows.append(self._mark(False, "", "python3-dbus が入っていません（sudo apt install python3-dbus）"))
        rows.append(self._mark(st["bluez"], "Bluetooth サービス（BlueZ）が動いています",
                               "Bluetooth サービス（BlueZ）が動いていません"))
        soft, hard = st["rfkill"]
        if hard:
            rows.append(self._mark(False, "", "Bluetooth が本体のスイッチ等でオフになっています（ハードウェアのブロック）"))
        elif soft:
            rows.append(self._mark(False, "", "Bluetooth がブロックされています（rfkill）"))
        a = st["adapter"]
        if a:
            rows.append(self._mark(a["powered"], f"Bluetooth はオンです（この端末の名前：<b>{a['alias']}</b>）",
                                   f"Bluetooth がオフです（この端末の名前：{a['alias']}）"))
        else:
            rows.append(self._mark(False, "", "Bluetooth のアダプターが見つかりません"))
        if st["dbus"]:
            rows.append(self._mark(link.registered, "Motivnavi Link からの接続を受けられます",
                                   link.error or "Motivnavi Link からの接続を受ける準備ができていません"))
        rows.append(self._mark(st["conf_ok"], "高速再接続・起動時に自動でオンの設定済み",
                               "高速再接続・起動時に自動でオンの設定がまだです（任意）"))
        names = link.connected_names()
        if names:
            rows.append(self._mark(True, f"Motivnavi Link とつながっています：<b>{'、'.join(names)}</b>"))
        elif link.last_connected:
            rows.append(f"最後に Motivnavi Link がつながったのは {link.last_connected}")
        else:
            rows.append("<span style='color:#9aa4ae'>まだ Motivnavi Link からの接続はありません</span>")
        self.state_label.setText("<br>".join(rows))

        if st["devices"]:
            self.dev_label.setText("<br>".join(
                f"<b>{d['alias'] or d['address']}</b>　<span style='color:#9aa4ae'>{d['address']}</span>　"
                + ("接続中" if d["connected"] else "未接続") + "・"
                + ("信頼済み" if d["trusted"] else "<span style='color:#ffd23f'>未信頼（準備ボタンで信頼済みにします）</span>")
                for d in st["devices"]))
        else:
            self.dev_label.setText("<span style='color:#9aa4ae'>まだありません。上の「スマホとペアリングする」から登録してください。</span>")
        return st

    def _tick(self):
        if self.pair_left > 0:
            self.pair_left -= 1
            st = self.doc.state()
            # ペアリング中に新しく登録された端末は、自動で「信頼済み」にする
            new = [d for d in st["devices"] if d["address"] not in self.known_paired]
            if new:
                self.doc.trust_paired(st)
                self.known_paired |= {d["address"] for d in st["devices"]}
                self.pair_label.setText(f"「{new[0]['alias']}」とペアリングしました。"
                                        "スマホの Motivnavi Link で、接続先にこの端末を選んでください。")
                self.pair_left = 0
                self._end_pairing(st)
            elif self.pair_left == 0:
                self.pair_label.setText("時間切れです。もう一度押すと、また3分間見つけられるようになります。")
                self._end_pairing(st)
            else:
                name = st["adapter"]["alias"] if st["adapter"] else ""
                self.pair_label.setText(f"スマホから「<b>{name}</b>」として見えています（残り {self.pair_left} 秒）")
        if self.isVisible():
            self.refresh()

    # -------------------------------------------------- ペアリング
    def start_pairing(self):
        st = self.doc.state()
        if not st["adapter"] or not st["adapter"]["powered"]:
            QMessageBox.information(self, APP_NAME, "先に「Bluetooth を準備する」を押して、Bluetooth をオンにしてください。")
            return
        try:
            self.doc.set_adapter(st, Pairable=True, PairableTimeout=0,
                                 DiscoverableTimeout=self.PAIR_SECONDS, Discoverable=True)
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, APP_NAME, f"見つけられる状態にできませんでした。\n{e}")
            return
        self.known_paired = {d["address"] for d in st["devices"]}
        self.pair_left = self.PAIR_SECONDS
        self.pair_btn.setEnabled(False)
        self._tick()

    def _end_pairing(self, st):
        self.pair_btn.setEnabled(True)
        try:
            if st["adapter"]:
                self.doc.set_adapter(st, Discoverable=False)
        except Exception:  # noqa: BLE001
            pass

    # -------------------------------------------------- ワンクリック準備
    def run_fix(self):
        self.fix_btn.setEnabled(False)
        self.lines = []
        st = self.doc.state()
        if not st["dbus"]:
            self._say(False, "python3-dbus が無いため準備できません。sudo apt install python3-dbus を実行してください")
            self.fix_btn.setEnabled(True)
            return
        if self.doc.need_root(st):
            self._say(None, "システムの設定を整えています（パスワードを聞かれたら入力してください）…")
            self.proc = QProcess(self)
            self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
            self.proc.finished.connect(self._root_done)
            self.proc.errorOccurred.connect(lambda *_: self._root_done())
            cmd = bt.helper_command()
            self.proc.start(cmd[0], cmd[1:])
        else:
            self._user_steps()

    def _root_done(self, *_):
        if self.proc is None:
            return
        out = bytes(self.proc.readAll()).decode(errors="ignore")
        code = self.proc.exitCode()
        self.proc = None
        self.lines = [ln for ln in self.lines if not ln.endswith("…")]
        got = False
        for ln in out.splitlines():
            if ln.startswith("OK "):
                self._say(True, ln[3:]); got = True
            elif ln.startswith("NG "):
                self._say(False, ln[3:]); got = True
        if not got:
            self._say(False, "システムの設定を変えられませんでした（認証を取り消したか、pkexec が使えません）"
                      if code else "システムの設定を確認しました")
        # bluetoothd の再起動を少し待ってから続き
        QTimer.singleShot(2500, self._user_steps)

    def _user_steps(self):
        st = self.doc.state()
        if not st["bluez"] or not st["adapter"]:
            self._say(False, "Bluetooth のアダプターが見つかりません。Bluetooth 付きの端末か、USB アダプターを確認してください")
            self._finish()
            return
        try:
            self.doc.set_adapter(st, Powered=True)
            self.doc.set_adapter(st, Pairable=True, PairableTimeout=0)
            self._say(True, f"Bluetooth をオンにしました（この端末の名前：{st['adapter']['alias']}）")
        except Exception as e:  # noqa: BLE001
            self._say(False, f"Bluetooth をオンにできませんでした：{e}")
        if self.ctl.gps.link.register():
            self._say(True, "Motivnavi Link からの接続を受ける準備をしました")
        else:
            self._say(False, self.ctl.gps.link.error or "接続を受ける準備に失敗しました")
        st = self.doc.state()
        n = self.doc.trust_paired(st)
        if st["devices"]:
            self._say(True, f"ペアリング済みの端末 {len(st['devices'])} 台を確認しました"
                      + (f"（{n} 台を信頼済みにしました）" if n else "（すべて信頼済み）"))
        else:
            self._say(None, "まだペアリングした端末がありません。次の「スマホとペアリングする」へ進んでください")
        self._finish()

    def _say(self, ok, text):
        mark = {True: "<span style='color:#4cd38a'>✔</span>", False: "<span style='color:#ff8a8f'>✖</span>",
                None: "・"}[ok]
        self.lines.append(f"{mark} {text}")
        self.log.setText("<br>".join(self.lines))

    def _finish(self):
        self.fix_btn.setEnabled(True)
        self.refresh()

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
        cl.addWidget(label("速度の取締り（オービスなど）", "h2"))
        cl.addWidget(label(f"オービスの {s['start_distance'] / 1000:.1f}km 手前から判定を始めます。"
                           "オフにした距離では、音も画面も出しません。", "muted"))
        for key, _, text in STAGES + [(PASS_KEY, 0, "通過したとき")]:
            cb = QCheckBox(text if key == PASS_KEY else f"{text}（残り {text[:-1]}）")
            cb.setChecked(s.alert_on(key))
            cb.toggled.connect(lambda on, k=key: (s.set_alert(k, on), ctl.refresh_window()))
            cl.addWidget(cb)
        v.addWidget(c)

        c, cl = card()
        cl.addWidget(label("速度に関係ない取締り", "h2"))
        cl.addWidget(label(f"信号無視・一時停止などの取締りは、{int(s['rule_distance'])}m 手前で1回だけ知らせます。"
                           "種類ごとに「警報」（音と画面）・「表示のみ」（画面だけ）・「オフ」を選べます。", "muted"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        self.rule_groups = []
        for row, kind in enumerate(RULE_KINDS):
            grid.addWidget(QLabel(KINDS[kind]), row, 0)
            group = QButtonGroup(self)
            group.setExclusive(True)
            for col, (mode, text) in enumerate(RULE_MODES.items(), start=1):
                b = QPushButton(text)
                b.setCheckable(True)
                b.setChecked(s.rule_mode(kind) == mode)
                b.clicked.connect(lambda _=False, k=kind, m=mode: (s.set_rule_mode(k, m), ctl.refresh_window()))
                group.addButton(b)
                grid.addWidget(b, row, col)
            grid.addWidget(button("▶", None, lambda _=False, k=kind: ctl.player.play_alert("rule-" + k)), row, 4)
            self.rule_groups.append(group)
        grid.setColumnStretch(5, 1)
        cl.addLayout(grid)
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
        # 速度の取締りは種類ごとに読み上げが違う（「…オービスです」「…追尾式の取締りエリアです」など）
        row = QHBoxLayout()
        row.addWidget(label("種類ごとの読み上げ：", "muted"))
        for kind, text in (("fixed", "固定オービス"), ("tracking", "追尾式"), ("photo", "光電管"),
                           ("spot", "取締スポット"), ("other", "その他")):
            row.addWidget(button(f"▶ {text}", None,
                                 lambda _=False, k=kind: ctl.player.play_alert("500", k)))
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
        self.vol_label.setMinimumWidth(90)
        self.vol_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.vol_label.setObjectName("h2")

        def step(d):
            s["volume"] = max(0, min(store.MAX_VOLUME, int(s["volume"]) + d))
            self.vol_label.setText(f"{s['volume']}%")
            self.refresh_volume_note()
        minus = button("－", None, lambda: step(-10))
        plus = button("＋", None, lambda: step(10))
        for b in (minus, plus):
            b.setFixedWidth(72)
        row.addWidget(minus)
        row.addWidget(self.vol_label)
        row.addWidget(plus)
        row.addWidget(button(f"既定（{store.DEFAULT_SETTINGS['volume']}%）", None,
                             lambda: step(store.DEFAULT_SETTINGS["volume"] - int(s["volume"]))))
        row.addStretch(1)
        cl.addLayout(row)
        self.vol_note = label("", "muted")
        cl.addWidget(self.vol_note)
        v.addWidget(c)

        c, cl = card()
        cl.addWidget(label("オービス情報（OpenStreetMap）", "h2"))
        self.osm_label = label("", "muted")
        cl.addWidget(self.osm_label)
        cl.addWidget(label("アプリには取得済みのオービス情報が入っているので、ふだんは取り直す必要はありません。"
                           "取り直しても、自分で追加・編集・削除した内容はそのまま残ります"
                           "（インターネット接続が必要で、1分ほどかかることがあります）。", "muted"))
        row = QHBoxLayout()
        self.osm_btn = button("OpenStreetMap から取り直す", None, self.update_osm)
        row.addWidget(self.osm_btn)
        row.addStretch(1)
        cl.addLayout(row)
        self.osm_progress = label("", "muted")
        self.osm_progress.setVisible(False)
        cl.addWidget(self.osm_progress)
        v.addWidget(c)
        self.thread = None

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
        self.refresh_volume_note()
        st = self.ctl.store
        osm_n, user_n = st.counts()
        ts = st.meta.get("osm_timestamp")
        self.osm_label.setText(f"OpenStreetMap のデータ {osm_n} 件"
                               + (f"（{ts[:10]} 時点）" if ts else "")
                               + f"・自分で追加 {user_n} 件")

    def refresh_volume_note(self):
        vol = int(self.ctl.settings["volume"])
        tip = (f"0〜{store.MAX_VOLUME}% で設定できます。警告音と読み上げの音が小さいため、"
               "<b>300% 以上をおすすめします</b>。")
        if vol <= 100:
            self.vol_note.setText(tip + "100% を超えると音を増幅して鳴らします。")
        elif self.ctl.player.can_amplify():
            self.vol_note.setText(tip + "100% を超える分は音を増幅して鳴らします。"
                                  "音が割れて聞き取りにくいときは下げてください。")
        else:
            self.vol_note.setText(tip + "<br><span style='color:#ffd23f'>100% を超える音量で鳴らすには mpv が必要です"
                                  "（sudo apt install mpv）。いまは 100% で鳴らします。</span>")

    # -- OSM から取り直す
    def update_osm(self):
        if self.thread:
            return
        self.osm_btn.setEnabled(False)
        self.ctl.osm_busy(True)
        self.osm_progress.setText("取得しています…")
        self.osm_progress.setVisible(True)
        self.thread = QThread(self)
        self.worker = OsmWorker()
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.progress.connect(self.osm_progress.setText)
        self.worker.done.connect(self._osm_done)
        self.thread.start()

    def _osm_done(self, data, err):
        self.thread.quit()
        self.thread.wait()
        self.thread = None
        self.osm_btn.setEnabled(True)
        self.ctl.osm_busy(False)
        self.osm_progress.setVisible(False)
        if data is None:
            QMessageBox.warning(self, APP_NAME, "OpenStreetMap から取得できませんでした。\n"
                                "インターネット接続を確認して、少し時間をおいて試してください。\n\n" + err)
            return
        added, removed = self.ctl.store.merge_osm(data)
        self.ctl.cameras_changed()
        self.refresh()
        QMessageBox.information(self, APP_NAME, f"OpenStreetMap から {len(data['cameras'])} 件を取得しました。\n"
                                f"新規 {added} 件・消えたもの {removed} 件"
                                "（自分で追加・編集したものはそのまま残しています）")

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
        cl.addWidget(label("Web 版の取締スポット一覧", "h2"))
        cl.addWidget(label(
            "登録しているオービスと取締りスポットは、スマホやパソコンのブラウザーからも地図で確かめられます"
            f"（アプリとしてインストールも可）。<br><a style='color:#9ad' href='{WEB_URL}'>{WEB_URL}</a>"))
        row = QHBoxLayout()
        row.addWidget(button("ブラウザーで開く", None, lambda: QDesktopServices.openUrl(QUrl(WEB_URL))))
        row.addStretch(1)
        cl.addLayout(row)
        v.addWidget(c)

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
        self.status = StatusPage(ctl)
        self.cameras = CamerasPage(ctl)
        self.map_page = MapPage(ctl)
        self.settings_page = SettingsPage(ctl)
        self.link_page = LinkPage(ctl)
        self.about = AboutPage(ctl, self.show_welcome)

        self.nav = QListWidget()
        self.nav.setObjectName("nav")
        self.nav.setFixedWidth(200)
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.pages = [("状態", self.status), ("オービス", self.cameras), ("地図", self.map_page),
                      ("スマホ連携", self.link_page),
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

    def open_page(self, title):
        for i, (t, _) in enumerate(self.pages):
            if t == title:
                self.nav.setCurrentRow(i)

    def show_welcome(self):
        self.welcome.refresh()
        self.nav.hide()
        self.stack.setCurrentWidget(self.welcome)

    def finish_welcome(self):
        self.ctl.settings["welcome_done"] = True
        self.nav.setCurrentRow(-1)
        self.nav.setCurrentRow(0)

    def refresh(self):
        """いま開いているページだけ作り直す（ほかのページは開いたときに作り直す）"""
        page = self.stack.currentWidget()
        if page is self.welcome:
            self.welcome.refresh()
        elif hasattr(page, "refresh"):
            page.refresh()

    def refresh_live(self):
        if not self.isVisible():
            return
        if self.stack.currentWidget() is self.status:
            self.status.refresh()
        elif self.stack.currentWidget() is self.map_page:
            self.map_page.live()

    def closeEvent(self, e):
        # ウィンドウを閉じても見張りは続ける
        e.ignore()
        self.hide()
