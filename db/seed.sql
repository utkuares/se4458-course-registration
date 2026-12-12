-- =====================================================================
-- Fictional sample data. Every student is designed for one or more of
-- the mandatory test scenarios (T1-T13) - see the comments.
-- =====================================================================

-- ---------------------------------------------------------------------
-- Students
-- ---------------------------------------------------------------------
INSERT INTO students (student_id, full_name, eligibility_status, tuition_status, outstanding_amount, max_credits) VALUES
('STU-101', 'Ayse Yilmaz',  'ELIGIBLE',  'PAID',        0,       30),  -- T1, T6, T11, T12: happy path
('STU-102', 'Mehmet Kaya',  'INACTIVE',  'PAID',        0,       30),  -- T2: inactive student
('STU-103', 'Zeynep Demir', 'ELIGIBLE',  'OUTSTANDING', 1500.00, 30),  -- T3: unpaid tuition
('STU-104', 'Can Ozturk',   'ELIGIBLE',  'PAID',        0,       30),  -- T4: failed a prerequisite
('STU-105', 'Elif Sahin',   'ELIGIBLE',  'PAID',        0,       7),   -- T8: low credit limit
('STU-106', 'Burak Arslan', 'ELIGIBLE',  'PAID',        0,       30),  -- already holds the last seat of SE4460-01
('STU-107', 'Selin Celik',  'ELIGIBLE',  'PAID',        0,       30),  -- T5: requests a full section
('STU-108', 'Deniz Aydin',  'ELIGIBLE',  'PAID',        0,       30);  -- T7: timetable conflict

-- ---------------------------------------------------------------------
-- Courses
-- ---------------------------------------------------------------------
INSERT INTO courses (course_id, course_name, credits) VALUES
('SE2224', 'Software System Analysis',          3),
('SE3306', 'Database Management Systems',       3),
('SE3355', 'Web Development Frameworks',        3),
('SE4402', 'Software Testing',                  3),
('SE4458', 'Software for Large Scale Systems',  3),
('SE4460', 'Cloud Native Applications',         3),
('SE4470', 'Machine Learning Fundamentals',     3);

-- ---------------------------------------------------------------------
-- Prerequisites
-- ---------------------------------------------------------------------
INSERT INTO course_prerequisites (course_id, prerequisite_course_id) VALUES
('SE4458', 'SE3306'),
('SE3355', 'SE2224'),
('SE4402', 'SE2224');

-- ---------------------------------------------------------------------
-- Course sections for 2026-FALL
-- ---------------------------------------------------------------------
INSERT INTO course_sections (course_id, section_id, semester, capacity, enrolled_count) VALUES
('SE4458', '01', '2026-FALL', 40, 0),
('SE4458', '02', '2026-FALL', 40, 0),
('SE3355', '01', '2026-FALL', 35, 0),
('SE3355', '02', '2026-FALL', 35, 0),
('SE4402', '01', '2026-FALL', 30, 0),
('SE4460', '01', '2026-FALL', 1,  1),   -- FULL (T5)
('SE4470', '01', '2026-FALL', 30, 0);

-- ---------------------------------------------------------------------
-- Weekly timetable
-- ---------------------------------------------------------------------
INSERT INTO section_meetings (course_id, section_id, semester, day_of_week, start_time, end_time) VALUES
('SE4458', '01', '2026-FALL', 'MON', '09:00', '11:50'),
('SE4458', '02', '2026-FALL', 'TUE', '09:00', '11:50'),
('SE3355', '01', '2026-FALL', 'WED', '13:00', '15:50'),
('SE3355', '02', '2026-FALL', 'TUE', '13:00', '15:50'),
('SE4402', '01', '2026-FALL', 'THU', '13:00', '15:50'),
('SE4460', '01', '2026-FALL', 'FRI', '09:00', '11:50'),
('SE4470', '01', '2026-FALL', 'MON', '10:00', '12:50');  -- overlaps SE4458-01 (T7)

-- ---------------------------------------------------------------------
-- Academic history
-- ---------------------------------------------------------------------
INSERT INTO academic_history (student_id, course_id, semester, grade, completion_status) VALUES
('STU-101', 'SE2224', '2025-FALL',   'BA', 'PASSED'),
('STU-101', 'SE3306', '2026-SPRING', 'AA', 'PASSED'),
('STU-102', 'SE2224', '2025-FALL',   'CB', 'PASSED'),
('STU-102', 'SE3306', '2026-SPRING', 'CC', 'PASSED'),
('STU-103', 'SE2224', '2025-FALL',   'BB', 'PASSED'),
('STU-103', 'SE3306', '2026-SPRING', 'BB', 'PASSED'),
('STU-104', 'SE2224', '2025-FALL',   'CC', 'PASSED'),
('STU-104', 'SE3306', '2026-SPRING', 'FF', 'FAILED'),   -- T4: SE4458 prerequisite not met
('STU-105', 'SE2224', '2025-FALL',   'BA', 'PASSED'),
('STU-105', 'SE3306', '2026-SPRING', 'BA', 'PASSED'),
('STU-106', 'SE2224', '2025-FALL',   'AA', 'PASSED'),
('STU-106', 'SE3306', '2026-SPRING', 'AA', 'PASSED'),
('STU-107', 'SE2224', '2025-FALL',   'BB', 'PASSED'),
('STU-107', 'SE3306', '2026-SPRING', 'BB', 'PASSED'),
('STU-108', 'SE2224', '2025-FALL',   'CB', 'PASSED'),
('STU-108', 'SE3306', '2026-SPRING', 'CB', 'PASSED');

-- ---------------------------------------------------------------------
-- Existing enrolment that fills SE4460-01 (keeps enrolled_count consistent)
-- ---------------------------------------------------------------------
INSERT INTO enrollments (student_id, course_id, section_id, semester, registration_id) VALUES
('STU-106', 'SE4460', '01', '2026-FALL', NULL);
