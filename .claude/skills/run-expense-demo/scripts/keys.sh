#!/usr/bin/env bash
# Says which settings of the .env are filled, without showing any value.
cd "$(dirname "$0")/../../../../adk-2.0/expense-report" || exit 1
[[ -f .env ]] || cp .env.example .env
echo "$PWD/.env"
for key in INPUTLAYER_API_KEY GEMINI_API_KEY INPUTLAYER_WEBHOOK_SECRET; do
  if grep -qE "^$key=[^[:space:]\"']+[[:space:]]*$" .env; then echo "$key: filled"
  elif grep -qE "^$key=.*[^[:space:]]" .env; then echo "$key: remove the spaces or quotes"
  else echo "$key: empty"; fi
done
