"""警告音の再生：最初の音（mp3, 選択可）→ 残り距離の音声 の順に鳴らす

Qt Multimedia が使えればそれで、使えなければ mpv / ffplay で鳴らす。
音量は 0〜500%。Qt Multimedia は 100% までしか出せないので、
100% を超えるときは mpv / ffplay の音量フィルターで増幅して鳴らす。
"""
import shutil
from pathlib import Path

from PyQt6.QtCore import QObject, QProcess, QUrl

from . import store

try:
    from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
except ImportError:  # python3-pyqt6.qtmultimedia が無い
    QMediaPlayer = None


class AlertPlayer(QObject):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.queue = []
        self.proc = None
        self.player = None
        if QMediaPlayer is not None:
            self.output = QAudioOutput(self)
            self.player = QMediaPlayer(self)
            self.player.setAudioOutput(self.output)
            self.player.mediaStatusChanged.connect(self._on_status)
            self.player.errorOccurred.connect(self._on_error)

    def prefix_file(self):
        p = self.settings["prefix_sound"]
        if p and Path(p).is_file():
            return Path(p)
        return store.default_prefix_sound()

    def play_alert(self, key, kind=None):
        """key: "1000" / "500" / "200" / "pass" / "rule-<種類>"、kind: オービスの種類（読み上げを変える）"""
        files = [self.prefix_file()]
        if self.settings["voice_enabled"]:
            v = store.voice_file(key, kind)
            if v:
                files.append(v)
        self.play_files(files)

    def play_files(self, files):
        files = [Path(f) for f in files if f and Path(f).is_file()]
        self.stop()
        if self._volume() > 100 and self.can_amplify():
            self._play_external(files)  # 増幅は外部プレーヤーで
        elif self.player is not None:
            self.queue = files
            self._next()
        else:
            self._play_external(files)

    def stop(self):
        self.queue = []
        if self.player is not None:
            self.player.stop()
        if self.proc and self.proc.state() != QProcess.ProcessState.NotRunning:
            self.proc.kill()

    def _volume(self):
        """設定の音量（0〜500 %）"""
        try:
            return max(0, min(store.MAX_VOLUME, int(self.settings["volume"])))
        except (TypeError, ValueError):
            return 100

    @staticmethod
    def can_amplify():
        """100% を超える音量で鳴らせるか（mpv か ffplay が必要）"""
        return bool(shutil.which("mpv") or shutil.which("ffplay"))

    # -- Qt Multimedia
    def _next(self):
        if not self.queue:
            return
        f = self.queue.pop(0)
        self.output.setVolume(min(100, self._volume()) / 100.0)
        self.player.setSource(QUrl.fromLocalFile(str(f)))
        self.player.play()

    def _on_status(self, status):
        if status in (QMediaPlayer.MediaStatus.EndOfMedia, QMediaPlayer.MediaStatus.InvalidMedia):
            self._next()

    def _on_error(self, *_):
        # Qt 側で再生できない環境なら、以後は外部プレーヤーに切り替える
        rest = [Path(self.player.source().toLocalFile())] + self.queue
        self.player = None
        self._play_external(rest)

    # -- 外部プレーヤー
    def _play_external(self, files):
        if not files:
            return
        vol = self._volume()
        gain = f"{vol / 100:.2f}"
        if shutil.which("mpv"):
            if vol > 100:
                # mpv の --volume は 3 乗カーブなので、増幅は音量フィルター（倍率そのまま）で行う
                level = ["--volume=100", f"--af=lavfi=[volume={gain}]"]
            else:
                level = [f"--volume={vol}"]
            args = ["--no-video", "--really-quiet", "--no-terminal"] + level + [str(f) for f in files]
            prog = "mpv"
        elif shutil.which("ffplay"):
            # ffplay は1ファイルずつなので、順番に呼ぶ
            self.queue = files[1:]
            level = ["-af", f"volume={gain}"] if vol > 100 else ["-volume", str(vol)]
            args = ["-nodisp", "-autoexit", "-loglevel", "quiet"] + level + [str(files[0])]
            prog = "ffplay"
        else:
            return
        self.proc = QProcess(self)
        if prog == "ffplay":
            self.proc.finished.connect(lambda *_: self._play_external(self.queue))
        self.proc.start(prog, args)
