#!/usr/bin/env bash
# Starts ndag_runner.py if it is not already running (the runner holds a file
# lock, so a second copy exits immediately). Called from cron every 10 minutes
# and at reboot.
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="$HOME/miniconda3/envs/sparcfl/bin/python"
mkdir -p "$REPO/ndag/logs" "$REPO/ndag/state"
cd "$REPO" || exit 1
nohup "$PY" ndag/ndag_runner.py >> ndag/logs/runner.log 2>&1 &
