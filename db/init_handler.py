"""
DbInit Lambda: creates the schema and loads the fictional sample data.

The RDS instance is not reachable from a developer laptop by default, so the
SQL scripts are executed from inside AWS by this function.

WARNING: schema.sql drops all tables first - running this function resets
every registration. It is only ever invoked manually.
"""
import re
from pathlib import Path

from db_utils import get_connection, query

HERE = Path(__file__).parent
TABLES = [
    "students", "courses", "course_sections", "section_meetings",
    "course_prerequisites", "academic_history", "registration_requests",
    "registration_items", "enrollments", "notifications",
]


def split_sql(text):
    """Remove '--' comments and split a script into single statements."""
    without_comments = re.sub(r"--[^\n]*", "", text)
    return [s.strip() for s in without_comments.split(";") if s.strip()]


def lambda_handler(event, context):
    conn = get_connection()
    executed = 0
    for script in ("schema.sql", "seed.sql"):
        for statement in split_sql((HERE / script).read_text()):
            conn.run(statement)
            executed += 1

    counts = {t: query(f"SELECT COUNT(*) AS n FROM {t}")[0]["n"] for t in TABLES}
    return {"statementsExecuted": executed, "rowCounts": counts}
