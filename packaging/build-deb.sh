#!/bin/bash
# Linux Radar の deb パッケージを作る:  ./packaging/build-deb.sh [出力先.deb]
# 通常はリポジトリ直下の ./build.sh から呼ぶ（dist/linux-radar.deb を作る）
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PKGNAME="linux-radar"

BASE_VERSION="$(sed -n 's/^APP_VERSION = "\(.*\)"/\1/p' "$ROOT/src/linux_radar/main.py")"
VERSION="$BASE_VERSION"
GIT=(git -c "safe.directory=$ROOT" -C "$ROOT")
if command -v git >/dev/null 2>&1 && "${GIT[@]}" rev-parse HEAD >/dev/null 2>&1; then
  STAMP="$(TZ=UTC "${GIT[@]}" log -1 --format=%cd --date=format-local:%Y%m%d%H%M%S)"
  VERSION="${BASE_VERSION}+git${STAMP}.$("${GIT[@]}" rev-parse --short=7 HEAD)"
fi

OUT="$ROOT/dist"
DEB="${1:-$OUT/${PKGNAME}_${VERSION}_all.deb}"
mkdir -p "$(dirname "$DEB")"
BUILD="$(mktemp -d)"
trap 'rm -rf "$BUILD"' EXIT
STAGE="$BUILD/${PKGNAME}_${VERSION}_all"
PYDIR="$STAGE/usr/lib/python3/dist-packages/linux_radar"
SHARE="$STAGE/usr/share/$PKGNAME"

install -d "$STAGE/DEBIAN" "$STAGE/usr/bin" "$PYDIR" "$SHARE/sounds" "$SHARE/voice" "$SHARE/ui" \
           "$STAGE/usr/share/applications" "$STAGE/etc/xdg/autostart" \
           "$STAGE/usr/share/icons/hicolor/scalable/apps" "$STAGE/usr/share/doc/$PKGNAME"

# 本体
install -m 644 "$ROOT"/src/linux_radar/*.py "$PYDIR/"
install -m 755 "$ROOT/packaging/linux-radar.sh" "$STAGE/usr/bin/linux-radar"
# Bluetooth の準備（root で動かすスクリプトと、そのための polkit の定義）
install -D -m 755 "$ROOT/packaging/bt-setup.sh" "$STAGE/usr/lib/$PKGNAME/bt-setup"
install -D -m 644 "$ROOT/packaging/xyz.enoki.motivnavi.radar.policy" \
                  "$STAGE/usr/share/polkit-1/actions/xyz.enoki.motivnavi.radar.policy"

# 同梱データ（警告音・読み上げ・OSM のオービス情報）
install -m 644 "$ROOT"/data/sounds/*.mp3 "$SHARE/sounds/"
install -m 644 "$ROOT"/data/voice/*.mp3 "$SHARE/voice/"
install -m 644 "$ROOT"/data/ui/* "$SHARE/ui/"
install -m 644 "$ROOT/data/osm-cameras.json" "$SHARE/"
# 独自に調べたオービス情報は data/preset-cameras.csv から作る（CSV に間違いがあればここで止まる）
python3 "$ROOT/tools/presets.py" --out "$SHARE/preset-cameras.json"
chmod 644 "$SHARE/preset-cameras.json"

# デスクトップ統合・自動起動
install -m 644 "$ROOT/packaging/linux-radar.desktop" \
               "$STAGE/usr/share/applications/xyz.enoki.motivnavi.radar.desktop"
install -m 644 "$ROOT/packaging/linux-radar-autostart.desktop" \
               "$STAGE/etc/xdg/autostart/xyz.enoki.motivnavi.radar-autostart.desktop"
install -m 644 "$ROOT/packaging/icons/linux-radar.svg" \
               "$STAGE/usr/share/icons/hicolor/scalable/apps/linux-radar.svg"
for s in 16 22 24 32 48 64 128 256 512; do
  install -D -m 644 "$ROOT/packaging/icons/linux-radar-$s.png" \
                    "$STAGE/usr/share/icons/hicolor/${s}x${s}/apps/linux-radar.png"
done
install -m 644 "$ROOT/README.md" "$STAGE/usr/share/doc/$PKGNAME/README.md"
install -m 644 "$ROOT/packaging/copyright" "$STAGE/usr/share/doc/$PKGNAME/copyright"

find "$STAGE/usr" "$STAGE/etc" -type d -exec chmod 755 {} +
SIZE="$(du -sk "$STAGE/usr" | cut -f1)"
sed -e "s/@VERSION@/$VERSION/" -e "s/@SIZE@/$SIZE/" "$ROOT/packaging/control.in" > "$STAGE/DEBIAN/control"
# メンテナースクリプト（Windows で編集して CRLF になっていても動くよう、改行を LF にそろえる）
for s in prerm postinst; do
  sed 's/\r$//' "$ROOT/packaging/$s" > "$STAGE/DEBIAN/$s"
  chmod 755 "$STAGE/DEBIAN/$s"
done
echo "/etc/xdg/autostart/xyz.enoki.motivnavi.radar-autostart.desktop" > "$STAGE/DEBIAN/conffiles"

dpkg-deb --root-owner-group -Zxz --build "$STAGE" "$DEB" >/dev/null
echo "$DEB"
