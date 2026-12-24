#!/bin/sh
# Checks the hosted app's public health endpoint; on failure, pipes one line to
# EGEO_CLOUD_ALERT_CMD (for example `hermes send -t telegram`), or prints it.
set -u

base=${EGEO_CLOUD_BASE_URL:-https://app.egeoagents.com}
base=${base%/}
alert=${EGEO_CLOUD_ALERT_CMD:-cat}

tries=0
while [ "$tries" -lt 3 ]; do
	code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 "$base/healthz" || true)
	if [ "$code" = 200 ]; then
		exit 0
	fi
	tries=$((tries + 1))
	sleep 10
done
echo "E-GEO Cloud health check failed: $base/healthz returned ${code:-no answer}" | sh -c "$alert"
exit 1
