#!/bin/bash
# Runs ONE registration test end to end on AWS:
#   1. uploads the event file to s3://<bucket>/incoming/  (EventBridge starts the workflow)
#   2. waits until the new execution finishes
#   3. prints a short summary and saves the result to tests/results/<test-name>.json
#
# Usage (from the project root):  ./tests/run_test.sh events/t03-outstanding-tuition.json
set -euo pipefail

EVENT_FILE="$1"
NAME=$(basename "$EVENT_FILE" .json)
STACK=se4458-registration

output_of() {
  aws cloudformation describe-stacks --stack-name "$STACK" \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text
}
BUCKET=$(output_of BucketName)
SM_ARN=$(output_of RegistrationStateMachineArn)

latest_execution() {
  aws stepfunctions list-executions --state-machine-arn "$SM_ARN" --max-results 1 \
    --query 'executions[0].executionArn' --output text
}

BEFORE=$(latest_execution)
aws s3 cp "$EVENT_FILE" "s3://$BUCKET/incoming/$NAME-$(date +%s).json" > /dev/null
echo "Uploaded $EVENT_FILE -> waiting for EventBridge to start the workflow..."

ARN="$BEFORE"
for _ in $(seq 1 30); do
  ARN=$(latest_execution)
  [ "$ARN" != "$BEFORE" ] && break
  sleep 2
done
if [ "$ARN" == "$BEFORE" ]; then
  echo "ERROR: no new execution started within 60 seconds"; exit 1
fi

STATUS=RUNNING
while [ "$STATUS" == "RUNNING" ]; do
  sleep 2
  STATUS=$(aws stepfunctions describe-execution --execution-arn "$ARN" --query status --output text)
done

mkdir -p tests/results
aws stepfunctions describe-execution --execution-arn "$ARN" \
  --query '{executionArn:executionArn,status:status,error:error,cause:cause,output:output}' --output json \
  | python3 -c '
import json, sys
d = json.load(sys.stdin)
if d.get("output"):
    d["output"] = json.loads(d["output"])
json.dump(d, open(sys.argv[1], "w"), indent=2)
print("Execution status :", d["status"], "|", d.get("error") or "")
o = d.get("output") or {}
if o:
    print("Registration     :", o.get("registrationId"), "| student", o.get("studentId"))
    if o.get("duplicate"):
        print("Duplicate        : yes (existing status:", o.get("existingStatus"), ")")
    if o.get("rejectionReason"):
        print("Request rejected :", o["rejectionReason"])
    for c in o.get("studentChecks") or []:
        print("Check", c["check"].ljust(11), ":", "passed" if c["passed"] else "FAILED - " + str(c["reason"]))
    for c in (o.get("crossCourse") or {}).get("decisions", []):
        print("Course", (c["courseId"] + "-" + c["sectionId"]).ljust(10), ":", c["decision"], "-", c["reason"] or "")
    print("Final status     :", (o.get("result") or {}).get("status", "-"),
          "| notification:", (o.get("notification") or {}).get("notificationStatus", "-"))
print("Saved            :", sys.argv[1])
' "tests/results/$NAME.json"
