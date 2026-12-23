# CampusNotes: UI Redesign (v6)

This release is a **front-end redesign** of the existing Flask app. Routes, models, database schema, auth, roles, CSRF, uploads and features are unchanged. The public repository does not include a database or uploaded files; a fresh SQLite database with demo accounts is created on first run.

[![CampusNotes home page](CampusNotes/docs/screenshot.jpg)](https://campusnotes-p0ix.onrender.com)

**▶ Live demo:** [https://campusnotes-p0ix.onrender.com](https://campusnotes-p0ix.onrender.com) *(free tier — the first load may take ~30–60 seconds to wake up)*

## Run it (PyCharm, Windows 11)
1. Unzip the project and open the folder in PyCharm (**File > Open**).
2. **File > Settings > Project > Python Interpreter > Add Interpreter > Add Local Interpreter > Virtualenv** (Python 3.10+).
3. Open the PyCharm Terminal and run:
   ```
   pip install -r requirements.txt
   python app.py
   ```
   (or double-click `setup_and_run.bat` / `run.bat`)
4. Browse to http://127.0.0.1:5000
5. Optional: set `SECRET_KEY` and `GEMINI_API_KEY` as environment variables (Run > Edit Configurations > Environment variables). No keys are stored in the code.

The pages load Bootstrap, Bootstrap Icons, Chart.js and Google Fonts from CDNs, so an internet connection is needed for the full look.

## Database: SQLite primary, Neon backup

CampusNotes always runs on its local **SQLite** database (`instance/campusnotes.db`) — that is the primary database, exactly as before. **Neon Postgres is only a secondary backup**: a snapshot (blob) of the whole SQLite file, with a timestamp and SHA-256 checksum, is stored in a `campusnotes_sqlite_backups` table in Neon (the last 10 snapshots are kept). This matters on hosts with an ephemeral filesystem (e.g. Render's free tier), where the SQLite file is wiped on redeploy/restart.

- **Disabled by default.** With no backup environment variable set, nothing changes: no Neon connection is ever made and the app behaves exactly as before.
- **Enable it (Render):** create a free Neon project, copy its connection string, then in Render open this service → **Environment** → **Add Environment Variable** → key `NEON_DATABASE_URL`, value = the Neon connection string (it looks like `postgresql://user:password@host/dbname?sslmode=require`) → **Save Changes** (Render redeploys). `BACKUP_DATABASE_URL` is accepted as an alias. Never commit the connection string to the repo. Until this variable is set on Render, Neon backup is **not** active.
- **Backup:** after writes, a debounced background snapshot is taken (default 30 s after the last write, `BACKUP_DEBOUNCE_SECONDS`), plus a periodic snapshot (default hourly, `BACKUP_INTERVAL_SECONDS`) and one shortly after boot. Unchanged databases are skipped (checksum match). A backup failure is only logged — it never blocks or fails a request. Manual backup: log in as admin and `POST /admin/backup-now` (status: `GET /admin/backup-status`), or run `python backup.py backup|status|restore`.
- **Restore:** on boot, *before* tables are created and before demo seeding, if the local SQLite file is missing/empty and a Neon snapshot exists, the latest snapshot is restored (checksum- and integrity-checked first). A local database that already has data is never overwritten. Demo seeding (`demo_seed.py`) then only fills in what is missing, so restored real data is preserved and the one-tap demo logins keep working.
- **Limitations:** only the SQLite database **rows** are backed up. **Uploaded files are NOT backed up** (`static/uploads/...` — note/assignment/submission files, timetable PDFs), so after a restore on a fresh host, a restored row may point at a file that no longer exists. Snapshots are whole-file and last-write-wins (no per-row sync or conflict merging), and with multiple server workers each may snapshot — identical snapshots are de-duplicated by checksum. The driver is `psycopg[binary]` (psycopg 3: maintained, ships wheels, no build tools needed on Render).

## Timezone

All times are shown in **Asia/Kolkata** (India) by default, even on hosts that run in UTC such as Render. Audit timestamps (`created_at` etc.) are stored in UTC and converted for display; timetable periods, assignment deadlines and note expiry are local wall times and are compared against India time. Override with the `APP_TIMEZONE` environment variable (see `tzutil.py`).

## PDF downloads (notes, previous papers, assignments)

Downloads are generated on the server as real multi-page PDFs (`pdf_gen.py`, ReportLab) instead of short text files, so no binary PDFs are stored in the repository:

- **Notes** download/view as a **12-page** study PDF: cover, contents/overview, one section per important topic (explanation, key points, worked example, common mistakes, quick check), concept map, important questions with answer outlines, revision plan/checklist, and summary/glossary/self-test.
- **Previous papers** download as a **12-page** practice edition in previous-paper style: cover, instructions and marks distribution, Sections A-D, model-answer outlines, important topics, and a marking scheme/self-assessment page. It is clearly labelled a CampusNotes practice edition, not an official university paper.
- **Assignment briefs** download as a **10-page** PDF: brief, learning outcomes, four task sections, guidance, marking rubric and submission checklist.

Content is built from each item's own summary, topics, questions and extracted text plus original study scaffolding. If PDF generation ever fails, the original uploaded file is served instead.

## What changed
- **Design system** (`static/css/style.css`): dark-first palette (#10131D / #1E2535 / accent #8B7CFF), light theme toggle, Plus Jakarta Sans + Inter, bento dashboards.
- **App shell** (`templates/base.html`): collapsible role-aware sidebar (icon-only mode and mobile drawer), top bar with search, Ctrl+K palette, notification bell, theme toggle, avatar menu and breadcrumbs.
- **Every page restyled**: landing, login, register, three dashboards, notes library, note reader (inline PDF preview), AI Study Studio, exam prep (including a distraction-free mock test), assignments, announcements, timetable, bookmarks, notifications, profile/settings, analytics and all admin pages.
- **New files**: `templates/_macros.html`, `static/js/charts.js`, `REDESIGN_PROGRESS.md`.
- **Additive backend changes in `app.py`** (no schema change): extra context for the dashboards, plus one new route `GET /notes/<id>/view` that shows a note inline with the same permission check as download and without touching the download counter.

Icons are Bootstrap Icons outline variants chosen to look like Lucide; the Lucide library itself is not used.

---

# CampusNotes — Advanced Academic Resource Management Platform

**Mini Project** · St Agnes College (Autonomous) · PG Department of Computer Applications (MCA)

## What's New in v5: Admin control center

The administrator now has a proper control panel (**Admin** menu in the top bar):

| Page | What the admin can do |
|---|---|
| **Overview** | Stats, a *Needs attention* list (subjects nobody teaches, faculty with no subjects, deactivated accounts, expired notes), a branch chart and quick actions. |
| **Faculty** | **Add** a faculty member (name, username, email, branch, subjects). A strong password is generated and shown **once** with a "Copy both" button. Edit, reset password, deactivate/activate, and **remove**. |
| **Students** | Search and filter by branch or semester; reset password, deactivate, remove. |
| **Subjects** | **Add subjects per branch and semester** (or as a *common* subject for all branches), assign the faculty who teach them, edit, and **remove**. Codes are generated automatically (e.g. `MCA3-DBM`). |
| **Branches** | One managed list of branches used by every form (registration, notes, assignments, subjects, timetable). Add a branch, then add its subjects. |

**Removing people is safe.** When a faculty member is removed, everything they *created* for the class (notes, assignments, announcements, question papers, important topics, timetable periods, doubt answers) is **transferred** to another faculty/admin you choose, so nothing is lost. Only their personal data (bookmarks, ratings, notifications) is deleted. You must type the username to confirm. **Removing a subject** lets you move its notes, assignments and papers to another subject, or leave notes/assignments uncategorised.

**Branch-aware forms.** On *Upload note* and *New assignment*, choosing a branch shows only that branch's subjects (plus common ones), the faculty member's own subjects are listed first, and picking a subject fills in its semester.

**Faculty accounts are created by the admin only.** The public sign-up form now creates *students* only (it used to offer a "faculty" role to anyone). Subjects are now managed by the admin; faculty choose from them.

> **Upgrading from v4:** replace the files and start the app. Two small tables are added automatically (`branches`, `faculty_subjects`) and the branch list is filled from your existing data. Nothing is deleted. The zip contains no database file, so it cannot overwrite your data.

---

## What's New in v4

**Timed (disappearing) notes.** When faculty upload a note they *must* choose how long students can see it (1 hour, 3 hours ... 30 days, an exact date and time, or "never expires"). When the time ends the note **disappears from the student section**: the list, search, direct link, download, bookmarks, AI tools, quizzes, flashcards, mock tests and the home page. The file can't be fetched by URL either. Faculty and admins still see expired notes (marked *Expired*) and can bring them back, extend the timer, make a note permanent, or hide it right now from the note's *Visibility timer* panel. Students see a live countdown badge and are notified when a timed note is posted.

**Class timetable with alerts.** *Campus -> Class timetable.* Faculty add periods for a class (branch + semester): day, start/end, subject, Lecture / Lab / Tutorial, room, teacher, and an optional reminder such as *"Keep your observation ready"*. They can also upload a CSV (sample included) and attach the official timetable as a PDF/image. Students see their own class's week, a **Next class** card on the dashboard, and are alerted up to **an hour before each period** ("Next hour: DBMS Lab ... Keep your observation ready") as a pop-up, a bell notification and, if allowed, a desktop notification. Labs with no custom reminder default to "Keep your observation / record book ready." Students are also told whenever the timetable changes.

**Study groups removed** (pages, menus, search, dashboards and assistant answers). Old group data stays untouched inside the database file but is no longer reachable.

> **How the alerts work:** alerts are checked once a minute *while the student has CampusNotes open in a browser tab*. They are in-app (pop-up, bell and optional desktop notification), not SMS or e-mail.
>
> **Times** use the clock of the computer running the site, so "1 hour from now" and class times are in local time.
>
> **Upgrading from v3:** replace the files and start the app. One column (`notes.expires_at`) and three tables are added automatically; existing notes simply have no expiry.

---

## What's New in v3: Exam Preparation

A new **Exam Prep** menu (students) with everything needed to plan and revise:

| Feature | Where | What it does |
|---|---|---|
| **Exam planner + auto timetable** | Exam Prep → Planner | Add exams (date, difficulty, topics) and your daily hours / rest day. A day-by-day timetable is built automatically: harder and closer exams get more time, and the last 1-3 days of each exam are revision + mock test. Warns you if time is too tight and suggests hours/day. |
| **Exam countdown** | Dashboard + Planner | "12 days left" cards that turn amber / red as the date nears. |
| **Syllabus tracker** | Planner → Syllabus | Topic checklist per exam with progress. Import topics from the subject's notes. Ticking topics re-plans the timetable. |
| **Revision reminders** | Exam Prep → Revise | Spaced repetition (Leitner boxes): add a note's flashcards to your schedule, review what's due, rate Again / Hard / Good / Easy. |
| **Focus Areas** | Exam Prep → Focus Areas | Built from your quiz and mock-test answers; links to the note's quiz or AI chat. |
| **Mock tests** | Exam Prep → Mock test | Timed exam from your notes, question palette, flagging, auto-submit, full report. |
| **Previous papers** | Exam Prep → Papers | Faculty upload papers per subject; students download. **Most repeated questions** and frequent topics are detected automatically. |
| **Important topics** | Exam Prep → Important Topics | Faculty post "likely in exam" topics; students tick them as prepared. |
| **Study stats** | Exam Prep → Stats | Weekly chart, streak and 12-week heat-map. Finished focus timers are logged automatically; you can also log time by hand. |
| **Doubt board** | Exam Prep → Doubts, and on every note | Ask, reply, mark resolved, or get an AI-suggested answer from the note. Notifications are sent on new doubts and replies. |
| **Download timetable** | Planner → Full timetable | **Print / Save as PDF** (always prints in light colours) and **.ics calendar export** for Google / Apple / Outlook calendars. |

Everything works offline with no API key. With a Gemini API key added in the admin page, quizzes and answers get smarter.

> **Upgrading from v2:** replace the files and start the app. Twelve new database tables are created automatically on first start. Your existing data is untouched.

---

## What's New in v2

**Redesign:** new home page with custom illustrations (`static/img/`), glass navbar, dark mode (remembers your choice), split-screen login/register with one-click demo accounts, drag-and-drop uploads, fully responsive.

**AI Study Studio** (on every note): Overview + listen-aloud, 4/7/10-mark questions, **flashcards**, **multiple-choice quiz** (earns XP), and **Ask AI** chat grounded in the note. Download a **study kit** (.md) per note.

**More:** floating AI campus assistant (searches your notes + answers "how do I...?"), **AI Tools** page (summarise / topics / questions / flashcards / quiz from any pasted text or note), **Ctrl+K** command palette, Pomodoro focus timer, XP / levels / streaks / leaderboard on the student dashboard, notification badge, related notes, live stats and a try-it-now AI demo on the landing page, DOCX and PPTX text extraction.

### Turning on real AI (optional) - Google Gemini (free)
Everything works out of the box with a built-in offline engine. For much smarter answers, quizzes and summaries, log in as **admin** and open **Admin -> AI Chatbot**:

1. Create a free key at <https://aistudio.google.com/apikey> (no billing needed).
2. Paste it, press **Test connection** (shows whether it works), then **Save settings**.

The default model is `gemini-2.5-flash` (free tier); `gemini-2.5-flash-lite` is used automatically if the first one hits its limit. *Load models* lists every model your key can use. You can also switch Gemini off from the same page. Alternatively set the `GEMINI_API_KEY` (and optional `GEMINI_MODEL`) environment variable; a key saved in the admin page takes priority. You can also save a **backup key** (from a different Google account/project, or set `GEMINI_API_KEY_BACKUP`): if the primary key hits its quota/rate limit or is rejected, the backup key activates automatically for the same request, and the admin Status box shows the last failover time (IST). *Test connection* checks the primary and backup keys separately. If both keys fail or Google is unreachable, the app silently falls back to the offline engine. The public landing-page demo always uses the offline engine.

> After updating, run `pip install -r requirements.txt` again (adds python-docx and python-pptx). A new database table (`quiz_attempts`) is created automatically on first start, and your existing data is untouched.

---

## Quick Start (Fix for common errors)

### 1. Install Python 3.10+
Make sure Python is installed and added to PATH.

### 2. Install Dependencies
Open terminal **inside the CampusNotes folder** and run:

```bash
pip install -r requirements.txt
```

Or on some systems:
```bash
pip3 install -r requirements.txt
```

If you get permission errors on Linux/Mac:
```bash
pip3 install -r requirements.txt --user
```

### 3. Run the Application
```bash
python app.py
```
or
```bash
python3 app.py
```

Then open your browser: **http://127.0.0.1:5000**

### Windows users
Double-click `run.bat`  
Or open Command Prompt in this folder and run the commands above.

### Linux / Mac users
```bash
chmod +x run.sh
./run.sh
```

---

## Demo Login Credentials

| Role    | Username   | Password     |
|---------|------------|--------------|
| Admin   | admin      | admin123     |
| Faculty | faculty1   | faculty123   |
| Student | student1   | student123   |
| Student | student2   | student123   |
| Faculty | sweedle    | faculty123   |
| Faculty | akshatha   | faculty123   |
| Student | sucheth    | student123   |
| Faculty | ananya     | faculty123   |
| Faculty | rohan      | faculty123   |
| Faculty | divya      | faculty123   |
| Faculty | karthik    | faculty123   |
| Faculty | meera      | faculty123   |
| Student | aarav      | student123   |
| Student | isha       | student123   |
| Student | neha       | student123   |
| Student | rahul      | student123   |
| Student | sneha      | student123   |
| Student | vikram     | student123   |
| Student | priya      | student123   |
| Student | arjun      | student123   |
| Student | kavya      | student123   |
| Student | manish     | student123   |
| Student | anjali     | student123   |
| Student | deepak     | student123   |

**Other branches** (seeded by `branch_seed.py`, same demo passwords — faculty
`faculty123`, students `student123`, Semesters 1/3/5):

- **Information Technology** — faculty: `itnikhil`, `itshreya`, `itvarun`, `itnisha`;
  students: `itdev`, `itmaya`, `itkabir`, `itzoya`, `itaditya`, `ittanvi`, `itomkar`, `itsara`, `itnaveen`
- **Electronics** — faculty: `ecpranav`, `ecsowmya`, `ecvinod`, `ecdeepa`;
  students: `ecabhi`, `ecgeeta`, `ecrishi`, `ecpooja`, `ecmanoj`, `ecshruti`, `ecakash`, `ecrekha`, `ecsandeep`
- **Mechanical** — faculty: `mesanjay`, `memadhuri`, `meashok`, `mevidya`;
  students: `mebalaji`, `mekeerthi`, `menitin`, `meshridhar`, `mepallavi`, `megirish`, `meharsha`, `mepoornima`, `mesatish`
- **Civil** — faculty: `ceramesh`, `celatha`, `cemahesh`, `cesunita`;
  students: `ceanil`, `cebhavya`, `cecharan`, `cedhanya`, `ceelias`, `cefarhan`, `cegayathri`, `ceharish`, `ceindu`

On the login page, the Admin / Faculty / Student demo buttons log you in with one tap.
The last three accounts, two extra subjects (Principles of Cybersecurity, Cloud
Computing), two notes, the PCA assignment and the real class timetable were imported
from the original project database via `imported_seed.py` (sanitized: no raw database,
API keys, password hashes or private e-mails are stored in this repository).
Every boot also seeds rich demo content for MCA Semester 3 (idempotently, only what's
missing — see `demo_seed.py`): 10 notes with AI summaries/flashcards/quizzes, 5 assignments,
announcements, the weekly class timetable, previous question papers, Important Topics,
exam-planner/syllabus data, Focus Areas quiz history and doubt-board threads, so no page
of the public demo starts empty. On top of that, `rich_seed.py` fills the campus with
15 students and 8 faculty, notes/assignments/papers/Important Topics for every subject,
submissions with grades and feedback, bookmarks, ratings, comments, notifications,
exam plans, flashcards, quiz history (XP/streaks/leaderboard) and focus-timer history,
spread over the past few weeks relative to the boot date. `branch_seed.py` gives
Information Technology, Electronics, Mechanical and Civil the same treatment: 4 faculty
and 9 students (Semesters 1/3/5) per branch, 5 subjects with 2 notes each, assignments
with graded submissions, announcements, weekly timetables, previous papers, Important
Topics, doubt threads, exam plans and study activity. The Analytics page (admin and
faculty) shows campus KPIs, note views/downloads, assignment submissions, subject-wise
and branch-wise activity, a 14-day activity chart and a recent-activity feed; students
see their own study stats, streaks and leaderboard.

---

## Project Structure (All folders included)

```
CampusNotes/
├── app.py                 # Main Flask application
├── models.py              # Database models
├── ai_module.py           # Text extraction, summary, exam questions
├── ai_engine.py           # AI tutor, flashcards, quiz, assistant (Gemini + offline)
├── admin_panel.py         # Admin control center: faculty, students, subjects, branches
├── catalog.py             # Managed branch list + subject codes
├── access.py              # Who can see which note (timed-note rules)
├── class_schedule.py      # Class timetable + next-hour alerts (blueprint)
├── exam_prep.py           # Exam planner, revision, mock tests, papers, doubts (blueprint)
├── planner.py             # Timetable algorithm + spaced-repetition scheduling
├── config.py              # Configuration
├── requirements.txt       # Python packages
├── run.bat / run.sh       # Easy start scripts
├── README.md
├── sample_python_notes.txt
├── instance/
│   └── campusnotes.db     # SQLite database (pre-initialized)
├── static/
│   ├── css/style.css
│   ├── img/               # hero.svg, auth.svg, favicon.svg
│   ├── js/main.js, ai.js
│   └── uploads/
│       ├── notes/
│       ├── assignments/
│       └── submissions/
└── templates/             # All HTML pages (25 files)
```

---

## Features

- Role-based access (Admin / Faculty / Student)
- Notes upload, search, filter, download, rate, bookmark, comment
- **AI module**: auto summary, important topics, 4/7/10-mark questions
- Assignment creation, deadline enforcement, digital submission, grading
- Class timetable posted by faculty, with "next hour" alerts for students
- Timed notes that disappear from the student section when their timer ends
- Announcements & notifications
- Analytics dashboard (Chart.js)
- Modern responsive Bootstrap 5 UI with dark mode
- AI tutor chat, flashcards, quizzes, XP & streaks (see What's New)

---

## Common Errors & Fixes

| Error | Fix |
|-------|-----|
| `ModuleNotFoundError: No module named 'flask'` | Run `pip install -r requirements.txt` |
| `Address already in use` | Change port in `app.py` last line to `port=5001` |
| Database errors | Delete `instance/campusnotes.db` and run `python app.py` again (it auto-creates) |
| Upload fails | Make sure folders `static/uploads/notes` etc. exist |

---

## Authors
- Rohistan Pinto (2584218)
- Winol Fernandes (2584252)

Date of Submission: 15-09-2026

## Quick start (Windows)
1. Unzip the folder.
2. Double-click `setup_and_run.bat` (creates a fresh .venv, installs packages, starts the app).
3. Open http://localhost:5000
Next time just double-click `run.bat`.

If AI summaries say "Insufficient content", run `python reprocess.py` after installing requirements.
