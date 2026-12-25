#!/bin/bash
# Recovery uses the installed runtime. Preparing a release uses checksum-pinned Python.
set -euo pipefail
if [[ "${1:-}" == --help || "${1:-}" == -h ]]; then
  cat <<'HELP'
Field Lab: bash deploy/bootstrap.sh COMMAND [OPTIONS]
  install/update [--source CHECKOUT] [--offline] [--activate --offshoot-idle]
  activate --release RELEASE_ID --offshoot-idle
  configure --volume MOUNT [--ingest-folder Ingests] [--port 8766]
  configure-offshoot --offshoot-idle | verify-offshoot | ccc-status
  reindex --project PROJECT [--run --offshoot-idle]
  premiere [--home PATH] stage|package|attach-ccx|install|reconcile|verify-runtime|status [OPTIONS]
  desktop [--desktop PATH]
  backup-shortcut [--home PATH] install|bind|status|run-current|run|reconcile-attempt [OPTIONS]
  primary [--home PATH] init|register|status|ledger-path|backup-register|backup-current [OPTIONS]
  cutover [--home PATH] prepare|apply|validate|accept|finish|status [OPTIONS]
  status | doctor | start | stop | reconcile (offline after activation)
  rollback --offshoot-idle
Every command accepts --home PATH. Default: ~/Library/Application Support/Field Lab.
Install/update prepare only unless --activate is explicitly supplied.
See docs/OPERATIONS.md and .agents/skills/field-lab/SKILL.md.
HELP
  exit 0
fi
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CACHE="${FIELD_LAB_CACHE:-$HOME/Library/Caches/Field Lab}"
OFFLINE=0
for arg in "$@"; do [[ "$arg" != --offline ]] || OFFLINE=1; done
[[ "$(uname -s)" == Darwin && "$(uname -m)" == arm64 ]] || { echo 'Requires an Apple Silicon Mac.' >&2; exit 2; }
# The download cache can disappear on a full laptop. Use the same active
# interpreter as the Desktop launcher, keeping field.py handling and locks.
recover_local() {
  local command="$1" home="$HOME/Library/Application Support/Field Lab" release
  shift
  while (( $# )); do
    case "$1" in
      --home) shift; home="${1:-}" ;;
      --home=*) home="${1#*=}" ;;
      --offline) ;; # Recovery already works offline.
      --help|-h) exec /bin/bash "${BASH_SOURCE[0]}" --help ;;
      *) echo "Use $command [--home PATH] [--offline]." >&2; exit 2 ;;
    esac
    [[ -n "$home" ]] || { echo 'Choose the Field Lab installation folder with --home PATH.' >&2; exit 2; }
    shift
  done
  if [[ "$command" == status && ! -L "$home/current" && ! -e "$home/current" ]]; then
    # Before first activation the installation prompt uses status for discovery.
    return 0
  fi
  home="$(cd -P -- "$home" 2>/dev/null && pwd -P)" || { echo "Choose the existing Field Lab installation with --home PATH." >&2; exit 2; }
  release="$(cd -P -- "$home/current" 2>/dev/null && pwd -P)" || release=''
  if [[ ! -L "$home/current" || "${release%/*}" != "$home/releases" ||
        ! "${release##*/}" =~ ^[0-9a-f]{64}$ || ! -x "$release/.venv/bin/python" ]]; then
    echo 'Field Lab could not open the active installation. Check the application folder or repair the installation.' >&2
    exit 2
  fi
  exec "$release/.venv/bin/python" "$REPO/deploy/field.py" "$command" --home "$home"
}
case "${1:-}" in
  status|doctor|start|stop|reconcile) recover_local "$@" ;;
esac
mkdir -p "$CACHE"
SHA=fbf4afef53c2a6b72bb741bc06d5671a9dfaf87bd84e5aa73ac9b3d0d589f14e
ARCHIVE="$CACHE/$SHA"
[[ -f "$ARCHIVE" ]] || ARCHIVE="$CACHE/$SHA.tar.gz"
if [[ ! -f "$ARCHIVE" ]] || [[ "$(shasum -a 256 "$ARCHIVE" | cut -d ' ' -f 1)" != "$SHA" ]]; then
  [[ "$OFFLINE" == 0 ]] || { echo 'Pinned Python archive is not cached; reconnect and retry.' >&2; exit 2; }
  PART="$(mktemp "$CACHE/python-download.XXXXXX")"
  trap 'rm -f "$PART"' EXIT
  curl --fail --location --retry 3 --connect-timeout 20 --max-time 900 'https://github.com/astral-sh/python-build-standalone/releases/download/20261026/cpython-3.12.16%2B20261026-aarch64-apple-darwin-install_only.tar.gz' -o "$PART"
  [[ "$(shasum -a 256 "$PART" | cut -d ' ' -f 1)" == "$SHA" ]] || { echo 'Python checksum mismatch; nothing executed.' >&2; exit 2; }
  mv "$PART" "$ARCHIVE"
fi
# Never execute a previously extracted interpreter: rebuild it from the pinned archive.
BOOT="$(mktemp -d "$CACHE/python-stage.XXXXXX")"
trap 'rm -rf "$BOOT"' EXIT
# Exact official archive checksum was verified before extraction.
tar -xzf "$ARCHIVE" -C "$BOOT"
[[ -x "$BOOT/python/bin/python3" ]] || { echo 'Python archive layout mismatch' >&2; exit 2; }
if [[ "${1:-}" == --release ]]; then
  "$BOOT/python/bin/python3" "$REPO/deploy/bootstrap.py" "$@" --cache "$CACHE"
else
  "$BOOT/python/bin/python3" "$REPO/deploy/field.py" "$@"
fi
