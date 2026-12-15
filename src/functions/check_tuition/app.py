from db_utils import query
from errors import maybe_simulate_failure


def lambda_handler(event, context):
    maybe_simulate_failure(event, "CheckTuition")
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
