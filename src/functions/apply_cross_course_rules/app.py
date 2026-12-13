from db_utils import query
from rules import existing_enrollments, find_conflict


def lambda_handler(event, context):
    student_id = event["studentId"]
    semester = event["semester"]
    evaluations = event["courseEvaluations"]

    max_credits = query(
        "SELECT max_credits FROM students WHERE student_id = :sid",
        sid=student_id,
    )[0]["max_credits"]

    credits, taken = existing_enrollments(student_id, semester)

    decisions = []
    for ev in evaluations:
        decision = {
            "courseId": ev["courseId"],
            "sectionId": ev["sectionId"],
            "credits": ev["credits"],
            "meetings": ev["meetings"],
        }
        conflict = find_conflict(ev["meetings"], taken)

        if not ev["eligible"]:
            decision["decision"] = "REJECTED"
            decision["reason"] = ev["reason"]
        elif conflict:
            decision["decision"] = "REJECTED"
            decision["reason"] = f"Timetable conflict with {conflict}"
        elif credits + ev["credits"] > max_credits:
            decision["decision"] = "REJECTED"
            decision["reason"] = f"Credit limit exceeded ({credits} + {ev['credits']} > {max_credits})"
        else:
            decision["decision"] = "APPROVED"
            decision["reason"] = None
            credits += ev["credits"]
            taken.extend(ev["meetings"])

        decisions.append(decision)

    return {"decisions": decisions, "maxCredits": max_credits}