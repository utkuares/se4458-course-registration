#!/bin/bash
# Starts the reporting workflow once (same input the Scheduler sends), waits for it,
# downloads the generated report from S3 and saves it to tests/results/<name>.json
#
# Usage (from the project root):  ./tests/run_report.sh t13-report
set -euo pipefail

NAME="${1:-report}"
STACK=se4458-registration
SM_ARN=$(aws cloudformation describe-stacks --stack-name "$STACK" \
  --query "Stacks[0].Outputs[?OutputKey=='ReportingStateMachineArn'].OutputValue" --output text)

ARN=$(aws stepfunctions start-execution --state-machine-arn "$SM_ARN" \
  --input '{"semester": "2026-FALL"}' --query executionArn --output text)
echo "Reporting workflow started, waiting..."

STATUS=RUNNING
while [ "$STATUS" == "RUNNING" ]; do
  sleep 2
  STATUS=$(aws stepfunctions describe-execution --execution-arn "$ARN" --query status --output text)
done
echo "Execution status: $STATUS"
[ "$STATUS" != "SUCCEEDED" ] && exit 1

RESULT=$(aws stepfunctions describe-execution --execution-arn "$ARN" --query output --output text)
BUCKET=$(echo "$RESULT" | python3 -c 'import json,sys; print(json.load(sys.stdin)["bucket"])')
KEY=$(echo "$RESULT" | python3 -c 'import json,sys; print(json.load(sys.stdin)["key"])')

mkdir -p tests/results
aws s3 cp "s3://$BUCKET/$KEY" "tests/results/$NAME.json" > /dev/null
echo "Report: s3://$BUCKET/$KEY"
python3 -c '
import json, sys
r = json.load(open(sys.argv[1]))
print("Generated at :", r["generatedAt"])
print("Registrations:", json.dumps(r["registrations"]))
for s in r["sections"]:
    print("  %-10s %2d/%-3d remaining %-3d %5.1f%%" % (s["section"], s["enrolledStudents"], s["capacity"], s["remainingCapacity"], s["occupancyPercent"]))
print("Full sections:", ", ".join(r["fullSections"]) or "-")
print("Saved        :", sys.argv[1])
' "tests/results/$NAME.json"
