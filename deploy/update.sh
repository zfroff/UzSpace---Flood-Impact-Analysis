#!/usr/bin/env bash
# Pull the deployed branch; restart the app only when something changed.
# Run by uzspace-update.timer every 2 minutes. Usage: update.sh <branch>
set -euo pipefail

BRANCH="${1:-feature/demo-app}"
cd /opt/uzspace

git fetch -q origin "$BRANCH"
LOCAL=$(git rev-parse HEAD)
REMOTE=$(git rev-parse "origin/$BRANCH")
[ "$LOCAL" = "$REMOTE" ] && exit 0

OLD_REQ=$(git show "$LOCAL:requirements.txt" | sha1sum)
git reset -q --hard "origin/$BRANCH"
NEW_REQ=$(sha1sum < requirements.txt)
if [ "$OLD_REQ" != "$NEW_REQ" ]; then
  .venv/bin/pip install -q -r requirements.txt
fi

sudo systemctl restart uzspace-app.service
# the bot runs only once a token is configured and the unit is enabled
if systemctl is-enabled --quiet uzspace-bot.service 2>/dev/null; then
  sudo systemctl restart uzspace-bot.service
fi
echo "$(date -Is) deployed $(git log --oneline -1)"
