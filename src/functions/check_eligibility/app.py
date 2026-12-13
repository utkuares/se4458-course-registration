from db_utils import query


def lambda_handler(event, context):
    student_id = event["studentId"]

    rows = query(
        "SELECT eligibility_status FROM students WHERE student_id = :sid",
        sid=student_id,
    )

    if not rows:
        return {"check": "ELIGIBILITY", "passed": False, "reason": "Student not found"}

    status = rows[0]["eligibility_status"]
    if status != "ELIGIBLE":
        return {"check": "ELIGIBILITY", "passed": False,
                "reason": f"Student is not eligible (status: {status})"}

    return {"check": "ELIGIBILITY", "passed": True, "reason": None}
