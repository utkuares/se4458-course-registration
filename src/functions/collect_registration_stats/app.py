"""
CollectRegistrationStats
------------------------
Reporting workflow, branch 1 of the Parallel state.
Counts registration requests of one semester by their processing status.

Reporting period: the whole semester so far (cumulative), not only the last
5 minutes. Each report is a complete snapshot, so a missed or failed run
loses nothing: the next report contains everything.
"""
from db_utils import query

FINAL_STATUSES = ("APPROVED", "PARTIALLY_APPROVED", "REJECTED", "FAILED")


def lambda_handler(event, context):
    semester = event["semester"]

    rows = query(
        "SELECT status, COUNT(*) AS n FROM registration_requests "
        "WHERE semester = :sem GROUP BY status",
        sem=semester,
    )
    counts = {r["status"]: int(r["n"]) for r in rows}

    notification_rows = query(
        "SELECT COUNT(*) AS n FROM registration_requests "
        "WHERE semester = :sem AND notification_status = 'FAILED'",
        sem=semester,
    )

    return {
        "totalProcessed": sum(counts.get(s, 0) for s in FINAL_STATUSES),
        "approved": counts.get("APPROVED", 0),
        "partiallyApproved": counts.get("PARTIALLY_APPROVED", 0),
        "rejected": counts.get("REJECTED", 0),
        "failed": counts.get("FAILED", 0),
        "inProgress": counts.get("RECEIVED", 0),
        "notificationFailures": int(notification_rows[0]["n"]),
    }
