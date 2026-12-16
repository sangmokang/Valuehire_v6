#!/bin/bash
set -eu
launchctl print "gui/$(id -u)/local.valueconnect.recruiting-v2" 2>/dev/null | grep -E '^\s*(state|pid|last exit code) =' || echo stopped
sqlite3 -cmd ".timeout 10000" -readonly "$HOME/.vh-data/recruiting-v2/queue.sqlite" "select status,count(*),error from jobs group by status,error"
