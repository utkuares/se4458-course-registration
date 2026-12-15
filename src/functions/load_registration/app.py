import json
import os
import re

import boto3

from db_utils import get_connection, query

s3 = boto3.client("s3")


def read_request(bucket, key):
    """Download the registration file from S3 and parse it as JSON."""
    body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    try:
        return json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None

ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,50}$")
SEMESTER_PATTERN = re.compile(r"^\d{4}-(FALL|SPRING|SUMMER)$")
MAX_COURSES = 8


def validate(request):
    """Return a list of validation errors. An empty list means the request is valid."""
    if not isinstance(request, dict):
        return ["File is not a valid JSON object"]

    errors = []
    if not ID_PATTERN.match(str(request.get("registrationId", ""))):
        errors.append("registrationId is missing or invalid")
    if not isinstance(request.get("studentId"), str) or not request["studentId"].strip():
        errors.append("studentId is missing")
    if not SEMESTER_PATTERN.match(str(request.get("semester", ""))):
        errors.append("semester must look like 2026-FALL")

    courses = request.get("courses")
    if not isinstance(courses, list) or not courses:
        errors.append("courses must be a non-empty list")
    elif len(courses) > MAX_COURSES:
        errors.append(f"at most {MAX_COURSES} courses can be requested at once")
    else:
        for c in courses:
            if not isinstance(c, dict) or not c.get("courseId") or not c.get("sectionId"):
                errors.append("every course needs courseId and sectionId")
                break
        ids = [c.get("courseId") for c in courses if isinstance(c, dict)]
        if len(ids) != len(set(ids)):
            errors.append("the same course is requested more than once")
    return errors

def lambda_handler(event, context):
    bucket = event["bucket"]
    key = event["key"]
    execution_arn = event.get("executionArn")

    request = read_request(bucket, key)
    errors = validate(request)
    if not isinstance(request, dict):
        request = {}

    registration_id = str(request.get("registrationId") or "")
    if not ID_PATTERN.match(registration_id):
        registration_id = ("INVALID-" + os.path.basename(key))[:50]
    student_id = str(request.get("studentId") or "UNKNOWN")[:20]
    semester = str(request.get("semester") or "UNKNOWN")[:20]
    courses = [] if errors else [
        {"courseId": str(c["courseId"]), "sectionId": str(c["sectionId"])}
        for c in request["courses"]
    ]

    output = {
        "registrationId": registration_id,
        "studentId": student_id,
        "semester": semester,
        "courses": courses,
        "valid": not errors,
        "duplicate": False,
        "rejectionReason": "; ".join(errors) or None,
        "sourceKey": key,
        "simulateFailure": request.get("simulateFailure") if isinstance(request.get("simulateFailure"), dict) else None,
    }

    conn = get_connection()
    conn.run("BEGIN")
    try:
        inserted = conn.run(
            "INSERT INTO registration_requests "
            "(registration_id, student_id, semester, status, rejection_reason, "
            " source_s3_key, execution_arn, processed_at) "
            "VALUES (:id, :sid, :sem, :status, :reason, :key, :arn, "
            "        CASE WHEN :is_rejected THEN NOW() END) "
            "ON CONFLICT (registration_id) DO NOTHING "
            "RETURNING registration_id",
            id=registration_id, sid=student_id, sem=semester,
            status="REJECTED" if errors else "RECEIVED",
            is_rejected=bool(errors),
            reason=output["rejectionReason"], key=key, arn=execution_arn,
        )

        if not inserted:
            existing = query(
                "SELECT status, execution_arn FROM registration_requests "
                "WHERE registration_id = :id",
                id=registration_id,
            )[0]
            conn.run("ROLLBACK")
            if execution_arn and existing["execution_arn"] == execution_arn:
                return output
            output["valid"] = False
            output["duplicate"] = True
            output["existingStatus"] = existing["status"]
            output["rejectionReason"] = "Duplicate registration request"
            return output

        for c in courses:
            conn.run(
                "INSERT INTO registration_items (registration_id, course_id, section_id, status) "
                "VALUES (:id, :c, :s, 'PENDING')",
                id=registration_id, c=c["courseId"], s=c["sectionId"],
            )
        conn.run("COMMIT")
    except Exception:
        conn.run("ROLLBACK")
        raise

    return output
