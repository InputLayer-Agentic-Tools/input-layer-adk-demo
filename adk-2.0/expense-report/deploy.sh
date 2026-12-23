#!/usr/bin/env bash
# Deploys the demo to your Google Cloud project. You can run it again at any time.
#
#   ./deploy.sh PROJECT_ID [REGION]
#
# It creates paid resources. "Remove everything" in the README deletes them.
set -euo pipefail
cd "$(dirname "$0")"

PROJECT=${1:?Usage: ./deploy.sh PROJECT_ID [REGION]}
REGION=${2:-us-central1}

[[ -f .env ]] || { echo "Create the .env first: cp .env.example .env"; exit 1; }
set -a; source .env; set +a
: "${INPUTLAYER_API_KEY:?Fill it in .env}" "${GEMINI_API_KEY:?Fill it in .env}"

export CLOUDSDK_CORE_PROJECT=$PROJECT CLOUDSDK_CORE_DISABLE_PROMPTS=1
NUMBER=$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')
AGENT_URL=https://expense-agent-$NUMBER.$REGION.run.app
WEBHOOK_URL=https://expense-webhook-$NUMBER.$REGION.run.app/inputlayer-webhook

if [[ -z ${INPUTLAYER_WEBHOOK_SECRET:-} ]]; then
  echo "Nothing was created yet. First:"
  echo "1. In InputLayer, set this webhook in your agent: $WEBHOOK_URL"
  echo "2. Put the secret that it shows in .env, as INPUTLAYER_WEBHOOK_SECRET"
  echo "3. Run this script again"
  exit 1
fi

AGENT_SA=expense-agent@$PROJECT.iam.gserviceaccount.com
WEBHOOK_SA=expense-webhook@$PROJECT.iam.gserviceaccount.com
BUILD_SA=expense-build@$PROJECT.iam.gserviceaccount.com
BUCKET=$PROJECT-expense-files
QUEUE=projects/$PROJECT/locations/$REGION/queues/expense-resume

step() { printf '\n== %s\n' "$*"; }

# A new service account takes a few seconds to exist everywhere.
retry() {
  for _ in {1..8}; do "$@" >/dev/null 2>&1 && return; sleep 8; done
  "$@" >/dev/null
}

step "APIs"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com cloudtasks.googleapis.com \
  secretmanager.googleapis.com aiplatform.googleapis.com storage.googleapis.com \
  iam.googleapis.com

step "Service accounts: each one can do only its part"
for name in expense-agent expense-webhook expense-build; do
  gcloud iam service-accounts describe "$name@$PROJECT.iam.gserviceaccount.com" \
    >/dev/null 2>&1 || gcloud iam service-accounts create "$name"
done
retry gcloud projects add-iam-policy-binding "$PROJECT" --condition=None \
  --member="serviceAccount:$AGENT_SA" --role=roles/aiplatform.user
retry gcloud projects add-iam-policy-binding "$PROJECT" --condition=None \
  --member="serviceAccount:$BUILD_SA" --role=roles/run.builder
# The webhook service signs the tasks of the queue as itself.
retry gcloud iam service-accounts add-iam-policy-binding "$WEBHOOK_SA" \
  --member="serviceAccount:$WEBHOOK_SA" --role=roles/iam.serviceAccountUser

step "Secrets"
secret() { # name, value, who reads it
  gcloud secrets describe "$1" >/dev/null 2>&1 ||
    gcloud secrets create "$1" --replication-policy=automatic
  if [[ $(gcloud secrets versions access latest --secret="$1" 2>/dev/null) != "$2" ]]; then
    printf %s "$2" | gcloud secrets versions add "$1" --data-file=-
  fi
  retry gcloud secrets add-iam-policy-binding "$1" \
    --member="serviceAccount:$3" --role=roles/secretmanager.secretAccessor
}
secret expense-inputlayer-key "$INPUTLAYER_API_KEY" "$AGENT_SA"
secret expense-gemini-key "$GEMINI_API_KEY" "$AGENT_SA"
secret expense-webhook-secret "$INPUTLAYER_WEBHOOK_SECRET" "$WEBHOOK_SA"

step "Bucket for the receipts and the reports"
gcloud storage buckets describe "gs://$BUCKET" >/dev/null 2>&1 ||
  gcloud storage buckets create "gs://$BUCKET" --location="$REGION" \
    --uniform-bucket-level-access --public-access-prevention
retry gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" \
  --member="serviceAccount:$AGENT_SA" --role=roles/storage.objectUser

step "Queue"
gcloud tasks queues describe expense-resume --location="$REGION" >/dev/null 2>&1 ||
  gcloud tasks queues create expense-resume --location="$REGION" \
    --max-attempts=30 --min-backoff=30s --max-backoff=600s
retry gcloud tasks queues add-iam-policy-binding expense-resume --location="$REGION" \
  --member="serviceAccount:$WEBHOOK_SA" --role=roles/cloudtasks.enqueuer

step "Sessions in Agent Platform"
ENGINES=https://$REGION-aiplatform.googleapis.com/v1/projects/$PROJECT/locations/$REGION/reasoningEngines
api() {
  curl -sS --fail-with-body "$@" -H "Content-Type: application/json" \
    -H @<(echo "Authorization: Bearer $(gcloud auth print-access-token)")
}
engine_id() { grep -o 'reasoningEngines/[0-9]*' | head -1 | cut -d/ -f2; }
FOUND=$(api -G "$ENGINES" --data-urlencode 'filter=display_name="expense-report"')
ENGINE=$(engine_id <<<"$FOUND" || true)
if [[ -z $ENGINE ]]; then
  # No code runs there: it only holds the sessions.
  ENGINE=$(api "$ENGINES" -d '{"displayName": "expense-report"}' | engine_id)
fi
echo "$ENGINE"

step "Agent (private)"
gcloud run deploy expense-agent --source=. --region="$REGION" \
  --no-allow-unauthenticated --service-account="$AGENT_SA" \
  --build-service-account="projects/$PROJECT/serviceAccounts/$BUILD_SA" \
  --timeout=900 --memory=1Gi --max-instances=5 --concurrency=10 \
  --set-env-vars="GOOGLE_CLOUD_PROJECT=$PROJECT,AGENT_ENGINE_ID=$ENGINE,AGENT_ENGINE_LOCATION=$REGION,FILES_BUCKET=$BUCKET,MODEL=${MODEL:-},INPUTLAYER_MCP_URL=${INPUTLAYER_MCP_URL:-}" \
  --set-secrets=INPUTLAYER_API_KEY=expense-inputlayer-key:latest,GEMINI_API_KEY=expense-gemini-key:latest
retry gcloud run services add-iam-policy-binding expense-agent --region="$REGION" \
  --member="serviceAccount:$WEBHOOK_SA" --role=roles/run.invoker

step "Webhook (public)"
# InputLayer has no Google account, so the service checks the signature by itself. Many
# organizations refuse --allow-unauthenticated, which would do the same.
IMAGE=$(gcloud run services describe expense-agent --region="$REGION" \
  --format='value(spec.template.spec.containers[0].image)')
gcloud run deploy expense-webhook --image="$IMAGE" --region="$REGION" \
  --no-invoker-iam-check --service-account="$WEBHOOK_SA" --max-instances=5 \
  --command=uvicorn --args=app.webhook:app,--host,0.0.0.0,--port,8080 \
  --set-env-vars="TASKS_QUEUE=$QUEUE,AGENT_URL=$AGENT_URL,QUEUE_SERVICE_ACCOUNT=$WEBHOOK_SA" \
  --set-secrets=INPUTLAYER_WEBHOOK_SECRET=expense-webhook-secret:latest

cat <<DONE

Deployed. The webhook of your agent in InputLayer must be:
$WEBHOOK_URL

Now open the private service in your machine, and follow the README:
gcloud run services proxy expense-agent --project=$PROJECT --region=$REGION
DONE
