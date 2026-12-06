"""画面の警告表示（全画面のアプリの上にも出す）

Wayland では普通のウィンドウを全画面アプリの上に出せないため、警告表示だけを
XWayland で動く小さな別プロセス（--overlay-helper）に任せる。
本体の画面は Wayland のまま動くので、タッチ操作やスクロールが普通に効く。
"""
import json
import os
import sys
from pathlib import Path

from PyQt6.QtCore import QObject, QProcess, QProcessEnvironment, QPropertyAnimation, QSocketNotifier, Qt, QTimer
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel,
                             QVBoxLayout, QWidget)

from .store import KINDS, PASS_KEY, STAGES

STAGE_STYLE = {
    "1000": ("#f2a20c", "#1b1300"),
    "500": ("#ff6d1f", "#1d0b00"),
    "200": ("#e3262f", "#ffffff"),
    PASS_KEY: ("#1f8f5f", "#ffffff"),
    "rule": ("#2457c5", "#ffffff"),   # 速度に関係ない取締り（信号無視・一時停止など）
}
STAGE_TEXT = {k: t for k, _, t in STAGES}
STAGE_TEXT[PASS_KEY] = "通過しました"


def fmt_distance(d):
    if d >= 1000:
        return f"{d / 1000:.1f} km"
    return f"{int(round(d / 10.0) * 10)} m"


class AlertOverlay(QWidget):
    def __init__(self):
        super().__init__(None, Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint |
                         Qt.WindowType.WindowStaysOnTopHint |
                         Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.camera_id = None
        self.key = None
        self.hide_timer = QTimer(self, singleShot=True, timeout=self.hide)

        self.card = QFrame(self)
        self.card.setObjectName("card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.card)

        self.title = QLabel()
        self.title.setObjectName("title")
        self.name = QLabel()
        self.name.setObjectName("name")
        self.name.setWordWrap(True)
        self.dist = QLabel()
        self.dist.setObjectName("dist")
        left = QVBoxLayout()
        left.setSpacing(2)
        left.addWidget(self.title)
        left.addWidget(self.dist)
        left.addWidget(self.name)

        self.speed = QLabel()
        self.speed.setObjectName("speed")
        self.speed.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.unit = QLabel("km/h")
        self.unit.setObjectName("unit")
        self.unit.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.limit = QLabel()
        self.limit.setObjectName("limit")
        self.limit.setAlignment(Qt.AlignmentFlag.AlignRight)
        right = QVBoxLayout()
        right.setSpacing(0)
        right.addWidget(self.speed)
        right.addWidget(self.unit)
        right.addWidget(self.limit)

        row = QHBoxLayout(self.card)
        row.setContentsMargins(28, 18, 28, 18)
        row.addLayout(left, 3)
        row.addLayout(right, 2)

        self.fx = QGraphicsOpacityEffect(self.card)
        self.card.setGraphicsEffect(self.fx)
        self.anim = QPropertyAnimation(self.fx, b"opacity", self)
        self.anim.setDuration(900)
        self.anim.setKeyValueAt(0, 1.0)
        self.anim.setKeyValueAt(0.25, 0.35)
        self.anim.setKeyValueAt(0.5, 1.0)
        self.anim.setKeyValueAt(0.75, 0.35)
        self.anim.setKeyValueAt(1, 1.0)

    # ---------------------------------------------------------------- 表示
    def _style(self, key):
        if key.startswith("rule-"):
            key = "rule"
        bg, fg = STAGE_STYLE.get(key, STAGE_STYLE["1000"])
        self.setStyleSheet(f"""
            #card {{ background:{bg}; border-radius:22px; border:3px solid rgba(255,255,255,.55); }}
            QLabel {{ color:{fg}; background:transparent; }}
            #title {{ font-size:34px; font-weight:800; }}
            #dist {{ font-size:28px; font-weight:600; }}
            #name {{ font-size:18px; }}
            #speed {{ font-size:84px; font-weight:800; }}
            #unit {{ font-size:20px; font-weight:600; }}
            #limit {{ font-size:20px; font-weight:700; }}
        """)

    def _place(self):
        scr = QGuiApplication.primaryScreen().availableGeometry()
        w = min(780, int(scr.width() * 0.9))
        self.setFixedWidth(w)
        self.adjustSize()
        self.move(scr.x() + (scr.width() - w) // 2, scr.y() + 16)

    def show_alert(self, key, camera, distance, speed_kmh):
        self.hide_timer.stop()
        self.camera_id = camera["id"]
        self.key = key
        self._style(key)
        kind = KINDS.get(camera.get("kind"), "オービス")
        label = "オービス" if camera.get("kind") == "fixed" else kind
        if key.startswith("rule-"):
            self.title.setText(f"{label}に注意")
        else:
            self.title.setText(f"{label} {STAGE_TEXT.get(key, '')}" if key != PASS_KEY
                               else f"{label}を通過しました")
        self.name.setText(camera.get("name") or "")
        self.name.setVisible(bool(camera.get("name")))
        lim = camera.get("limit")
        self.limit.setText(f"制限 {lim} km/h" if lim else "")
        self.update_values(distance, speed_kmh)
        self._place()
        self.show()
        self.raise_()
        self.anim.stop()
        self.anim.start()
        if key == PASS_KEY:
            self.hide_timer.start(5000)

    def update_values(self, distance, speed_kmh):
        if self.key == PASS_KEY:
            self.dist.setText("お疲れさまでした")
        else:
            self.dist.setText(f"残り {fmt_distance(distance)}")
        self.speed.setText("--" if speed_kmh is None else f"{speed_kmh:.0f}")

    def update_if(self, camera_id, distance, speed_kmh):
        if self.isVisible() and camera_id == self.camera_id:
            self.update_values(distance, speed_kmh)

    def end_if(self, camera_id):
        if camera_id == self.camera_id:
            self.hide()

    def mousePressEvent(self, e):  # タップで閉じる（次の段階でまた出る）
        self.hide()


# ====================================================================== 本体側の窓口
class OverlayClient(QObject):
    """AlertOverlay と同じ呼び方で使える。必要なら別プロセスに転送する"""

    def __init__(self, parent=None):
        super().__init__(parent)
        use_helper = (QGuiApplication.platformName().startswith("wayland")
                      and os.environ.get("DISPLAY")
                      and not os.environ.get("LINUX_RADAR_OVERLAY_INPROC"))
        self.local = None if use_helper else AlertOverlay()
        self.proc = None

    def _send(self, *msg):
        if self.local is not None:
            getattr(self.local, msg[0])(*msg[1:])
            return
        if self.proc is None or self.proc.state() == QProcess.ProcessState.NotRunning:
            self._start_helper()
        self.proc.write((json.dumps(msg, ensure_ascii=False) + "\n").encode())

    def _start_helper(self):
        self.proc = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("QT_QPA_PLATFORM", "xcb")
        pkg_parent = str(Path(__file__).resolve().parents[1])
        env.insert("PYTHONPATH", pkg_parent + (os.pathsep + env.value("PYTHONPATH") if env.value("PYTHONPATH") else ""))
        self.proc.setProcessEnvironment(env)
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.ForwardedErrorChannel)
        self.proc.start(sys.executable, ["-m", "linux_radar", "--overlay-helper"])
        self.proc.waitForStarted(3000)

    def show_alert(self, key, camera, distance, speed_kmh):
        self._send("show_alert", key, camera, distance, speed_kmh)

    def update_if(self, camera_id, distance, speed_kmh):
        self._send("update_if", camera_id, distance, speed_kmh)

    def end_if(self, camera_id):
        self._send("end_if", camera_id)

    def shutdown(self):
        if self.proc is not None:
            self.proc.closeWriteChannel()
            self.proc.waitForFinished(1000)


def run_helper(app):
    """--overlay-helper：標準入力から1行ずつ命令を受けて警告を表示する"""
    overlay = AlertOverlay()
    buf = bytearray()

    def on_read():
        try:
            data = os.read(0, 65536)
        except OSError:
            data = b""
        if not data:
            app.quit()
            return
        buf.extend(data)
        while b"\n" in buf:
            line, _, rest = bytes(buf).partition(b"\n")
            buf[:] = rest
            try:
                cmd, *args = json.loads(line)
                if cmd in ("show_alert", "update_if", "end_if"):
                    getattr(overlay, cmd)(*args)
            except (ValueError, TypeError):
                pass

    notifier = QSocketNotifier(0, QSocketNotifier.Type.Read)
    notifier.activated.connect(lambda *_: on_read())
    app._overlay_keep = (overlay, notifier)
    return app.exec()
