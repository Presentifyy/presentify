# Presentify — PostgreSQL schema reference

The current [PostgreSQL schema](../sql/schema_postgres.sql) is the source of truth. This reference describes the email-based version; older installations may contain additional legacy columns or indexes.

## 1. Table overview

| Table | Responsibility | Primary key |
| --- | --- | --- |
| `students` | Student metadata and optional email | `roll_no` |
| `attendance` | Historical event records | `id` |
| `student_status` | Latest recorded presence state | `roll_no` |
| `alerts` | Alert metadata and email-delivery flag | `id` |
| `rollcall_sessions` | Emergency session records | `id` |
| `rollcall_entries` | Entries associated with a session | `session_id`, `roll_no` |
| `notification_log` | Notification attempt history | `id` |

## 2. Relationships

```mermaid
erDiagram
    students ||--o{ attendance : references
    students ||--o| student_status : references
    students ||--o{ alerts : references
    students ||--o{ rollcall_entries : references
    rollcall_sessions ||--o{ rollcall_entries : contains
```

The diagram shows the relationships enforced by foreign keys. Attendance and alert records may have a null student reference. `notification_log` has no foreign key to `students` in the current schema.

## 3. Column reference

The types below describe PostgreSQL, not SQLite. `BIGSERIAL` is represented as `bigint` in database metadata.

| Table | Columns and types |
| --- | --- |
| `students` | `roll_no TEXT`, `name TEXT`, `room TEXT`, `enrolled_at TIMESTAMPTZ`, `email TEXT`, `on_leave SMALLINT` |
| `attendance` | `id BIGSERIAL`, `roll_no TEXT`, `direction TEXT`, `timestamp TIMESTAMPTZ`, `confidence REAL`, `note TEXT` |
| `student_status` | `roll_no TEXT`, `status TEXT`, `last_seen TIMESTAMPTZ` |
| `alerts` | `id BIGSERIAL`, `type TEXT`, `roll_no TEXT`, `timestamp TIMESTAMPTZ`, `details TEXT`, `snapshot_path TEXT`, `sent_email SMALLINT` |
| `rollcall_sessions` | `id BIGSERIAL`, `started_at TIMESTAMPTZ`, `ended_at TIMESTAMPTZ` |
| `rollcall_entries` | `session_id BIGINT`, `roll_no TEXT`, `safe SMALLINT`, `safe_at TIMESTAMPTZ`, `marked_by TEXT` |
| `notification_log` | `id BIGSERIAL`, `day TEXT`, `roll_no TEXT`, `kind TEXT`, `sent_at TIMESTAMPTZ`, `ok SMALLINT` |

## 4. Constraints and consistency

- Primary keys identify records. Foreign keys prevent references to non-existent students or sessions when those references are non-null.
- `attendance.direction` is restricted to `IN`, `OUT`, `SAFE`, and `UNKNOWN`; `student_status.status` is restricted to `IN` and `OUT`.
- The alert type is restricted to `LATE_ENTRY`, `TAILGATING`, and `UNKNOWN_FACE`.
- `rollcall_entries` has a composite primary key; the same student cannot appear twice within a single session.
- `notification_log` has a uniqueness constraint on `(day, roll_no, kind)`. In PostgreSQL, multiple null values are normally permitted in unique constraints. This constraint alone therefore does not guarantee deduplication for rows with a null `roll_no`; the application must handle those cases.
- The current schema does not itself enforce a single active roll-call session. Application logic or a separately reviewed migration would be needed for that invariant.
- Attendance history and current status are separate tables. The schema does not automatically synchronize them with a trigger; consistency depends on application transactions.

## 5. Indexes and timestamps

The current SQL defines indexes for attendance time, attendance student/time, and alert time. These support common chronological and student-filtered queries. PostgreSQL stores timezone-aware instants using `TIMESTAMPTZ`; application display can convert them to Pakistan time. The local date in `notification_log.day` is a text field, not a PostgreSQL date column.

## 6. Access and storage boundaries

All seven tables have RLS enabled in the current schema. RLS without permissive policies restricts ordinary API access, but owners or roles with bypass privileges are not necessarily constrained. The prototype's connection URL must be protected.

The schema contains no facial-embedding or image binary columns. `snapshot_path` is metadata referring to a local file, not image content. Local biometric information is sensitive and must not be committed, shared through ordinary channels or used without appropriate approval. Cloud metadata is also personal information; use fictional records in development.

## 7. Verify the deployed schema

Run `python scripts/verify_schema.py` with authorized database credentials. It checks required columns and types and RLS settings without retrieving personal records. Extra legacy columns are not treated as failures. This is a compatibility check, not a complete security or constraint audit.
