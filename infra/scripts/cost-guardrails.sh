#!/usr/bin/env bash
# Account-wide cost guardrails, made once for the AWS account that both environments share:
#   - AWS Budgets: a monthly cost budget (BUDGET_USD, default 60), with alerts when actual spend
#     passes 80% and when the month's forecast passes 100%;
#   - AWS Cost Anomaly Detection: a monitor on every AWS service, and a daily email of anomalies
#     of $5 or more.
# Both are free. AWS Budgets has no CloudFormation resource in eu-north-1, so this uses the CLI.
# Safe to run again: whatever already exists is kept. The alerts go to ALARM_EMAIL; without it,
# the budget and the monitor are still created and shown in the console, with no email.
#
#   ALARM_EMAIL=you@example.com infra/scripts/cost-guardrails.sh
set -euo pipefail
account=$(aws sts get-caller-identity --query Account --output text)
budget=tiragn-monthly
amount=${BUDGET_USD:-60}
email=${ALARM_EMAIL:-}

if aws budgets describe-budget --account-id "$account" --budget-name "$budget" >/dev/null 2>&1; then
  echo "Budget $budget: exists"
else
  aws budgets create-budget --account-id "$account" --budget "{
    \"BudgetName\": \"$budget\", \"BudgetType\": \"COST\", \"TimeUnit\": \"MONTHLY\",
    \"BudgetLimit\": {\"Amount\": \"$amount\", \"Unit\": \"USD\"}}"
  echo "Budget $budget: created, $amount USD a month"
fi
if [[ -n "$email" ]]; then
  have=$(aws budgets describe-notifications-for-budget --account-id "$account" --budget-name "$budget" \
    --query 'Notifications[].NotificationType' --output text)
  for kind in ACTUAL:80 FORECASTED:100; do
    type=${kind%%:*} pct=${kind##*:}
    if [[ "$have" != *"$type"* ]]; then
      aws budgets create-notification --account-id "$account" --budget-name "$budget" \
        --notification "NotificationType=$type,ComparisonOperator=GREATER_THAN,Threshold=$pct,ThresholdType=PERCENTAGE" \
        --subscribers "SubscriptionType=EMAIL,Address=$email"
      echo "Budget alert: $type spend over $pct%"
    fi
  done
fi

# Cost Explorer's API lives in us-east-1 only.
ce() { aws ce "$@" --region us-east-1; }
monitor=$(ce get-anomaly-monitors --query "AnomalyMonitors[?MonitorName=='tiragn-services'].MonitorArn | [0]" --output text)
if [[ "$monitor" == "None" || -z "$monitor" ]]; then
  monitor=$(ce create-anomaly-monitor --anomaly-monitor \
    '{"MonitorName": "tiragn-services", "MonitorType": "DIMENSIONAL", "MonitorDimension": "SERVICE"}' \
    --query MonitorArn --output text)
  echo "Anomaly monitor: created"
else
  echo "Anomaly monitor: exists"
fi
if [[ -n "$email" ]]; then
  subs=$(ce get-anomaly-subscriptions --monitor-arn "$monitor" --query 'length(AnomalySubscriptions)' --output text)
  if [[ "$subs" == "0" ]]; then
    ce create-anomaly-subscription --anomaly-subscription "{
      \"SubscriptionName\": \"tiragn-daily\", \"MonitorArnList\": [\"$monitor\"], \"Frequency\": \"DAILY\",
      \"Subscribers\": [{\"Type\": \"EMAIL\", \"Address\": \"$email\"}],
      \"ThresholdExpression\": {\"Dimensions\": {\"Key\": \"ANOMALY_TOTAL_IMPACT_ABSOLUTE\",
        \"Values\": [\"5\"], \"MatchOptions\": [\"GREATER_THAN_OR_EQUAL\"]}}}" >/dev/null
    echo "Anomaly alerts: a daily email for anomalies of \$5 or more"
  fi
fi
