"""
HandleFailure
-------------
Target of the Catch blocks in the registration workflow.

- failedStage = NOTIFICATION: the registration itself succeeded, so ONLY
  notification_status becomes FAILED. Enrolments stay as they are.
- failedStage = REGISTRATION: processing stopped with a permanent error.
  The failed step rolled back its own transaction, so no capacity was used.
  The request is marked FAILED with the error message for investigation.
"""
import json

from db_utils import get_connection


def error_message(error):
    """Step Functions puts the Lambda error JSON (as text) into error['Cause']."""
    error = error or {}
    cause = error.get("Cause") or ""
    try:
        parsed = json.loads(cause)
        if isinstance(parsed, dict) and parsed.get("errorMessage"):
            cause = parsed["errorMessage"]
    except (ValueError, TypeError):
        pass  # Cause was plain text, keep it as it is
    return f"{error.get('Error', 'Error')}: {cause}"[:255]


def lambda_handler(event, context):
    registration_id = event.get("registrationId")
    stage = event.get("failedStage", "REGISTRATION")
    message = error_message(event.get("error"))
    print(json.dumps({"failure": {
        "registrationId": registration_id, "failedStage": stage, "error": message}}))

    if not registration_id:
        # The file could not even be read, so there is nothing to update.
        return {"handled": "UNTRACKED_FAILURE", "error": message}

    conn = get_connection()
    conn.run("BEGIN")
    try:
        if stage == "NOTIFICATION":
            conn.run(
                "UPDATE registration_requests SET notification_status = 'FAILED' "
                "WHERE registration_id = :id",
                id=registration_id,
            )
            handled = "NOTIFICATION_FAILED"
        else:
            conn.run(
                "UPDATE registration_requests "
                "SET status = 'FAILED', rejection_reason = :m, processed_at = NOW() "
                "WHERE registration_id = :id AND status = 'RECEIVED'",
                m=message, id=registration_id,
            )
            conn.run(
                "UPDATE registration_items "
                "SET status = 'REJECTED', rejection_reason = 'Processing failed' "
                "WHERE registration_id = :id AND status = 'PENDING'",
                id=registration_id,
            )
            handled = "REGISTRATION_FAILED"
        conn.run("COMMIT")
    except Exception:
        conn.run("ROLLBACK")
        raise

    return {"handled": handled, "error": message}
