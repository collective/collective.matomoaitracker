#!/bin/sh
# Write every AI bot request Varnish delivers as a JSON line to $LOG_FILE, for
# the shipper of collective.matomoaitracker.  With other $QUERY and
# $FORMAT_FILE values it writes other requests, with a format file mounted in
# the container.
#
# There is no logrotate in the container, so rotate here: every
# $ROTATE_INTERVAL seconds the log is renamed to $LOG_FILE.1 (replacing the
# previous one) and varnishncsa reopens it on SIGHUP.  The shipper finishes
# reading $LOG_FILE.1 first, so it may be down for one interval without
# losing requests.  ROTATE_INTERVAL=0 turns this off.
#
# A log of more than $ROTATE_SIZE bytes is rotated earlier, so a flood of
# requests cannot fill the disk; ROTATE_SIZE=0 turns that off.
set -eu

LOG_FILE=${LOG_FILE:-/var/log/varnish/ai-bots.log}
QUERY=${QUERY:-VCL_Log:ai-bot}
FORMAT_FILE=${FORMAT_FILE:-/etc/varnish/ai-bots.format}
ROTATE_INTERVAL=${ROTATE_INTERVAL:-86400}
ROTATE_SIZE=${ROTATE_SIZE:-100000000}

# Varnish may not have created its shared memory log yet.
until varnishlog -d -k 1 > /dev/null 2>&1; do
    echo "Waiting for Varnish in /var/lib/varnish/varnishd"
    sleep 5
done

# Daemon mode: only then varnishncsa reopens its log on SIGHUP, in the
# foreground it exits.
PID_FILE=/tmp/varnishncsa.pid
varnishncsa -c -j -a -t off -D -P "$PID_FILE" \
    -q "$QUERY" \
    -f "$FORMAT_FILE" \
    -w "$LOG_FILE"
pid=$(cat "$PID_FILE")
echo "varnishncsa writes $QUERY to $LOG_FILE"

trap 'kill -TERM "$pid"; exit 0' TERM INT

rotation_due() {
    [ -s "$LOG_FILE" ] || return 1
    if [ "$ROTATE_INTERVAL" -gt 0 ] && [ "$elapsed" -ge "$ROTATE_INTERVAL" ]; then
        return 0
    fi
    [ "$ROTATE_SIZE" -gt 0 ] && [ "$(stat -c %s "$LOG_FILE")" -gt "$ROTATE_SIZE" ]
}

elapsed=0
while kill -0 "$pid" 2> /dev/null; do
    sleep 10 &
    wait $! || true
    elapsed=$((elapsed + 10))
    if rotation_due; then
        mv -f "$LOG_FILE" "$LOG_FILE.1"
        kill -HUP "$pid"
        elapsed=0
    fi
done

# varnishncsa stopped: let Docker or Swarm restart the container.
echo "varnishncsa stopped"
exit 1
