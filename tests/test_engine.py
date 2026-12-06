"""判定ロジックのシミュレーション:  python3 tests/test_engine.py"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from linux_radar.engine import Engine, Fix  # noqa: E402
from linux_radar.store import DEFAULT_SETTINGS, new_camera  # noqa: E402


class S(dict):
    def alert_on(self, k):
        return self["alerts"].get(k, True)


def settings(**kw):
    s = S({**DEFAULT_SETTINGS, "alerts": dict(DEFAULT_SETTINGS["alerts"])})
    s.update(kw)
    return s


def drive(cams, start, heading, kmh, seconds, sett=None, jitter=0.0):
    """start から heading 方向へ一定速度で走る（1秒ごと）"""
    eng = Engine(sett or settings())
    eng.set_cameras(cams)
    lat, lon = start
    v = kmh / 3.6
    out = []
    for i in range(seconds):
        dlat = v * math.cos(math.radians(heading)) / 110540
        dlon = v * math.sin(math.radians(heading)) / (111320 * math.cos(math.radians(lat)))
        lat += dlat
        lon += dlon
        j = jitter * math.sin(i * 1.7)
        for ev in eng.update(Fix(lat + j / 110540, lon, v, heading, t=float(i))):
            if ev.kind != "update":
                out.append((i, ev.kind, ev.key, round(ev.distance), ev.camera["name"]))
    return out


def show(title, events):
    print(f"--- {title}")
    for e in events:
        print("   ", e)


base = (35.0, 139.0)
# 北へ 2km 先にオービス
north_2k = (base[0] + 2000 / 110540, base[1])
cam = new_camera(name="正面", lat=north_2k[0], lon=north_2k[1])

ev = drive([cam], base, 0, 60, 180)
show("正面のオービスを 60km/h で通過", ev)
assert [e[2] for e in ev] == ["1000", "500", "200", "pass"], ev

ev = drive([cam], base, 0, 120, 100)
show("120km/h で通過", ev)
assert [e[2] for e in ev] == ["1000", "500", "200", "pass"], ev

# 反対車線（南向きを取り締まる）
cam_rev = new_camera(name="反対車線", lat=north_2k[0], lon=north_2k[1] + 15 / 91000, direction=180.0)
ev = drive([cam_rev], base, 0, 60, 180)
show("反対車線のオービス（向き=南）→ 鳴らない", ev)
assert ev == [], ev

# 後ろにあるオービス（南 300m）
cam_back = new_camera(name="後ろ", lat=base[0] - 300 / 110540, lon=base[1])
ev = drive([cam_back], base, 0, 60, 60)
show("後ろのオービス → 鳴らない", ev)
assert ev == [], ev

# 横道（東 600m、北上する道と交差しない）
cam_side = new_camera(name="横道", lat=base[0] + 800 / 110540, lon=base[1] + 600 / 91000, axis=90.0)
ev = drive([cam_side], base, 0, 60, 120)
show("横の道（東西方向の道路沿い）→ 鳴らない", ev)
assert ev == [], ev

# 距離ごとのオン・オフ
ev = drive([cam], base, 0, 60, 180, settings(alerts={"1000": False, "500": True, "200": False, "pass": True}))
show("1km と 200m をオフ", [e for e in ev])
print("    （sound=False のイベントは画面・音とも出さない）")

# GPS のふらつき（±5m）
ev = drive([cam], base, 0, 50, 200, jitter=5)
show("GPS が ±5m ふらつく", ev)
assert [e[2] for e in ev] == ["1000", "500", "200", "pass"], ev
# 速度に関係ない取締り：200m 手前で1回だけ。警報 / 表示のみ / オフ
def drive_ev(cams, sett=None):
    eng = Engine(sett or settings())
    eng.set_cameras(cams)
    lat, lon = base
    v = 40 / 3.6
    out = []
    for i in range(240):
        lat += v / 110540
        for ev in eng.update(Fix(lat, lon, v, 0.0, t=float(i))):
            if ev.kind != "update":
                out.append((ev.kind, ev.key, round(ev.distance), ev.sound, ev.display))
    return out


sig = new_camera(name="交差点", lat=north_2k[0], lon=north_2k[1], kind="signal")
ev = drive_ev([sig])
show("信号無視取締（既定＝警報）を 40km/h で通過", ev)
assert [(e[0], e[1], e[3], e[4]) for e in ev] == [("stage", "rule-signal", True, True),
                                                   ("pass", "pass", False, False)], ev
assert 170 <= ev[0][2] <= 200, ev
ev = drive_ev([sig], settings(rule_modes={"signal": "display"}))
show("表示のみ", ev)
assert [(e[0], e[3], e[4]) for e in ev] == [("stage", False, True), ("pass", False, False)], ev
ev = drive_ev([sig], settings(rule_modes={"signal": "off"}))
show("オフ", ev)
assert ev == [], ev
stop = new_camera(name="一時停止", lat=north_2k[0], lon=north_2k[1], kind="stop")
ev = drive_ev([stop], settings(rule_modes={"signal": "off"}))
assert [e[1] for e in ev] == ["rule-stop", "pass"], ev  # 種類ごとに別の設定
trk = new_camera(name="追尾式", lat=north_2k[0], lon=north_2k[1], kind="tracking")
ev = drive_ev([trk])
assert [e[1] for e in ev] == ["1000", "500", "200", "pass"], ev  # 追尾式は速度の取締り
print("速度に関係ない取締り OK")

print("OK: すべてのシナリオが想定どおり")
