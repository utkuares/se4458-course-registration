"""
CollectSectionOccupancy
-----------------------
Reporting workflow, branch 2 of the Parallel state.
Returns enrolment, remaining capacity and occupancy for every section of one semester.

enrolled_count is the stored counter that CommitEnrollment updates atomically,
so the report shows exactly the numbers the registration workflow used.
"""
from db_utils import query


def lambda_handler(event, context):
    semester = event["semester"]

    rows = query(
        "SELECT s.course_id, c.course_name, s.section_id, s.capacity, s.enrolled_count "
        "FROM course_sections s JOIN courses c ON c.course_id = s.course_id "
        "WHERE s.semester = :sem "
        "ORDER BY s.course_id, s.section_id",
        sem=semester,
    )

    sections = []
    for r in rows:
        capacity = int(r["capacity"])
        enrolled = int(r["enrolled_count"])
        sections.append({
            "section": f"{r['course_id']}-{r['section_id']}",
            "courseId": r["course_id"],
            "courseName": r["course_name"],
            "sectionId": r["section_id"],
            "enrolledStudents": enrolled,
            "capacity": capacity,
            "remainingCapacity": capacity - enrolled,
            "occupancyPercent": round(enrolled * 100 / capacity, 1),
        })

    return {
        "sections": sections,
        "fullSections": [s["section"] for s in sections if s["remainingCapacity"] == 0],
    }
