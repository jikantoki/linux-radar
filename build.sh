#!/bin/bash
# Linux Radar の deb を作る:  ./build.sh  →  dist/linux-radar.deb
#   ./build.sh --install  … 作ってそのまま apt でインストール
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
if ! command -v dpkg-deb >/dev/null 2>&1; then
  echo "dpkg-deb が見つかりません（Debian / Ubuntu 系でビルドしてください）。" >&2
  exit 1
fi
DEB="$ROOT/dist/linux-radar.deb"
bash "$ROOT/packaging/build-deb.sh" "$DEB" >/dev/null
echo "作成しました: $DEB"
dpkg-deb -f "$DEB" Package Version
if [ "${1:-}" = "--install" ]; then
  SUDO=""
  [ "$(id -u)" -ne 0 ] && SUDO="sudo"
  $SUDO apt-get -o DPkg::Lock::Timeout=600 install -y "$DEB"
fi
