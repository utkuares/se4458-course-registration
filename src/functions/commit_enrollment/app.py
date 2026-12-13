from db_utils import get_connection
from registration_store import FINAL_STATUSES, overall_status, stored_result
from rules import existing_enrollments, find_conflict


def reject(decision, reason):
    """Return a copy of the decision marked as REJECTED with the given reason."""
    return {**decision, "decision": "REJECTED", "reason": reason}


def enroll(conn, registration_id, student_id, semester, decision):
    """Insert the enrollment and take a seat. Returns None on success or a rejection reason."""
    course_id = decision["courseId"]
    section_id = decision["sectionId"]

    inserted = conn.run(
        "INSERT INTO enrollments (student_id, course_id, section_id, semester, registration_id) "
        "VALUES (:sid, :c, :s, :sem, :id) "
        "ON CONFLICT (student_id, course_id, semester) DO NOTHING "
        "RETURNING enrollment_id",
        sid=student_id, c=course_id, s=section_id, sem=semester, id=registration_id,
    )
    if not inserted:
        return "Already enrolled in this course (duplicate)"
    enrollment_id = inserted[0][0]

    # Atomic seat reservation: only succeeds while there is still a free seat.
    seat = conn.run(
        "UPDATE course_sections SET enrolled_count = enrolled_count + 1 "
        "WHERE course_id = :c AND section_id = :s AND semester = :sem "
        "  AND enrolled_count < capacity "
        "RETURNING enrolled_count",
        c=course_id, s=section_id, sem=semester,
    )
    if not seat:
        conn.run("DELETE FROM enrollments WHERE enrollment_id = :eid", eid=enrollment_id)
        return "Section became full before the registration was completed"
    return None


def lambda_handler(event, context):
    registration_id = event["registrationId"]
    student_id = event["studentId"]
    semester = event["semester"]
    decisions = event["crossCourse"]["decisions"]

    conn = get_connection()
    conn.run("BEGIN")
    try:
        # 1) Lock the request; if it was already finished, do nothing (idempotent).
        rows = conn.run(
            "SELECT status FROM registration_requests WHERE registration_id = :id FOR UPDATE",
            id=registration_id,
        )
        if not rows:
            raise ValueError(f"Registration {registration_id} not found")
        if rows[0][0] in FINAL_STATUSES:
            conn.run("ROLLBACK")
            return stored_result(registration_id)

        # 2) Lock the student so two requests of the same student run one after another.
        student = conn.run(
            "SELECT max_credits FROM students WHERE student_id = :sid FOR UPDATE",
            sid=student_id,
        )
        if not student:
            raise ValueError(f"Student {student_id} not found")
        max_credits = student[0][0]

        # 3) What the student already has this semester.
        total_credits, taken_meetings = existing_enrollments(student_id, semester)

        # 4) Final check and enrollment, in request order.
        final_decisions = []
        for d in decisions:
            if d["decision"] != "APPROVED":
                final_decisions.append(d)
                continue

            conflict = find_conflict(d["meetings"], taken_meetings)
            if conflict:
                final_decisions.append(reject(d, f"Timetable conflict with {conflict}"))
                continue
            if total_credits + d["credits"] > max_credits:
                final_decisions.append(reject(
                    d, f"Credit limit exceeded ({total_credits} + {d['credits']} > {max_credits})"))
                continue

            failure = enroll(conn, registration_id, student_id, semester, d)
            if failure:
                final_decisions.append(reject(d, failure))
                continue

            total_credits += d["credits"]
            taken_meetings = taken_meetings + d["meetings"]
            final_decisions.append(d)

        # 5) Store each item's final decision.
        for d in final_decisions:
            conn.run(
                "UPDATE registration_items SET status = :st, rejection_reason = :r "
                "WHERE registration_id = :id AND course_id = :c",
                st=d["decision"], r=d.get("reason"), id=registration_id, c=d["courseId"],
            )

        # 6) Overall status (partial approval rule).
        status = overall_status([d["decision"] for d in final_decisions])
        conn.run(
            "UPDATE registration_requests "
            "SET status = :st, processed_at = NOW(), rejection_reason = :r "
            "WHERE registration_id = :id",
            st=status,
            r="All requested courses were rejected" if status == "REJECTED" else None,
            id=registration_id,
        )

        # 7) Make everything permanent at once.
        conn.run("COMMIT")
    except Exception:
        conn.run("ROLLBACK")
        raise

    return stored_result(registration_id)
