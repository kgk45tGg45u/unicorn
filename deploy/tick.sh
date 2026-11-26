#!/usr/bin/env bash
# The ONE cron job of a Unicorn site (every 20 minutes or so). It does two things, in this order:
#   1. run_site.sh ensure   starts the web app if it is not running (after a reboot or a crash); silent when all is well
#   2. manage.py tick       does what is due: the daily work (once a day, after 00:05) and the queued jobs
# The first comes first on purpose: if something is wrong with Python or the database, the web app is still restarted.
# `flock -n` means: if the last tick is still going, this one does nothing (one runner at a time).
# Cron mails whatever a job prints. `manage.py tick` always prints a line ("0 job(s) run."), so that line is thrown
# away here; errors still reach the mail (they go to stderr), and so does "not running, starting".
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "${HERE}/../.." && pwd)"
mkdir -p "${ROOT}/run"

"${HERE}/run_site.sh" ensure
status=$?

exec 9>"${ROOT}/run/tick.lock"
flock -n 9 || exit "${status}"
"${HERE}/manage.sh" tick >/dev/null || status=$?
exit "${status}"
