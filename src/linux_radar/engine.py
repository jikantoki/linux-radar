"""オービス接近の判定（GUI に依存しない部分）

・start_distance（既定 1.5km）以内に入ったら判定を開始
・前方にあり（進行方向 ±40°）、近づいていて、向きが合うものだけを対象にする
・1km / 500m / 200m を初めて下回ったときと、通過したときにイベントを出す
・速度に関係ない取締り（信号無視・一時停止など）は 200m 手前で1回だけ知らせ、
  種類ごとの設定で 警報（音と画面）／表示のみ／オフ を切り替える
"""
import time
from collections import deque
from dataclasses import dataclass, field

from .geo import angle_diff, axis_diff, bbox_deg, bearing_deg, distance_m
from .store import PASS_KEY, STAGES, is_rule_kind

MIN_HEADING_SPEED = 2.8   # m/s（約10km/h）。これより遅いと GPS の進行方向は当てにならない
FRONT_TOLERANCE = 40      # 前方とみなす角度（遠いとき）
FRONT_TOLERANCE_NEAR = 70 # 近いとき（道路の横にあるぶん角度が開く）
DIRECTION_TOLERANCE = 60  # オービスの向きと進行方向の差の許容
AXIS_TOLERANCE = 45       # 道路の軸との差の許容


@dataclass
class Fix:
    lat: float
    lon: float
    speed: float = None    # m/s
    course: float = None   # 度
    t: float = field(default_factory=time.monotonic)
    source: str = ""


@dataclass
class Event:
    kind: str              # "stage" / "pass" / "update" / "end"
    camera: dict
    distance: float
    key: str = ""          # "1000" / "500" / "200" / "pass"
    sound: bool = True     # 音を鳴らすか
    display: bool = None   # 警告を画面に出すか（None なら sound と同じ）

    def __post_init__(self):
        if self.display is None:
            self.display = self.sound


class _Track:
    def __init__(self, d):
        self.dists = deque([d], maxlen=4)
        self.min_d = d
        self.fired = set()
        self.passed = False


class Engine:
    def __init__(self, settings):
        self.settings = settings
        self.cameras = []
        self.tracks = {}
        self.heading = None
        self.speed = None
        self._last_fix = None
        self._heading_ref = None  # 進行方向を位置の変化から求めるための基準点

    def set_cameras(self, cameras):
        self.cameras = [c for c in cameras if c.get("enabled", True)]
        alive = {c["id"] for c in self.cameras}
        self.tracks = {k: v for k, v in self.tracks.items() if k in alive}

    # ---------------------------------------------------------------- 速度と進行方向
    def _update_motion(self, fix):
        last = self._last_fix
        speed = fix.speed
        if speed is None and last and fix.t > last.t:
            speed = distance_m(last.lat, last.lon, fix.lat, fix.lon) / (fix.t - last.t)
        self.speed = speed
        heading = None
        if fix.course is not None and speed is not None and speed >= MIN_HEADING_SPEED:
            heading = fix.course
        else:
            ref = self._heading_ref
            if ref is None:
                self._heading_ref = fix
            elif distance_m(ref.lat, ref.lon, fix.lat, fix.lon) >= 15:
                heading = bearing_deg(ref.lat, ref.lon, fix.lat, fix.lon)
                self._heading_ref = fix
            elif self.heading is not None and fix.t - ref.t < 20:
                heading = self.heading
        if speed is not None and speed < 1.0:
            heading = None  # 停車中
        self.heading = heading
        self._last_fix = fix

    # ---------------------------------------------------------------- 条件
    def _front_ok(self, fix, cam, d):
        if not self.settings["front_filter"] or d < 40:
            return True
        if self.heading is None:
            return False
        tol = FRONT_TOLERANCE if d > 150 else FRONT_TOLERANCE_NEAR
        return angle_diff(bearing_deg(fix.lat, fix.lon, cam["lat"], cam["lon"]), self.heading) <= tol

    def _direction_ok(self, cam):
        if self.heading is None:
            return True
        if cam.get("direction") is not None:
            return angle_diff(self.heading, float(cam["direction"])) <= DIRECTION_TOLERANCE
        if cam.get("axis") is not None:
            return axis_diff(self.heading, float(cam["axis"])) <= AXIS_TOLERANCE
        return True

    # ---------------------------------------------------------------- 速度に関係ない取締り
    def rule_mode(self, cam):
        """None（速度の取締り）か "alert" / "display" / "off" """
        if not is_rule_kind(cam.get("kind")):
            return None
        return (self.settings["rule_modes"] or {}).get(cam["kind"], "alert")

    def _rule_distance(self):
        return float(self.settings["rule_distance"])

    def _candidates(self, fix, radius):
        dlat, dlon = bbox_deg(fix.lat, radius)
        for cam in self.cameras:
            if self.rule_mode(cam) == "off":
                continue
            if abs(cam["lat"] - fix.lat) <= dlat and abs(cam["lon"] - fix.lon) <= dlon:
                d = distance_m(fix.lat, fix.lon, cam["lat"], cam["lon"])
                if d <= radius:
                    yield cam, d

    # ---------------------------------------------------------------- メイン
    def update(self, fix):
        self._update_motion(fix)
        start = float(self.settings["start_distance"])
        events = []
        seen = set()
        for cam, d in self._candidates(fix, start + 200):
            cid = cam["id"]
            seen.add(cid)
            tr = self.tracks.get(cid)
            mode = self.rule_mode(cam)
            if tr is None:
                # 速度に関係ない取締りは、知らせる距離の倍の手前から見始める（近づいているかを確かめるため）
                begin = start if mode is None else min(start, self._rule_distance() * 2)
                if d <= begin and self.heading is not None and self._front_ok(fix, cam, d) \
                        and self._direction_ok(cam):
                    self.tracks[cid] = _Track(d)
                continue
            tr.dists.append(d)
            tr.min_d = min(tr.min_d, d)
            if tr.passed:
                continue
            active = bool(tr.fired)

            # 通過の判定（いちばん近づいた後に離れ始めた）
            behind = self.heading is not None and angle_diff(
                bearing_deg(fix.lat, fix.lon, cam["lat"], cam["lon"]), self.heading) > 100
            if (active or tr.min_d <= 250) and (
                    (tr.min_d <= 80 and d > tr.min_d + 15) or
                    (behind and tr.min_d <= 150 and d > tr.min_d + 10)):
                tr.passed = True
                if mode is None:
                    events.append(Event("pass", cam, d, PASS_KEY, self.settings.alert_on(PASS_KEY)))
                elif active:
                    events.append(Event("pass", cam, d, PASS_KEY, False))  # 表示を消すだけ
                continue

            dists = tr.dists
            approaching = len(dists) >= 3 and dists[-1] < dists[-3] - 3
            receding = len(dists) >= 3 and dists[-1] > dists[-3] + 10
            front = self.heading is None or self._front_ok(fix, cam, d)

            if receding and not front:
                # 曲がって離れていった（通過していない）
                del self.tracks[cid]
                if active:
                    events.append(Event("end", cam, d))
                continue

            if approaching and front and self._direction_ok(cam) and mode is not None:
                if d <= self._rule_distance() and not tr.fired:
                    tr.fired.add("rule")
                    events.append(Event("stage", cam, d, "rule-" + cam["kind"],
                                        sound=(mode == "alert"), display=True))
                    continue
            elif approaching and front and self._direction_ok(cam):
                crossed = [(k, th) for k, th, _ in STAGES if d <= th and k not in tr.fired]
                if crossed:
                    key = crossed[-1][0]          # 一度に複数越えたら一番近い段階だけ鳴らす
                    tr.fired.update(k for k, _ in crossed)
                    events.append(Event("stage", cam, d, key, self.settings.alert_on(key)))
                    continue
            if active:
                events.append(Event("update", cam, d))

        for cid in [c for c in self.tracks if c not in seen]:
            tr = self.tracks.pop(cid)
            if tr.fired and not tr.passed:
                cam = next((c for c in self.cameras if c["id"] == cid), None)
                if cam:
                    events.append(Event("end", cam, tr.dists[-1]))
        return events

    def nearest_ahead(self, fix, radius=5000):
        """状態画面用：前方で一番近いオービス"""
        best = None
        for cam, d in self._candidates(fix, radius):
            if self.rule_mode(cam) is not None and d > self._rule_distance():
                continue  # 速度に関係ない取締りは、知らせる距離に入ってから
            if self.heading is not None and self.settings["front_filter"] and \
                    not self._front_ok(fix, cam, d):
                continue
            if best is None or d < best[1]:
                best = (cam, d)
        return best
