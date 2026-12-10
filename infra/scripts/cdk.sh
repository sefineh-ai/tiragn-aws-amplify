#!/usr/bin/env bash
# Runs a cdk command for one Amplify environment, reading the Amplify side from the Amplify CLI:
#   scripts/cdk.sh preview synth | deploy
set -euo pipefail
env_name="$1"; shift
here="$(cd "$(dirname "$0")/.." && pwd)"
# The alarm email comes from the environment's root env file (git-ignored) unless ALARM_EMAIL is set,
# so a deploy never drops the subscription by accident.
if [[ -z "${ALARM_EMAIL:-}" && -f "$here/../.env.$env_name" ]]; then
  ALARM_EMAIL=$(grep -E '^TIRAGN_ALARM_EMAIL=' "$here/../.env.$env_name" | tail -1 | cut -d= -f2- | tr -d "\"'")
fi
export AWS_REGION=eu-north-1 AWS_DEFAULT_REGION=eu-north-1
cd "$here/../frontend"
branch_json=$(aws amplifygen3 branch list --env "$env_name" --output json)
branch_arn=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["branches"][0]["BranchArn"])' <<<"$branch_json")
branch_name=${branch_arn##*/}
info=$(aws amplifygen3 branch get --name "$branch_name" --env "$env_name" --output json)
db_host=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["Backend"]["DatabaseConnection"]["Host"])' <<<"$info")
backend_url=$(python3 -c 'import json,sys; print(json.load(sys.stdin)["Backend"]["Url"])' <<<"$info")
site=$(aws amplifygen3 env get --env "$env_name" --output json | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("Url") or d.get("Environment",{}).get("Url",""))')
key_id=$(aws amplifygen3 backend publishable-key list --env "$env_name" --output json | python3 -c 'import json,sys; d=json.load(sys.stdin); ks=d.get("ApiKeys") or d.get("keys") or d.get("Items") or d; print([k for k in ks if k.get("Status")=="ACTIVE"][0]["ApiKeyId"])')
pkey=$(aws amplifygen3 backend publishable-key get --id "$key_id" --env "$env_name" --output json | python3 -c 'import json,sys; print(json.load(sys.stdin)["ApiKey"])')
cd "$here"
exec npx cdk "$@" -c env="$env_name" -c branchArn="$branch_arn" -c dbHost="$db_host" -c backendUrl="$backend_url" \
  -c frontendOrigin="${site%/}" -c publishableKey="$pkey" ${SES_FROM:+-c sesFrom="$SES_FROM"} ${ALARM_EMAIL:+-c alarmEmail="$ALARM_EMAIL"}
