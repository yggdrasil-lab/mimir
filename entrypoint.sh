#!/bin/sh
set -eu

fail() {
  echo "ERROR: $*" >&2
  exit 1
}

# Escape a string for safe inclusion inside YAML double quotes
yaml_quote() {
  printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g'
}

MODE="${QUARTZ_MODE:-}"
case "$MODE" in
  docs|wiki) ;;
  "") fail "QUARTZ_MODE is required (expected 'docs' or 'wiki')" ;;
  *) fail "Invalid QUARTZ_MODE '$MODE' (expected 'docs' or 'wiki')" ;;
esac

[ -n "${BASE_URL:-}" ] || fail "BASE_URL is required"
[ -n "${PAGE_TITLE:-}" ] || fail "PAGE_TITLE is required"

case "$BASE_URL$PAGE_TITLE" in
  *"
"*) fail "BASE_URL and PAGE_TITLE must not contain newlines" ;;
esac

BASE_CONFIG="/usr/src/app/quartz.${MODE}.yaml"
[ -f "$BASE_CONFIG" ] || fail "Missing base config: $BASE_CONFIG"

RUNTIME_CONFIG="/tmp/quartz.runtime.yaml"
ESCAPED_BASE_URL="$(yaml_quote "$BASE_URL")"
ESCAPED_PAGE_TITLE="$(yaml_quote "$PAGE_TITLE")"

cat > "$RUNTIME_CONFIG" <<EOF
extends: ${BASE_CONFIG}
configuration:
  baseUrl: "${ESCAPED_BASE_URL}"
  pageTitle: "${ESCAPED_PAGE_TITLE}"
EOF

CONTENT_DIR="/usr/src/app/content"
INDEX_LINK="${CONTENT_DIR}/index.md"

if [ "$MODE" = "docs" ]; then
  INDEX_TARGET="${CONTENT_DIR}/04-references/systems/index.md"
else
  INDEX_TARGET="${CONTENT_DIR}/04-references/index.md"
fi

if [ ! -e "$INDEX_LINK" ] && [ ! -L "$INDEX_LINK" ] && [ -f "$INDEX_TARGET" ]; then
  ln -s "$INDEX_TARGET" "$INDEX_LINK"
fi

if [ "${1:-}" = "build-only" ]; then
  OUT_DIR="${2:-}"
  [ -n "$OUT_DIR" ] || fail "build-only requires an output directory argument"
  exec npx quartz build --config "$RUNTIME_CONFIG" --output "$OUT_DIR" --concurrency 1
fi

exec npx quartz build --config "$RUNTIME_CONFIG" --serve --port 8080 --concurrency 1
