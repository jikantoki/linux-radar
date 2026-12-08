"""レー探 本体：裏で常駐して見張り、必要なときに画面を開く"""
import argparse
import os
import sys

APP_VERSION = "1.0.0"


def _select_platform(overlay_helper):
    # 本体の画面は Wayland のまま（タッチ操作のため）。
    # 全画面アプリの上に出す警告表示だけ、別プロセスを XWayland で動かす。
    forced = os.environ.get("LINUX_RADAR_QPA")
    if forced and not overlay_helper:
        os.environ["QT_QPA_PLATFORM"] = forced
    elif overlay_helper and os.environ.get("DISPLAY"):
        os.environ["QT_QPA_PLATFORM"] = "xcb"


def main():
    ap = argparse.ArgumentParser(prog="linux-radar")
    ap.add_argument("--background", action="store_true", help="画面を開かずに見張りだけ始める")
    ap.add_argument("--quit", action="store_true", help="動いている レー探 を終了する")
    ap.add_argument("--overlay-helper", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()

    _select_platform(args.overlay_helper)
    from PyQt6.QtCore import QObject, QTimer
    from PyQt6.QtGui import QAction, QIcon
    from PyQt6.QtNetwork import QLocalServer, QLocalSocket
    from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

    from . import store
    from .audio import AlertPlayer
    from .engine import Engine
    from .gps import GpsManager
    from .overlay import OverlayClient, run_helper
    from .store import PASS_KEY

    server_name = f"linux-radar-{os.getuid()}"

    app = QApplication(sys.argv)
    if args.overlay_helper:
        app.setQuitOnLastWindowClosed(False)
        return run_helper(app)
    app.setApplicationName("linux-radar")
    app.setApplicationDisplayName("レー探")
    app.setDesktopFileName("xyz.enoki.motivnavi.radar")
    app.setQuitOnLastWindowClosed(False)

    # すでに動いていれば、そちらに「画面を開いて」と伝えて終わる
    sock = QLocalSocket()
    sock.connectToServer(server_name)
    if sock.waitForConnected(300):
        msg = b"quit" if args.quit else (b"noop" if args.background else b"show")
        sock.write(msg)
        sock.flush()
        sock.waitForBytesWritten(300)
        return 0
    if args.quit:
        return 0
    QLocalServer.removeServer(server_name)

    class Controller(QObject):
        def __init__(self):
            super().__init__()
            self.version = APP_VERSION
            self.settings = store.Settings()
            self.store = store.CameraStore()
            self.engine = Engine(self.settings)
            self.engine.set_cameras(self.store.cameras)
            self.player = AlertPlayer(self.settings, self)
            self.overlay = OverlayClient(self)
            app.aboutToQuit.connect(self.overlay.shutdown)
            self.gps = GpsManager(self)
            self.gps.fix.connect(self.on_fix)
            self.gps.status_changed.connect(self.on_gps_status)
            self.window = None
            self._busy = False
            self.app_icon = QIcon.fromTheme("linux-radar")
            if self.app_icon.isNull():
                png = store.ASSET_DIR.parent / "packaging/icons/linux-radar-256.png"
                self.app_icon = QIcon(str(png))
            app.setWindowIcon(self.app_icon)

            self.tray = QSystemTrayIcon(self.app_icon, self)
            menu = QMenu()
            for text, slot in (("開く", self.show_window), ("テスト警告", self.test_alert),
                               ("終了", app.quit)):
                act = QAction(text, menu)
                act.triggered.connect(slot)
                menu.addAction(act)
            self.tray_menu = menu
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(
                lambda r: self.show_window() if r == QSystemTrayIcon.ActivationReason.Trigger else None)
            self.tray.show()
            self.on_gps_status()

            # 起動から 90 秒たっても GPS が来なければ一度だけ知らせる
            self._ever_fix = False
            QTimer.singleShot(90_000, self.notify_no_gps)

        # -------------------------------------------------- GPS
        def on_fix(self, fx):
            self._ever_fix = True
            speed_kmh = None if self.engine.speed is None else self.engine.speed * 3.6
            for ev in self.engine.update(fx):
                speed_kmh = None if self.engine.speed is None else self.engine.speed * 3.6
                cid = ev.camera["id"]
                if ev.kind in ("stage", PASS_KEY):
                    if ev.display:
                        self.overlay.show_alert(ev.key, ev.camera, ev.distance, speed_kmh)
                        if ev.sound:
                            self.player.play_alert(ev.key, ev.camera.get("kind"))
                    elif ev.kind == PASS_KEY:
                        self.overlay.end_if(cid)
                    else:
                        self.overlay.update_if(cid, ev.distance, speed_kmh)
                elif ev.kind == "update":
                    self.overlay.update_if(cid, ev.distance, speed_kmh)
                elif ev.kind == "end":
                    self.overlay.end_if(cid)

        def on_gps_status(self):
            if self.gps.has_fix():
                tip = f"レー探：見張り中（{self.gps.source_label()}）"
            elif self.gps.link_devices():
                tip = "レー探：スマホと通信中・位置情報を取得中"
            else:
                tip = "レー探：GPS 未接続"
            self.tray.setToolTip(tip)
            self.refresh_window()

        def notify_no_gps(self):
            # スマホとつながっていれば位置を取得中なので、「見つからない」とは知らせない
            if not self._ever_fix and not self.gps.has_fix() and not self.gps.link_devices():
                self.tray.showMessage(
                    "レー探：GPS が見つかりません",
                    "USB の GPS 受信機をつなぐか、Motivnavi Link を入れた Android スマホと "
                    "Bluetooth で接続してください。",
                    QSystemTrayIcon.MessageIcon.Warning, 15000)

        # -------------------------------------------------- 画面
        def show_window(self):
            if self.window is None:
                from .ui import MainWindow
                self.window = MainWindow(self)
            self.window.showNormal()
            self.window.raise_()
            self.window.activateWindow()

        def open_page(self, title):
            self.show_window()
            self.window.open_page(title)

        def refresh_window(self):
            if self.window is not None and self.window.isVisible():
                self.window.refresh()

        def cameras_changed(self):
            self.engine.set_cameras(self.store.cameras)
            self.refresh_window()

        def osm_busy(self, busy):
            self._busy = busy

        def test_alert(self):
            cam = {"id": "__test__", "name": "テスト表示（実際のオービスではありません）",
                   "kind": "fixed", "limit": 60}
            sp = None if self.engine.speed is None else self.engine.speed * 3.6
            self.overlay.show_alert("500", cam, 480, sp if sp is not None else 58)
            self.player.play_alert("500")
            QTimer.singleShot(6000, lambda: self.overlay.end_if("__test__"))

    ctl = Controller()

    server = QLocalServer()
    server.listen(server_name)

    def on_client():
        c = server.nextPendingConnection()
        if not c:
            return

        def read():
            m = bytes(c.readAll())
            if m == b"show":
                ctl.show_window()
            elif m == b"quit":
                app.quit()
        c.readyRead.connect(read)
        if c.bytesAvailable():
            read()
    server.newConnection.connect(on_client)

    # --background（ログイン時の自動起動・インストール直後の起動）では、初回でも画面は出さずに
    # 裏で見張りだけ始める。ようこそ画面は、利用者が自分で開いたときに表示される。
    if not args.background:
        ctl.show_window()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
