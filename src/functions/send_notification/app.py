"""
SendNotification
----------------
Simulated student notification: no real e-mail/SMS provider is used.
The message is stored in the notifications table and written to CloudWatch Logs.

It runs AFTER the registration has been committed. If it fails, only
notification_status changes; enrolments are never repeated or rolled back.
UNIQUE(registration_id) makes a retried send harmless.
"""
import json

from db_utils import get_connection
from errors import maybe_simulate_failure
from registration_store import stored_result


def build_message(result):
    status = result["status"].replace("_", " ")
    lines = [f"Dear {result['studentId']}, your registration {result['registrationId']} "
             f"for {result['semester']} is {status}."]
    for item in result["items"]:
        line = f"- {item['courseId']}-{item['sectionId']}: {item['decision']}"
        if item["reason"]:
            line += f" ({item['reason']})"
        lines.append(line)
    if not result["items"] and result["reason"]:
        lines.append(f"Reason: {result['reason']}")
    return "\n".join(lines)


def lambda_handler(event, context):
    maybe_simulate_failure(event, "SendNotification")
    registration_id = event["registrationId"]
    result = stored_result(registration_id)
    if result is None:
        raise ValueError(f"Registration {registration_id} not found")
    message = build_message(result)

    conn = get_connection()
    conn.run("BEGIN")
    try:
        conn.run(
            "INSERT INTO notifications (registration_id, student_id, message) "
            "VALUES (:id, :sid, :m) ON CONFLICT (registration_id) DO NOTHING",
            id=registration_id, sid=result["studentId"], m=message,
        )
        conn.run(
            "UPDATE registration_requests SET notification_status = 'SENT' "
            "WHERE registration_id = :id",
            id=registration_id,
        )
        conn.run("COMMIT")
    except Exception:
        conn.run("ROLLBACK")
        raise

    # "Delivery" of the simulated notification = a structured log line in CloudWatch.
    print(json.dumps({"simulatedNotification": {
        "to": result["studentId"], "registrationId": registration_id, "message": message}}))
    return {"notificationStatus": "SENT", "message": message}
