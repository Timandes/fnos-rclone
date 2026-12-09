#!/bin/sh
# Run only against disposable local data, with no real remote configuration.
set -eu
binary=${1:?usage: smoke_test.sh /absolute/path/to/rclone}
case "$binary" in /*) ;; *) echo 'an absolute binary path is required' >&2; exit 1 ;; esac
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT HUP INT TERM
export HOME="$work/home" XDG_CONFIG_HOME="$work/config" XDG_CACHE_HOME="$work/cache"
export RCLONE_CONFIG="$work/rclone.conf"
mkdir -p "$HOME" "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME" "$work/source/中文 空格" "$work/copy"
: > "$RCLONE_CONFIG"
test "$(id -u)" -ne 0 || { echo 'run this smoke test as a non-root user' >&2; exit 1; }
"$binary" version | tee "$work/version"
grep -Fx 'rclone v1.76.0' "$work/version"
test -z "$("$binary" listremotes)"
printf 'first\n' > "$work/source/中文 空格/file.txt"
printf 'removed\n' > "$work/source/old.txt"
"$binary" copy "$work/source" "$work/copy"
"$binary" check "$work/source" "$work/copy"
cmp "$work/source/中文 空格/file.txt" "$work/copy/中文 空格/file.txt"
rm "$work/source/old.txt"
printf 'changed\n' > "$work/source/中文 空格/file.txt"
printf 'new\n' > "$work/source/new.txt"
"$binary" sync "$work/source" "$work/copy"
"$binary" check "$work/source" "$work/copy"
test ! -e "$work/copy/old.txt"
cmp "$work/source/new.txt" "$work/copy/new.txt"
cmp "$work/source/中文 空格/file.txt" "$work/copy/中文 空格/file.txt"
export RCLONE_CONFIG_SMOKE_TYPE=local
"$binary" copy "$work/source" "smoke:$work/remote-copy"
"$binary" check "$work/source" "smoke:$work/remote-copy"
test ! -s "$RCLONE_CONFIG"
echo 'PASS: version, empty config, copy, sync, deletion, Unicode, checksums, environment remote'
