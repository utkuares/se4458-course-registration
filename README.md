# Serverless University Course Registration System

SE 4458 – Software for Large Scale Systems, Assignment 3.

An event-driven, serverless course registration system on AWS. A student's registration request is a JSON
file. Uploading it to Amazon S3 starts an AWS Step Functions workflow automatically (through Amazon EventBridge).
The workflow validates the request and checks every business rule with AWS Lambda functions against an
Amazon RDS for PostgreSQL database, then approves or rejects each course, updates enrolments and capacity, and
sends a (simulated) notification. A second workflow, started by Amazon EventBridge Scheduler, writes a summary
report of registrations and course occupancy to S3.

All student, course and financial data in this repository is **fictional test data**.

**Demo video:** https://www.youtube.com/watch?v=nImGs787IiM

> **Cost summary** (details in [section 9](#9-cost-analysis)): the serverless parts – Step Functions, Lambda,
> EventBridge, S3 – stay inside the AWS always-free limits at assignment scale. The only real cost is the
> RDS database (about **$0.65 per day**), paid from the AWS Free plan credits. Estimated total for the whole
> assignment period: **about $10**, all covered by credits. At a real university scale (50,000 requests per
> registration period) the workflow would cost about **$22 per period** in Step Functions plus a larger database.

---

## Contents

1. [Architecture](#1-architecture)
2. [Workflows](#2-workflows)
3. [Lambda functions](#3-lambda-functions)
4. [Database design and selection](#4-database-design-and-selection)
5. [Business assumptions and design decisions](#5-business-assumptions-and-design-decisions)
6. [Deployment and configuration](#6-deployment-and-configuration)
7. [Testing](#7-testing)
8. [Architecture and scalability questions](#8-architecture-and-scalability-questions)
9. [Cost analysis](#9-cost-analysis)
10. [Known limitations](#10-known-limitations)
11. [Repository structure](#11-repository-structure)

---

## 1. Architecture

```mermaid
flowchart LR
    subgraph Upload["Event-driven trigger"]
        U([Registration JSON file]) -->|PUT incoming/*.json| S3[(Amazon S3<br/>se4458-registration-ACCOUNT_ID)]
        S3 -->|Object Created event| EB{{EventBridge rule<br/>bucket = ours<br/>key = incoming/*.json}}
    end

    EB -->|StartExecution| RWF[[Step Functions<br/>se4458-registration-workflow<br/>STANDARD]]

    subgraph RL["Registration Lambdas"]
        L1[LoadRegistration]
        L2[CheckEligibility]
        L3[CheckTuition]
        L4[EvaluateCourse]
        L5[ApplyCrossCourseRules]
        L6[CommitEnrollment]
        L7[RejectRegistration]
        L8[SendNotification]
        L9[HandleFailure]
    end
    RWF --> RL
    L1 -->|GetObject| S3

    SCH{{EventBridge Scheduler<br/>rate 5 minutes}} -->|StartExecution| PWF[[Step Functions<br/>se4458-reporting-workflow<br/>STANDARD]]
    subgraph PL["Reporting Lambdas"]
        P1[CollectRegistrationStats]
        P2[CollectSectionOccupancy]
        P3[StoreReport]
    end
    PWF --> PL
    P3 -->|PUT reports/SEMESTER/*.json| S3

    RL --> DB[(Amazon RDS<br/>PostgreSQL 17<br/>db.t4g.micro)]
    P1 --> DB
    P2 --> DB
    SM[(Secrets Manager<br/>DB credentials)] -.-> RL
    SM -.-> PL
    RL -.->|logs, simulated notifications| CW[(CloudWatch Logs)]
```

| Component | AWS service | Role |
|---|---|---|
| Request intake | **Amazon S3** (`incoming/`) | Students' registration files. Also stores the generated reports (`reports/`). S3 is never used as the database. |
| Trigger | **Amazon EventBridge rule** | Receives S3 *Object Created* events and starts the registration workflow only for `incoming/*.json` in our bucket. |
| Orchestration | **AWS Step Functions** (2 Standard workflows) | Order of steps, branching, parallelism, retries and error handling. No Lambda calls another Lambda. |
| Business logic | **AWS Lambda** (Python 3.12, arm64), 12 functions + 1 setup function | Each function has one responsibility (section 3). Shared code (DB helper, rules, simulated errors) is in a Lambda Layer. |
| Persistence | **Amazon RDS for PostgreSQL** | Students, courses, sections, timetable, prerequisites, academic history, requests, items, enrolments, notifications. |
| Scheduling | **Amazon EventBridge Scheduler** | Starts the reporting workflow every 5 minutes (demo setting, disabled by default). |
| Secrets | **AWS Secrets Manager** | The RDS master password is generated and stored by RDS (`ManageMasterUserPassword`); no password is in the code or repository. |
| Monitoring | **Step Functions execution history**, **CloudWatch Logs** | Which state failed, its input/output and the error; Lambda logs and simulated notification messages. |

The whole stack is defined as Infrastructure as Code with **AWS SAM** in [`template.yaml`](template.yaml).
The EventBridge rule and the Scheduler configuration are the `Events` sections of the two state machines in that file.

## 2. Workflows

Both workflows are **Standard** workflows (justification in section 8.1). Definitions:
[`statemachines/registration.asl.json`](statemachines/registration.asl.json) and
[`statemachines/reporting.asl.json`](statemachines/reporting.asl.json).

### 2.1 Registration workflow

```mermaid
flowchart TD
    A([S3 upload → EventBridge]) --> LR[LoadRegistration<br/>Task]
    LR -->|error| LF([LoadFailed<br/>Fail])
    LR --> C1{IsRequestAcceptable<br/>Choice}
    C1 -->|duplicate = true| DI([DuplicateIgnored<br/>Succeed])
    C1 -->|valid = false| NS
    C1 -->|default| SC

    subgraph SC[StudentChecks – Parallel]
        CE[CheckEligibility]
        CT[CheckTuition<br/>Retry TransientError]
    end
    SC --> C2{IsStudentEligible<br/>Choice}
    C2 -->|both passed| MAP
    C2 -->|default| RR[RejectRegistration]
    RR --> NS

    subgraph MAP[EvaluateCourses – Map, one iteration per course]
        EC[EvaluateCourse<br/>Retry TransientError]
    end
    MAP --> AX[ApplyCrossCourseRules]
    AX --> CM[CommitEnrollment]
    CM --> NS[NotifyStudent<br/>Retry TransientError]
    NS --> OK([RegistrationCompleted<br/>Succeed])
    NS -->|Catch| HNF[HandleNotificationFailure] --> OK

    SC -->|Catch| HRF[HandleRegistrationFailure]
    MAP -->|Catch| HRF
    AX -->|Catch| HRF
    CM -->|Catch| HRF
    RR -->|Catch| HRF
    HRF --> RF([RegistrationFailed<br/>Fail])
```

| State | Type | Purpose |
|---|---|---|
| `LoadRegistration` | Task | Reads the file from S3, validates it, stores the request and its items (`RECEIVED`) or a rejected request, detects duplicates. |
| `IsRequestAcceptable` | **Choice** | Duplicate → stop successfully; invalid → notify the student; otherwise continue. |
| `StudentChecks` | **Parallel** | `CheckEligibility` and `CheckTuition` are independent reads, so they run at the same time. Both results are kept, so a rejection message can list every reason. |
| `IsStudentEligible` | **Choice** | Both checks passed → course evaluation; otherwise the whole request is rejected. |
| `RejectRegistration` | Task | Marks the request and its items `REJECTED` with the reasons. No capacity is used. |
| `EvaluateCourses` | **Map** | Runs `EvaluateCourse` once per requested course, in parallel (course exists, section offered, not already completed, not already enrolled, prerequisites passed, seat available, timetable of the section). |
| `ApplyCrossCourseRules` | Task | Rules that need all courses together: timetable conflicts (with existing enrolments and inside the request) and the credit limit. |
| `CommitEnrollment` | Task | One database transaction: enrolments, atomic seat update, item and request statuses. Re-checks everything under row locks. |
| `NotifyStudent` | Task | Simulated notification (stored in `notifications`, written to CloudWatch Logs). |
| `HandleRegistrationFailure` / `HandleNotificationFailure` | Task | Records a permanent failure (request `FAILED`) or a notification failure (`notification_status = FAILED`). |
| `DuplicateIgnored`, `RegistrationCompleted` / `LoadFailed`, `RegistrationFailed` | Succeed / Fail | Termination states. A notification failure still ends in `Succeed`, because the registration itself was completed. |

**Data between states.** Every Task uses `ResultPath` (or `ResultSelector`) so that its result is **added** to the
state data instead of replacing it: `studentChecks`, `courseEvaluations`, `crossCourse`, `result`, `notification`.
Later steps can still read `registrationId`, `studentId` and `courses` from `LoadRegistration`. Lambda responses
are unwrapped with `OutputPath: $.Payload`.

**Retry and Catch.**
- `Retry` is configured for `TransientError` (a temporary problem, e.g. the database is briefly unavailable) and
  for Lambda service errors (`Lambda.ServiceException`, `Lambda.TooManyRequestsException`,
  `Lambda.SdkClientException`): 3 attempts, 2 s first interval, backoff rate 2 (2 s → 4 s → 8 s).
- `PermanentError` is deliberately **not** retried: retrying bad data or a bug wastes time and money.
  `Catch` (`States.ALL`) sends it to `HandleRegistrationFailure`, which sets the request to `FAILED`, then the
  execution ends in the `RegistrationFailed` Fail state so the failure is visible in the console and in metrics.
- `LoadRegistration` cannot use `HandleFailure` (there may be no stored request yet), so its Catch goes straight to
  a Fail state. Bad *files* are not errors: they are stored as rejected requests and notified.

**Failure simulation for testing.** A registration file may contain
`"simulateFailure": {"stage": "CheckTuition", "type": "TRANSIENT"}` (stages `CheckTuition`, `EvaluateCourse`,
`SendNotification`; types `TRANSIENT`, `PERMANENT`). The workflow passes it with the retry counter
(`$$.State.RetryCount`) to the Lambda; a transient failure fails twice and then succeeds. Normal files do not
contain the field. Code: [`src/layers/common/errors.py`](src/layers/common/errors.py).

### 2.2 Reporting workflow

```mermaid
flowchart LR
    S([EventBridge Scheduler<br/>input: semester]) --> P
    subgraph P[CollectReportData – Parallel]
        A[CollectRegistrationStats]
        B[CollectSectionOccupancy]
    end
    P --> W[StoreReport] --> OK([ReportGenerated<br/>Succeed])
    P -->|Catch| F([ReportFailed<br/>Fail])
    W -->|Catch| F
```

The two queries are independent, so they run in parallel; `StoreReport` merges them, adds the generation
timestamp and writes `s3://<bucket>/reports/<semester>/registration-summary-<UTC timestamp>.json`.

The report contains: total processed requests, fully approved, partially approved, rejected and failed requests,
requests still in progress, notification failures, and for every section of the semester the enrolled students,
capacity, remaining capacity, occupancy percentage, plus the list of full sections and the generation time.
Example: [`tests/results/t13-report-after.json`](tests/results/t13-report-after.json).

## 3. Lambda functions

| Function | Workflow | Responsibility | Reads / writes |
|---|---|---|---|
| `se4458-load-registration` | Registration | Read and validate the S3 file, store request and items, detect duplicates | S3 read, DB write |
| `se4458-check-eligibility` | Registration | Student exists and `eligibility_status = ELIGIBLE` | DB read |
| `se4458-check-tuition` | Registration | `tuition_status = PAID` | DB read |
| `se4458-evaluate-course` | Registration (Map) | Rules of one course (see 2.1) | DB read |
| `se4458-apply-cross-course-rules` | Registration | Timetable conflicts and credit limit across all requested and existing courses | DB read |
| `se4458-commit-enrollment` | Registration | Transactional commit of the final decisions | DB write |
| `se4458-reject-registration` | Registration | Reject the whole request (student-level checks) | DB write |
| `se4458-send-notification` | Registration | Simulated notification | DB write, CloudWatch Logs |
| `se4458-handle-failure` | Registration | Record permanent / notification failures | DB write |
| `se4458-collect-registration-stats` | Reporting | Request counts by status | DB read |
| `se4458-collect-section-occupancy` | Reporting | Enrolment, remaining capacity, occupancy per section | DB read |
| `se4458-store-report` | Reporting | Build the report and store it in S3 | S3 write |
| `se4458-db-init` | – (manual) | Create the schema and load the fictional seed data | DB write |

Each function has its own IAM role with least privilege: only `LoadRegistration` may read the bucket, only
`StoreReport` may write to it, the state machines may invoke only their own functions, and only functions that
use the database may read its secret.

## 4. Database design and selection

**Amazon RDS for PostgreSQL 17** (`db.t4g.micro`, single-AZ). Schema: [`db/schema.sql`](db/schema.sql),
seed data: [`db/seed.sql`](db/seed.sql), loader: [`db/init_handler.py`](db/init_handler.py).

| Table | Key columns | Notes |
|---|---|---|
| `students` | `student_id`, `full_name`, `eligibility_status`, `tuition_status`, `outstanding_amount`, `max_credits` | Eligibility values `ELIGIBLE`, `INACTIVE`, `SUSPENDED`; tuition `PAID`, `OUTSTANDING` |
| `courses` | `course_id`, `course_name`, `credits` | |
| `course_sections` | PK (`course_id`, `section_id`, `semester`), `capacity`, `enrolled_count` | `CHECK (0 <= enrolled_count <= capacity)` |
| `section_meetings` | section + `day_of_week`, `start_time`, `end_time` | Timetable; a section may meet several times a week |
| `course_prerequisites` | (`course_id`, `prerequisite_course_id`) | |
| `academic_history` | (`student_id`, `course_id`, `semester`), `grade`, `completion_status` | `PASSED`, `FAILED`, `WITHDRAWN` |
| `registration_requests` | `registration_id` PK, `student_id`, `semester`, `status`, `rejection_reason`, `notification_status`, `source_s3_key`, `execution_arn`, `received_at`, `processed_at` | Status `RECEIVED`, `APPROVED`, `PARTIALLY_APPROVED`, `REJECTED`, `FAILED` |
| `registration_items` | (`registration_id`, `course_id`), `section_id`, `status`, `rejection_reason` | One row per requested course |
| `enrollments` | `UNIQUE (student_id, course_id, semester)` | Successful registrations |
| `notifications` | `UNIQUE (registration_id)` | Simulated messages |

**Why RDS (relational) instead of DynamoDB.** The core of registration is *checking several related facts and
changing several rows atomically*: the seat counter, the enrolment, the item and request statuses must change
together or not at all, and two concurrent registrations must not both take the last seat. PostgreSQL gives
multi-row transactions, row locks (`SELECT … FOR UPDATE`), conditional updates and constraints
(`CHECK`, `UNIQUE`, foreign keys) that enforce these rules inside the database. Prerequisites, timetables and
reports are natural joins and aggregations (`GROUP BY`), which would need extra tables, indexes or
pre-computed counters in DynamoDB. The data volume of one university is small for a relational database.
How it behaves with many concurrent Lambdas is answered in section 8.2.

**Stored vs. calculated values (required decision).**
- **Capacity is stored** (`enrolled_count` next to `capacity`). The seat is taken with one atomic statement,
  `UPDATE … SET enrolled_count = enrolled_count + 1 WHERE … AND enrolled_count < capacity RETURNING …`.
  If no row is returned the section is full. Counting enrolments with `COUNT(*)` at commit time would need a
  lock on the whole section and is slower for reports; the `CHECK` constraint keeps the stored counter safe.
- **Total registered credits are calculated** (`SUM(credits)` of the student's enrolments in the semester).
  They change only when this student registers, they are computed inside the commit transaction while the
  student row is locked, and storing them would create a second value that could get out of sync.

## 5. Business assumptions and design decisions

Each entry lists the ambiguity, the decision, the reason, where it is implemented and its limitation.

**5.1 Partial registration.**
*Ambiguity:* single all-or-nothing operation or independent courses?
*Decision:* student-level problems (invalid request, ineligible student, unpaid tuition) reject the **whole**
request; course-level problems reject **only the affected course**. Result: `APPROVED`, `PARTIALLY_APPROVED`
or `REJECTED` (no course approved).
*Reason:* a student should not lose three valid courses because one section is full; real registration
systems work per course.
*Implementation:* `IsStudentEligible` Choice → `RejectRegistration`; per-course decisions in
`registration_items`; `overall_status()` in `registration_store.py`.
*Limitation:* no "all or nothing" option for students who only want a complete schedule.

**5.2 Valid registration request.**
*Decision:* `registrationId` (letters, digits, `-`, `_`, max 50), non-empty `studentId`, `semester` in the form
`YYYY-FALL|SPRING|SUMMER`, 1–8 courses each with `courseId` and `sectionId`, no course twice. Unreadable JSON is
invalid. Invalid requests are **stored as `REJECTED`** with the reason and the student is notified; the student
and course checks are skipped.
*Reason:* every received file leaves a trace; checking a student for an unusable request is pointless.
*Implementation:* `validate()` in `load_registration`. If the `registrationId` itself is unusable the request is
stored as `INVALID-<file name>`.
*Limitation:* an invalid request is stored with the semester value it was sent with, so a request with an
invalid semester appears in no semester report (seen in T2, REG-1000).

**5.3 Unknown student.** `student_id` in `registration_requests` has no foreign key on purpose, so a request
from an unknown student is still stored and rejected with "Student not found".

**5.4 Eligible student.** `eligibility_status = ELIGIBLE` **and** `tuition_status = PAID`. Both are checked
in parallel and both reasons are reported if both fail.

**5.5 Successful prerequisite.** Only an `academic_history` row with `completion_status = PASSED` counts;
`FAILED` and `WITHDRAWN` do not. All prerequisites of a course must be passed.

**5.6 Completed courses.** A course the student already **passed** cannot be registered again ("Course already
completed"). A failed or withdrawn course may be retaken.

**5.7 Multiple sections of the same course.** Not allowed. Inside one request it makes the request invalid
(duplicate course); across requests `EvaluateCourse` rejects it ("Already enrolled in section 01") and the
`UNIQUE (student_id, course_id, semester)` constraint guarantees it even under concurrency.

**5.8 Only some courses available.** Follows 5.1: unavailable courses (section not offered, full) are rejected,
the others can still be approved.

**5.9 Timetable conflict inside the request.**
*Decision:* courses are processed **in the order they appear in the request**; a course that overlaps a course
already approved earlier in the request (or an existing enrolment) is rejected, the earlier one is kept.
*Reason:* the order is the student's priority; the rule is deterministic and easy to explain.
*Implementation:* `ApplyCrossCourseRules` (`rules.py` – same day and `a.start < b.end and b.start < a.end`).
*Limitation:* the system does not search for the "best" combination (e.g. most credits).

**5.10 Credit limit exceeded.** Same priority rule: courses are added in request order while
`existing credits + new credits <= max_credits`; the first course that would exceed the limit, and any later
one that does not fit, is rejected ("Credit limit exceeded (6 + 3 > 7)").

**5.11 When capacity is updated.** Only in `CommitEnrollment`, only for approved courses, in the same
transaction as the enrolment. Evaluation steps only *read* capacity, so rejected registrations never consume a
seat. A seat that was free during evaluation but taken before the commit makes that course
`REJECTED` ("Section became full before the registration was completed").

**5.12 Duplicate requests.**
*Decision:* a duplicate is a request with a `registrationId` that already exists. It is ignored
(`DuplicateIgnored`, no second notification) and the original result stays unchanged.
*Implementation:* `registration_id` is the primary key; `INSERT … ON CONFLICT DO NOTHING`. If the existing row
was created by the **same execution** (a retried `LoadRegistration`), processing continues normally, so a retry is
not mistaken for a duplicate. `CommitEnrollment` returns the stored result if the request is already final, and
the `UNIQUE` enrolment constraint is a last line of defence.
*Limitation:* the same courses sent again with a **new** `registrationId` are a new request; they are then rejected
per course as "Already enrolled".

**5.13 Notification failure after a completed registration.** The registration is **not** rolled back or repeated.
`HandleNotificationFailure` sets `notification_status = FAILED` and the execution still succeeds; the report shows
the number of notification failures so they can be re-sent. `UNIQUE (registration_id)` on `notifications` makes a
re-send harmless.

**5.14 Simultaneous registrations for the same section.** See 8.5; enforced with the atomic seat update and the
`CHECK` constraint.

**5.15 Processing failure.** A permanent failure sets the request to `FAILED`, pending items to `REJECTED`
("Processing failed"). Because the commit is one transaction, a failure never leaves half-written enrolments.
*Limitation:* the student is not notified of a `FAILED` request; operators see it in Step Functions,
CloudWatch Logs and in the report (`failed`).

**5.16 Reporting period and semester.**
*Decision:* each report is a **cumulative snapshot of one semester** (all requests of that semester up to
`generatedAt`). The semester is a deployment parameter (`ReportSemester`, default `2026-FALL`) passed by the
Scheduler as workflow input.
*Reason:* a complete snapshot is easy to read and a missed or failed run loses nothing – the next report contains
everything. Occupancy is a current state, not a per-interval value, anyway.
*Implementation:* `CollectRegistrationStats` (`WHERE semester = :sem`), `ReportSemester` parameter in
`template.yaml`. Every run writes a new file with a timestamp, so earlier reports are kept.
*Limitation:* no "requests in the last 5 minutes" figure; one semester per schedule.

**5.17 No processed requests.** A report is still generated with zero counts, the current occupancy and the note
"No registration requests have been processed for this semester yet."

**5.18 Notifications are simulated.** No e-mail/SMS provider; the message is stored in `notifications` and logged
as `{"simulatedNotification": …}` in CloudWatch Logs.

**5.19 Recursive triggers.** Reports are written to the **same bucket** under `reports/`, but the EventBridge rule
matches only `incoming/*.json`, so writing a report can never start a registration.

## 6. Deployment and configuration

**Prerequisites:** an AWS account, AWS CLI v2 configured with an IAM user that can deploy (do not commit
credentials), AWS SAM CLI, Python 3.12. Region used: `eu-central-1`.

```bash
# 1. Build and deploy (first time: --guided creates samconfig.toml)
sam build
sam deploy --guided        # stack: se4458-registration, region: eu-central-1, allow IAM role creation
# later deploys:  sam build && sam deploy

# 2. Create the schema and load the fictional seed data (drops and recreates all tables!)
aws lambda invoke --function-name se4458-db-init --payload '{}' \
  --cli-binary-format raw-in-base64-out out.json && cat out.json

# 3. Submit a registration: upload a file to incoming/ (the workflow starts automatically)
aws s3 cp events/t01-valid-registration.json s3://se4458-registration-<ACCOUNT_ID>/incoming/t01.json

# 4. Run one test end to end (upload, wait, summary, result saved to tests/results/)
./tests/run_test.sh events/t07-timetable-conflict.json

# 5. Generate a report on demand (same input the Scheduler sends)
./tests/run_report.sh my-report
```

**Parameters** (`sam deploy --parameter-overrides Key=Value`):

| Parameter | Default | Meaning |
|---|---|---|
| `ReportScheduleState` | `DISABLED` | `ENABLED` turns on the 5-minute report schedule. Keep it disabled outside the demo. |
| `ReportSemester` | `2026-FALL` | Semester summarised by scheduled reports |
| `DBInstanceClass` | `db.t4g.micro` | RDS instance size |
| `DBAllowedCidr` | `0.0.0.0/0` | Network range allowed to reach PostgreSQL (see limitations) |

```bash
# Enable the scheduler for the demo, then disable it again
sam deploy --parameter-overrides ReportScheduleState=ENABLED
sam deploy --parameter-overrides ReportScheduleState=DISABLED
```

**Clean-up** (after grading): empty the bucket, then delete the stack (this deletes the database too).

```bash
aws s3 rm s3://se4458-registration-<ACCOUNT_ID> --recursive
sam delete --stack-name se4458-registration
```

## 7. Testing

All mandatory scenarios T1–T13 and an additional notification-failure scenario were executed on AWS by
uploading files to S3. Inputs, expected and actual results:
- Plan and inputs: [`tests/TEST_PLAN.md`](tests/TEST_PLAN.md), files in [`events/`](events/)
- Results: [`tests/TEST_RESULTS.md`](tests/TEST_RESULTS.md), raw workflow outputs in [`tests/results/`](tests/results/)

Summary: **all scenarios passed.** Highlights: T9 recovered after two `TransientError`s (2 s and 4 s backoff);
T10 failed once with `PermanentError`, was caught and the request was stored as `FAILED`; T11 did not change any
capacity (report before/after); T12 increased SE4470-01 from 1/30 to 2/30.

## 8. Architecture and scalability questions

### 8.1 Workflow selection – why Standard?
- **Exactly-once execution.** Standard workflows run each step once (unless we retry it); Express workflows are
  *at-least-once* when started asynchronously, so a step could run twice. Our steps are idempotent anyway
  (5.12), but registration changes money-like resources (seats), so the stronger guarantee is preferred.
- **Duration.** A registration takes 2–20 s, longer with retries and backoff; both types allow this, but Standard
  also allows waiting for minutes or hours (e.g. if a human approval or a long retry were added).
- **Monitoring and demonstration.** Standard keeps the full execution history (every state's input, output,
  error and retry) for 90 days and shows it graphically – this is how we identify which operation failed and how
  it was handled (assignment section 5.6). Express sends history only to CloudWatch Logs.
- **Cost.** Standard is billed per state transition (≈ 15–20 per registration, $0.025 per 1,000), Express per
  request and duration. At the expected volume (tens of thousands of registrations per semester) Standard costs a
  few dollars (section 9). At millions of registrations per day, Express (or Express for the stateless check part
  inside a Standard parent) would be cheaper – a trade-off we document but did not need.
- **Volume.** Standard has lower start/transition rate quotas than Express; for registration peaks we would add
  a queue in front (8.4) rather than switch types.

### 8.2 Database selection and concurrent Lambdas
RDS PostgreSQL was chosen for transactions, row locks and constraints (section 4). Concurrency handling in our
implementation:
- **Connection reuse:** each Lambda container opens **one** connection and reuses it across invocations
  (`db_utils.py`), so connections ≈ concurrently running containers, not invocations.
- **Short transactions:** only `CommitEnrollment`, `RejectRegistration`, `LoadRegistration`, `HandleFailure` and
  `SendNotification` write, each in one short transaction; the checks are plain reads.
- **Limit:** a `db.t4g.micro` (1 GiB) allows only around a hundred connections. With many concurrent workflows
  (each running up to ~8 Lambdas, more in the Map state) the connection limit is the first bottleneck.
- **How we would scale it:** RDS Proxy (connection pooling between Lambda and RDS), a larger instance class, read
  replicas for the read-only checks and the reports, `MaxConcurrency` on the Map state, reserved concurrency on
  the Lambdas, and a queue to control how many workflows run at once (8.4).

### 8.3 Parallel vs. sequential operations
- **Sequential (dependencies):** `LoadRegistration` must finish first – nothing can be checked before the request
  is read, validated and stored. Course evaluation runs only after the student checks pass (no point evaluating
  courses of an ineligible student, and it saves cost). `ApplyCrossCourseRules` needs **all** course evaluations
  (a timetable conflict or the credit sum involves several courses). `CommitEnrollment` needs the final decisions.
  `NotifyStudent` must come after the commit, because the message reports the final result.
- **Parallel:** `CheckEligibility` and `CheckTuition` read different facts and do not depend on each other
  (**Parallel** state). The per-course checks (existence, section, completed, enrolled, prerequisites, capacity,
  meetings) of different courses are independent (**Map** state). In the reporting workflow the registration
  statistics and the section occupancy are collected in parallel.

### 8.4 50,000 requests in ten minutes
That is about **83 new files per second**, each starting a workflow with ~15–20 state transitions and ~8–10
Lambda invocations.
- **S3 and EventBridge** handle this rate without problems.
- **Step Functions:** the `StartExecution` rate and state-transition rate of Standard workflows are limited by
  account quotas; above them, starts are throttled. EventBridge retries a failed target only for a limited time,
  so some registrations could be **delayed or lost**.
- **Lambda:** ~800 invocations per second, the default concurrency quota of the account (1,000) may be reached;
  throttled steps are retried by our `Lambda.TooManyRequestsException` retry, which adds delay.
- **Database – the main bottleneck:** hundreds of concurrent connections exceed what a small RDS instance accepts,
  and popular sections become **hot rows** – many transactions wait for the same `course_sections` row lock.

**How Amazon SQS would improve it:** put an SQS queue between S3/EventBridge and the workflow
(S3 → EventBridge → **SQS** → small starter Lambda → `StartExecution`).
- The queue **absorbs the peak**: 50,000 messages wait durably instead of being throttled or dropped.
- The starter Lambda's event source mapping has a **maximum concurrency**, so we choose how many registrations
  run at once (e.g. a number the database can handle) – back-pressure instead of overload.
- Failed messages are retried automatically (visibility timeout) and finally moved to a **dead-letter queue**
  for inspection, so no request is lost.
- Optionally, a **FIFO queue with `studentId` as message group** would process requests of the same student in
  order, which also removes most same-student race conditions.
Together with RDS Proxy this turns a peak into a steady, controlled load. The trade-off is extra latency at peak
time (requests wait in the queue), which is acceptable for registration.

### 8.5 Data consistency and reliability
**Two students, last seat, same time.** Both may pass `EvaluateCourse` (it only reads). The decision is made in
`CommitEnrollment`:
`UPDATE course_sections SET enrolled_count = enrolled_count + 1 WHERE … AND enrolled_count < capacity RETURNING …`.
PostgreSQL locks the row for the first transaction; the second waits, then re-evaluates the condition, sees no free
seat and updates **zero rows**. Its course is rejected ("Section became full before the registration was
completed") and no enrolment is kept for it. The `CHECK (enrolled_count <= capacity)`
constraint makes over-booking impossible even if code were wrong. We verified this against PostgreSQL with two
concurrent commits for the last seat: exactly one was approved.

**One student, two requests that together exceed the credit limit.** Each request alone passes
`ApplyCrossCourseRules` (it sees only already-committed enrolments). `CommitEnrollment` therefore **locks the
student row** (`SELECT … FROM students … FOR UPDATE`) and **re-calculates** the student's credits and timetable from
the enrolments inside the transaction. The two commits run one after another; the second sees the first one's
enrolments and rejects the courses that no longer fit ("Credit limit exceeded …"). Verified against PostgreSQL with
two concurrent requests of the same student.

Further reliability measures: idempotent steps (duplicate detection, final-status check in the commit, unique
constraints), retries only for transient errors, and failures recorded in the database (`FAILED`,
`notification_status`) as well as in the execution history.

## 9. Cost analysis

The instructor noted that Step Functions, Lambda and EventBridge create a small cost. Prices below are AWS list
prices (USD, `eu-central-1` / us-east-1 where identical) at the time of writing.

| Service | Pricing model | Free tier | Our usage (development + tests + demo) | Cost |
|---|---|---|---|---|
| Step Functions (Standard) | $0.025 per 1,000 state transitions | 4,000 transitions/month, always free | ~16 transitions per registration (T9 with 2 retries: 16), ~6 per report; ~40 executions ≈ 700 transitions | $0 |
| Lambda | per request + GB-seconds | 1 M requests + 400,000 GB-s/month, always free | ~400 invocations × 256 MB × < 1 s | $0 |
| EventBridge rule (S3 events) / Scheduler | AWS service events free; Scheduler $1 per million after free tier | Scheduler: 14 M invocations/month | < 100 | $0 |
| S3 | storage + requests | 5 GB, 20k GET, 2k PUT (free offers) | a few KB, < 200 requests | $0 |
| RDS PostgreSQL `db.t4g.micro` | per instance-hour (~$0.019/h in Frankfurt ≈ $14/month) + 20 GB gp2 storage | covered by the AWS Free plan credits for new accounts | running for the assignment period | ~$0.46/day, paid from credits |
| Public IPv4 address (public RDS) | ~$0.005/h | – | 1 address | ~$0.12/day, paid from credits |
| Secrets Manager | $0.40 per secret/month | – | 1 secret (RDS-managed) | ~$0.40/month, from credits |
| CloudWatch Logs | ingestion + storage | 5 GB (free offer) | a few MB | $0 |

**Result:** the serverless parts (Step Functions, Lambda, EventBridge, S3) stayed inside the always-free limits.
The only real cost is the **database** (and its public IP), about **$0.6 per day**, which is covered by the AWS
Free plan credits of the account; the account is on the Free plan, so it cannot be charged beyond the credits.

**Actual usage during the assignment (estimate, 13–27 December 2026, about 15 days):**

| Item | Calculation | Estimated cost |
|---|---|---|
| RDS `db.t4g.micro` instance | 15 days × 24 h × ~$0.019 | ~$6.80 |
| RDS storage (20 GB gp2) | ~$2.70 per month × 0.5 | ~$1.35 |
| Public IPv4 address of the database | 15 days × 24 h × $0.005 | ~$1.80 |
| Secrets Manager (1 secret) | $0.40 per month × 0.5 | ~$0.20 |
| Step Functions | ~60 registration executions + reports. The report schedule was once left enabled for about 4.5 days (~1,300 runs × ~6 transitions ≈ 7,800 transitions), which used up the 4,000 free transitions | ~$0.10 |
| Lambda, EventBridge, Scheduler, S3, CloudWatch | inside the always-free limits | $0 |
| **Total** | | **~$10, covered by Free plan credits** |

The real figure can be checked in the AWS console under *Billing and Cost Management → Bills*. The lesson from the
schedule that stayed enabled is reflected below: it is disabled by default and turned on only for the demo.

**Things that would create cost and how we avoided them:**
- **Scheduler every 5 minutes:** 288 reports/day × ~6 transitions ≈ 1,700 transitions/day, so the 4,000 free
  transitions would be used up in about two and a half days (≈ $1.3 per month afterwards). The schedule is
  therefore **`DISABLED` by default** and enabled only while recording the demo.
- **Retries** are billed as extra transitions; we retry only transient errors, at most 3 times.
- **Idle database:** the stack is deleted after grading (`sam delete`), see section 6.

**Projection – one registration period of a real university (50,000 requests):**
50,000 × ~18 transitions = 900,000 transitions ≈ **$22.40**; ~450,000 Lambda invocations – inside the free
tier for requests, a few dollars at most for duration; hourly reports during a 2-week period ≈ 2,000 transitions
(free). The database would need a larger instance (e.g. `db.t4g.medium` ≈ $54/month in Frankfurt) plus RDS Proxy.
With Express workflows for the registration path the Step Functions part would drop to well under $1, at the price
of the weaker execution guarantees discussed in 8.1.

## 10. Known limitations

- **Public database endpoint.** Lambdas run outside a VPC, so RDS is publicly accessible and the security group
  allows `0.0.0.0/0:5432` (`DBAllowedCidr`). Access still requires the Secrets Manager password and SSL. Production:
  put Lambdas and RDS in a VPC with private subnets (plus VPC endpoints / RDS Proxy).
- **SSL without certificate verification.** The connection is encrypted, but the RDS CA certificate is not verified
  (the CA bundle is not packaged). Production: ship the RDS CA bundle in the layer and verify it.
- **PostgreSQL version pin.** `EngineVersion: "17"` produces a cfn-lint warning (W3691); it was not changed after
  creation because modifying the engine version of the existing instance is risky. `sam validate` without
  `--lint` passes.
- **Single-AZ, small instance.** No high availability; connection limit is the first bottleneck (8.2).
- **No queue in front of the workflow.** Peak load is not buffered (8.4).
- **Simulated notifications** only; failed requests (`FAILED`) are not notified to the student.
- **Request priority = order in the file.** No optimisation of the best course combination (5.9, 5.10).
- **Reports are cumulative per semester**, one semester per schedule; requests with an invalid semester value
  appear in no report (5.2, 5.16).
- **Failure simulation fields** (`simulateFailure`) are accepted from the uploaded file. This is for testing only;
  in production they would be removed or restricted to a test environment.
- **Database reset** via `se4458-db-init` drops all tables; it is meant for development and testing only.

## 11. Repository structure

```
├── template.yaml                     # AWS SAM: S3, RDS, Lambdas, layer, state machines, EventBridge rule, Scheduler
├── samconfig.toml                    # SAM deploy settings (no secrets)
├── statemachines/
│   ├── registration.asl.json         # Registration workflow (ASL)
│   └── reporting.asl.json            # Reporting workflow (ASL)
├── src/
│   ├── layers/common/                # Lambda Layer: db_utils, rules, registration_store, errors, pg8000
│   └── functions/<name>/app.py       # One folder per Lambda function
├── db/
│   ├── schema.sql                    # Database schema
│   ├── seed.sql                      # Fictional sample data
│   └── init_handler.py               # se4458-db-init Lambda
├── events/                           # Sample registration files (one per test scenario)
└── tests/
    ├── TEST_PLAN.md                  # Inputs and expected results
    ├── TEST_RESULTS.md               # Actual results
    ├── results/                      # Raw workflow outputs and reports
    ├── run_test.sh                   # Upload a file and wait for the workflow result
    └── run_report.sh                 # Run the reporting workflow and download the report
```
