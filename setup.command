#!/bin/bash
set -e
cd "$(dirname "$0")"

if [ "${PVS_MANAGED_PYTHON:-}" != 1 ]; then
  for candidate in python3.11 python3.12 python3; do
    executable=$(command -v "$candidate") || continue
    if [ "$executable" = /usr/bin/python3 ] && ! /usr/bin/xcode-select -p >/dev/null 2>&1; then
      continue
    fi
    if "$executable" -c 'import sys, venv, ensurepip; sys.exit(not ((3,11) <= sys.version_info[:2] <= (3,12)))' 2>/dev/null; then
      exec "$executable" scripts/launcher.py setup "$@"
    fi
  done
fi

architecture=$(/usr/bin/uname -m)
if [ "$architecture" = arm64 ] || [ "$(/usr/sbin/sysctl -n hw.optional.arm64 2>/dev/null || true)" = 1 ]; then
  target=aarch64-apple-darwin
else
  target="${architecture}-apple-darwin"
fi
platform=""
while read -r platform url checksum; do
  if [ "$platform" = "$target" ]; then break; fi
done < scripts/python-runtime.txt
if [ "$platform" != "$target" ]; then
  echo "This Mac is not supported by the automatic Python setup." >&2
  exit 1
fi

cache=.python-runtime
runtime="$target-${checksum:0:12}"
python="$cache/$runtime/bin/python3"
if [ ! -x "$python" ]; then
  mkdir -p "$cache"
  stage=$(mktemp -d "$cache/.bootstrap.XXXXXX")
  trap 'rm -rf "$stage"' EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  echo "Downloading Python for Vajin (about 27 MB)..."
  if ! /usr/bin/curl --fail --location --retry 2 --output "$stage/python.tar.gz" "$url"; then
    echo "Python download failed. Check your internet connection and reopen setup.command." >&2
    exit 1
  fi
  if ! printf '%s  %s\n' "$checksum" "$stage/python.tar.gz" | /usr/bin/shasum -a 256 -c -; then
    echo "Python download failed verification. Reopen setup.command to try again." >&2
    exit 1
  fi
  /usr/bin/tar -xzf "$stage/python.tar.gz" -C "$stage"
  mv "$stage/python" "$stage/$runtime"
  "$stage/$runtime/bin/python3" -c 'import venv, ensurepip'
  mv -n "$stage/$runtime" "$cache/"
  rm -rf "$stage"
  trap - EXIT INT TERM
fi
exec "$python" scripts/launcher.py setup "$@"
