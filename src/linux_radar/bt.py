"""Bluetooth の状態確認と、Motivnavi Link とつなぐための準備（スマホ連携画面で使う）"""
import os
import re
from pathlib import Path

MAIN_CONF = Path("/etc/bluetooth/main.conf")
WANT_CONF = {"General": {"FastConnectable": "true"}, "Policy": {"AutoEnable": "true"}}

# root で動かす準備スクリプト（インストール後と、リポジトリから動かすとき）
_REPO_HELPER = Path(__file__).resolve().parents[2] / "packaging" / "bt-setup.sh"
ROOT_HELPER = Path("/usr/lib/linux-radar/bt-setup")


def root_helper():
    return ROOT_HELPER if ROOT_HELPER.exists() else _REPO_HELPER


def conf_ok():
    """main.conf に「高速再接続」と「起動時に自動でオン」が入っているか"""
    try:
        text = MAIN_CONF.read_text(errors="ignore")
    except OSError:
        return False
    section = None
    found = {}
    for line in text.splitlines():
        m = re.match(r"^\s*\[(.+?)\]", line)
        if m:
            section = m.group(1).strip()
            continue
        m = re.match(r"^\s*([A-Za-z]+)\s*=\s*(\S+)", line)
        if m and section in WANT_CONF and m.group(1) in WANT_CONF[section]:
            found[(section, m.group(1))] = m.group(2).lower()
    return all(found.get((s, k)) == v for s, kv in WANT_CONF.items() for k, v in kv.items())


def rfkill_blocked():
    """Bluetooth が rfkill でブロックされているか（ソフト・ハード）"""
    soft = hard = False
    for d in Path("/sys/class/rfkill").glob("rfkill*"):
        try:
            if (d / "type").read_text().strip() != "bluetooth":
                continue
            soft |= (d / "soft").read_text().strip() == "1"
            hard |= (d / "hard").read_text().strip() == "1"
        except OSError:
            continue
    return soft, hard


class BluetoothDoctor:
    """LinkSource（gps.py）と同じ D-Bus 接続を使って、アダプターや端末を調べる・設定する"""

    def __init__(self, link):
        self.link = link

    @property
    def ok(self):
        return hasattr(self.link, "bus")

    def _objects(self):
        dbus = self.link.dbus
        om = dbus.Interface(self.link.bus.get_object("org.bluez", "/"),
                            "org.freedesktop.DBus.ObjectManager")
        return om.GetManagedObjects()

    def state(self):
        st = {"dbus": self.ok, "bluez": False, "adapter": None, "devices": [],
              "conf_ok": conf_ok(), "rfkill": rfkill_blocked()}
        if not self.ok:
            return st
        try:
            objs = self._objects()
        except Exception:  # noqa: BLE001  bluetoothd が動いていない
            return st
        st["bluez"] = True
        for path, ifaces in objs.items():
            if "org.bluez.Adapter1" in ifaces and st["adapter"] is None:
                a = ifaces["org.bluez.Adapter1"]
                st["adapter"] = {"path": str(path), "alias": str(a.get("Alias", "")),
                                 "address": str(a.get("Address", "")), "powered": bool(a.get("Powered")),
                                 "discoverable": bool(a.get("Discoverable")),
                                 "pairable": bool(a.get("Pairable"))}
            if "org.bluez.Device1" in ifaces:
                d = ifaces["org.bluez.Device1"]
                if d.get("Paired") or d.get("Bonded"):
                    st["devices"].append({"path": str(path), "alias": str(d.get("Alias", "")),
                                          "address": str(d.get("Address", "")),
                                          "trusted": bool(d.get("Trusted")),
                                          "connected": bool(d.get("Connected"))})
        st["devices"].sort(key=lambda x: (not x["connected"], x["alias"]))
        return st

    def need_root(self, st):
        return (not st["bluez"] or st["adapter"] is None or st["rfkill"][0] or not st["conf_ok"])

    def _set(self, path, iface, prop, value):
        props = self.link.dbus.Interface(self.link.bus.get_object("org.bluez", path),
                                         "org.freedesktop.DBus.Properties")
        props.Set(iface, prop, value)

    def set_adapter(self, st, **values):
        dbus = self.link.dbus
        conv = {"DiscoverableTimeout": dbus.UInt32, "PairableTimeout": dbus.UInt32}
        for k, v in values.items():
            self._set(st["adapter"]["path"], "org.bluez.Adapter1", k,
                      conv[k](v) if k in conv else dbus.Boolean(v))

    def trust_paired(self, st):
        """ペアリング済みの端末を「信頼済み」にする（以後の接続で確認を出さない）"""
        n = 0
        for d in st["devices"]:
            if not d["trusted"]:
                try:
                    self._set(d["path"], "org.bluez.Device1", "Trusted", self.link.dbus.Boolean(True))
                    n += 1
                except Exception:  # noqa: BLE001
                    pass
        return n


def helper_command():
    """root の準備スクリプトを pkexec で動かすコマンド"""
    return ["pkexec", str(root_helper())] if os.geteuid() != 0 else ["bash", str(root_helper())]
