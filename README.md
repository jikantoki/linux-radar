# Linux Radar（レー探）

Motivnavi OS 用のオービス・取締りスポット警報アプリです（アプリ ID：`xyz.enoki.motivnavi.radar`、日本語名：レー探）。
アプリを開いていなくても裏で見張り、近づくと **音と画面** でお知らせします。

製作: **エノキ電気 ENOKI ELECTRONICS** — https://enoki.xyz

## できること

- ログインと同時に裏で起動して見張り続けます（ウィンドウを閉じても止まりません。トレイから開けます）
- オービスの **1.5km 手前から判定** を始め、**1km・500m・200m・通過時** に警告
  - 画面：全画面のアプリ（Android Auto など）の上に、残り距離と **GPS から求めた今の速度** を大きく表示
  - 音：最初に警告音（好きな mp3 に変更可）→ 続けて残り距離を読み上げ。音量は 0〜200%（既定 200%）
  - 距離ごとに警告のオン・オフを設定画面で切り替え
- 誤報を減らす判定
  - 進行方向の前方（±40°）にあり、実際に近づいているものだけ対象
  - 取り締まる向きが分かっているオービスは、向きが合うときだけ
  - OSM から取得するときに、一方通行の道の上にあるオービスは向きを、対面通行の道なら道路の軸を自動で推定
- オービス情報は端末内の JSON（`~/.local/share/linux-radar/cameras.json`）に保存し、画面から追加・編集・削除
  - OpenStreetMap（`highway=speed_camera`）から取得済みのオービス情報（`data/osm-cameras.json`）を **最初から同梱**。インストールしてすぐ使えます
  - アプリの更新で同梱データが新しくなると、自分で追加・編集・削除した内容を保ったまま一度だけ取り込みます
  - 取り直しは「設定」画面の「OpenStreetMap から取り直す」から（自分で追加・編集・削除した内容は保たれます）
- **地図画面**：OpenStreetMap の地図に、オービスの位置・取り締まる向き・制限速度と、現在地・進行方向を表示
  - 指でなぞって移動、2本指でつまんで拡大・縮小、ダブルタップで拡大、＋／－ボタン
  - 「✎ 編集」で、十字の位置や現在地に追加、タップして選んだオービスの編集・移動（ドラッグか「十字の位置へ移動」）・削除
  - 見た場所の地図は `~/.cache/linux-radar/tiles` に保存し、オフラインでも表示します
- オービス情報の **インポート・エクスポート**（「オービス」画面）
  - **JSON**：レー探どうしで丸ごとやり取りする形式。GeoJSON（Point）も読み込めます
  - **CSV**：Excel などで編集する形式（UTF-8 BOM 付きで書き出し。読み込みは UTF-8 / Shift_JIS、
    見出しは `name,lat,lon,kind,direction,limit,memo` のほか「名前・緯度・経度・種類・向き・制限速度・メモ」も可）
  - 書き出しは「すべて」か「自分で追加・編集した分だけ」を選べます
  - 読み込みは「追加（同じ場所・同じ向きのものは飛ばす）」か「置き換え」を選べます
- GPS は 2 通り
  - **USB の GPS 受信機**（gpsd 経由で自動認識）
  - **Android スマホ＋Motivnavi Link**：スマホに登録したこの端末と Bluetooth でつながると、スマホが自動で位置を送ります（RFCOMM で NMEA を受信）
  - どちらも無いときは、画面と通知で GPS のつなぎ方を案内します

## インストール

```bash
sudo git clone https://github.com/jikantoki/linux-radar.git /motivnavi/linux-radar
cd /motivnavi/linux-radar
sudo ./build.sh            # dist/linux-radar.deb を作る
sudo apt install ./dist/linux-radar.deb
```

`./build.sh --install` でビルドからインストールまでまとめて行えます。
インストール・アップデートが終わると、ログイン中のユーザーの画面ですぐに裏で見張りを始めます（アップデート前の版は自動で止めます）。ログインしていないユーザーは次回ログインから自動で始まります。
「ログインしたら自動で見張りを始める」をオフにしたユーザーでは起動しません。インストール直後に起動させたくないときは `sudo LINUX_RADAR_NO_START=1 apt install ./dist/linux-radar.deb`。

### 必要なもの

- `python3-pyqt6`・`python3-dbus`・`bluez`（Kubuntu には入っています）
- 音の再生：`python3-pyqt6.qtmultimedia`（無ければ `mpv` で鳴らします）
- 100% を超える音量（既定 200%、最大 200%）で鳴らすには `mpv`（または `ffplay`）。deb の推奨パッケージに入っています
- USB の GPS 受信機を使うなら `gpsd`

## Motivnavi Link（Android）との接続

レー探の「スマホ連携」画面で行います。

1. **Bluetooth を準備する（ワンクリック）**：Bluetooth のオン・rfkill の解除・サービスの起動・受信の準備・
   ペアリング済み端末の「信頼」・`/etc/bluetooth/main.conf` の設定（`FastConnectable`・`AutoEnable`）をまとめて行います。
   システムの設定を変えるときだけ pkexec でパスワードを聞きます（変更前の設定は `main.conf.linux-radar.bak` に保存）
2. **スマホとペアリングする**：3分間この端末をスマホから見つけられる状態にします。スマホの Bluetooth 設定でペアリングすると、
   その端末を自動で「信頼済み」にします
3. スマホの Motivnavi Link で権限を許可し、「接続先を選ぶ」でこのタブレットを選びます
4. 以後は、Bluetooth がつながるたびにスマホが自動で位置を送り始め、切れると止まります

「いまの状態」に、つまずきやすい箇所（サービス・ブロック・受信の準備・接続の有無）が ✔／✖ で表示されます。

通信は Bluetooth の RFCOMM（UUID `5a1d7e2c-8b3f-4c6a-9e0d-6d6f74697667`, チャンネル 23）で、
中身は NMEA（`$GPRMC`・`$GPGGA`）を 1 秒ごとに送るだけです。

## 音声の差し替え

- 最初に鳴る警告音：設定画面の「mp3 を選ぶ」
- 残り距離の読み上げ：`~/.local/share/linux-radar/voice/` に
  `1000.mp3`・`500.mp3`・`200.mp3`・`pass.mp3` を置くと、同梱の音声の代わりに使います

## 同梱のオービス情報を作り直す

```bash
python3 tools/fetch-osm.py   # data/osm-cameras.json を更新
```

## ファイル構成

| 場所 | 内容 |
|---|---|
| `src/linux_radar/` | 本体（`main.py` 常駐・トレイ、`engine.py` 判定、`gps.py` gpsd と Bluetooth、`ui.py` 画面、`mapview.py` 地図、`overlay.py` 警告表示、`audio.py` 音、`store.py` JSON、`transfer.py` インポート・エクスポート、`osm.py` OSM 取得） |
| `data/` | 既定の警告音・読み上げ音声・同梱の OSM データ |
| `packaging/` | deb 用のファイルとアイコン（`icons/gen-icons.py` で再生成） |
| `tests/` | 判定ロジックのシミュレーションなど（`python3 tests/test_engine.py`） |

## ライセンスと出典

- オービスの位置：© OpenStreetMap contributors（[ODbL 1.0](https://www.openstreetmap.org/copyright)）。
  このリポジトリの `data/osm-cameras.json` も ODbL で提供します
- 読み上げ音声：Open JTalk と HTS voice “Mei”（© Nagoya Institute of Technology, MMDAgent Project Team, CC BY 3.0）で作成

※ 警告はあくまで補助です。登録されていないオービスや撤去済みのものもあり得ます。制限速度を守って安全運転してください。
