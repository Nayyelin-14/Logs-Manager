#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOST="${SYSLOG_HOST:-127.0.0.1}"
PORT="${SYSLOG_PORT:-514}"
REWRITE_TIMESTAMP=false
POSITIONAL=()

usage() {
  echo "Usage: $0 [--now] [udp|tcp|logger] [file]"
  echo "  --now  Rewrite Syslog header timestamps to the current UTC time."
}

for arg in "$@"; do
  case "$arg" in
    --now) REWRITE_TIMESTAMP=true ;;
    --help|-h) usage; exit 0 ;;
    *) POSITIONAL+=("$arg") ;;
  esac
done

MODE="${POSITIONAL[0]:-udp}"
FILE="${POSITIONAL[1]:-${SCRIPT_DIR}/syslog_firewall.log}"
if (( ${#POSITIONAL[@]} > 2 )); then
  usage >&2
  exit 1
fi

if [[ ! -f "${FILE}" ]]; then
  echo "File not found: ${FILE}" >&2
  exit 1
fi

read_messages() {
  if [[ "$REWRITE_TIMESTAMP" == false ]]; then
    cat -- "$FILE"
    return
  fi

  python3 - "$FILE" <<'PY'
import re
import sys
from datetime import datetime, timezone

rfc3164 = re.compile(rb"^(<\d{1,3}>)?[A-Z][a-z]{2}\s+\d{1,2} \d{2}:\d{2}:\d{2}(?=\s)")
rfc5424 = re.compile(rb"^((?:<\d{1,3}>)?1\s+)\S+(?=\s)")
months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()

with open(sys.argv[1], "rb") as source:
    for line in source:
        now = datetime.now(timezone.utc)
        header = rfc5424.match(line)
        if header:
            stamp = now.isoformat().replace("+00:00", "Z").encode("ascii")
        else:
            header = rfc3164.match(line)
            stamp = f"{months[now.month - 1]} {now.day:2} {now:%H:%M:%S}".encode("ascii")
        if header:
            line = (header[1] or b"") + stamp + line[header.end():]
        sys.stdout.buffer.write(line)
PY
}

send_messages() {
  case "$MODE" in
    udp) nc -u -w 1 "$HOST" "$PORT" ;;
    tcp) nc -w 2 "$HOST" "$PORT" ;;
    logger)
      while IFS= read -r line || [[ -n "$line" ]]; do
        logger --udp --server "$HOST" --port "$PORT" -- "${line#<*>}"
      done
      ;;
    *) usage >&2; return 1 ;;
  esac
}

read_messages | send_messages

echo "Sent ${FILE} to ${HOST}:${PORT} over ${MODE}."
