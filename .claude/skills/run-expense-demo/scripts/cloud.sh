#!/usr/bin/env bash
# Talks to the demo in Google Cloud, with the account signed in gcloud.
#
#   cloud.sh PROJECT_ID webhook-url | check | start | report SESSION_ID | logs
set -euo pipefail
cd "$(dirname "$0")/../../../../adk-2.0/expense-report"

PROJECT=${1:?Usage: cloud.sh PROJECT_ID COMMAND}
REGION=${REGION:-us-central1}
NUMBER=$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')
AGENT=https://expense-agent-$NUMBER.$REGION.run.app
WEBHOOK=https://expense-webhook-$NUMBER.$REGION.run.app/inputlayer-webhook

code() { curl -sS -o /dev/null -w '%{http_code}' -X POST "$@" -d '{}'; }
call() { # the token does not appear in the output nor in the list of processes
  curl -sS "$@" -H @<(echo "Authorization: Bearer $(gcloud auth print-identity-token)")
}

case ${2:-} in
webhook-url) echo "$WEBHOOK" ;;
check)
  echo "webhook: $(code "$WEBHOOK") (401 is right: public, and it wants a signature)"
  echo "agent: $(code "$AGENT/reports") (403 is right: private)"
  ;;
start)
  call -w '\n%{http_code}\n' "$AGENT/reports" -H 'Content-Type: application/json' \
    -d @app/data/report.json
  ;;
report)
  FILE=output/cloud/${3:?Which session?}.html
  mkdir -p output/cloud
  STATUS=$(call -o "$FILE" -w '%{http_code}' "$AGENT/reports/$3")
  if [[ $STATUS == 200 ]]; then echo "Report: $PWD/$FILE"
  else echo "$STATUS: $(cat "$FILE")"; rm "$FILE"; fi
  ;;
logs)
  for service in expense-webhook expense-agent; do
    echo "== $service"
    gcloud run services logs read "$service" --project="$PROJECT" --region="$REGION" --limit=30
  done
  echo "== tasks waiting in the queue"
  gcloud tasks list --queue=expense-resume --location="$REGION" --project="$PROJECT"
  ;;
*) echo "Commands: webhook-url, check, start, report SESSION_ID, logs"; exit 1 ;;
esac
