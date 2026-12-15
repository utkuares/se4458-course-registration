# Test Plan – Registration and Reporting Workflows

All tests run on AWS. A test file is uploaded to `s3://<bucket>/incoming/`; EventBridge starts the
registration workflow automatically. `./tests/run_test.sh <event-file>` performs the upload, waits for the
execution and saves the result to `tests/results/`.

**Starting state:** the seed data (`db/seed.sql`) after `se4458-db-init`, followed by T1, T9 and T10
(already executed). Tests are run **in the order below** because later tests depend on the enrolments
created by earlier ones (for example T12 and T14).

| Order | Test | Event file | Input summary | Expected result |
|---|---|---|---|---|
| 1 | T1 Valid registration | `t01-valid-registration.json` | REG-1001, STU-101: SE4458-01, SE3355-02, SE4402-01 | APPROVED, 3 enrolments, notification SENT |
| 2 | T9 Temporary failure | `t09-transient-failure.json` | REG-1009, STU-107: SE4470-01, CheckTuition fails twice (TransientError) | 2 retries, then APPROVED |
| 3 | T10 Permanent failure | `t10-permanent-failure.json` | REG-1010, STU-108: SE3355-01, EvaluateCourse PermanentError | No retry, Catch → HandleFailure, request FAILED, execution FAILED |
| 4 | T2a Invalid request | `t00-invalid-request.json` | REG-1000: wrong semester format, empty course list | REJECTED by LoadRegistration, no student/course checks, notification SENT |
| 5 | T2b Ineligible student | `t02-ineligible-student.json` | REG-1002, STU-102 (INACTIVE) | REJECTED: "Student is not eligible (status: INACTIVE)" |
| 6 | T3 Outstanding tuition | `t03-outstanding-tuition.json` | REG-1003, STU-103 (1500 TRY unpaid) | REJECTED: "Outstanding tuition payment (1500.00 TRY)" |
| 7 | T4 Prerequisite missing | `t04-prerequisite-missing.json` | REG-1004, STU-104 (failed SE3306): SE4458-02, SE3355-01 | PARTIALLY_APPROVED: SE4458-02 rejected (prerequisite SE3306), SE3355-01 approved |
| 8 | T5 Section full | `t05-last-seat-taken.json` | REG-1005, STU-107: SE4460-01 (1/1 seats taken) | SE4460-01 rejected (section full); no course left → REJECTED |
| 9 | T6 Multiple courses | `t06-multiple-courses.json` | REG-1006, STU-106: SE4458-02, SE3355-01, SE4402-01, SE4460-01 | All 4 evaluated in the Map state; SE4460-01 rejected (already enrolled), other 3 approved → PARTIALLY_APPROVED |
| 10 | T7 Timetable conflict | `t07-timetable-conflict.json` | REG-1007, STU-108: SE4458-01 (MON 09:00–11:50), SE4470-01 (MON 10:00–12:50) | SE4458-01 approved, SE4470-01 rejected (conflict with SE4458-01) → PARTIALLY_APPROVED |
| 11 | T8 Credit limit | `t08-credit-limit.json` | REG-1008, STU-105 (max 7 credits): 3 × 3-credit courses | First two approved, SE4402-01 rejected "Credit limit exceeded (6 + 3 > 7)" → PARTIALLY_APPROVED |
| 12 | T11 Duplicate request | `t11-duplicate-request.json` | REG-1001 again (same content as T1) | DuplicateIgnored, no new enrolment, capacity unchanged (compare reports before/after) |
| 13 | T12 Capacity update | `t12-capacity-update.json` | REG-1012, STU-104: SE4470-01 | APPROVED; SE4470-01 enrolled count 1 → 2 (report before/after) |
| 14 | Notification failure | `t14-notification-failure.json` | REG-1014, STU-108: SE4402-01, SendNotification PermanentError | Registration APPROVED and kept, notification_status FAILED, execution SUCCEEDED via HandleNotificationFailure |
| 15 | T13 Scheduled report | – (`./tests/run_report.sh`, then EventBridge Scheduler) | semester 2026-FALL | Report stored in `s3://<bucket>/reports/2026-FALL/`, numbers below |

## Expected final report (after all tests above)

| Metric | Expected |
|---|---|
| Total processed | 12 (2026-FALL requests; REG-1000 is stored under its invalid semester value `FALL-2026`, so it is not part of the 2026-FALL report) |
| Approved | 4 (REG-1001, 1009, 1012, 1014) |
| Partially approved | 4 (REG-1004, 1006, 1007, 1008) |
| Rejected | 3 (REG-1002, 1003, 1005) |
| Failed | 1 (REG-1010) |
| Notification failures | 1 (REG-1014) |

| Section | Enrolled / Capacity | Remaining | Occupancy |
|---|---|---|---|
| SE3355-01 | 3 / 35 | 32 | 8.6 % |
| SE3355-02 | 1 / 35 | 34 | 2.9 % |
| SE4402-01 | 3 / 30 | 27 | 10.0 % |
| SE4458-01 | 2 / 40 | 38 | 5.0 % |
| SE4458-02 | 2 / 40 | 38 | 5.0 % |
| SE4460-01 | 1 / 1 | 0 | 100.0 % (full) |
| SE4470-01 | 2 / 30 | 28 | 6.7 % |

Actual results are stored per test in `tests/results/<event-name>.json` and summarised in
`tests/TEST_RESULTS.md`.
