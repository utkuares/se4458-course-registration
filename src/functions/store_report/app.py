"""
StoreReport
-----------
Reporting workflow, last step. Combines the results of the two Parallel
branches into one summary report and stores it in S3 under reports/.

reports/ is NOT matched by the EventBridge rule (incoming/*.json only), so
writing a report can never start the registration workflow (no recursion).
"""
import json
import os
from datetime import datetime, timezone

import boto3

s3 = boto3.client("s3")


def lambda_handler(event, context):
    semester = event["semester"]
    stats = event["registrationStats"]
    occupancy = event["sectionOccupancy"]
    now = datetime.now(timezone.utc)

    report = {
        "reportType": "COURSE_REGISTRATION_SUMMARY",
        "semester": semester,
        "reportingPeriod": "Cumulative: all registration requests of the semester up to generatedAt",
        "generatedAt": now.isoformat(timespec="seconds"),
        "executionId": event.get("executionId"),
        "registrations": stats,
        "sections": occupancy["sections"],
        "fullSections": occupancy["fullSections"],
    }
    if stats["totalProcessed"] == 0:
        report["note"] = "No registration requests have been processed for this semester yet."

    key = f"reports/{semester}/registration-summary-{now.strftime('%Y%m%dT%H%M%SZ')}.json"
    s3.put_object(
        Bucket=os.environ["REPORT_BUCKET"],
        Key=key,
        Body=json.dumps(report, indent=2, ensure_ascii=False).encode("utf-8"),
        ContentType="application/json",
    )

    print(json.dumps({"reportStored": key, "totalProcessed": stats["totalProcessed"]}))
    return {"bucket": os.environ["REPORT_BUCKET"], "key": key,
            "totalProcessed": stats["totalProcessed"],
            "fullSections": occupancy["fullSections"]}
