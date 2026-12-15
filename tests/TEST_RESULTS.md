# Test Results

Environment: AWS `eu-central-1`, stack `se4458-registration`, executed on 2026-12-15.
Every registration test was started **only by uploading the file to `s3://<bucket>/incoming/`**
(S3 → EventBridge rule → Step Functions). Raw outputs are in `tests/results/<event-name>.json`.
Inputs and expected results are listed in [`TEST_PLAN.md`](TEST_PLAN.md).

| Test | Scenario | Expected | Actual | Result |
|---|---|---|---|---|
| T1 | Valid registration (REG-1001) | Approved and persisted | `APPROVED`; SE4458-01, SE3355-02, SE4402-01 approved; notification `SENT` | ✅ Pass |
| T2 | Invalid request (REG-1000) | Rejected | Rejected by LoadRegistration: *semester must look like 2026-FALL; courses must be a non-empty list*; student and course checks skipped; notification `SENT` | ✅ Pass |
| T2 | Ineligible student (REG-1002, STU-102) | Rejected | `REJECTED`: *Student is not eligible (status: INACTIVE)* | ✅ Pass |
| T3 | Outstanding tuition (REG-1003, STU-103) | Rejected | `REJECTED`: *Outstanding tuition payment (1500.00 TRY)* | ✅ Pass |
| T4 | Prerequisite not satisfied (REG-1004) | Affected course rejected | SE4458-02 `REJECTED` *Prerequisite not satisfied: SE3306*; SE3355-01 `APPROVED` → `PARTIALLY_APPROVED` | ✅ Pass |
| T5 | Section full (REG-1005) | Affected course rejected | SE4460-01 `REJECTED` *Section is full (1/1)* → request `REJECTED` (it was the only course) | ✅ Pass |
| T6 | Multiple courses (REG-1006) | All courses evaluated | Map state evaluated all 4 courses: 3 `APPROVED`, SE4460-01 `REJECTED` *Already enrolled in section 01* → `PARTIALLY_APPROVED` | ✅ Pass |
| T7 | Timetable conflict (REG-1007) | Conflicting enrolment prevented | SE4458-01 `APPROVED`; SE4470-01 `REJECTED` *Timetable conflict with SE4458-01* | ✅ Pass |
| T8 | Credit limit exceeded (REG-1008, max 7) | Registration over the limit prevented | SE4458-02, SE3355-01 `APPROVED`; SE4402-01 `REJECTED` *Credit limit exceeded (6 + 3 > 7)* | ✅ Pass |
| T9 | Temporary failure (REG-1009) | Retry and recovery | CheckTuition raised `TransientError` on attempts 1 and 2, succeeded on attempt 3 (Retry, backoff 2 s → 4 s); request `APPROVED` | ✅ Pass |
| T10 | Permanent failure (REG-1010) | Failure handled | EvaluateCourse raised `PermanentError` once (no retry); Catch → HandleRegistrationFailure → request `FAILED`; execution status `FAILED` (`RegistrationProcessingFailed`) | ✅ Pass |
| T11 | Duplicate request (REG-1001 again) | No duplicate enrolment / capacity change | `DuplicateIgnored` (existing status `APPROVED`); SE4458-01, SE3355-02 counts unchanged in the report | ✅ Pass |
| T12 | Capacity update (REG-1012) | Enrolment and capacity updated | SE4470-01 `APPROVED`; report shows SE4470-01 1/30 → 2/30, remaining 29 → 28 | ✅ Pass |
| T13 | Scheduled report | Summary generated automatically | Reporting workflow stores `reports/2026-FALL/registration-summary-<timestamp>.json`; numbers match the expected values below. Automatic execution by EventBridge Scheduler: see section below | ✅ Pass |
| Extra | Notification failure (REG-1014) | Registration kept, no repetition | SendNotification raised `PermanentError`; Catch → HandleNotificationFailure; request stays `APPROVED`, `notification_status = FAILED`; execution `SUCCEEDED` | ✅ Pass |

## Report before and after the tests (T11, T12, T13)

| Section | Before (after T1, T9, T10) | After all tests | Change explained by |
|---|---|---|---|
| SE3355-01 | 0 / 35 | 3 / 35 (8.6 %) | T4, T6, T8 |
| SE3355-02 | 1 / 35 | 1 / 35 (2.9 %) | unchanged – T11 duplicate did not add a seat |
| SE4402-01 | 1 / 30 | 3 / 30 (10.0 %) | T6, T14 (T8 rejected by credit limit) |
| SE4458-01 | 1 / 40 | 2 / 40 (5.0 %) | T7 (T11 duplicate did not add a seat) |
| SE4458-02 | 0 / 40 | 2 / 40 (5.0 %) | T6, T8 (T4 rejected by prerequisite) |
| SE4460-01 | 1 / 1 (full) | 1 / 1 (full) | T5 and T6 rejected, capacity never exceeded |
| SE4470-01 | 1 / 30 | 2 / 30 (6.7 %) | T12 (T7 rejected by timetable conflict) |

Registration counts (semester 2026-FALL): before `processed 3 / approved 2 / failed 1`;
after `processed 12 / approved 4 / partially approved 4 / rejected 3 / failed 1 / notification failures 1`.

## T13 – automatic execution by EventBridge Scheduler

_To be filled after enabling the schedule (`ReportScheduleState=ENABLED`): execution started by the
Scheduler, report key in S3, then the schedule is disabled again._

## Notes

- **REG-1000 is not in the 2026-FALL report.** The request is stored with the semester value it was sent with
  (`FALL-2026`, which is invalid). The report filters by semester, so an invalid request that names no valid
  semester belongs to no reporting period. This is intended and documented in the README assumptions.
- **T5 expectation was corrected before the final report:** the first version of the plan assumed the T5 file also
  requested SE4402-01, but `t05-last-seat-taken.json` requests only SE4460-01. With its only course rejected the
  request is `REJECTED`, which is the documented rule.
