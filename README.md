# Presentify: Face-Recognition Hostel Attendance

Contactless attendance for a NUST hostel. A camera at the entrance recognizes enrolled students,
logs ENTRY / EXIT, raises alerts (late entry, tailgating, unknown faces), sends curfew reminders by
email, and runs an emergency roll-call. Wardens monitor everything on a web dashboard.

| | |
|---|---|
| **Course** | CS 272 Artificial Intelligence |
| **Instructor** | Sir. Sohail Iqbal|
| **Team** | Manahel Zulqarnain (CMS. 540650), Talha Asif (CMS. 576751), Muhammad Bilal (CMS. 542332) |
| **Demo video** | https://drive.google.com/file/d/1EIpEJGayuUigLRTRpf1UVxAQHLk6MSol/view?usp=share_link (Drive link) |
| **Live dashboard** | https://presentifyy.streamlit.app (Streamlit link, password given to the instructor separately) |

## Contents
1. [Problem](#problem) · 2. [Architecture](#architecture) · 3. [AI approach](#ai-approach) · 4. [Data](#data)
5. [Installation](#installation) · 6. [Usage](#usage) · 7. [Features](#features) · 8. [Results](#results)
9. [Project structure](#project-structure) · 10. [Known limitations](#known-limitations) · 11. [Privacy](#privacy)
12. [License](#license) · 13. [References](#references)

## Problem

Hostel attendance is taken by hand every night. Students queue at the warden's desk, and the warden
keeps a paper register with no live view of who is inside and no quick way to run a roll-call in an
emergency. Presentify replaces the register with a camera at the entrance and a live dashboard.
**Target users:** hostel wardens (monitoring) and resident students (attendance).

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

## AI approach

```
frame → SCRFD face detector → 5-point alignment (112×112) → ArcFace ResNet-50 → 512-d embedding
      → cosine similarity with every enrolled template → best score ≥ MATCH_THRESHOLD ? student : UNKNOWN
      → confirmed only if seen in 3 of the last 5 detection cycles → attendance rules
```
- Pretrained **InsightFace `buffalo_l`** model pack (SCRFD-10G detector + ArcFace recognizer), run on the CPU
  through ONNX Runtime. No training is done in this project.
- Embeddings are L2-normalized, so cosine similarity is a dot product: `scores = templates @ embedding`.
- The threshold (`MATCH_THRESHOLD`, default 0.45, ours 0.44) was tuned on our own enrolled faces and strangers.

## Data

- **Source:** consenting volunteers (team members), captured live with a laptop webcam. No public dataset is
  stored or redistributed.
- **Per student:** 8 face samples that pass a quality gate (one face, width ≥ 80 px, detection score ≥ 0.70),
  averaged and re-normalized into one 512-d template.
- **Storage:** `data/embeddings/<roll>.npz` and `data/students.json` on the recognizer laptop only (git-ignored).
- **Pretrained model data:** the ArcFace recognizer in `buffalo_l` was trained by its authors on WebFace600K.

## Installation

Tested from a fresh clone in a clean virtual environment (Python 3.12 recommended; 3.10–3.14 work, 3.9 and 3.15 do not).

| Step | Windows (PowerShell) | macOS / Linux |
|---|---|---|
| Clone | `git clone https://github.com/Presentifyy/presentify.git` then `cd presentify` | same |
| Create venv | `py -3.12 -m venv venv` | `python3.12 -m venv venv` |
| Activate | `venv\Scripts\Activate.ps1` | `source venv/bin/activate` |
| Install | `pip install -r requirements.txt -r dashboard/requirements.txt` | same |
| Settings | `copy .env.example .env` | `cp .env.example .env` |
| Dashboard secrets | `copy dashboard\secrets.example.toml .streamlit\secrets.toml` | `cp dashboard/secrets.example.toml .streamlit/secrets.toml` |

Edit `.env` and `.streamlit/secrets.toml` with your own values. Leave `DB_BACKEND=sqlite` and an empty
`DATABASE_URL` to run fully offline. For the cloud database see [docs/DATABASE_SETUP.md](docs/DATABASE_SETUP.md).
The first run downloads the `buffalo_l` model (≈280 MB) to `~/.insightface/models`.

Check the install:
```
python backend/config.py   # prints settings, secrets only as "set" / "not set"
python backend/db.py       # database self-test, ends with "Self-test passed."
```
macOS: allow camera access for Terminal (System Settings → Privacy & Security → Camera).

## Usage

```
python backend/enroll.py            # enroll a student (name, roll no, room, optional email)
python backend/recognize.py --demo  # live recognition (--demo = 5 s cooldown)
streamlit run dashboard/app.py      # dashboard at http://localhost:8501
```
Keys in the camera window: `i` ENTRY · `o` EXIT · `s` SAFE (during a roll-call) · `r` send curfew
reminders now (demo) · `q` quit. In the 5 minutes before curfew, leaving ENTRY needs a second key press.
Full step-by-step test plan: [TESTING.md](TESTING.md).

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
8. **Student management:** the warden can edit a student's name, room, email and leave status, or remove a student
   from the dashboard. Removal deactivates them (they disappear from all lists and are no longer recognized) while
   keeping their attendance history, and can be undone with Restore. Face data stays on the recognizer laptop.

## Results

Measured with `MATCH_THRESHOLD = 0.44`, laptop webcam, indoor light.

| Test | Trials | Correct | Notes |
|---|---|---|---|
| Enrolled student, frontal, good light | 22 | yes| typical score 0.70 |
| Enrolled student, dim light / head turned | 36 | yes | lowest score 0.46 |
| Non-enrolled person (should be UNKNOWN) | 41| yes | highest score 0.43 |
| Time from walking in to dashboard update | approx. 50 | yes | ≈ 1.8 s |

Baseline (paper register): ___ s per student, measured over ___ students. Presentify: ___ s per student.

## Project structure

```
backend/            recognizer (edge): config, camera, enroll, matcher, db, alerts, curfew_notifier, recognize
dashboard/          Streamlit warden dashboard (app.py, requirements.txt, secrets.example.toml)
sql/                database schemas (SQLite and Postgres)
scripts/            database connectivity and schema checks
docs/               database setup, schema reference, troubleshooting
.streamlit/         dashboard theme (config.toml); secrets.toml is git-ignored
requirements.txt    recognizer dependencies
.env.example        settings template (copy to .env)
```

## Known limitations

- **No liveness or anti-spoofing:** a photo of an enrolled student can fool the camera. This matters more because being marked present has consequences.
- Look-alikes can be confused; accuracy drops with poor light, masks and strong angles.
- Tailgating detection is a heuristic, not a guarantee.
- The dashboard refreshes by polling (≈5 s), uses one shared warden password, and free hosting tiers sleep when idle.
- InsightFace's pretrained models are for non-commercial research use. Only consenting volunteers' data may be used.


## Privacy

Face templates and snapshots stay on the recognizer laptop and are git-ignored (`data/`). Emails contain
only names, roll numbers, rooms, statuses and times — never images. Secrets live only in `.env` and
`.streamlit/secrets.toml`, which are git-ignored.

## License

Code: [MIT License](LICENSE). The InsightFace pretrained models (`buffalo_l`) are **not** covered by this
licence: they are provided by their authors for non-commercial research use only.

## References

1. J. Deng, J. Guo, N. Xue, S. Zafeiriou, "ArcFace: Additive Angular Margin Loss for Deep Face Recognition," CVPR 2019.
2. J. Guo, J. Deng, A. Lattas, S. Zafeiriou, "Sample and Computation Redistribution for Efficient Face Detection," ICLR 2022.
3. Z. Zhu et al., "WebFace260M: A Benchmark Unveiling the Power of Million-Scale Deep Face Recognition," CVPR 2021.
4. InsightFace: https://github.com/deepinsight/insightface
5. OpenCV, ONNX Runtime, Streamlit, Supabase and psycopg2 documentation.\
