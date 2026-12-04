# Data plan (draft)

The app tracks one student's internship search, so there is no student table.

## MySQL tables

| Table | One row is | Columns | Keys and rules |
|---|---|---|---|
| `company` | a company | company_id, name, industry, city | PK company_id; name unique |
| `posting` | an internship posting | posting_id, company_id, title, location, salary_per_hour, deadline | PK posting_id; FK company_id → company; salary ≥ 0 |
| `skill` | a skill | skill_id, name | PK skill_id; name unique |
| `posting_skill` | "this posting asks for this skill" | posting_id, skill_id | PK (posting_id, skill_id); both FKs |
| `application` | my application to a posting | application_id, posting_id, applied_on, status | PK application_id; FK posting_id → posting; one application per posting; status is Applied, Interview, Offer or Rejected |
| `interview` | one interview round | interview_id, application_id, scheduled_on, round_number, interview_type | PK interview_id; FK application_id → application; round ≥ 1; type is Phone, Technical or Behavioral |

How they link: a company has many postings; a posting asks for many skills
(through `posting_skill`); a posting has at most one application; an
application has many interviews.

## MongoDB collections

**`interview_notes`**: one document per interview.

```json
{
  "interview_id": 12,
  "company_id": 3,
  "written_at": "2026-11-20T15:00:00Z",
  "rating": 4,
  "tags": ["sql", "behavioral"],
  "questions": ["Tell me about a team conflict", "Write a JOIN for..."],
  "tips": "Review window functions"
}
```

Fields vary from note to note (some have coding problems, some have salary
details), which is why this is a document and not a table.

**`activity_log`**: one document per event on an application.

```json
{
  "application_id": 7,
  "ts": "2026-11-21T10:30:00Z",
  "type": "status_change",
  "from": "Applied",
  "to": "Interview"
}
```

Event types carry different fields (`status_change`, `interview_added`,
`note_added`).

## Access patterns and indexes

| Access pattern | Index |
|---|---|
| Show one application's timeline, newest first | `activity_log`: `{application_id: 1, ts: -1}` |
| Find notes with a given tag, newest first (e.g. "sql") | `interview_notes`: `{tags: 1, written_at: -1}` (a multikey index, because `tags` is an array) |

For each index, record `explain("executionStats")` before and after creating
it: `COLLSCAN` → `IXSCAN`, and the change in `totalDocsExamined`.

## Requirement checklist (proposed)

| Requirement | Feature |
|---|---|
| Two operations using 3+ tables | Application list (application + posting + company); skills chart (skill + posting_skill + posting + application) |
| Two aggregations | Count of applications per status; success rate per company |
| Two create/update/delete actions | Add an application; change its status; log an interview |
| Two user-controlled queries | Filter postings by skill and location; filter applications by date range |
| NoSQL feature in the app | Application page shows its timeline; interview page saves notes |
| Dynamic outputs | Status chart responding to a date range (SQL); top note tags (MongoDB) |
