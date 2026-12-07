#!/usr/bin/env bash
set -eu
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
ln -s /usr/bin/false "$stage/claude"
ln -s /usr/bin/false "$stage/codex"
export PATH="$stage:$PATH" CODEX_ACP_CLI_PATH="$PWD/fixtures/acp/scripted-peer.py"
for failure in auth cancel malformed timeout; do
  mkdir "$stage/$failure"
  cp fixtures/acp/scripted-peer.py "$stage/$failure/peer"
  export CODEX_ACP_CLI_PATH="$stage/$failure/peer" GH_TOKEN=credential-canary
  export SPRING_AI_ACP_HARNESS_TIMEOUT=3s
  if java -cp 'target/classes:target/dependency/*' dev.rookery.Rookery codex-patch "$stage/edit.diff" >"$stage/log" 2>&1; then
    echo "Unexpected success for $failure" >&2; exit 1
  fi
  case "$failure" in
    auth) diagnostic='authentication required';;
    cancel) diagnostic='CANCELLED';;
    malformed) diagnostic='Expected a regular first_line.py';;
    timeout) diagnostic='timed out';;
  esac
  grep -iF "$diagnostic" "$stage/log"
  if grep -q 'credential-canary' "$stage/log"; then echo 'Leaked diagnostic payload' >&2; exit 1; fi
  test ! -e "$stage/edit.diff"
done
