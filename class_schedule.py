"""
Class timetable
===============
Faculty post the weekly timetable for a class (branch + semester). Students see their own
class's timetable, get a "Next class" card, and are alerted before each period starts,
e.g. "Next hour: DBMS Lab, keep your observation ready".

How the alerts work (no background job needed):
  * While a student has the site open, the browser asks /api/class-alerts once a minute.
  * For any period of their class that starts within the next 60 minutes and that they
    have not been told about today, a notification is created (bell icon) and returned so
    the page can show a pop-up (and a desktop notification if the student allowed it).
  * Each period is announced once per day per student.

Teachers get the same kind of reminder ("Next hour: PCS ... starts at 9:00 AM"). A period is
matched to a teacher by (1) the Teacher name typed on the period, otherwise (2) the subjects the
faculty member is assigned in the admin panel, otherwise (3) whoever posted the period
(switch off with TEACHER_FALLBACK_TO_CREATOR). Each period is announced once per day per teacher.
"""
import csv
import io
import os
import re
from datetime import datetime, date, time, timedelta
from functools import wraps

from flask import (Blueprint, render_template, redirect, url_for, flash, request, jsonify,
                   abort, send_from_directory, Response, current_app, session)
from flask_login import login_required, current_user
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from werkzeug.utils import secure_filename

import catalog
import tzutil
from models import db, User, Notification, TimetableEntry, TimetableFile, TimetableAlert, FacultySubject, Subject

bp = Blueprint('sched', __name__)

DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
KINDS = {'lecture': 'Lecture', 'lab': 'Lab', 'tutorial': 'Tutorial', 'other': 'Other'}
SEMESTERS = list(range(1, 9))
FILE_TYPES = {'pdf', 'png', 'jpg', 'jpeg', 'webp'}
ALERT_WINDOW_MIN = 60
DEFAULT_LAB_REMINDER = 'Keep your observation / record book ready.'
TEACHER_ALERT_WINDOW_MIN = 60            # remind teachers this many minutes before a class starts
TEACHER_FALLBACK_TO_CREATOR = True       # period has no teacher name and no subject match -> tell whoever posted it
TEACHER_LAB_REMINDER = 'Lab session: check the systems and keep the attendance sheet ready.'


# ------------------------------------------------------------------ helpers
def staff_only(f):
    @wraps(f)
    @login_required
    def wrapper(*a, **kw):
        if current_user.role not in ('faculty', 'admin'):
            flash('Only faculty can change the timetable.', 'warning')
            return redirect(url_for('sched.view'))
        return f(*a, **kw)
    return wrapper


def parse_time(text):
    text = (text or '').strip().upper().replace('.', ':')
    for fmt in ('%H:%M', '%I:%M %p', '%I:%M%p', '%H:%M:%S', '%I %p'):
        try:
            return datetime.strptime(text, fmt).time()
        except ValueError:
            continue
    return None


def parse_day(text):
    t = (text or '').strip().lower()
    if t.isdigit() and 0 <= int(t) <= 6:
        return int(t)
    for i, d in enumerate(DAYS):
        if t and (d.lower() == t or d.lower()[:3] == t[:3]):
            return i
    return None


def fmt_time(t):
    return t.strftime('%I:%M %p').lstrip('0')


def reminder_text(entry):
    if entry.reminder:
        return entry.reminder
    return DEFAULT_LAB_REMINDER if entry.kind == 'lab' else ''


def class_of(user):
    return (user.branch or '').strip(), user.semester


def branch_is(column, branch):
    """Branch comparison that ignores capitalisation and stray spaces ('Computer Science ' == 'computer science')."""
    return func.lower(func.trim(column)) == (branch or '').strip().lower()


def _overlap(branch, semester, day, start, end, ignore_id=None):
    q = TimetableEntry.query.filter(branch_is(TimetableEntry.branch, branch), TimetableEntry.semester == semester,
                                    TimetableEntry.day == day)
    for e in q:
        if e.id != ignore_id and start < e.end_time and e.start_time < end:
            return e
    return None


def _can_change(obj):
    return current_user.role == 'admin' or obj.created_by == current_user.id


def notify_class(branch, semester, title, message):
    """Tell every student of the class the timetable changed (at most once per 10 minutes each).
    Returns how many students belong to that class, so faculty can see who was reached."""
    since = tzutil.utc_naive_now() - timedelta(minutes=10)
    students = User.query.filter(User.role == 'student', branch_is(User.branch, branch), User.semester == semester).all()
    for st in students:
        recent = Notification.query.filter(Notification.user_id == st.id, Notification.title == title,
                                           Notification.created_at >= since).first()
        if not recent:
            db.session.add(Notification(user_id=st.id, title=title, message=message,
                                        link=url_for('sched.view')))
    return len(students)


def reach_text(count, branch, semester):
    if count:
        return f' {count} student{"" if count == 1 else "s"} of {branch} Sem {semester} will be alerted.'
    rows = db.session.query(User.branch, User.semester, func.count(User.id)).filter(User.role == 'student') \
        .group_by(User.branch, User.semester).all()
    have = ', '.join(f'{b or "no branch"} Sem {sm or "?"} ({n})' for b, sm, n in rows) or 'none yet'
    return (f' Nobody is registered in {branch} Sem {semester}, so no one was alerted. '
            f'Student classes on the site: {have}.')


def faculty_default_class(user):
    """The class of the first subject a faculty member teaches (used as the default selection)."""
    row = Subject.query.join(FacultySubject, FacultySubject.subject_id == Subject.id) \
        .filter(FacultySubject.user_id == user.id, Subject.semester.isnot(None), Subject.branch.isnot(None)) \
        .order_by(Subject.semester).first()
    return (row.branch, row.semester) if row else (None, None)


def entries_for_class(branch, semester):
    return TimetableEntry.query.filter(branch_is(TimetableEntry.branch, branch), TimetableEntry.semester == semester) \
        .order_by(TimetableEntry.day, TimetableEntry.start_time).all()


def next_period(entries, now):
    """Pure next-period logic. ``now`` is app-local wall time (tzutil), and
    entry start/end times are local wall times, so an evening check in India
    never treats a 1:15 PM period as starting in a few minutes."""
    for offset in range(0, 8):
        day = now.date() + timedelta(days=offset)
        for e in (x for x in entries if x.day == day.weekday()):
            start, end = datetime.combine(day, e.start_time), datetime.combine(day, e.end_time)
            if offset == 0 and start <= now < end:
                return {'entry': e, 'ongoing': True, 'minutes': 0, 'when': 'Now',
                        'reminder': reminder_text(e)}
            if start > now:
                mins = int((start - now).total_seconds() // 60)
                when = 'Today' if offset == 0 else 'Tomorrow' if offset == 1 else DAYS[day.weekday()]
                return {'entry': e, 'ongoing': False, 'minutes': mins, 'when': when,
                        'reminder': reminder_text(e)}
    return None


def next_class_for(user):
    """The period happening now or starting next for a student (looks up to 7 days ahead)."""
    branch, sem = class_of(user)
    if user.role != 'student' or not branch or not sem:
        return None
    entries = entries_for_class(branch, sem)
    if not entries:
        return None
    return next_period(entries, tzutil.local_naive_now())


def human_minutes(m):
    if m < 60:
        return f'{m} min'
    h, mm = divmod(m, 60)
    return f'{h}h {mm}m' if mm else f'{h}h'


# --------------------------------------------------------------- the page
def _resolve_class():
    branch = (request.args.get('branch') or '').strip()
    sem = request.args.get('semester', type=int)
    ub, us = class_of(current_user)
    own_class = False
    if current_user.role == 'faculty' and not branch and not sem:
        fb, fs = faculty_default_class(current_user)
        if fb:
            ub, us = fb, fs
    if not branch:
        branch = ub or ('MCA' if current_user.role != 'student' else '')
        own_class = bool(ub)
    if not sem:
        sem = us
        if not sem and branch:
            # Default to the semester most students of this branch belong to
            # (the demo students are MCA Sem 3), then any posted timetable.
            common = db.session.query(User.semester, func.count(User.id)).filter(
                User.role == 'student', branch_is(User.branch, branch),
                User.semester.isnot(None)).group_by(User.semester) \
                .order_by(func.count(User.id).desc()).first()
            first = TimetableEntry.query.filter_by(branch=branch).order_by(TimetableEntry.semester).first()
            sem = common[0] if common else (first.semester if first else 3)
    if current_user.role == 'student' and ub and us:           # students always see their own class
        branch, sem, own_class = ub, us, True
    return branch, sem, own_class


@bp.route('/class-timetable')
@login_required
def view():
    branch, sem, own_class = _resolve_class()
    entries = entries_for_class(branch, sem) if branch and sem else []
    now = tzutil.local_naive_now()  # timetable times are local wall times
    today = now.weekday()
    by_day = {i: [] for i in range(7)}
    for e in entries:
        start, end = datetime.combine(now.date(), e.start_time), datetime.combine(now.date(), e.end_time)
        e.status = ''
        e.editable = current_user.role == 'admin' or (current_user.role == 'faculty' and e.created_by == current_user.id)
        if e.day == today:
            e.status = 'done' if end <= now else 'now' if start <= now < end else 'later'
        by_day[e.day].append(e)
    days = [(i, DAYS[i], by_day[i]) for i in range(7) if by_day[i] or i < 6]
    student_count = User.query.filter(User.role == 'student', branch_is(User.branch, branch), User.semester == sem).count() \
        if branch and sem and current_user.role != 'student' else None
    tomorrow = (today + 1) % 7
    full_week = request.args.get('week') == '1' or current_user.role != 'student'
    if not full_week:                       # students see today + tomorrow by default
        days = [(i, DAYS[i], by_day[i]) for i in (today, tomorrow)]
    files = TimetableFile.query.filter(branch_is(TimetableFile.branch, branch), TimetableFile.semester == sem).order_by(TimetableFile.created_at.desc()).all() if branch and sem else []
    nxt = next_class_for(current_user) if own_class and current_user.role == 'student' else None
    return render_template('class_timetable.html', branch=branch, semester=sem, days=days, today=today,
                           files=files, next_class=nxt, branches=catalog.branch_names(), semesters=SEMESTERS, kinds=KINDS,
                           fmt_time=fmt_time, reminder_text=reminder_text, human_minutes=human_minutes,
                           total=len(entries), own_class=own_class, tomorrow=tomorrow, full_week=full_week, student_count=student_count,
                           can_edit=current_user.role in ('faculty', 'admin'))


# -------------------------------------------------- faculty: add / edit / delete
def _read_entry_form():
    f = request.form
    branch = (f.get('branch') or '').strip()
    sem = f.get('semester', type=int)
    day = parse_day(f.get('day'))
    start, end = parse_time(f.get('start_time')), parse_time(f.get('end_time'))
    subject = (f.get('subject') or '').strip()[:120]
    kind = f.get('kind') if f.get('kind') in KINDS else 'lecture'
    err = None
    if not branch or not sem or sem not in SEMESTERS:
        err = 'Choose the branch and semester.'
    elif day is None or not start or not end or not subject:
        err = 'Day, start time, end time and subject are required.'
    elif end <= start:
        err = 'The end time must be after the start time.'
    data = dict(branch=branch, semester=sem, day=day, start_time=start, end_time=end, subject=subject, kind=kind,
                room=(f.get('room') or '').strip()[:60] or None, teacher=(f.get('teacher') or '').strip()[:100] or None,
                reminder=(f.get('reminder') or '').strip()[:255] or None)
    return data, err


@bp.route('/class-timetable/entries', methods=['POST'])
@staff_only
def add_entry():
    data, err = _read_entry_form()
    if not err:
        clash = _overlap(data['branch'], data['semester'], data['day'], data['start_time'], data['end_time'])
        if clash:
            err = f'That time overlaps with {clash.subject} ({fmt_time(clash.start_time)}-{fmt_time(clash.end_time)}).'
    if err:
        flash(err, 'danger')
    else:
        db.session.add(TimetableEntry(created_by=current_user.id, **data))
        n = notify_class(data['branch'], data['semester'], 'Class timetable updated',
                         f'Your {data["branch"]} Sem {data["semester"]} timetable was updated. Check your classes.')
        db.session.commit()
        flash(f'Added {data["subject"]} on {DAYS[data["day"]]}.' + reach_text(n, data['branch'], data['semester']),
              'success' if n else 'warning')
    return redirect(url_for('sched.view', branch=request.form.get('branch'), semester=request.form.get('semester')))


@bp.route('/class-timetable/entries/<int:eid>/edit', methods=['POST'])
@staff_only
def edit_entry(eid):
    e = db.session.get(TimetableEntry, eid) or abort(404)
    if not _can_change(e):
        abort(403)
    data, err = _read_entry_form()
    if not err:
        clash = _overlap(data['branch'], data['semester'], data['day'], data['start_time'], data['end_time'], ignore_id=e.id)
        if clash:
            err = f'That time overlaps with {clash.subject} ({fmt_time(clash.start_time)}-{fmt_time(clash.end_time)}).'
    if err:
        flash(err, 'danger')
    else:
        for k, v in data.items():
            setattr(e, k, v)
        notify_class(e.branch, e.semester, 'Class timetable updated',
                     f'Your {e.branch} Sem {e.semester} timetable was updated. Check your classes.')
        db.session.commit()
        flash('Period updated.', 'success')
    return redirect(url_for('sched.view', branch=e.branch, semester=e.semester))


@bp.route('/class-timetable/entries/<int:eid>/delete', methods=['POST'])
@staff_only
def delete_entry(eid):
    e = db.session.get(TimetableEntry, eid) or abort(404)
    if not _can_change(e):
        abort(403)
    branch, sem = e.branch, e.semester
    TimetableAlert.query.filter_by(entry_id=e.id).delete()
    db.session.delete(e)
    notify_class(branch, sem, 'Class timetable updated', f'Your {branch} Sem {sem} timetable was updated. Check your classes.')
    db.session.commit()
    flash('Period removed.', 'info')
    return redirect(url_for('sched.view', branch=branch, semester=sem))


# ------------------------------------------------------------- CSV upload
CSV_SAMPLE = ('day,start,end,subject,type,room,teacher,reminder\n'
              'Monday,09:00,10:00,Python Programming,lecture,Room 101,Dr. Priya Sharma,\n'
              'Monday,10:00,12:00,DBMS Lab,lab,Lab 2,Dr. Priya Sharma,Keep your observation ready\n'
              'Tuesday,09:00,10:00,Web Technologies,lecture,Room 102,,\n'
              'Wednesday,14:00,16:00,Python Lab,lab,Lab 1,,Bring your record book\n')


@bp.route('/class-timetable/template.csv')
@login_required
def csv_template():
    return Response(CSV_SAMPLE, mimetype='text/csv',
                    headers={'Content-Disposition': 'attachment; filename="timetable-template.csv"'})


@bp.route('/class-timetable/import', methods=['POST'])
@staff_only
def import_csv():
    branch = (request.form.get('branch') or '').strip()
    sem = request.form.get('semester', type=int)
    f = request.files.get('file')
    back = redirect(url_for('sched.view', branch=branch, semester=sem))
    if not branch or sem not in SEMESTERS or not f or not f.filename:
        flash('Choose the branch, semester and a CSV file.', 'danger')
        return back
    try:
        text = f.read().decode('utf-8-sig')
    except UnicodeDecodeError:
        flash('Could not read that file. Save it as CSV (UTF-8) and try again.', 'danger')
        return back
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:
        flash('The file has no rows.', 'danger')
        return back
    if request.form.get('replace') == '1' and current_user.role == 'admin':
        old = [e.id for e in TimetableEntry.query.filter_by(branch=branch, semester=sem)]
        if old:
            TimetableAlert.query.filter(TimetableAlert.entry_id.in_(old)).delete(synchronize_session=False)
            TimetableEntry.query.filter(TimetableEntry.id.in_(old)).delete(synchronize_session=False)
    added, problems = 0, []
    for n, row in enumerate(rows, start=2):
        r = {(k or '').strip().lower(): (v or '').strip() for k, v in row.items()}
        day, start, end = parse_day(r.get('day')), parse_time(r.get('start')), parse_time(r.get('end'))
        subject = r.get('subject', '')[:120]
        if day is None or not start or not end or not subject or end <= start:
            problems.append(f'Row {n}: check day, times and subject.')
            continue
        clash = _overlap(branch, sem, day, start, end)
        if clash:
            problems.append(f'Row {n}: overlaps with {clash.subject}.')
            continue
        kind = (r.get('type') or r.get('kind') or 'lecture').lower()
        db.session.add(TimetableEntry(branch=branch, semester=sem, day=day, start_time=start, end_time=end,
                                      subject=subject, kind=kind if kind in KINDS else 'lecture',
                                      room=r.get('room')[:60] or None, teacher=r.get('teacher')[:100] or None,
                                      reminder=r.get('reminder')[:255] or None, created_by=current_user.id))
        db.session.flush()
        added += 1
    if added:
        notify_class(branch, sem, 'Class timetable updated', f'Your {branch} Sem {sem} timetable was updated. Check your classes.')
    db.session.commit()
    flash(f'Imported {added} period{"" if added == 1 else "s"}.' + (f' Skipped {len(problems)}: ' + ' '.join(problems[:4]) if problems else ''),
          'success' if added and not problems else 'warning' if added else 'danger')
    return back


# ------------------------------------------------- optional official document
def _folder():
    path = os.path.join(current_app.config['UPLOAD_FOLDER'], 'timetables')
    os.makedirs(path, exist_ok=True)
    return path


@bp.route('/class-timetable/file', methods=['POST'])
@staff_only
def upload_file():
    branch = (request.form.get('branch') or '').strip()
    sem = request.form.get('semester', type=int)
    f = request.files.get('file')
    ext = f.filename.rsplit('.', 1)[-1].lower() if f and f.filename and '.' in f.filename else ''
    if not branch or sem not in SEMESTERS or ext not in FILE_TYPES:
        flash('Choose the class and a PDF or image file (PDF, PNG, JPG, WEBP).', 'danger')
    else:
        name = f"{tzutil.timestamp_name()}_{secure_filename(f.filename)}"
        f.save(os.path.join(_folder(), name))
        db.session.add(TimetableFile(branch=branch, semester=sem, filename=name, file_type=ext, created_by=current_user.id,
                                     title=(request.form.get('title') or '').strip()[:200] or 'Official timetable'))
        notify_class(branch, sem, 'New timetable document', f'A new timetable file was posted for {branch} Sem {sem}.')
        db.session.commit()
        flash('Timetable file uploaded. Students can open it from their timetable page.', 'success')
    return redirect(url_for('sched.view', branch=branch, semester=sem))


@bp.route('/class-timetable/file/<int:fid>')
@login_required
def open_file(fid):
    tf = db.session.get(TimetableFile, fid) or abort(404)
    if current_user.role == 'student' and (class_of(current_user)[0].lower(), class_of(current_user)[1]) != ((tf.branch or '').strip().lower(), tf.semester):
        abort(404)
    return send_from_directory(_folder(), tf.filename, as_attachment=request.args.get('dl') == '1',
                               download_name=f'{secure_filename(tf.title or "timetable")}.{tf.file_type}')


@bp.route('/class-timetable/file/<int:fid>/delete', methods=['POST'])
@staff_only
def delete_file(fid):
    tf = db.session.get(TimetableFile, fid) or abort(404)
    if not _can_change(tf):
        abort(403)
    branch, sem = tf.branch, tf.semester
    try:
        os.remove(os.path.join(_folder(), tf.filename))
    except OSError:
        pass
    db.session.delete(tf)
    db.session.commit()
    flash('Timetable file removed.', 'info')
    return redirect(url_for('sched.view', branch=branch, semester=sem))


# ------------------------------------------------- teacher: which periods are mine?
_TITLES = {'dr', 'prof', 'professor', 'mr', 'mrs', 'ms', 'miss', 'sir', 'madam', 'er', 'shri', 'smt'}
_STOP = {'of', 'and', 'the', 'to', 'in', 'for', 'a', 'an', 'with'}
_LAB_WORDS = {'lab', 'laboratory', 'practical', 'practicals', 'tutorial'}


def _words(text):
    return re.findall(r'[a-z0-9]+', (text or '').lower())


def teacher_name_matches(entry_teacher, user):
    """'Sweedle' / 'Dr. Priya Sharma' / 'Dr. A / Dr. B' against a faculty account's full name."""
    mine = {w for w in _words(user.full_name) if w not in _TITLES}
    for part in re.split(r'[,/&;]|\band\b', entry_teacher or '', flags=re.I):
        theirs = {w for w in _words(part) if w not in _TITLES}
        if theirs and mine and (theirs <= mine or mine <= theirs):
            return True
    return False


def _acronym(name):
    return ''.join(w[0] for w in _words(name) if w not in _STOP)


def subject_matches(entry_subject, subj):
    """Timetable text ('ML LAB', 'CC', 'DBMS') against an admin-panel subject (name / code / initials)."""
    e = ''.join(w for w in _words(entry_subject) if w not in _LAB_WORDS)
    if not e:
        return False
    name = ''.join(_words(subj.name))
    code = ''.join(_words(subj.code))
    if e in (name, code, _acronym(subj.name)):
        return True
    return len(e) >= 4 and bool(name) and (e in name or name in e)


def _subject_in_class(subj, entry):
    return ((not subj.branch or subj.branch.strip().lower() == (entry.branch or '').strip().lower())
            and (not subj.semester or subj.semester == entry.semester))


def teacher_owns_entry(entry, user, links):
    """True if this faculty member takes the period. `links` = [(faculty_user_id, Subject), ...]."""
    if (entry.teacher or '').strip():                       # a named teacher always wins
        return teacher_name_matches(entry.teacher, user)
    owners = {uid for uid, subj in links if _subject_in_class(subj, entry) and subject_matches(entry.subject, subj)}
    if owners:                                              # the subject is assigned to someone in the admin panel
        return user.id in owners
    return TEACHER_FALLBACK_TO_CREATOR and entry.created_by == user.id


def teacher_alerts_for(user):
    """Create (once per period per day) and return 'next hour' reminders for a faculty member."""
    now = tzutil.local_naive_now()  # timetable times are local wall times
    entries = TimetableEntry.query.filter(TimetableEntry.day == now.weekday()) \
        .order_by(TimetableEntry.start_time).all()
    links = db.session.query(FacultySubject.user_id, Subject) \
        .join(Subject, Subject.id == FacultySubject.subject_id).all()
    groups = {}
    for e in entries:
        mins = (datetime.combine(now.date(), e.start_time) - now).total_seconds() / 60
        running = mins <= 0 and now < datetime.combine(now.date(), e.end_time)
        if not (0 < mins <= TEACHER_ALERT_WINDOW_MIN or running):
            continue
        if not teacher_owns_entry(e, user, links):
            continue
        if TimetableAlert.query.filter_by(user_id=user.id, entry_id=e.id, day=now.date()).first():
            continue
        # the same period posted for several classes (e.g. MCA + Computer Science) becomes one reminder
        key = (e.start_time, e.end_time, (e.subject or '').strip().lower(), e.kind, (e.room or '').strip().lower())
        groups.setdefault(key, []).append((e, mins, running))

    out = []
    for items in groups.values():
        first, mins, running = items[0]
        try:
            for e, _, _ in items:
                db.session.add(TimetableAlert(user_id=user.id, entry_id=e.id, day=now.date()))
            db.session.flush()
        except IntegrityError:
            db.session.rollback()
            continue
        classes = ' & '.join(dict.fromkeys(f'{e.branch} Sem {e.semester}' for e, _, _ in items))
        kind_word = KINDS.get(first.kind, '')
        suffix = '' if first.kind == 'other' or kind_word.lower() in first.subject.lower() else f' {kind_word.lower()}'
        title = f'{"Class now" if running else "Next hour"}: {first.subject}{suffix}'
        left = max(1, int(round(mins)))
        when = (f'Started at {fmt_time(first.start_time)}, in progress now' if running
                else f'Starts at {fmt_time(first.start_time)} (in {human_minutes(left)})')
        msg = f'{classes}. {when}' + (f' in {first.room}.' if first.room else '.')
        if first.kind == 'lab':
            msg += f' {TEACHER_LAB_REMINDER}'
        link = url_for('sched.view', branch=first.branch, semester=first.semester)
        db.session.add(Notification(user_id=user.id, title=title, message=msg, link=link))
        out.append({'title': title, 'message': msg, 'link': link, 'kind': first.kind})
    db.session.commit()
    return out


# ------------------------------------------------------------- the alerts
@bp.route('/api/class-alerts')
@login_required
def api_alerts():
    """Called by the browser every minute. Creates (once) and returns 'next hour' alerts (students and teachers)."""
    if current_user.role == 'faculty':
        return jsonify({'alerts': teacher_alerts_for(current_user)})
    if current_user.role != 'student':
        return jsonify({'alerts': []})
    branch, sem = class_of(current_user)
    if not branch or not sem:
        return jsonify({'alerts': []})
    now = tzutil.local_naive_now()  # timetable times are local wall times
    out = []
    for e in TimetableEntry.query.filter(branch_is(TimetableEntry.branch, branch), TimetableEntry.semester == sem,
                                         TimetableEntry.day == now.weekday()):
        mins = (datetime.combine(now.date(), e.start_time) - now).total_seconds() / 60
        running = mins <= 0 and now < datetime.combine(now.date(), e.end_time)
        if not (0 < mins <= ALERT_WINDOW_MIN or running):       # starts within the hour, or is on right now
            continue
        if TimetableAlert.query.filter_by(user_id=current_user.id, entry_id=e.id, day=now.date()).first():
            continue
        try:
            db.session.add(TimetableAlert(user_id=current_user.id, entry_id=e.id, day=now.date()))
            db.session.flush()
        except IntegrityError:
            db.session.rollback()
            continue
        left = max(1, int(round(mins)))
        kind_word = KINDS.get(e.kind, '')
        suffix = '' if e.kind == 'other' or kind_word.lower() in e.subject.lower() else f' {kind_word.lower()}'
        title = f'{"Class now" if running else "Next hour"}: {e.subject}{suffix}'
        parts = [f'Started at {fmt_time(e.start_time)}, in progress now' if running
                 else f'Starts at {fmt_time(e.start_time)} (in {human_minutes(left)})']
        if e.room:
            parts.append(f'in {e.room}')
        msg = ' '.join(parts) + '.'
        rem = reminder_text(e)
        if rem:
            msg += f' {rem}'
        db.session.add(Notification(user_id=current_user.id, title=title, message=msg, link=url_for('sched.view')))
        out.append({'title': title, 'message': msg, 'link': url_for('sched.view'), 'kind': e.kind})
    # pop up "timetable updated" notices once each, so students notice changes without opening the bell
    seen = set(session.get('toasted', []))
    since = tzutil.utc_naive_now() - timedelta(hours=24)
    for n in Notification.query.filter(Notification.user_id == current_user.id, Notification.is_read == False,
                                       Notification.title.in_(('Class timetable updated', 'New timetable document')),
                                       Notification.created_at >= since):
        if n.id not in seen:
            seen.add(n.id)
            out.append({'title': n.title, 'message': n.message, 'link': url_for('sched.view'), 'kind': 'other', 'in_bell': True})
    session['toasted'] = sorted(seen)[-200:]
    db.session.commit()
    return jsonify({'alerts': out})
