from db_utils import query
from errors import maybe_simulate_failure

def result(course, eligible, reason=None, credits=0, meetings=None):
    return {
        "courseId": course["courseId"],
        "sectionId": course["sectionId"],
        "eligible": eligible,
        "reason": reason,
        "credits": credits,
        "meetings": meetings or [],
    }


def lambda_handler(event, context):
    maybe_simulate_failure(event, "EvaluateCourse")
    student_id = event["studentId"]
    semester = event["semester"]
    course = event["course"]
    course_id = course["courseId"]
    section_id = course["sectionId"]

    rows = query("SELECT credits FROM courses WHERE course_id = :c", c=course_id)
    if not rows:
        return result(course, False, f"Course {course_id} does not exist")
    credits = rows[0]["credits"]

    section = query(
        "SELECT capacity, enrolled_count FROM course_sections "
        "WHERE course_id = :c AND section_id = :s AND semester = :sem",
        c=course_id, s=section_id, sem=semester,
    )
    if not section:
        return result(course, False,
                      f"Section {section_id} is not offered in {semester}", credits)

    passed = query(
        "SELECT 1 FROM academic_history "
        "WHERE student_id = :sid AND course_id = :c AND completion_status = 'PASSED'",
        sid=student_id, c=course_id,
    )
    if passed:
        return result(course, False, "Course already completed", credits)

    enrolled = query(
        "SELECT section_id FROM enrollments "
        "WHERE student_id = :sid AND course_id = :c AND semester = :sem",
        sid=student_id, c=course_id, sem=semester,
    )
    if enrolled:
        return result(course, False,
                      f"Already enrolled in section {enrolled[0]['section_id']}", credits)

    missing = query(
        "SELECT p.prerequisite_course_id AS id FROM course_prerequisites p "
        "WHERE p.course_id = :c AND NOT EXISTS ("
        "  SELECT 1 FROM academic_history h "
        "  WHERE h.student_id = :sid AND h.course_id = p.prerequisite_course_id "
        "  AND h.completion_status = 'PASSED')",
        c=course_id, sid=student_id,
    )
    if missing:
        names = ", ".join(m["id"] for m in missing)
        return result(course, False, f"Prerequisite not satisfied: {names}", credits)

    capacity = section[0]["capacity"]
    enrolled_count = section[0]["enrolled_count"]
    if enrolled_count >= capacity:
        return result(course, False,
                      f"Section is full ({enrolled_count}/{capacity})", credits)

    rows = query(
        "SELECT day_of_week, start_time, end_time FROM section_meetings "
        "WHERE course_id = :c AND section_id = :s AND semester = :sem",
        c=course_id, s=section_id, sem=semester,
    )
    meetings = [
        {"day": r["day_of_week"],
         "start": r["start_time"].strftime("%H:%M"),
         "end": r["end_time"].strftime("%H:%M"),
         "label": f"{course_id}-{section_id}"}
        for r in rows
    ]
    return result(course, True, None, credits, meetings)
