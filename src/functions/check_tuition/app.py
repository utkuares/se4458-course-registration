from db_utils import query


def lambda_handler(event, context):
    student_id = event["studentId"]

    rows = query(
        "SELECT tuition_status, outstanding_amount FROM students WHERE student_id = :sid",
        sid=student_id,
    )

    if not rows:
        return {"check": "TUITION", "passed": False, "reason": "Student not found"}

    if rows[0]["tuition_status"] != "PAID":
        amount = rows[0]["outstanding_amount"]
        return {"check": "TUITION", "passed": False,
                "reason": f"Outstanding tuition payment ({amount} TRY)"}

    return {"check": "TUITION", "passed": True, "reason": None}