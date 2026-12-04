"""GPS の受信

・gpsd（USB GPS など）… localhost:2947 に JSON で接続
・Motivnavi Link（Android）… BlueZ に RFCOMM のサーバーを登録し、スマホから NMEA を受け取る

どちらから来た位置も GpsManager.fix シグナルで同じ形（engine.Fix）にして流す。
"""
import json
import os
import time

from PyQt6.QtCore import QObject, QSocketNotifier, QTimer, pyqtSignal
from PyQt6.QtNetwork import QAbstractSocket, QTcpSocket

from .engine import Fix

# Motivnavi Link（Android アプリ）と共通の UUID。変えるときは両方変えること
LINK_UUID = "5a1d7e2c-8b3f-4c6a-9e0d-6d6f74697667"
LINK_CHANNEL = 23
PROFILE_PATH = "/xyz/enoki/motivnavi/radar/link"
KNOT = 0.514444
STALE_SEC = 5.0


# ---------------------------------------------------------------- NMEA
def _checksum_ok(line):
    if "*" not in line:
        return True
    body, _, cs = line[1:].partition("*")
    calc = 0
    for ch in body:
        calc ^= ord(ch)
    try:
        return calc == int(cs[:2], 16)
    except ValueError:
        return False


def _coord(value, hemi, deg_len):
    if not value:
        return None
    deg = float(value[:deg_len])
    minutes = float(value[deg_len:])
    v = deg + minutes / 60.0
    return -v if hemi in ("S", "W") else v


class NmeaParser:
    def __init__(self):
        self.sats = None
        self.hdop = None

    def feed(self, line):
        """1行受け取って、位置が確定したら Fix を返す"""
        line = line.strip()
        if not line.startswith("$") or not _checksum_ok(line):
            return None
        f = line.split("*")[0].split(",")
        kind = f[0][3:]
        try:
            if kind == "GGA" and len(f) > 8:
                self.sats = int(f[7]) if f[7] else None
                self.hdop = float(f[8]) if f[8] else None
            elif kind == "RMC" and len(f) > 8 and f[2] == "A":
                lat = _coord(f[3], f[4], 2)
                lon = _coord(f[5], f[6], 3)
                if lat is None or lon is None:
                    return None
                speed = float(f[7]) * KNOT if f[7] else None
                course = float(f[8]) if f[8] else None
                return Fix(lat, lon, speed, course)
        except (ValueError, IndexError):
            return None
        return None


# ---------------------------------------------------------------- gpsd
class GpsdSource(QObject):
    fix = pyqtSignal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.connected = False
        self.sock = QTcpSocket(self)
        self.sock.connected.connect(self._on_connected)
        self.sock.readyRead.connect(self._on_read)
        self.sock.disconnected.connect(self._on_disconnected)
        self.sock.errorOccurred.connect(lambda *_: self._on_disconnected())
        self.timer = QTimer(self, interval=5000, timeout=self._connect)
        self.timer.start()
        self._buf = b""
        self._connect()

    def _connect(self):
        if self.sock.state() == QAbstractSocket.SocketState.UnconnectedState:
            self.sock.connectToHost(os.environ.get("GPSD_HOST", "127.0.0.1"),
                                    int(os.environ.get("GPSD_PORT", "2947")))

    def _on_connected(self):
        self.connected = True
        self.sock.write(b'?WATCH={"enable":true,"json":true};\n')

    def _on_disconnected(self):
        self.connected = False
        self.sock.abort()

    def _on_read(self):
        self._buf += bytes(self.sock.readAll())
        *lines, self._buf = self._buf.split(b"\n")
        for raw in lines:
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if msg.get("class") == "TPV" and msg.get("mode", 0) >= 2 \
                    and "lat" in msg and "lon" in msg:
                self.fix.emit(Fix(msg["lat"], msg["lon"], msg.get("speed"),
                                  msg.get("track"), source="gpsd"))


# ---------------------------------------------------------------- Motivnavi Link（Bluetooth）
class LinkSource(QObject):
    fix = pyqtSignal(object)
    devices_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.error = ""
        self.registered = False
        self.last_connected = ""  # 最後につながった端末と時刻（診断用）
        self.conns = {}  # device path -> dict(fd, notifier, buf, parser, name)
        self._profile = None
        try:
            import dbus
            import dbus.mainloop.glib
            import dbus.service
        except ImportError:
            self.error = "python3-dbus が入っていません"
            return
        dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
        self.dbus = dbus
        try:
            bus = dbus.SystemBus()
        except dbus.DBusException:
            self.error = "システムの D-Bus に接続できません"
            return
        self.bus = bus
        source = self

        class Profile(dbus.service.Object):
            @dbus.service.method("org.bluez.Profile1", in_signature="", out_signature="")
            def Release(self):
                pass

            @dbus.service.method("org.bluez.Profile1", in_signature="oha{sv}", out_signature="")
            def NewConnection(self, path, fd, props):
                source._new_connection(str(path), fd.take())

            @dbus.service.method("org.bluez.Profile1", in_signature="o", out_signature="")
            def RequestDisconnection(self, path):
                source._close(str(path))

        self._profile = Profile(self.bus, PROFILE_PATH)
        self.bus.watch_name_owner("org.bluez", self._on_bluez)

    def _on_bluez(self, owner):
        self.registered = False
        if not owner:
            self.error = "Bluetooth（BlueZ）が動いていません"
            return
        self.register()

    def register(self):
        """BlueZ に「Motivnavi Link からの接続を受ける」プロファイルを登録する（何度呼んでもよい）"""
        if not hasattr(self, "bus"):
            return False
        try:
            mgr = self.dbus.Interface(self.bus.get_object("org.bluez", "/org/bluez"),
                                      "org.bluez.ProfileManager1")
        except self.dbus.DBusException:
            self.error = "Bluetooth（BlueZ）が動いていません"
            self.registered = False
            return False
        try:
            mgr.UnregisterProfile(PROFILE_PATH)
        except self.dbus.DBusException:
            pass
        try:
            mgr.RegisterProfile(PROFILE_PATH, LINK_UUID, {
                "Name": "Motivnavi Link",
                "Role": "server",
                "Channel": self.dbus.UInt16(LINK_CHANNEL),
                "RequireAuthentication": True,
                "RequireAuthorization": False,
                "AutoConnect": False,
            })
            self.error = ""
            self.registered = True
        except self.dbus.DBusException as e:
            self.registered = False
            self.error = f"Bluetooth の受信準備に失敗しました: {e.get_dbus_message()}"
        self.devices_changed.emit()
        return self.registered

    def _device_name(self, path):
        try:
            props = self.dbus.Interface(self.bus.get_object("org.bluez", path),
                                        "org.freedesktop.DBus.Properties")
            return str(props.Get("org.bluez.Device1", "Alias"))
        except Exception:  # noqa: BLE001
            return "Android"

    def _new_connection(self, path, fd):
        self._close(path)
        os.set_blocking(fd, False)
        notifier = QSocketNotifier(fd, QSocketNotifier.Type.Read, self)
        self.conns[path] = {"fd": fd, "notifier": notifier, "buf": b"",
                            "parser": NmeaParser(), "name": self._device_name(path)}
        notifier.activated.connect(lambda *_: self._on_read(path))
        self.last_connected = f"{self.conns[path]['name']}（{time.strftime('%H:%M:%S')}）"
        self.devices_changed.emit()

    def _on_read(self, path):
        c = self.conns.get(path)
        if not c:
            return
        try:
            data = os.read(c["fd"], 4096)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if not data:
            self._close(path)
            return
        c["buf"] += data
        *lines, c["buf"] = c["buf"].split(b"\n")
        for raw in lines:
            fx = c["parser"].feed(raw.decode("ascii", "ignore"))
            if fx:
                fx.source = "link:" + c["name"]
                self.fix.emit(fx)

    def _close(self, path):
        c = self.conns.pop(path, None)
        if c:
            c["notifier"].setEnabled(False)
            c["notifier"].deleteLater()
            try:
                os.close(c["fd"])
            except OSError:
                pass
            self.devices_changed.emit()

    def connected_names(self):
        return [c["name"] for c in self.conns.values()]


# ---------------------------------------------------------------- まとめ役
class GpsManager(QObject):
    fix = pyqtSignal(object)
    status_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.gpsd = GpsdSource(self)
        self.link = LinkSource(self)
        self.gpsd.fix.connect(self._on_fix)
        self.link.fix.connect(self._on_fix)
        self.link.devices_changed.connect(self.status_changed)
        self.last_fix = None
        self.last_time = 0.0
        self.started = time.monotonic()
        self._was_ok = False
        QTimer(self, interval=1000, timeout=self._tick).start()

    def _on_fix(self, fx):
        # いま使っている受信元がまだ生きているなら、別の受信元の位置は混ぜない
        if self.last_fix and self.has_fix() and fx.source != self.last_fix.source:
            return
        self.last_fix = fx
        self.last_time = time.monotonic()
        self.fix.emit(fx)
        self._tick()

    def _tick(self):
        ok = self.has_fix()
        if ok != self._was_ok:
            self._was_ok = ok
            self.status_changed.emit()

    def has_fix(self):
        return self.last_fix is not None and time.monotonic() - self.last_time < STALE_SEC

    def source_label(self):
        if not self.has_fix():
            return ""
        s = self.last_fix.source
        if s == "gpsd":
            return "GPS 受信機（gpsd）"
        if s.startswith("link:"):
            return f"Motivnavi Link（{s[5:]}）"
        return s

    def link_devices(self):
        return self.link.connected_names()
