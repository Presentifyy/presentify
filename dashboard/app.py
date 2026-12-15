"""Presentify dashboard (Streamlit). Self-contained: reads the database only,
never imports recognizer code. Run locally: streamlit run dashboard/app.py"""
import html
import os
import sqlite3
from datetime import datetime, time as dtime, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

TZ = ZoneInfo("Asia/Karachi")
st.set_page_config(page_title="Presentify", page_icon="P", layout="wide")


# ================================================================ settings and database
def setting(name, default=""):
    """st.secrets first (Streamlit Cloud), then environment (local runs)."""
    try:
        if name in st.secrets:
            return str(st.secrets[name])
    except Exception:
        pass
    return os.getenv(name, default)


DATABASE_URL = setting("DATABASE_URL")
# Why: with no DATABASE_URL, fall back to the recognizer's local SQLite file (offline demo).
SQLITE_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "presentify.db")
IS_PG = bool(DATABASE_URL)


@st.cache_resource
def get_conn():
    if IS_PG:
        import psycopg2
        conn = psycopg2.connect(DATABASE_URL, connect_timeout=5)
        conn.autocommit = True
        return conn
    conn = sqlite3.connect(SQLITE_PATH, check_same_thread=False)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _run(sql, params, fetch):
    conn = get_conn()
    sql = sql if IS_PG else sql.replace("%s", "?")  # we write %s; SQLite wants ?
    cur = conn.cursor()
    cur.execute(sql, params)
    if fetch:
        cols = [c[0] for c in cur.description]
        return pd.DataFrame(cur.fetchall(), columns=cols)
    if not IS_PG:
        conn.commit()


def run(sql, params=(), fetch=True):
    """Parameterized query. Reconnects once if the cached connection died."""
    try:
        return _run(sql, params, fetch)
    except Exception:
        get_conn.clear()
        return _run(sql, params, fetch)


def ts_param(dt):
    """A datetime bound in the format each backend stores (UTC)."""
    dt = dt.astimezone(timezone.utc)
    return dt if IS_PG else dt.isoformat(timespec="seconds")


def local(series):
    """Stored UTC timestamps -> Asia/Karachi. Why: Streamlit Cloud runs in UTC."""
    return pd.to_datetime(series, utc=True, errors="coerce", format="mixed").dt.tz_convert(TZ)


def fmt(series, pattern="%d %b %Y, %H:%M"):
    return local(series).dt.strftime(pattern).fillna("—")


# ================================================================ design system
# All styling lives here. Fonts: Plus Jakarta Sans (UI) and JetBrains Mono (numbers, times).
CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=JetBrains+Mono:wght@500;600&display=swap');
:root { --ink:#0b1b33; --navy:#10264a; --slate:#52627a; --muted:#7a879a; --line:#e4e8ef; --bg:#f5f7fb;
        --teal:#0d9488; --teal-soft:#e6f6f4; --green:#15803d; --green-soft:#e8f5ec; --red:#b42318;
        --red-soft:#fdecea; --amber:#b45309; --amber-soft:#fdf3e6; --grey-soft:#eef1f5; }
html, body, .stApp, .stApp * { font-family: 'Plus Jakarta Sans', sans-serif; }
.stApp .mono, .stApp .mono *, .kpi .value, .alert .time { font-family: 'JetBrains Mono', monospace !important; }
[data-testid="stIconMaterial"], .material-symbols-rounded { font-family: 'Material Symbols Rounded' !important; }
.stApp { background: var(--bg); color: var(--ink); }
.block-container { padding: 1.4rem 2rem 3rem; max-width: 1240px; }
[data-testid="stHeader"] { background: transparent; }
[data-testid="stToolbarActions"], [data-testid="stAppDeployButton"], [data-testid="stMainMenu"],
[data-testid="stDecoration"] { display: none !important; }
.mono { font-family: 'JetBrains Mono', monospace; }

/* sidebar */
section[data-testid="stSidebar"] { background: var(--ink); border-right: 0; }
section[data-testid="stSidebar"] .block-container, section[data-testid="stSidebar"] > div { padding-top: 1rem; }
section[data-testid="stSidebar"] p, section[data-testid="stSidebar"] span { color: #c9d3e3; }
.logo { display:flex; align-items:center; gap:10px; margin: 4px 0 2px; }
.logo-mark { width:34px; height:34px; border-radius:9px; background: var(--teal); color:#fff !important;
             display:flex; align-items:center; justify-content:center; font-weight:800; font-size:1.05rem; }
.logo-text { color:#fff !important; font-weight:800; font-size:1.25rem; letter-spacing:-0.02em; }
.logo-sub { color:#8496b3 !important; font-size:0.78rem; margin: 0 0 18px 44px; }
.nav-label { color:#6f80a0 !important; font-size:0.7rem; font-weight:700; letter-spacing:.12em; margin: 8px 0 6px 4px; }
section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] { gap: 0.15rem; }
section[data-testid="stSidebar"] .stButton, section[data-testid="stSidebar"] [data-testid="stElementContainer"] { width: 100% !important; }
section[data-testid="stSidebar"] .stButton > button { width:100%; justify-content:flex-start; text-align:left;
    background: transparent; border: 0; color:#c9d3e3; padding: 9px 12px; border-radius: 8px; font-weight:500; }
section[data-testid="stSidebar"] .stButton > button:hover { background: rgba(255,255,255,0.06); color:#fff; }
section[data-testid="stSidebar"] .stButton > button[kind="primary"] { background: rgba(13,148,136,0.18); color:#fff;
    box-shadow: inset 3px 0 0 var(--teal); font-weight:600; }
section[data-testid="stSidebar"] .stButton > button p { color: inherit; text-align: left; }
section[data-testid="stSidebar"] .stButton > button > div { justify-content: flex-start; width: 100%; }
.side-status { background: rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.07); border-radius:10px;
               padding: 12px 14px; margin-top: 18px; font-size:0.8rem; line-height:1.7; color:#dbe3ef; }

/* page hero */
.hero { background: var(--ink); border-radius: 16px; padding: 22px 26px; margin-bottom: 18px; color:#fff;
        position: relative; overflow: hidden; }
.hero::after { content:""; position:absolute; right:-60px; top:-60px; width:220px; height:220px; border-radius:50%;
               border: 36px solid rgba(13,148,136,0.25); }
.hero .eyebrow { color:#7fd3ca; font-size:0.75rem; font-weight:700; letter-spacing:.14em; text-transform:uppercase; }
.hero h1 { color:#fff; font-size:1.75rem; font-weight:800; margin: 4px 0 2px; padding:0; letter-spacing:-0.02em; }
.hero p { color:#b8c4d8; margin:0; font-size:0.95rem; }

/* stat tiles */
.kpis { display:grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 14px; margin-bottom: 18px; }
.kpi { background:#fff; border:1px solid var(--line); border-radius: 14px; padding: 16px 18px; transition: transform .15s, box-shadow .15s; }
.kpi:hover { transform: translateY(-2px); box-shadow: 0 8px 20px rgba(11,27,51,0.06); }
.kpi .label { color: var(--muted); font-size:0.78rem; font-weight:600; }
.kpi .value { font-family:'JetBrains Mono', monospace; font-size: 2rem; font-weight:600; color: var(--ink); line-height:1.25; }
.kpi .hint { color: var(--muted); font-size:0.78rem; }
.kpi.green { border-top: 3px solid var(--green); } .kpi.red { border-top: 3px solid var(--red); }
.kpi.amber { border-top: 3px solid var(--amber); } .kpi.navy { border-top: 3px solid var(--navy); }

/* panels and tables */
.panel { background:#fff; border:1px solid var(--line); border-radius: 14px; padding: 18px 20px; margin-bottom: 16px; }
.panel h3 { font-size: 1rem; font-weight:700; margin: 0 0 12px; padding:0; color: var(--ink); }
.tbl-wrap { overflow-x: auto; }
table.tbl { width:100%; border-collapse: collapse; font-size: 0.88rem; border: 0 !important; margin: 0; }
table.tbl th, table.tbl td { border-left: 0 !important; border-right: 0 !important; border-top: 0 !important; background: transparent; }
table.tbl th { text-align:left; color: var(--muted); font-weight:600; font-size:0.75rem; text-transform:uppercase;
               letter-spacing:.05em; padding: 8px 10px; border-bottom: 1px solid var(--line); white-space:nowrap; }
table.tbl td { padding: 10px; border-bottom: 1px solid #f0f2f6; white-space: nowrap; }
table.tbl tr:last-child td { border-bottom: 0; }
table.tbl tr:hover td { background: #fafbfd; }
.who { font-weight:600; color: var(--ink); } .sub { color: var(--muted); font-size:0.78rem; }
.badge { display:inline-flex; align-items:center; gap:6px; padding: 3px 10px; border-radius: 999px; font-size:0.75rem; font-weight:700; }
.badge::before { content:""; width:6px; height:6px; border-radius:50%; background: currentColor; }
.b-green { background: var(--green-soft); color: var(--green); } .b-red { background: var(--red-soft); color: var(--red); }
.b-amber { background: var(--amber-soft); color: var(--amber); } .b-teal { background: var(--teal-soft); color: var(--teal); }
.b-grey { background: var(--grey-soft); color: var(--slate); }
.bar { display:flex; height: 12px; border-radius: 6px; overflow:hidden; background: var(--grey-soft); margin: 6px 0 12px; }
.legend { display:flex; gap: 16px; flex-wrap: wrap; font-size: 0.85rem; color: var(--slate); }
.dot { display:inline-block; width:9px; height:9px; border-radius:50%; margin-right:6px; }
.empty { background:#fff; border: 1.5px dashed var(--line); border-radius: 14px; padding: 34px 20px; text-align:center; }
.empty b { display:block; color: var(--ink); font-size: 1rem; margin-bottom: 4px; } .empty span { color: var(--muted); font-size: 0.9rem; }

/* alert cards */
.alert { background:#fff; border:1px solid var(--line); border-left: 4px solid var(--amber); border-radius: 12px;
         padding: 14px 18px; margin-bottom: 10px; display:flex; gap: 16px; align-items:flex-start; flex-wrap: wrap; }
.alert.red { border-left-color: var(--red); }
.alert .main { flex: 1 1 320px; } .alert .title { font-weight:700; margin: 6px 0 2px; }
.alert .meta { display:flex; gap: 8px; flex-wrap: wrap; align-items:center; }
.alert .time { font-family:'JetBrains Mono', monospace; font-size: 0.8rem; color: var(--muted); }
.chip { font-size: 0.75rem; color: var(--slate); background: var(--grey-soft); padding: 3px 9px; border-radius: 6px; }

/* widgets */
.stTextInput input, .stDateInput input, div[data-baseweb="select"] > div { border-radius: 10px !important; }
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button { border-radius: 10px; font-weight:600; }
.stButton > button[kind="primary"], .stFormSubmitButton > button { background: var(--teal); border-color: var(--teal); }
button[kind="segmented_controlActive"], [data-testid="stBaseButton-segmented_controlActive"]
  { background: var(--teal) !important; border-color: var(--teal) !important; color: #fff !important; }
[data-testid="stDataFrame"] { border: 1px solid var(--line); border-radius: 12px; overflow: hidden; background:#fff; }

/* login */
.login-brand { background: var(--ink); border-radius: 18px; padding: 38px 34px; color:#fff; min-height: 430px; position:relative; overflow:hidden; }
.login-brand::after { content:""; position:absolute; right:-80px; bottom:-80px; width:280px; height:280px; border-radius:50%;
                      border: 44px solid rgba(13,148,136,0.28); }
.login-brand h1 { color:#fff; font-size: 2.3rem; font-weight:800; letter-spacing:-0.03em; margin: 26px 0 8px; padding:0; }
.login-brand p { color:#b8c4d8; font-size: 1rem; line-height:1.6; }
.login-brand li { color:#dbe3ef; margin: 8px 0; list-style: none; } .login-brand ul { padding:0; margin-top: 22px; }
.login-brand li::before { content:"—"; color: #2dd4bf; margin-right: 10px; }
.login-form h2 { font-size: 1.5rem; font-weight:800; margin: 18px 0 4px; padding:0; color: var(--ink); }
.login-form p { color: var(--muted); margin-bottom: 14px; }
[data-testid="InputInstructions"] { display:none !important; }
[data-testid="stForm"] { background:#fff; border:1px solid var(--line); border-radius: 16px; padding: 22px; }

@media (max-width: 700px) {
  .block-container { padding: 1rem 0.8rem 2rem; }
  .hero { padding: 18px; } .hero h1 { font-size: 1.35rem; }
  .kpi .value { font-size: 1.5rem; } .kpi { padding: 12px 14px; }
  .login-brand { min-height: auto; padding: 26px; } .login-brand h1 { font-size: 1.7rem; }
}
</style>
"""
BADGE = {"ENTRY": "b-green", "EXIT": "b-red", "SAFE": "b-teal", "UNKNOWN": "b-amber",
         "Inside": "b-green", "Outside": "b-red", "Not seen yet": "b-grey",
         "Late entry": "b-amber", "Tailgating": "b-red", "Unknown face": "b-red"}


def esc(v):
    return html.escape("" if v is None or (isinstance(v, float) and pd.isna(v)) else str(v))


def badge(text):
    """Coloured pill that always carries a text label (colour is never the only cue)."""
    return f'<span class="badge {BADGE.get(text, "b-grey")}">{esc(text)}</span>'


def html_block(markup):
    st.markdown(markup, unsafe_allow_html=True)


def hero(eyebrow, title, subtitle):
    html_block(f'<div class="hero"><div class="eyebrow">{esc(eyebrow)}</div><h1>{esc(title)}</h1>'
               f'<p>{esc(subtitle)}</p></div>')


def kpis(items):
    """items: [(label, value, hint, colour)] rendered as a responsive grid."""
    tiles = "".join(f'<div class="kpi {c}"><div class="label">{esc(l)}</div><div class="value">{esc(v)}</div>'
                    f'<div class="hint">{esc(h)}</div></div>' for l, v, h, c in items)
    html_block(f'<div class="kpis">{tiles}</div>')


def empty(title, text):
    html_block(f'<div class="empty"><b>{esc(title)}</b><span>{esc(text)}</span></div>')


def html_table(df, badge_cols=(), mono_cols=()):
    """Small, readable HTML table with status pills (returns markup). Used for short lists."""
    head = "".join(f"<th>{esc(c)}</th>" for c in df.columns)
    rows = []
    for _, r in df.iterrows():
        cells = []
        for c in df.columns:
            v = r[c]
            if c in badge_cols:
                cells.append(f"<td>{badge(v)}</td>")
            elif c in mono_cols:
                cells.append(f'<td class="mono">{esc(v)}</td>')
            else:
                cells.append(f"<td>{esc(v)}</td>")
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return (f'<div class="tbl-wrap"><table class="tbl"><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def panel(title, inner):
    """One white card. Built as a single string: Streamlit cannot wrap separate elements in a div."""
    html_block(f'<div class="panel">{f"<h3>{esc(title)}</h3>" if title else ""}{inner}</div>')


def data_table(df, height=None):
    """Interactive, sortable table for long lists."""
    extra = {"height": height} if height else {}
    st.dataframe(df, hide_index=True, width="stretch", **extra)


# ================================================================ shared queries
EVENT_LABEL = {"IN": "ENTRY", "OUT": "EXIT", "SAFE": "SAFE", "UNKNOWN": "UNKNOWN"}


def events(limit=None, where="", params=()):
    sql = ("SELECT a.timestamp, s.name, a.roll_no, s.room, a.direction, a.confidence, a.note "
           "FROM attendance a LEFT JOIN students s ON s.roll_no = a.roll_no "
           f"{where} ORDER BY a.timestamp DESC" + (f" LIMIT {int(limit)}" if limit else ""))
    df = run(sql, params)
    if df.empty:
        return df
    return pd.DataFrame({
        "Student": df["name"].fillna("Unknown person"),
        "Roll no": df["roll_no"].fillna("—"),
        "Room": df["room"].fillna("—"),
        "Event": df["direction"].map(EVENT_LABEL),
        "Time": fmt(df["timestamp"]),
        "Confidence": (df["confidence"].astype(float) * 100).round(0).map(
            lambda v: "—" if pd.isna(v) else f"{v:.0f}%"),
        "Note": df["note"].fillna(""),
    })


def students_with_status():
    df = run("SELECT s.name, s.roll_no, s.room, st.status, st.last_seen FROM students s "
             "LEFT JOIN student_status st ON st.roll_no = s.roll_no WHERE s.active = 1 ORDER BY s.room, s.name")
    if not df.empty:
        df["state"] = df["status"].map({"IN": "Inside", "OUT": "Outside"}).fillna("Not seen yet")
    return df


def greeting():
    h = datetime.now(TZ).hour
    return "Good morning" if h < 12 else "Good afternoon" if h < 17 else "Good evening"


# ================================================================ pages
def page_overview():
    now = datetime.now(TZ)
    hero(f"{greeting()}, Warden", "Hostel overview", f"{now:%A, %d %B} · live occupancy, activity and alerts")
    df = students_with_status()
    total = len(df)
    inside = int((df["state"] == "Inside").sum()) if total else 0
    outside = int((df["state"] == "Outside").sum()) if total else 0
    unseen = total - inside - outside
    since = ts_param(now - timedelta(hours=24))
    n_alerts = int(run("SELECT COUNT(*) AS n FROM alerts WHERE timestamp >= %s", (since,))["n"][0])
    kpis([("Registered students", total, "enrolled with face templates", "navy"),
          ("Currently inside", inside, f"{(100 * inside / total):.0f}% of residents" if total else "—", "green"),
          ("Currently outside", outside, f"{unseen} not seen yet", "red"),
          ("Alerts, last 24 h", n_alerts, "late entry, tailgating, unknown", "amber")])

    left, right = st.columns([3, 2], gap="medium")
    with left:
        ev = events(limit=8)
        if ev.empty:
            empty("No attendance records yet",
                  "Events appear here as soon as the entrance camera recognizes someone.")
        else:
            panel("Recent activity", html_table(ev[["Student", "Room", "Event", "Time"]],
                                                    badge_cols=("Event",), mono_cols=("Time",)))
    with right:
        if total:
            p = lambda n: 100 * n / total
            html_block(
                f'<div class="panel"><h3>Occupancy</h3><div class="bar">'
                f'<div style="width:{p(inside)}%;background:#15803d"></div>'
                f'<div style="width:{p(outside)}%;background:#b42318"></div></div><div class="legend">'
                f'<span><span class="dot" style="background:#15803d"></span>Inside {inside}</span>'
                f'<span><span class="dot" style="background:#b42318"></span>Outside {outside}</span>'
                f'<span><span class="dot" style="background:#dfe4ec"></span>Not seen {unseen}</span></div></div>')
        sess = run("SELECT id, started_at FROM rollcall_sessions WHERE ended_at IS NULL ORDER BY id DESC LIMIT 1")
        roll = (f'<span class="badge b-red">Active</span> &nbsp;since {fmt(sess["started_at"], "%H:%M")[0]}'
                if not sess.empty else '<span class="badge b-grey">No active session</span>')
        curfew = setting("CURFEW_TIME", "22:00")
        mins = int(setting("REMINDER_MINUTES_BEFORE", "5"))
        rem = (datetime.combine(now.date(), dtime.fromisoformat(curfew)) - timedelta(minutes=mins)).strftime("%H:%M")
        html_block(f'<div class="panel"><h3>Emergency roll-call</h3>{roll}</div>'
                   f'<div class="panel"><h3>Curfew</h3><div class="legend">'
                   f'<span>Curfew <b class="mono">{esc(curfew)}</b></span>'
                   f'<span>Reminders <b class="mono">{rem}</b></span></div></div>')


def page_live():
    hero("Live", "Live activity", "The 20 most recent recognition events · refreshes every 5 seconds")
    ev = events(limit=20)
    if ev.empty:
        empty("No events yet", "Walk past the entrance camera to create the first one.")
    else:
        panel("", html_table(ev, badge_cols=("Event",), mono_cols=("Time", "Confidence", "Roll no")))


def page_inside():
    hero("Residents", "Who's inside", "Every enrolled student and their current hostel status")
    df = students_with_status()
    if df.empty:
        empty("No students enrolled yet", "Run enroll.py on the recognizer laptop to add the first student.")
        return
    c1, c2, c3 = st.columns([2, 1, 1])
    q = c1.text_input("Search", placeholder="Name or roll number").strip().lower()
    rooms = c2.multiselect("Room", sorted(df["room"].dropna().unique()))
    states = c3.multiselect("Status", ["Inside", "Outside", "Not seen yet"])
    if q:
        df = df[df["name"].str.lower().str.contains(q, regex=False) | df["roll_no"].str.lower().str.contains(q, regex=False)]
    if rooms:
        df = df[df["room"].isin(rooms)]
    if states:
        df = df[df["state"].isin(states)]
    kpis([("Inside (shown)", int((df["state"] == "Inside").sum()), "", "green"),
          ("Outside (shown)", int((df["state"] == "Outside").sum()), "", "red"),
          ("Students shown", len(df), "", "navy")])
    if df.empty:
        empty("No students match", "Try clearing the search or filters.")
        return
    out = pd.DataFrame({"Student": df["name"], "Roll no": df["roll_no"], "Room": df["room"],
                        "Status": df["state"], "Last seen": fmt(df["last_seen"])})
    panel("", html_table(out, badge_cols=("Status",), mono_cols=("Roll no", "Last seen")))


ALERT_LABEL = {"LATE_ENTRY": "Late entry", "TAILGATING": "Tailgating", "UNKNOWN_FACE": "Unknown face"}


def page_alerts():
    hero("Security", "Alerts", "Late entries, tailgating and unknown faces, newest first")
    choice = st.segmented_control("Filter", ["All"] + list(ALERT_LABEL.values()), default="All",
                                  label_visibility="collapsed")
    df = run("SELECT a.timestamp, a.type, s.name, a.roll_no, s.room, a.details, a.sent_email, a.snapshot_path "
             "FROM alerts a LEFT JOIN students s ON s.roll_no = a.roll_no ORDER BY a.timestamp DESC LIMIT 200")
    if not df.empty:
        df["label"] = df["type"].map(ALERT_LABEL)
        if choice and choice != "All":
            df = df[df["label"] == choice]
    if df.empty:
        empty("No alerts", "Nothing to review. Alerts appear here the moment the recognizer raises one.")
        return
    df["when"] = fmt(df["timestamp"])
    cards = []
    for _, r in df.iterrows():
        who = (f'{esc(r["name"])} <span class="sub">· {esc(r["roll_no"])} · room {esc(r["room"])}</span>'
               if isinstance(r["name"], str) else '<span class="sub">No enrolled student involved</span>')
        email = "Email sent" if r["sent_email"] else "Email not sent"
        # Why: snapshots are biometric data and never leave the recognizer laptop.
        snap = (f'Snapshot on recognizer laptop: {esc(r["snapshot_path"])}' if isinstance(r["snapshot_path"], str)
                and r["snapshot_path"] else "No snapshot")
        tone = "" if r["type"] == "LATE_ENTRY" else "red"
        cards.append(f'<div class="alert {tone}"><div class="main"><div class="meta">{badge(r["label"])}'
                     f'<span class="time">{esc(r["when"])}</span></div>'
                     f'<div class="title">{esc(r["details"])}</div><div>{who}</div></div>'
                     f'<div class="meta"><span class="chip">{email}</span><span class="chip">{snap}</span></div></div>')
    html_block("".join(cards))


def page_history():
    hero("Records", "Attendance history", "Search past events by student, date and type · times in Asia/Karachi")
    c1, c2, c3 = st.columns([2, 2, 2])
    q = c1.text_input("Student", placeholder="Name or roll number").strip()
    today = datetime.now(TZ).date()
    dates = c2.date_input("Date range", (today - timedelta(days=7), today))
    kinds = c3.multiselect("Event type", ["ENTRY", "EXIT", "SAFE", "UNKNOWN"])
    if not isinstance(dates, (list, tuple)) or len(dates) != 2:
        st.info("Pick a start and an end date.")
        return
    start = datetime.combine(dates[0], dtime.min, TZ)
    end = datetime.combine(dates[1] + timedelta(days=1), dtime.min, TZ)
    where, params = "WHERE a.timestamp >= %s AND a.timestamp < %s", [ts_param(start), ts_param(end)]
    if q:
        where += " AND (LOWER(s.name) LIKE %s OR LOWER(a.roll_no) LIKE %s)"
        params += [f"%{q.lower()}%"] * 2
    if kinds:
        rev = {v: k for k, v in EVENT_LABEL.items()}
        where += f" AND a.direction IN ({','.join(['%s'] * len(kinds))})"
        params += [rev[k] for k in kinds]
    ev = events(where=where, params=tuple(params))
    if ev.empty:
        empty("No records match", "Widen the date range or clear the filters.")
        return
    top_l, top_r = st.columns([3, 1])
    top_l.caption(f"{len(ev)} records, newest first. Click a column header to sort.")
    top_r.download_button("Export CSV", ev.to_csv(index=False).encode(), "attendance_history.csv",
                          "text/csv", width="stretch")
    data_table(ev, height=min(480, 40 + 35 * len(ev)))


def active_session():
    df = run("SELECT id, started_at FROM rollcall_sessions WHERE ended_at IS NULL ORDER BY id DESC LIMIT 1")
    return None if df.empty else df.iloc[0]


def rollcall_entries(sid):
    df = run("SELECT s.name, e.roll_no, s.room, e.safe, e.safe_at, e.marked_by FROM rollcall_entries e "
             "JOIN students s ON s.roll_no = e.roll_no WHERE e.session_id = %s ORDER BY s.room, s.name", (int(sid),))
    df["Safe at"] = fmt(df["safe_at"], "%H:%M:%S")
    return df


def report_csv(df):
    out = pd.DataFrame({"Name": df["name"], "Roll no": df["roll_no"], "Room": df["room"],
                        "Status": df["safe"].map(lambda v: "SAFE" if v else "MISSING"),
                        "Safe at": df["Safe at"], "Marked by": df["marked_by"].fillna("")})
    return out.to_csv(index=False).encode()


def start_rollcall():
    """New session; everyone currently IN becomes the expected list."""
    run("INSERT INTO rollcall_sessions (started_at) VALUES (%s)", (ts_param(datetime.now(TZ)),), fetch=False)
    sid = int(active_session()["id"])
    run("INSERT INTO rollcall_entries (session_id, roll_no) "
        "SELECT %s, st.roll_no FROM student_status st JOIN students s ON s.roll_no = st.roll_no "
        "WHERE st.status = 'IN' AND s.active = 1", (sid,), fetch=False)


def page_rollcall():
    sess = active_session()
    if sess is None:
        hero("Emergency", "Emergency roll-call", "Account for every resident at the assembly point")
        n_in = int(run("SELECT COUNT(*) AS n FROM student_status st JOIN students s ON s.roll_no = st.roll_no "
                       "WHERE st.status = 'IN' AND s.active = 1")["n"][0])
        panel("How it works",
              f"<p>Starting a roll-call takes everyone currently marked <b>inside</b> "
              f"(<b class='mono'>{n_in}</b> students right now) as the expected list. Students become safe "
              f"when the camera scans them in <b>SAFE</b> mode (press <b class='mono'>s</b> on the recognizer), "
              f"or when you mark them safe here.</p>")
        if st.button("Start emergency roll-call", type="primary"):
            start_rollcall()
            st.rerun()
        last = run("SELECT id, started_at, ended_at FROM rollcall_sessions ORDER BY id DESC LIMIT 1")
        if not last.empty:
            df = rollcall_entries(last["id"][0])
            st.download_button(f"Download last report ({fmt(last['started_at'], '%d %b, %H:%M')[0]})",
                               report_csv(df), "rollcall_report.csv", "text/csv")
        return

    sid = int(sess["id"])
    hero("Emergency · live", "Roll-call in progress", f"Started at {fmt(pd.Series([sess['started_at']]), '%H:%M')[0]} · "
         "refreshes every 5 seconds")
    df = rollcall_entries(sid)
    total, safe = len(df), int(df["safe"].astype(int).sum()) if len(df) else 0
    pct = 100 * safe / total if total else 100
    kpis([("Accounted for", f"{safe} of {total}", f"{pct:.0f}% safe", "green"),
          ("Missing", total - safe, "sorted by room below", "red")])
    html_block(f'<div class="bar" style="height:14px"><div style="width:{pct}%;background:#15803d"></div></div>')

    left, right = st.columns([3, 2], gap="medium")
    with left:
        missing = df[df["safe"].astype(int) == 0]
        st.markdown("#### Missing students")
        if missing.empty:
            empty("Everyone is accounted for", "You can end the roll-call.")
        for _, r in missing.iterrows():
            c1, c2 = st.columns([4, 1.3])
            c1.markdown(f'<div class="who">{esc(r["name"])}</div><div class="sub">Room {esc(r["room"])} · '
                        f'{esc(r["roll_no"])}</div>', unsafe_allow_html=True)
            if c2.button("Mark safe", key=f"safe_{r['roll_no']}"):
                run("UPDATE rollcall_entries SET safe = 1, safe_at = %s, marked_by = 'manual' "
                    "WHERE session_id = %s AND roll_no = %s",
                    (ts_param(datetime.now(TZ)), sid, r["roll_no"]), fetch=False)
                st.rerun()
    with right:
        done = df[df["safe"].astype(int) == 1].sort_values("safe_at")
        tbl = pd.DataFrame({"Student": done["name"], "Room": done["room"], "Safe at": done["Safe at"],
                            "By": done["marked_by"].fillna("")})
        panel("Accounted for", html_table(tbl, mono_cols=("Safe at",)) if not tbl.empty
              else '<span class="sub">Nobody yet.</span>')
        st.download_button("Export report (CSV)", report_csv(df), "rollcall_report.csv", "text/csv", width="stretch")
        if st.session_state.get("confirm_end"):
            st.warning("End this roll-call? Missing students stay listed in the report.")
            a, b = st.columns(2)
            if a.button("Yes, end it", type="primary", width="stretch"):
                run("UPDATE rollcall_sessions SET ended_at = %s WHERE id = %s",
                    (ts_param(datetime.now(TZ)), sid), fetch=False)
                st.session_state.confirm_end = False
                st.rerun()
            if b.button("Cancel", width="stretch"):
                st.session_state.confirm_end = False
                st.rerun()
        elif st.button("End roll-call", width="stretch"):
            st.session_state.confirm_end = True
            st.rerun()


def page_curfew():
    curfew = setting("CURFEW_TIME", "22:00")
    hero("Curfew", "Curfew management", f"Tonight's curfew is {curfew} · flagged students, leave and manual overrides")
    day = datetime.now(TZ).date().isoformat()
    df = run("SELECT s.name, s.roll_no, s.room, s.email, st.status, st.last_seen, n.sent_at, n.ok, "
             "r.sent_at AS resolved_at FROM notification_log n JOIN students s ON s.roll_no = n.roll_no "
             "LEFT JOIN student_status st ON st.roll_no = s.roll_no "
             "LEFT JOIN notification_log r ON r.day = n.day AND r.roll_no = n.roll_no AND r.kind = 'RESOLVED_STUDENT' "
             "WHERE n.day = %s AND n.kind = 'STUDENT_REMINDER' ORDER BY s.room, s.name", (day,))
    resolved = df["status"].eq("IN") if not df.empty else pd.Series(dtype=bool)
    kpis([("Curfew", curfew, "Asia/Karachi", "navy"),
          ("Flagged today", len(df), "not inside at reminder time", "amber"),
          ("Resolved", int(resolved.sum()), "now marked inside", "green"),
          ("No email on file", int(df["email"].isna().sum()) if not df.empty else 0, "could not be reminded", "red")])
    if df.empty:
        empty("No students flagged today", "Flagged students appear here once the reminder step runs "
              "(automatically before curfew, or press r on the recognizer).")
    else:
        out = pd.DataFrame({
            "Student": df["name"], "Roll no": df["roll_no"], "Room": df["room"],
            "Email": df["email"].map(lambda e: "Yes" if isinstance(e, str) and e else "No"),
            "Reminder": fmt(df["sent_at"], "%H:%M"),
            "State": resolved.map({True: "Resolved", False: "Unresolved"}),
            # self-scan time if logged, otherwise the last time they were seen (e.g. warden override)
            "Resolved at": fmt(df["resolved_at"].fillna(df["last_seen"]), "%H:%M").where(resolved, "—")})
        BADGE.update({"Resolved": "b-green", "Unresolved": "b-amber"})
        panel("Flagged students", html_table(out, badge_cols=("State",), mono_cols=("Reminder", "Resolved at")))

    left, right = st.columns(2, gap="medium")
    with left:
        st.markdown("#### Approved leave")
        st.caption("Students on leave are skipped by reminders and the curfew list.")
        students = run("SELECT name, roll_no, room, on_leave FROM students WHERE active = 1 ORDER BY room, name")
        if students.empty:
            empty("No students", "Enroll students first.")
        else:
            students["on_leave"] = students["on_leave"].astype(int).astype(bool)
            edited = st.data_editor(students, hide_index=True, width="stretch", key="leave_editor",
                                    disabled=["name", "roll_no", "room"],
                                    column_config={"name": "Student", "roll_no": "Roll no", "room": "Room",
                                                   "on_leave": st.column_config.CheckboxColumn("On leave")})
            changed = edited[edited["on_leave"] != students["on_leave"]]
            if not changed.empty and st.button("Save leave changes", type="primary"):
                for _, row in changed.iterrows():
                    run("UPDATE students SET on_leave = %s WHERE roll_no = %s",
                        (int(row["on_leave"]), row["roll_no"]), fetch=False)
                st.success(f"Saved {len(changed)} change(s).")
    with right:
        st.markdown("#### Warden override")
        st.caption("Manual administrative action: marks a student inside without a camera scan. It is logged.")
        if st.session_state.get("override_msg"):
            st.success(st.session_state.pop("override_msg"))
        outside = run("SELECT s.name, s.roll_no FROM students s LEFT JOIN student_status st ON st.roll_no = s.roll_no "
                      "WHERE s.active = 1 AND (st.status IS NULL OR st.status <> 'IN') ORDER BY s.name")
        if outside.empty:
            empty("Everyone is inside", "No override needed.")
            return
        with st.form("override", clear_on_submit=True):
            who = st.selectbox("Student", outside["roll_no"],
                               format_func=lambda r: f"{outside.set_index('roll_no').at[r, 'name']} ({r})")
            reason = st.text_input("Reason (required)", placeholder="e.g. seen in common room, camera missed")
            sure = st.checkbox("I confirm this student is inside the hostel")
            if st.form_submit_button("Mark present", type="primary"):
                if not reason.strip() or not sure:
                    st.error("Type a reason and tick the confirmation first.")
                else:
                    try:
                        now = ts_param(datetime.now(TZ))
                        run("INSERT INTO attendance (roll_no, direction, timestamp, confidence, note) "
                            "VALUES (%s, 'IN', %s, NULL, %s)", (who, now, f"warden override: {reason.strip()}"), fetch=False)
                        run("INSERT INTO student_status (roll_no, status, last_seen) VALUES (%s, 'IN', %s) "
                            "ON CONFLICT (roll_no) DO UPDATE SET status = 'IN', last_seen = excluded.last_seen",
                            (who, now), fetch=False)
                        st.session_state.override_msg = "Marked present. The override is recorded in Attendance History."
                        st.rerun()  # refresh the lists so the student shows as Resolved
                    except Exception as e:
                        st.error(f"Could not save the override: {type(e).__name__}.")


def remove_section():
    """Remove = deactivate. History stays; the recognizer stops matching them within ~2 s."""
    with st.expander("Remove or restore a student"):
        if st.session_state.get("remove_msg"):
            st.success(st.session_state.pop("remove_msg"))
        active = run("SELECT roll_no, name, room FROM students WHERE active = 1 ORDER BY name")
        if not active.empty:
            label = {r.roll_no: f"{r.name} ({r.roll_no}, room {r.room})" for r in active.itertuples()}
            who = st.selectbox("Student to remove", list(label), format_func=label.get, key="rm_who")
            sure = st.checkbox("I understand: they disappear from lists and are no longer recognized. "
                               "Their attendance history is kept.", key="rm_sure")
            if st.button("Remove student", disabled=not sure):
                run("UPDATE students SET active = 0 WHERE roll_no = %s", (who,), fetch=False)
                run("DELETE FROM student_status WHERE roll_no = %s", (who,), fetch=False)
                st.session_state.remove_msg = f"Removed {label[who]}."
                st.rerun()
        removed = run("SELECT roll_no, name FROM students WHERE active = 0 ORDER BY name")
        if not removed.empty:
            st.caption("Removed students")
            back = st.selectbox("Restore", removed["roll_no"], key="rs_who",
                                format_func=lambda r: f"{removed.set_index('roll_no').at[r, 'name']} ({r})")
            if st.button("Restore student"):
                run("UPDATE students SET active = 1 WHERE roll_no = %s", (back,), fetch=False)
                st.session_state.remove_msg = "Student restored."
                st.rerun()
        st.caption("Face data stays on the recognizer laptop. To erase it completely, delete "
                   "data/embeddings/<roll>.npz and the entry in data/students.json there.")


def page_students():
    hero("Directory", "Students", "Edit residents' details. Face enrollment stays on the recognizer laptop (enroll.py).")
    remove_section()
    df = run("SELECT roll_no, name, room, email, on_leave FROM students WHERE active = 1 ORDER BY room, name")
    if df.empty:
        empty("No students enrolled yet", "Run python backend/enroll.py on the recognizer laptop to add one.")
        return
    df["email"] = df["email"].fillna("")
    df["on_leave"] = df["on_leave"].astype(int).astype(bool)
    q = st.text_input("Search", placeholder="Name, roll number or room").strip().lower()
    shown = df[df.apply(lambda r: q in f"{r['name']} {r['roll_no']} {r['room']}".lower(), axis=1)] if q else df
    st.caption(f"{len(shown)} of {len(df)} students · click a cell to edit, then Save changes")
    edited = st.data_editor(shown, hide_index=True, width="stretch", key="students_editor", disabled=["roll_no"],
                            column_config={"roll_no": "Roll no", "name": st.column_config.TextColumn("Name", required=True),
                                           "room": "Room", "email": "Email",
                                           "on_leave": st.column_config.CheckboxColumn("On leave")})
    changed = edited[(edited != shown).any(axis=1)]
    if changed.empty:
        return
    bad = [r["name"] for _, r in changed.iterrows() if r["email"] and "@" not in r["email"]]
    if bad:
        st.error("Fix the email address for: " + ", ".join(bad))
    elif st.button(f"Save changes ({len(changed)})", type="primary"):
        try:
            for _, r in changed.iterrows():
                run("UPDATE students SET name = %s, room = %s, email = %s, on_leave = %s WHERE roll_no = %s",
                    (r["name"].strip(), str(r["room"]).strip(), r["email"].strip() or None,
                     int(r["on_leave"]), r["roll_no"]), fetch=False)
            st.session_state.pop("students_editor", None)
            st.success(f"Saved {len(changed)} student(s).")
        except Exception as e:
            st.error(f"Could not save: {type(e).__name__}.")


PAGES = {"Overview": page_overview, "Live Activity": page_live, "Who's Inside": page_inside,
         "Alerts": page_alerts, "Emergency Roll-call": page_rollcall,
         "Curfew Management": page_curfew, "Attendance History": page_history,
         "Students": page_students}
LIVE_PAGES = {"Overview", "Live Activity", "Alerts", "Emergency Roll-call"}  # auto-refresh these (no typing on them)


# ================================================================ login and shell
def login():
    password = setting("ADMIN_PASSWORD")
    st.write("")
    left, right = st.columns([1.15, 1], gap="large")
    with left:
        html_block('<div class="login-brand"><div class="logo"><div class="logo-mark">P</div>'
                   '<div class="logo-text">Presentify</div></div>'
                   '<h1>Know who is present,<br>at a glance.</h1>'
                   '<p>Face-recognition attendance for the hostel entrance. Built for wardens.</p>'
                   '<ul><li>Live entry and exit log</li><li>Curfew and late-entry alerts</li>'
                   '<li>Emergency roll-call in one click</li></ul></div>')
    with right:
        html_block('<div class="login-form"><h2>Warden sign in</h2>'
                   '<p>Enter the dashboard password to continue.</p></div>')
        with st.form("login"):
            st.selectbox("Hostel", ["Zakariya Hostel", "Razi", "Hajveri", "Fatima 1", "Fatima 2", "Fatima 3",
                                    "Fatima 4", "Fatima 5", "Maryam", "Khadija", "Amna"])  # display only for now
            entered = st.text_input("Password", type="password", placeholder="Dashboard password",
                                    autocomplete="new-password")  # stops browsers offering saved emails
            if st.form_submit_button("Sign in", type="primary", width="stretch"):
                if not password:
                    st.error("ADMIN_PASSWORD is not configured in .streamlit/secrets.toml.")
                elif entered == password:
                    st.session_state.auth = True
                    st.rerun()
                else:
                    st.error("Incorrect password. Please try again.")
        st.caption("Student face data never leaves the recognizer laptop.")


def sidebar(db_ok):
    page = st.session_state.setdefault("page", "Overview")
    with st.sidebar:
        html_block('<div class="logo"><div class="logo-mark">P</div><div class="logo-text">Presentify</div></div>'
                   '<div class="logo-sub">Hostel Attendance Management</div><div class="nav-label">MENU</div>')
        for name in PAGES:
            if st.button(name, key=f"nav_{name}", type="primary" if name == page else "secondary"):
                st.session_state.page = name
                st.rerun()
        dot = "#2dd4bf" if db_ok else "#f87171"
        html_block(f'<div class="side-status"><span class="dot" style="background:{dot}"></span>'
                   f'{"Database connected" if db_ok else "Database unreachable"}<br>'
                   f'<span style="color:#8496b3">{"Supabase (cloud)" if IS_PG else "Local SQLite"}</span><br>'
                   f'<span class="mono" style="color:#8496b3">{datetime.now(TZ):%a %d %b · %H:%M} PKT</span></div>')
        html_block('<div style="height:10px"></div>')
        if st.button("Sign out", key="signout"):
            st.session_state.auth = False
            st.rerun()
    return st.session_state.page


@st.fragment(run_every=5)
def live_fragment(page):
    PAGES[page]()


def main():
    html_block(CSS)
    if not st.session_state.get("auth"):
        login()
        return
    try:
        run("SELECT 1 AS ok")
        db_ok = True
    except Exception:
        db_ok = False
    page = sidebar(db_ok)
    if not db_ok:
        hero("Connection", page, "")
        st.error("Cannot reach the database right now. Check DATABASE_URL in secrets, "
                 "or wait a moment if Supabase is waking up, then press R to retry.")
        return
    try:
        if page in LIVE_PAGES:
            live_fragment(page)
        else:
            PAGES[page]()
    except Exception as e:
        st.error(f"Something went wrong loading this page: {type(e).__name__}. Try refreshing.")


main()
