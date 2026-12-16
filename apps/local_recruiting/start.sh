#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
label=local.valueconnect.recruiting-v2
domain=gui/$(id -u)
if launchctl print "$domain/$label" >/dev/null 2>&1; then exec ./status.sh; fi
mkdir -p "$HOME/Library/LaunchAgents"
plist="$HOME/Library/LaunchAgents/$label.plist"
.venv/bin/python - "$plist" <<'PY'
import plistlib,sys,pathlib
root=pathlib.Path.cwd()
template=plistlib.load(open('service/agent.plist','rb'))
template.update(WorkingDirectory=str(root),ProgramArguments=[str(root/'.venv/bin/python'),'-B',str(root/'worker.py')])
plistlib.dump(template,open(sys.argv[1],'wb'))
PY
plutil -lint "$plist"
launchctl bootstrap "$domain" "$plist"
./status.sh
