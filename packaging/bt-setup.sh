#!/bin/bash
# レー探（Linux Radar）：Motivnavi Link とつなぐための Bluetooth の準備（root で実行）
#   ・rfkill のブロックを解除
#   ・Bluetooth サービスを有効化して起動
#   ・/etc/bluetooth/main.conf に「高速再接続（FastConnectable）」と
#     「起動時に自動でオン（AutoEnable）」を設定（変えたときだけ Bluetooth を再起動）
# 結果は1行ずつ「OK ...」「NG ...」で出力する（レー探の画面に表示される）
set -u

ok() { echo "OK $*"; }
ng() { echo "NG $*"; }

if command -v rfkill >/dev/null 2>&1; then
  if rfkill unblock bluetooth; then ok "Bluetooth のブロック（rfkill）を解除しました"
  else ng "Bluetooth のブロック（rfkill）を解除できませんでした"; fi
fi

systemctl enable bluetooth.service >/dev/null 2>&1
if systemctl start bluetooth.service; then ok "Bluetooth サービスを起動しました"
else ng "Bluetooth サービスを起動できませんでした（bluez が入っているか確認してください）"; fi

CONF="${LINUX_RADAR_BT_CONF:-/etc/bluetooth/main.conf}"
RESULT="$(python3 - "$CONF" <<'PY'
import os, re, shutil, sys
path = sys.argv[1]
want = {"General": {"FastConnectable": "true"}, "Policy": {"AutoEnable": "true"}}
lines = open(path, encoding="utf-8", errors="ignore").read().splitlines() if os.path.exists(path) else []
done = set()
section = None
out = []
for line in lines:
    m = re.match(r"^\s*\[(.+?)\]", line)
    if m:
        # 前のセクションに足りないキーを足してから次へ
        if section in want:
            for k, v in want[section].items():
                if (section, k) not in done:
                    out.append(f"{k} = {v}")
                    done.add((section, k))
        section = m.group(1).strip()
        out.append(line)
        continue
    m = re.match(r"^\s*#?\s*([A-Za-z]+)\s*=", line)
    if m and section in want and m.group(1) in want[section] and (section, m.group(1)) not in done:
        out.append(f"{m.group(1)} = {want[section][m.group(1)]}")
        done.add((section, m.group(1)))
        continue
    out.append(line)
if section in want:
    for k, v in want[section].items():
        if (section, k) not in done:
            out.append(f"{k} = {v}")
            done.add((section, k))
for s, kv in want.items():
    missing = [(k, v) for k, v in kv.items() if (s, k) not in done]
    if missing:
        out += ["", f"[{s}]"] + [f"{k} = {v}" for k, v in missing]
new = "\n".join(out) + "\n"
old = "\n".join(lines) + "\n" if lines else ""
if new == old:
    print("SAME")
else:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path) and not os.path.exists(path + ".linux-radar.bak"):
        shutil.copy2(path, path + ".linux-radar.bak")
    with open(path, "w", encoding="utf-8") as f:
        f.write(new)
    print("CHANGED")
PY
)"

case "$RESULT" in
  CHANGED)
    if systemctl restart bluetooth.service; then
      sleep 2
      ok "Bluetooth の設定（高速再接続・起動時に自動でオン）を変更して、再起動しました"
    else
      ng "Bluetooth の設定は変えましたが、再起動に失敗しました"
    fi ;;
  SAME) ok "Bluetooth の設定はすでに整っています" ;;
  *) ng "Bluetooth の設定ファイル（$CONF）を更新できませんでした" ;;
esac
exit 0
