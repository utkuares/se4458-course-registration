-- =====================================================================
-- SE 4458 - Serverless University Course Registration System
-- Database schema (Amazon RDS for PostgreSQL)
--
-- The script is idempotent: it drops and recreates every table, so it
-- can be re-run safely by the DbInit Lambda during development.
-- =====================================================================

DROP TABLE IF EXISTS notifications        CASCADE;
DROP TABLE IF EXISTS enrollments          CASCADE;
DROP TABLE IF EXISTS registration_items   CASCADE;
DROP TABLE IF EXISTS registration_requests CASCADE;
DROP TABLE IF EXISTS academic_history     CASCADE;
DROP TABLE IF EXISTS course_prerequisites CASCADE;
DROP TABLE IF EXISTS section_meetings     CASCADE;
DROP TABLE IF EXISTS course_sections      CASCADE;
DROP TABLE IF EXISTS courses              CASCADE;
DROP TABLE IF EXISTS students             CASCADE;

-- ---------------------------------------------------------------------
-- Reference data
-- ---------------------------------------------------------------------

-- A student may register only if eligibility_status = 'ELIGIBLE'
-- and tuition_status = 'PAID'.
CREATE TABLE students (
    student_id          VARCHAR(20)  PRIMARY KEY,
    full_name           VARCHAR(100) NOT NULL,
    eligibility_status  VARCHAR(20)  NOT NULL
        CHECK (eligibility_status IN ('ELIGIBLE', 'INACTIVE', 'SUSPENDED')),
    tuition_status      VARCHAR(20)  NOT NULL
        CHECK (tuition_status IN ('PAID', 'OUTSTANDING')),
    outstanding_amount  NUMERIC(10,2) NOT NULL DEFAULT 0,
    max_credits         INTEGER      NOT NULL CHECK (max_credits > 0)
);

CREATE TABLE courses (
    course_id    VARCHAR(20)  PRIMARY KEY,
    course_name  VARCHAR(100) NOT NULL,
    credits      INTEGER      NOT NULL CHECK (credits > 0)
);

-- enrolled_count is STORED (not calculated). It is only changed with an
-- atomic "UPDATE ... SET enrolled_count = enrolled_count + 1
-- WHERE enrolled_count < capacity", so two concurrent registrations can
-- never take the same last seat. The CHECK constraint is a final safety net.
CREATE TABLE course_sections (
    course_id       VARCHAR(20) NOT NULL REFERENCES courses(course_id),
    section_id      VARCHAR(10) NOT NULL,
    semester        VARCHAR(20) NOT NULL,
    capacity        INTEGER     NOT NULL CHECK (capacity > 0),
    enrolled_count  INTEGER     NOT NULL DEFAULT 0,
    PRIMARY KEY (course_id, section_id, semester),
    CHECK (enrolled_count >= 0 AND enrolled_count <= capacity)
);

-- Timetable: one row per weekly meeting (a section can meet several times).
CREATE TABLE section_meetings (
    meeting_id   SERIAL      PRIMARY KEY,
    course_id    VARCHAR(20) NOT NULL,
    section_id   VARCHAR(10) NOT NULL,
    semester     VARCHAR(20) NOT NULL,
    day_of_week  VARCHAR(3)  NOT NULL
        CHECK (day_of_week IN ('MON','TUE','WED','THU','FRI','SAT','SUN')),
    start_time   TIME        NOT NULL,
    end_time     TIME        NOT NULL,
    CHECK (end_time > start_time),
    FOREIGN KEY (course_id, section_id, semester)
        REFERENCES course_sections(course_id, section_id, semester)
);

CREATE TABLE course_prerequisites (
    course_id               VARCHAR(20) NOT NULL REFERENCES courses(course_id),
    prerequisite_course_id  VARCHAR(20) NOT NULL REFERENCES courses(course_id),
    PRIMARY KEY (course_id, prerequisite_course_id),
    CHECK (course_id <> prerequisite_course_id)
);

-- A prerequisite is satisfied only by a row with completion_status = 'PASSED'.
CREATE TABLE academic_history (
    student_id         VARCHAR(20) NOT NULL REFERENCES students(student_id),
    course_id          VARCHAR(20) NOT NULL REFERENCES courses(course_id),
    semester           VARCHAR(20) NOT NULL,
    grade              VARCHAR(2),
    completion_status  VARCHAR(20) NOT NULL
        CHECK (completion_status IN ('PASSED', 'FAILED', 'WITHDRAWN')),
    PRIMARY KEY (student_id, course_id, semester)
);

-- ---------------------------------------------------------------------
-- Registration processing data
-- ---------------------------------------------------------------------

-- registration_id is the PRIMARY KEY, so the same request can never be
-- stored twice (first layer of duplicate protection).
-- student_id has NO foreign key on purpose: a request from an unknown
-- student must still be persisted (with status REJECTED).
CREATE TABLE registration_requests (
    registration_id      VARCHAR(50)  PRIMARY KEY,
    student_id           VARCHAR(20)  NOT NULL,
    semester             VARCHAR(20)  NOT NULL,
    status               VARCHAR(20)  NOT NULL
        CHECK (status IN ('RECEIVED', 'APPROVED', 'PARTIALLY_APPROVED',
                          'REJECTED', 'FAILED')),
    rejection_reason     VARCHAR(255),
    notification_status  VARCHAR(20)  NOT NULL DEFAULT 'PENDING'
        CHECK (notification_status IN ('PENDING', 'SENT', 'FAILED', 'SKIPPED')),
    source_s3_key        VARCHAR(500),
    execution_arn        VARCHAR(500),
    received_at          TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    processed_at         TIMESTAMPTZ
);

-- One row per requested course and its individual result.
CREATE TABLE registration_items (
    registration_id   VARCHAR(50) NOT NULL
        REFERENCES registration_requests(registration_id),
    course_id         VARCHAR(20) NOT NULL,
    section_id        VARCHAR(10) NOT NULL,
    status            VARCHAR(20) NOT NULL
        CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED')),
    rejection_reason  VARCHAR(255),
    PRIMARY KEY (registration_id, course_id)
);

-- Actual enrolments. The UNIQUE constraint means a student can hold only
-- one section of a course per semester, even across different requests
-- (second layer of duplicate protection).
CREATE TABLE enrollments (
    enrollment_id    SERIAL      PRIMARY KEY,
    student_id       VARCHAR(20) NOT NULL REFERENCES students(student_id),
    course_id        VARCHAR(20) NOT NULL,
    section_id       VARCHAR(10) NOT NULL,
    semester         VARCHAR(20) NOT NULL,
    registration_id  VARCHAR(50) REFERENCES registration_requests(registration_id),
    enrolled_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (student_id, course_id, semester),
    FOREIGN KEY (course_id, section_id, semester)
        REFERENCES course_sections(course_id, section_id, semester)
);

-- Simulated student notifications (no real e-mail/SMS is sent).
CREATE TABLE notifications (
    notification_id  SERIAL       PRIMARY KEY,
    registration_id  VARCHAR(50)  NOT NULL
        REFERENCES registration_requests(registration_id),
    student_id       VARCHAR(20)  NOT NULL,
    message          TEXT         NOT NULL,
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    UNIQUE (registration_id)
);

CREATE INDEX idx_enrollments_student_semester ON enrollments (student_id, semester);
CREATE INDEX idx_requests_processed_at       ON registration_requests (processed_at);
