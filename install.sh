#!/usr/bin/env bash
set -euo pipefail

# Install KBrowser icon and desktop launcher for the current user.
force=0
if [ "${1:-}" = "--force" ]; then
  force=1
elif [ "$#" -gt 0 ]; then
  echo "Usage: $0 [--force]" >&2
  exit 2
fi

repo_dir="$(cd "$(dirname "$0")" && pwd)"
data_dir="${XDG_DATA_HOME:-$HOME/.local/share}"
icon_dir="$data_dir/icons/hicolor/512x512/apps"
icon_path="$icon_dir/kbrowser.png"
desktop_dir="$data_dir/applications"
desktop_path="$desktop_dir/kbrowser.desktop"

mkdir -p "$icon_dir" "$desktop_dir"
cp "$repo_dir/kbrowser.png" "$icon_path"

repo_esc="${repo_dir//&/\\&}"
repo_esc="${repo_esc//|/\\|}"
icon_esc="${icon_path//&/\\&}"
icon_esc="${icon_esc//|/\\|}"

tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT
sed -e "s|@APP_DIR@|$repo_esc|g" -e "s|@ICON_PATH@|$icon_esc|g" "$repo_dir/kbrowser.desktop.in" > "$tmp"
chmod 644 "$tmp"

if [ -f "$desktop_path" ] && ! cmp -s "$tmp" "$desktop_path" && [ "$force" -ne 1 ]; then
  echo "Đã có $desktop_path với nội dung khác; không ghi đè. Chạy lại với --force nếu muốn thay." >&2
  exit 1
fi

install -m 644 "$tmp" "$desktop_path"
echo "Đã cài $desktop_path và icon $icon_path"
