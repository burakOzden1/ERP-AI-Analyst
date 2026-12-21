#!/bin/sh
# n8n start: on the first run, import both workflows pointed at the analyst container, then start n8n.
# The Gmail credential and the recipient address are still set by hand in the n8n editor.
set -eu

marker=/home/node/.n8n/.analyst-workflows-imported
if [ ! -f "$marker" ]; then
    mkdir -p /tmp/workflows
    for name in weekly_report daily_alerts; do
        sed 's#http://127.0.0.1:8000#http://app:8000#' "/workflows/$name.json" > "/tmp/workflows/$name.json"
        n8n import:workflow --input="/tmp/workflows/$name.json"
    done
    touch "$marker"
fi

exec n8n start
