#!/usr/bin/env bash
# Scans tracked files AND full git history for key-like strings. Run before every push.
PAT='sk-proj-|sk-[A-Za-z0-9]{20,}|tvly-[A-Za-z0-9]|ak_live_|ctxt_secret_|eyJ[A-Za-z0-9_-]{20,}\.|postgres(ql)?://[^ ]*:[^ ]+@'
fail=0
echo "== working tree =="
if git grep -nEI "$PAT" -- . ':!scripts/check_secrets.sh' ':!docs'; then fail=1; fi
echo "== history =="
if git log -p --all | grep -v 'PAT=' | grep -nE "$PAT" | head -5 | grep .; then fail=1; fi
[ "$fail" -eq 0 ] && echo "OK: no key-like strings found" || { echo "FAIL: possible secret"; exit 1; }
