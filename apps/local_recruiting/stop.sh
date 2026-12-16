#!/bin/bash
set -eu
target=gui/$(id -u)/local.valueconnect.recruiting-v2
if launchctl print "$target" >/dev/null 2>&1; then launchctl bootout "$target"; fi
