#!/usr/bin/env bash
# Fails if the repo (working tree + .git history) exceeds 10 MB. Run before every push in Phase 2 and before submission.
set -euo pipefail
LIMIT_KB=$((9 * 1024))   # 9 MB safety margin
git gc --quiet 2>/dev/null || true
GIT_KB=$(du -sk .git | cut -f1)
TREE_KB=$(git ls-files -z | xargs -0 du -ck 2>/dev/null | tail -1 | cut -f1)
echo ".git: ${GIT_KB} KB | tracked files: ${TREE_KB} KB | limit: ${LIMIT_KB} KB"
echo "Largest tracked files:"; git ls-files -z | xargs -0 du -k 2>/dev/null | sort -rn | head -5
FIX_KB=$(du -sk fixtures 2>/dev/null | cut -f1 || echo 0)
echo "fixtures: ${FIX_KB} KB (cap 500)"
[ "$FIX_KB" -le 500 ] || { echo "FAIL: fixtures > 500 KB"; exit 1; }
TOTAL=$((GIT_KB + TREE_KB))
[ "$TOTAL" -le "$LIMIT_KB" ] && echo "OK" || { echo "FAIL: too big"; exit 1; }
