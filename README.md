# Linux Radar（レー探）

Motivnavi OS 用のオービス・取締りスポット警報アプリです（アプリ ID：`xyz.enoki.motivnavi.radar`、日本語名：レー探）。
アプリを開いていなくても裏で見張り、近づくと **音と画面** でお知らせします。

製作: **エノキ電気 ENOKI ELECTRONICS** — https://enoki.xyz

🗺️ **取締スポット一覧（Web 版）：<https://speed.enoki.xyz>** — 登録しているオービスと取締りスポットを、ブラウザーの地図で確かめられます

## できること

- ログインと同時に裏で起動して見張り続けます（初めてログインしたときも画面は開かず、警報だけ出します。ウィンドウを閉じても止まりません。トレイから開けます）
- オービスの **1.5km 手前から判定** を始め、**1km・500m・200m・通過時** に警告
  - 画面：全画面のアプリ（Android Auto など）の上に、残り距離と **GPS から求めた今の速度** を大きく表示
  - 音：最初に警告音（好きな mp3 に変更可）→ 続けて残り距離を読み上げ。音量は 0〜500%（既定 300%。音が小さいので 300% 以上がおすすめ）
  - 距離ごとに警告のオン・オフを設定画面で切り替え
- **速度に関係ない取締り**（信号無視・歩行者妨害・一時停止・通行禁止）は **200m 手前で1回だけ** 知らせます
  - 種類ごとに「警報（音と画面）／表示のみ（画面だけ）／オフ」を設定画面で選べます（既定はすべて警報）
  - 画面の表示は青。地図のマーカーは、信号無視＝信号機・歩行者妨害＝横断歩道・一時停止＝止まれ の絵、
    通行禁止＝四角に「禁」（絵は `data/ui/kind-<種類>.svg`）。読み上げは `rule-<種類>.mp3`
- 誤報を減らす判定
  - 進行方向の前方（±40°）にあり、実際に近づいているものだけ対象
  - 取り締まる向きが分かっているオービスは、向きが合うときだけ
  - OSM から取得するときに、一方通行の道の上にあるオービスは向きを、対面通行の道なら道路の軸を自動で推定
- オービス情報は端末内の JSON（`~/.local/share/linux-radar/cameras.json`）に保存し、画面から追加・編集・削除
  - OpenStreetMap（`highway=speed_camera`）から取得済みのオービス情報（`data/osm-cameras.json`）を **最初から同梱**。インストールしてすぐ使えます
  - アプリの更新で同梱データが新しくなると、自分で追加・編集・削除した内容を保ったまま一度だけ取り込みます
  - 取り直しは「設定」画面の「OpenStreetMap から取り直す」から（自分で追加・編集・削除した内容は保たれます）
  - OSM に無いものは、独自に調べた分として `data/preset-cameras.csv` に書いて同梱しています（下の「独自に調べたオービス情報」）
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
- 100% を超える音量（既定 300%、最大 500%）で鳴らすには `mpv`（または `ffplay`）。deb の推奨パッケージに入っています
- USB の GPS 受信機を使うなら `gpsd`

## 取締スポット一覧の Web ページ（Docker）

**公開中：<https://speed.enoki.xyz>**（スマホ・パソコンのブラウザーで、登録しているオービスと取締りスポットを地図で確かめられます。
アプリとしてインストールも可）。アプリの「アプリ情報」画面と「オービス」画面からも開けます。

自分の環境で動かすときは、リポジトリの直下で次を実行すると、Leaflet の地図で取締スポットを一覧できるページが開きます。

```bash
docker compose up -d
# → http://localhost:16060/
```

- `/`：地図と一覧（検索・種類や出典での絞り込み・現在地・場所ごとのリンク）
- `/about.html`：説明ページ（使い方・マーカーの見かた・種類・データの出典）
- どのページの「製作者情報」からも、製作者情報のダイアログを開けます
- データは `data/osm-cameras.json` と `data/preset-cameras.json` をそのまま読みます。
  CSV を直して `python3 tools/presets.py` を実行すれば、ページを再読み込みするだけで反映されます
- ページの中身は `web/`、nginx の設定は `docker/nginx.conf`。止めるときは `docker compose down`
- **PWA 対応**：ブラウザーの「インストール」（ページ右上のボタン）でアプリとして使えます。一度開いたページと見た地図は
  保存され、オフラインでも表示できます（インストールとオフライン動作は https か localhost で開いたときだけ有効）。
  ページの中身を変えたら `web/sw.js` の `VERSION` を上げてください
- **OGP**：SNS にリンクを貼ると `web/assets/og.jpg`（1920×1080）が出ます。`og:url`・`og:image` などのアドレスは
  公開先の `https://speed.enoki.xyz` で書いています（別の場所で公開するときは `web/index.html`・`web/about.html` を書き換えてください）
- OGP 画像と PWA のスクリーンショット（`web/assets/screenshots/`）は、ページを起動した状態で
  `python3 tools/make-web-images.py` を実行すると作り直せます（playwright が必要）

## 独自に調べたオービス情報（data/preset-cameras.csv）

OpenStreetMap に無いオービスは `data/preset-cameras.csv` に書くと、アプリに同梱されます。

1. `data/preset-cameras.csv` を Excel などで開いて編集する
   - 列：`ID, 名前, 緯度,経度, 種類, 向き, 制限速度, メモ, 有効`
   - 「緯度,経度」の列には、Google マップでコピーした `35.66399, 140.02060` をそのまま貼れます
   - **新しい行の ID は空欄**にします。一度付いた ID は変えないでください（消した ID は再利用しません）
   - 種類は「固定オービス / 追尾式取締 / 光電管速度取締 / 速度取締スポット / 信号無視取締 / 歩行者妨害取締 /
     一時停止取締 / 通行禁止取締 / その他」（空欄なら固定オービス）。「信号無視取締重点スポット」のような書き方でも、
     キーワードから判断します。
     向きは取り締まる車の進行方向（北=0・東=90・南=180・西=270、または「北東」などの8方位）。空欄も可
   - 有効：空欄か ○ で警告する、× で警告しない
2. `python3 tools/presets.py` を実行する
   - 新しい行に ID を付けて CSV に書き戻し（ID 以外のセルは書いたまま）、`data/preset-cameras.json` を作り直します
   - 間違いがあれば行番号つきで知らせ、何も書き換えません
3. CSV と JSON をコミットする（`build.sh` でも CSV から作り直し、ID の無い行があれば止まります）

各端末では、本人が編集・削除していない分だけ、この内容に合わせて追加・更新・削除されます。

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
  `1000.mp3`・`500.mp3`・`200.mp3`・`pass.mp3`・`rule-signal.mp3` など（`rule-<種類>.mp3`）を置くと、同梱の音声の代わりに使います
- 速度の取締りは、種類ごとに読み上げが変わります（固定オービスは「500メートル先、オービスです」、追尾式取締は「500メートル先、追尾式の取締りエリアです」など）。
  種類ごとの音声は `<種類>-<距離>.mp3`（`tracking-500.mp3`・`photo-pass.mp3` など。種類は `tracking`・`photo`・`spot`・`other`）で、
  `~/.local/share/linux-radar/voice/` に置くと差し替えられます。固定オービスは種類の付かない `500.mp3` などを使います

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
