from db_utils import query


def existing_enrollments(student_id, semester):
    """Credits the student already has this semester and the weekly meetings they occupy."""
    credits = query(
        "SELECT COALESCE(SUM(c.credits), 0) AS total FROM enrollments e "
        "JOIN courses c ON c.course_id = e.course_id "
        "WHERE e.student_id = :sid AND e.semester = :sem",
        sid=student_id, sem=semester,
    )[0]["total"]

    rows = query(
        "SELECT m.course_id, m.section_id, m.day_of_week, m.start_time, m.end_time "
        "FROM enrollments e JOIN section_meetings m "
        "  ON m.course_id = e.course_id AND m.section_id = e.section_id "
        "  AND m.semester = e.semester "
        "WHERE e.student_id = :sid AND e.semester = :sem",
        sid=student_id, sem=semester,
    )
    meetings = [
        {"day": r["day_of_week"],
         "start": r["start_time"].strftime("%H:%M"),
         "end": r["end_time"].strftime("%H:%M"),
         "label": f"{r['course_id']}-{r['section_id']}"}
        for r in rows
    ]
    return credits, meetings


def overlaps(a, b):
    """Two meetings clash if they are on the same day and their time ranges intersect."""
    return a["day"] == b["day"] and a["start"] < b["end"] and b["start"] < a["end"]


def find_conflict(new_meetings, taken_meetings):
    """Return the label of the first section that clashes, or None."""
    for new in new_meetings:
        for taken in taken_meetings:
            if overlaps(new, taken):
                return taken["label"]
    return None