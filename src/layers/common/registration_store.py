"""
Shared helpers for reading and summarising a registration request.

Used by commit_enrollment, reject_registration, send_notification and
handle_failure so they all return the result in exactly the same format.
"""
from db_utils import query

# Once a request reaches one of these statuses it must never be processed again.
FINAL_STATUSES = ("APPROVED", "PARTIALLY_APPROVED", "REJECTED", "FAILED")


def stored_result(registration_id):
    """Read the request and its items from the database. Returns None if not found."""
    rows = query(
        "SELECT registration_id, student_id, semester, status, rejection_reason, "
        "       notification_status "
        "FROM registration_requests WHERE registration_id = :id",
        id=registration_id,
    )
    if not rows:
        return None
    request = rows[0]

    items = query(
        "SELECT course_id, section_id, status, rejection_reason "
        "FROM registration_items WHERE registration_id = :id ORDER BY course_id",
        id=registration_id,
    )
    return {
        "registrationId": request["registration_id"],
        "studentId": request["student_id"],
        "semester": request["semester"],
        "status": request["status"],
        "reason": request["rejection_reason"],
        "notificationStatus": request["notification_status"],
        "items": [
            {"courseId": i["course_id"],
             "sectionId": i["section_id"],
             "decision": i["status"],
             "reason": i["rejection_reason"]}
            for i in items
        ],
    }


def overall_status(decisions):
    """Partial approval rule: all approved -> APPROVED, none -> REJECTED, mixed -> PARTIALLY_APPROVED."""
    approved = sum(1 for d in decisions if d == "APPROVED")
    if decisions and approved == len(decisions):
        return "APPROVED"
    if approved == 0:
        return "REJECTED"
    return "PARTIALLY_APPROVED"
