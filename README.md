# Presentify

Face-recognition attendance for a NUST hostel. A camera at the entrance recognizes enrolled
students, logs ENTRY / EXIT, raises alerts (late entry, tailgating, unknown faces), sends curfew
reminders by email, and supports an emergency roll-call. Wardens use a web dashboard.

## Architecture

```
Camera ─▶ Laptop (edge): backend/recognize.py ──queue + retry──▶ Supabase Postgres ◀── Streamlit dashboard (cloud)
                          └─▶ Gmail SMTP (alerts, curfew reminders)
```

- **Recognition runs on the laptop.** Face templates (`data/embeddings/`) and snapshots
  (`data/snapshots/`) never leave it. Only names, roll numbers, rooms, statuses and times go to the cloud.
- **InsightFace buffalo_l** gives a 512-d, L2-normalized embedding per face, so cosine similarity is a dot
  product. A face matches the best template if the score ≥ `MATCH_THRESHOLD`.
- **Reliability:** an identity is confirmed only if seen in 3 of the last 5 detection cycles; a cooldown
  prevents duplicates; all database writes go through a background queue that retries, so a Wi-Fi drop
  never freezes the video or loses events.

| File | Purpose |
|---|---|
| `backend/config.py` | All settings from `.env`, with defaults |
| `backend/camera_reader.py` | Threaded camera reader, ignores frames older than 2 s |
| `backend/enroll.py` | Enroll a student: 8 quality-checked samples → averaged template |
| `backend/matcher.py` | Template matrix, matching, 3-of-5 voting, cooldowns |
| `backend/db.py` | SQLite/Postgres adapter, schema + migration, writer queue, read cache (`python backend/db.py` = self-test) |
| `backend/alerts.py` | Alert rows, local snapshots, background email |
| `backend/curfew_notifier.py` | Curfew reminders, warden summary, final list, self-correction |
| `backend/recognize.py` | Live loop and keyboard controls |
| `dashboard/app.py` | Warden dashboard (self-contained, no recognizer imports) |
| `sql/` | Schemas for SQLite and Postgres |

## Setup (Python 3.12)

| Step | Windows | macOS |
|---|---|---|
| Create venv | `py -3.12 -m venv venv` | `python3.12 -m venv venv` |
| Activate | `venv\Scripts\Activate.ps1` | `source venv/bin/activate` |
| Install | `pip install -r requirements.txt -r dashboard/requirements.txt` | same |
| Settings | `copy .env.example .env` | `cp .env.example .env` |

Fill in `.env` (camera, `DB_BACKEND`, `DATABASE_URL`, Gmail app password, warden emails) and
`.streamlit/secrets.toml` (`DATABASE_URL`, `ADMIN_PASSWORD`, `CURFEW_TIME`). Never commit either file.

## Running

```
python backend/enroll.py            # enroll a student (name, roll no, room, optional email)
python backend/recognize.py --demo  # live recognition (--demo = 5 s cooldown)
streamlit run dashboard/app.py      # dashboard at http://localhost:8501
```

Keys in the camera window: `i` ENTRY · `o` EXIT · `s` SAFE (only during a roll-call) · `r` send curfew
reminders now (demo) · `q` quit. In the 5 minutes before curfew, leaving ENTRY needs a second key press.

## Features

1. **Attendance:** ENTRY → IN, EXIT → OUT. No duplicate row if the status would not change.
2. **Late-entry alert:** an ENTRY between `CURFEW_TIME` and `CURFEW_END` emails the warden.
3. **Tailgating (heuristic):** in ENTRY mode, a known and an unknown face within a few seconds, or 2+ faces
   in one frame with an unknown, raises an alert with a local snapshot.
4. **Unknown faces:** logged with a cropped local snapshot (deleted after `SNAPSHOT_RETENTION_DAYS`).
5. **Emergency roll-call:** the dashboard starts a session from everyone inside; students are marked safe by
   a SAFE-mode scan or manually; live progress and CSV report.
6. **Curfew reminders:** before curfew, flagged students (not inside, not on leave) get an email and the
   warden gets a summary; a flagged student who then scans in is marked present and both are notified.
   `notification_log` guarantees each message is sent at most once per day, even after restarts.
7. **Dashboard:** Overview, Live Activity, Who's Inside, Alerts, Emergency Roll-call, Curfew Management
   (leave + warden override with a reason), Attendance History (filters + CSV), Students (edit details).

## Accuracy (fill in from your own tests)

Measured with `MATCH_THRESHOLD = ____`, laptop webcam, indoor light.

| Test | Trials | Correct | Notes |
|---|---|---|---|
| Enrolled student, frontal, good light | | | typical score ____ |
| Enrolled student, dim light / head turned | | | lowest score ____ |
| Non-enrolled person (should be UNKNOWN) | | | highest score ____ |
| Time from walking in to dashboard update | | | ≈ ____ s |

## Demo script

1. Enroll a volunteer live (with room and email).
2. ENTRY: volunteer walks in → row appears on the deployed dashboard (second device) and they show as Inside.
3. Set `CURFEW_TIME` a minute ahead, restart, scan again after that time → late-entry email.
4. Enrolled + non-enrolled person together in ENTRY → tailgating email.
5. EXIT the volunteer, press `r` → reminder email to the student and summary to the warden. Scan at ENTRY →
   "MARKED PRESENT", confirmation emails, Resolved on the Curfew page.
6. Start an emergency roll-call, scan volunteers with `s`, watch the missing list shrink, export the report.
7. Robustness: restart mid-window (no duplicate emails); turn Wi-Fi off briefly (video keeps running, events
   upload after reconnect); clear the email settings (nothing crashes).

## Known limitations

- **No liveness or anti-spoofing:** a photo of an enrolled student can fool the camera. This matters more because
  being marked present has consequences.
- Look-alikes can be confused; accuracy drops with poor light, masks and strong angles.
- Tailgating detection is a heuristic, not a guarantee.
- The prototype uses one camera that switches roles by key press; a real deployment would use fixed cameras.
- The dashboard refreshes by polling (≈5 s), uses one shared warden password, and free hosting tiers sleep when idle.
- InsightFace's pretrained models are for non-commercial research use. Only consenting volunteers' data may be used.
- Out of scope: multi-camera processing, user accounts, SMS/WhatsApp, a student app, recognition in the cloud.

## Privacy

Face templates and snapshots stay on the recognizer laptop and are git-ignored (`data/`). Emails contain
only names, roll numbers, rooms, statuses and times — never images. Secrets live only in `.env` and
`.streamlit/secrets.toml`, which are git-ignored.
