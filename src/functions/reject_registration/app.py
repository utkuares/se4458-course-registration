"""
RejectRegistration
------------------
Used when the student-level checks fail (not eligible or outstanding tuition).
The whole request is rejected and NO course capacity is touched.
"""
from db_utils import get_connection
from registration_store import FINAL_STATUSES, stored_result


def lambda_handler(event, context):
    registration_id = event["registrationId"]

    # Collect the reasons of the failed checks. dict.fromkeys removes duplicates
    # (e.g. both checks say "Student not found") while keeping the order.
    reasons = [c["reason"] for c in event["studentChecks"] if not c["passed"]]
    reason = "; ".join(dict.fromkeys(reasons)) or "Student checks failed"

    conn = get_connection()
    conn.run("BEGIN")
    try:
        rows = conn.run(
            "SELECT status FROM registration_requests WHERE registration_id = :id FOR UPDATE",
            id=registration_id,
        )
        if not rows:
            raise ValueError(f"Registration {registration_id} not found")

        # Only a request that is still open can be rejected (idempotent on retry).
        if rows[0][0] not in FINAL_STATUSES:
            conn.run(
                "UPDATE registration_items SET status = 'REJECTED', rejection_reason = :r "
                "WHERE registration_id = :id",
                r=reason, id=registration_id,
            )
            conn.run(
                "UPDATE registration_requests "
                "SET status = 'REJECTED', rejection_reason = :r, processed_at = NOW() "
                "WHERE registration_id = :id",
                r=reason, id=registration_id,
            )
        conn.run("COMMIT")
    except Exception:
        conn.run("ROLLBACK")
        raise

    return stored_result(registration_id)
