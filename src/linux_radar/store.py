"""設定とオービス情報（JSON）の読み書き"""
import copy
import json
import os
import time
import uuid
from pathlib import Path

APP_ID = "linux-radar"

# 同梱データ（開発時はリポジトリの data/、インストール後は /usr/share/linux-radar）
_REPO_DATA = Path(__file__).resolve().parents[2] / "data"
ASSET_DIR = Path(os.environ.get("LINUX_RADAR_ASSETS") or
                 (_REPO_DATA if _REPO_DATA.is_dir() else Path("/usr/share") / APP_ID))

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / APP_ID
DATA_DIR = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / APP_ID
SETTINGS_FILE = CONFIG_DIR / "settings.json"
CAMERAS_FILE = DATA_DIR / "cameras.json"
USER_VOICE_DIR = DATA_DIR / "voice"

# 警告の段階（キー, しきい値m, 画面表示）
STAGES = [("1000", 1000, "1km先"), ("500", 500, "500m先"), ("200", 200, "200m先")]
PASS_KEY = "pass"

MAX_VOLUME = 500  # 100% を超えると音を増幅して鳴らす
SETTINGS_VERSION = 3

KINDS = {
    # 速度の取締り（1km・500m・200m・通過時に警告）
    "fixed": "固定オービス",
    "tracking": "追尾式取締",
    "photo": "光電管速度取締",
    "spot": "速度取締スポット",
    # 速度に関係ない取締り（200m 手前から。種類ごとに 警報／表示のみ／オフ）
    "signal": "信号無視取締",
    "pedestrian": "歩行者妨害取締",
    "stop": "一時停止取締",
    "restriction": "通行禁止取締",
    "other": "その他",
}
RULE_KINDS = ["signal", "pedestrian", "stop", "restriction"]
RULE_MODES = {"alert": "警報", "display": "表示のみ", "off": "オフ"}

# 種類の書き方の揺れ（CSV・インポート用）。完全一致 → キーワードの順に調べる
KIND_ALIASES = {"取締りスポット": "spot", "取締スポット": "spot", "オービス": "fixed", "固定": "fixed"}
KIND_KEYWORDS = [
    ("信号", "signal"), ("歩行者", "pedestrian"), ("横断", "pedestrian"),
    ("一時停止", "stop"), ("一時不停止", "stop"), ("一旦停止", "stop"),
    ("通行禁止", "restriction"), ("通行止", "restriction"), ("進入禁止", "restriction"),
    ("通行区分", "restriction"), ("通行帯", "restriction"),
    ("追尾", "tracking"), ("覆面", "tracking"), ("パトカー", "tracking"), ("白バイ", "tracking"),
    ("光電管", "photo"), ("ネズミ", "photo"), ("レーダー", "photo"), ("移動式", "spot"),
    ("オービス", "fixed"), ("速度", "spot"), ("取締", "spot"), ("スポット", "spot"), ("その他", "other"),
]


def kind_from_text(text):
    """「信号無視取締重点スポット」のような書き方から種類（キー）を求める。分からなければ None"""
    t = (text or "").strip()
    if not t:
        return None
    if t in KINDS:
        return t
    for k, label in KINDS.items():
        if t == label:
            return k
    if t in KIND_ALIASES:
        return KIND_ALIASES[t]
    for word, k in KIND_KEYWORDS:
        if word in t:
            return k
    return None


def is_rule_kind(kind):
    """速度に関係ない取締りか"""
    return kind in RULE_KINDS

DEFAULT_SETTINGS = {
    "alerts": {"1000": True, "500": True, "200": True, "pass": True},
    "start_distance": 1500,      # 判定を始める距離 (m)
    "prefix_sound": "",          # 最初に鳴らす mp3（空なら既定の音）
    "voice_enabled": True,       # 残り距離の読み上げ
    "volume": 300,               # 0〜500（%）。100 を超えると増幅して鳴らす（音が小さいので 300 以上がおすすめ）
    "front_filter": True,        # 進行方向の前方にあるオービスだけ対象にする
    "rule_modes": {k: "alert" for k in RULE_KINDS},  # 速度に関係ない取締り：alert / display / off
    "rule_distance": 200,        # 速度に関係ない取締りを知らせる距離 (m)
    "welcome_done": False,
    "settings_version": SETTINGS_VERSION,
}


def _atomic_write(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, path)


def _read_json(path: Path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- 設定
class Settings:
    def __init__(self):
        self.data = copy.deepcopy(DEFAULT_SETTINGS)
        saved = _read_json(SETTINGS_FILE)
        if isinstance(saved, dict):
            for k, v in saved.items():
                if k == "alerts" and isinstance(v, dict):
                    self.data["alerts"].update({kk: bool(vv) for kk, vv in v.items()})
                elif k == "rule_modes" and isinstance(v, dict):
                    self.data["rule_modes"].update({kk: vv for kk, vv in v.items()
                                                    if kk in RULE_KINDS and vv in RULE_MODES})
                elif k in self.data:
                    self.data[k] = v
            version = saved.get("settings_version", 1)
            if version < SETTINGS_VERSION:
                # 旧版の既定（1: 90%、2: 200%）のままなら、新しい既定の 300% にする
                if saved.get("volume") in (None, {1: 90, 2: 200}.get(version)):
                    self.data["volume"] = DEFAULT_SETTINGS["volume"]
                self.data["settings_version"] = SETTINGS_VERSION
        try:
            self.data["volume"] = max(0, min(MAX_VOLUME, int(self.data["volume"])))
        except (TypeError, ValueError):
            self.data["volume"] = DEFAULT_SETTINGS["volume"]

    def __getitem__(self, key):
        return self.data[key]

    def __setitem__(self, key, value):
        self.data[key] = value
        self.save()

    def alert_on(self, key):
        return bool(self.data["alerts"].get(key, True))

    def rule_mode(self, kind):
        """速度に関係ない取締りの扱い：alert（音と画面）/ display（画面だけ）/ off"""
        return self.data["rule_modes"].get(kind, "alert")

    def set_rule_mode(self, kind, mode):
        self.data["rule_modes"][kind] = mode
        self.save()

    def set_alert(self, key, on):
        self.data["alerts"][key] = bool(on)
        self.save()

    def save(self):
        _atomic_write(SETTINGS_FILE, self.data)


# ---------------------------------------------------------------- 音声ファイル
def default_prefix_sound():
    return ASSET_DIR / "sounds" / "alert.mp3"


def bundled_cameras():
    """アプリに同梱しているオービス情報（OpenStreetMap から取得済みのもの）"""
    return _read_json(ASSET_DIR / "osm-cameras.json") or {}


def bundled_presets():
    """アプリに同梱している、独自に調べて追加したオービス情報（data/preset-cameras.json）"""
    data = _read_json(ASSET_DIR / "preset-cameras.json") or {}
    return [c for c in data.get("cameras") or []
            if isinstance(c, dict) and c.get("id") and "lat" in c and "lon" in c]


def voice_file(key, kind=None):
    """残り距離の音声。
    key は "1000" / "500" / "200" / "pass"、速度に関係ない取締りは "rule-<種類>"。
    速度の取締りは種類ごとに読み上げを変える（"tracking-500.mp3" なら「500メートル先、追尾式の取締りエリアです」）。
    固定オービスと、種類ごとの音声が無いときは、種類の付かない "500.mp3"（「…オービスです」）を使う。
    ~/.local/share/linux-radar/voice/ に置いたファイルは、同梱の音声より優先する
    （<種類>-<key>.mp3 → <key>.mp3 → 同梱の <種類>-<key>.mp3 → 同梱の <key>.mp3 の順に探す）"""
    names = [f"{key}.mp3"]
    if kind and kind != "fixed" and not key.startswith("rule-"):
        names.insert(0, f"{kind}-{key}.mp3")
    for folder in (USER_VOICE_DIR, ASSET_DIR / "voice"):
        for name in names:
            f = folder / name
            if f.is_file():
                return f
    return None


# ---------------------------------------------------------------- オービス情報
def new_camera(**kw):
    cam = {
        "id": "user-" + uuid.uuid4().hex[:12],
        "source": "user",
        "osm_id": None,
        "edited": False,
        "name": "",
        "lat": 0.0,
        "lon": 0.0,
        "kind": "fixed",
        "direction": None,   # 取り締まる進行方向（度）。分からなければ None
        "axis": None,        # 道路の向き（上り下りを問わない, 度）
        "limit": None,       # 制限速度 (km/h)
        "memo": "",
        "enabled": True,
    }
    cam.update(kw)
    return cam


class CameraStore:
    """~/.local/share/linux-radar/cameras.json を読み書きする"""

    def __init__(self):
        self.meta = {}
        self.cameras = []
        self.deleted_osm_ids = set()
        self.load()

    # -- 読み込み
    def load(self):
        data = _read_json(CAMERAS_FILE)
        seed = bundled_cameras()
        seed_ts = seed.get("osm_timestamp") or ""
        if not isinstance(data, dict):
            # 初回は同梱の OSM データから作る
            data = {"cameras": [], "deleted_osm_ids": []}
            self._apply_osm(data, seed)
            if seed_ts:
                data["bundled_timestamp"] = seed_ts
            _atomic_write(CAMERAS_FILE, data)
        elif seed.get("cameras") and seed_ts > max(data.get("osm_timestamp") or "",
                                                    data.get("bundled_timestamp") or ""):
            # アプリの更新で同梱データが新しくなったら一度だけ取り込む
            # （自分で追加・編集・削除した分は保つ。取り込み済みの版は bundled_timestamp に記録）
            data.setdefault("cameras", [])
            self._apply_osm(data, seed)
            data["bundled_timestamp"] = seed_ts
            _atomic_write(CAMERAS_FILE, data)
        if self._apply_presets(data):
            _atomic_write(CAMERAS_FILE, data)
        self.meta = {k: v for k, v in data.items() if k not in ("cameras", "deleted_osm_ids")}
        self.deleted_osm_ids = set(data.get("deleted_osm_ids") or [])
        self.cameras = [new_camera(**c) for c in data.get("cameras") or []
                        if isinstance(c, dict) and "lat" in c and "lon" in c]

    def save(self):
        data = dict(self.meta)
        data["license_note"] = ("source が osm のデータは © OpenStreetMap contributors "
                                "（ODbL 1.0, https://www.openstreetmap.org/copyright）")
        data["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        data["deleted_osm_ids"] = sorted(self.deleted_osm_ids)
        data["cameras"] = self.cameras
        _atomic_write(CAMERAS_FILE, data)

    # -- 編集
    def get(self, cam_id):
        return next((c for c in self.cameras if c["id"] == cam_id), None)

    def add(self, cam):
        self.cameras.append(cam)
        self.save()

    def update(self, cam_id, **fields):
        cam = self.get(cam_id)
        if not cam:
            return
        cam.update(fields)
        if cam["source"] in ("osm", "preset"):
            cam["edited"] = True  # 次の OSM 更新で上書きしない・「自分で編集した分」として扱う
        self.save()

    def delete(self, cam_id):
        cam = self.get(cam_id)
        if not cam:
            return
        if cam.get("osm_id"):
            self.deleted_osm_ids.add(cam["osm_id"])  # 次の OSM 更新で復活させない
        self.cameras.remove(cam)
        self.save()

    def counts(self):
        """(OSM 由来, 自分で追加) の件数。同梱の独自追加分は preset_count()"""
        osm = sum(1 for c in self.cameras if c["source"] == "osm")
        return osm, len(self.cameras) - osm - self.preset_count()

    def preset_count(self):
        return sum(1 for c in self.cameras if c["source"] == "preset")

    # -- インポート
    def import_cameras(self, incoming, replace=False):
        from .transfer import merge
        self.cameras, added, skipped = merge(self.cameras, incoming, replace)
        # 取り込んだ OSM 由来のものは「削除済み」の記録から外す
        self.deleted_osm_ids -= {c.get("osm_id") for c in incoming if c.get("osm_id")}
        self.save()
        return added, skipped

    def own_cameras(self):
        """自分で追加・編集したもの"""
        return [c for c in self.cameras if c["source"] == "user" or c.get("edited")]

    # -- OSM データの取り込み
    def merge_osm(self, osm_data):
        data = {"cameras": self.cameras, "deleted_osm_ids": list(self.deleted_osm_ids), **self.meta}
        added, removed = self._apply_osm(data, osm_data)
        self.meta = {k: v for k, v in data.items() if k not in ("cameras", "deleted_osm_ids")}
        self.cameras = data["cameras"]
        self.save()
        return added, removed

    @staticmethod
    def _apply_presets(data):
        """同梱の独自追加分（data/preset-cameras.json）を反映する
        ・まだ取り込んでいないもの → 追加
        ・取り込み済みで、自分で編集していないもの → 同梱の内容に合わせる（同梱から消えたら消す）
        ・自分で編集・削除したもの → そのまま（復活・上書きしない）
        取り込んだ id は preset_ids に記録する"""
        presets = {c["id"]: c for c in bundled_presets()}
        seen = set(data.get("preset_ids") or [])
        cams = data.setdefault("cameras", [])
        changed = False
        keep = []
        for c in cams:
            if c.get("source") == "preset" and not c.get("edited"):
                p = presets.get(c.get("id"))
                if p is None:
                    changed = True  # 同梱から外れた
                    continue
                fresh = new_camera(**{**p, "source": "preset", "osm_id": None, "edited": False})
                if fresh != c:
                    c.clear()
                    c.update(fresh)
                    changed = True
            keep.append(c)
        have = {c.get("id") for c in keep}
        for pid, p in presets.items():
            if pid in seen or pid in have:
                continue
            keep.append(new_camera(**{**p, "source": "preset", "osm_id": None, "edited": False}))
            changed = True
        if changed:
            data["cameras"] = keep
        if not set(presets) <= seen:
            data["preset_ids"] = sorted(seen | set(presets))
            changed = True
        return changed

    @staticmethod
    def _apply_osm(data, osm_data):
        """自分で追加・編集したものは残し、OSM 由来の未編集分だけ入れ替える"""
        fresh = osm_data.get("cameras") or []
        deleted = set(data.get("deleted_osm_ids") or [])
        keep = [c for c in data["cameras"] if c.get("source") != "osm" or c.get("edited")]
        kept_ids = {c.get("osm_id") for c in keep if c.get("osm_id")}
        old_ids = {c.get("osm_id") for c in data["cameras"] if c.get("source") == "osm"}
        new = []
        for c in fresh:
            oid = c.get("osm_id")
            if not oid or oid in deleted or oid in kept_ids:
                continue
            new.append(new_camera(**{**c, "id": f"osm-{oid}", "source": "osm", "edited": False}))
        data["cameras"] = keep + new
        if osm_data.get("osm_timestamp"):
            data["osm_timestamp"] = osm_data["osm_timestamp"]
        new_ids = {c["osm_id"] for c in new}
        return len(new_ids - old_ids), len(old_ids - new_ids - kept_ids)
