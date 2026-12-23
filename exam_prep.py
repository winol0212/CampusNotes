"""
Exam-preparation features (blueprint)
=====================================
Planner + timetable, syllabus tracker, spaced-repetition revision, mock tests,
focus areas, previous papers, important topics, study stats, doubt board.
"""
import os
import re
import random
from collections import defaultdict
from datetime import date, datetime, timedelta
from functools import wraps

from flask import (Blueprint, render_template, redirect, url_for, flash, request, jsonify,
                   abort, send_from_directory, Response, current_app)
from flask_login import login_required, current_user
from sqlalchemy import or_
from werkzeug.utils import secure_filename

import access
import ai_engine
import catalog
import pdf_gen
import planner
import tzutil
from models import (db, User, Subject, Note, Notification, ExamSubject, SyllabusItem, PlanSettings,
                    StudySession, FlashcardReview, QuizAttempt, QuizAnswer, PreviousPaper,
                    ImportantQuestion, QuestionPrep, FocusSession, Doubt, DoubtReply)

bp = Blueprint('prep', __name__)


# ------------------------------------------------------------------ helpers
def roles(*allowed):
    def deco(f):
        @wraps(f)
        @login_required
        def wrapper(*a, **kw):
            if current_user.role not in allowed:
                flash('That page is for a different role.', 'warning')
                return redirect(url_for('dashboard'))
            return f(*a, **kw)
        return wrapper
    return deco


def admin_excluded(f):
    """Previous Papers / Important Topics / Doubt Board are student/faculty
    study features; admin manages people, subjects, branches, AI settings."""
    @wraps(f)
    @login_required
    def wrapper(*a, **kw):
        if current_user.role == 'admin':
            flash('That study feature is for students and faculty. '
                  'Use the Admin Control Centre for people, subjects and branches.', 'info')
            return redirect(url_for('dashboard'))
        return f(*a, **kw)
    return wrapper


def _parse_date(s):
    try:
        return datetime.strptime(s, '%Y-%m-%d').date()
    except (TypeError, ValueError):
        return None


def _settings(user):
    s = PlanSettings.query.filter_by(user_id=user.id).first()
    if not s:
        s = PlanSettings(user_id=user.id, daily_hours=3.0, rest_weekday=None)
        db.session.add(s)
        db.session.commit()
    return s


def _own_exam(exam_id):
    e = db.session.get(ExamSubject, exam_id) or abort(404)
    if e.user_id != current_user.id:
        abort(403)
    return e


def _group_by_date(sessions):
    out = defaultdict(list)
    for s in sessions:
        out[s.date].append(s)
    return sorted(out.items())


def _notify(user_id, title, message, link):
    if user_id:
        db.session.add(Notification(user_id=user_id, title=title, message=message, link=link))


# ------------------------------------------------------------- plan engine
def _plan_payload(user):
    today = tzutil.local_today()
    exams = ExamSubject.query.filter(ExamSubject.user_id == user.id, ExamSubject.exam_date > today) \
        .order_by(ExamSubject.exam_date).all()
    payload = []
    for e in exams:
        base = planner.BLOCKS_BY_DIFFICULTY.get(e.difficulty, 3)
        items = []
        for it in e.items:
            if it.done:
                continue
            done_min = db.session.query(db.func.coalesce(db.func.sum(StudySession.minutes), 0)).filter(
                StudySession.item_id == it.id, StudySession.done == True).scalar()
            items.append({'id': it.id, 'title': it.title,
                          'blocks': max(1, base - int(done_min) // planner.BLOCK)})
        payload.append({'id': e.id, 'name': e.name, 'exam_date': e.exam_date,
                        'difficulty': e.difficulty, 'items': items, 'use_generic': not e.items})
    return payload


def compute_plan(user):
    s = _settings(user)
    return planner.build_plan(_plan_payload(user), s.daily_hours, s.rest_weekday, tzutil.local_today())


def regenerate(user):
    """Rebuild every not-yet-done session. Done sessions are kept as history."""
    plan = compute_plan(user)
    StudySession.query.filter_by(user_id=user.id, done=False).delete()
    for s in plan['sessions']:
        db.session.add(StudySession(user_id=user.id, exam_id=s['exam_id'], item_id=s['item_id'],
                                    date=s['date'], minutes=s['minutes'], topic=s['topic'], kind=s['kind']))
    db.session.commit()
    return plan['summary']


# ------------------------------------------------------- focus areas / stats
def weak_topics(user, limit=None):
    rows = QuizAnswer.query.filter_by(user_id=user.id).order_by(QuizAnswer.created_at.desc()).limit(3000).all()
    agg = {}
    for r in rows:
        key = r.topic.strip().lower()
        a = agg.setdefault(key, {'topic': r.topic.strip(), 'attempts': 0, 'wrong': 0,
                                 'note_id': r.note_id, 'last': r.created_at})
        a['attempts'] += 1
        a['wrong'] += 0 if r.correct else 1
    out = []
    for a in agg.values():
        a['accuracy'] = round(100 * (a['attempts'] - a['wrong']) / a['attempts'])
        out.append(a)
    weak = sorted([a for a in out if a['wrong'] and a['accuracy'] < 70],
                  key=lambda a: (a['accuracy'], -a['wrong']))
    strong = sorted([a for a in out if a['accuracy'] >= 80 and a['attempts'] >= 2],
                    key=lambda a: -a['attempts'])
    note_ids = {a['note_id'] for a in weak + strong if a['note_id']}
    titles = {n.id: n.title for n in Note.query.filter(Note.id.in_(note_ids)).all()} if note_ids else {}
    for a in weak + strong:
        a['note_title'] = titles.get(a['note_id'])
    return (weak[:limit] if limit else weak), strong[:6]


def focus_minutes_by_day(user, days=84):
    since = tzutil.utc_naive_now() - timedelta(days=days + 1)
    rows = FocusSession.query.filter(FocusSession.user_id == user.id, FocusSession.created_at >= since).all()
    by_day = defaultdict(int)
    for r in rows:
        by_day[tzutil.local_date_of(r.created_at)] += r.minutes  # created_at is UTC
    return by_day


def study_streak(by_day):
    streak, day = 0, tzutil.local_today()
    if by_day.get(day, 0) == 0:
        day -= timedelta(days=1)
    while by_day.get(day, 0) > 0:
        streak += 1
        day -= timedelta(days=1)
    return streak


def live_cards(user):
    """The student's revision cards, minus cards from notes that have expired."""
    return FlashcardReview.query.join(Note, FlashcardReview.note_id == Note.id) \
        .filter(FlashcardReview.user_id == user.id, access.live_clause())


def due_card_count(user):
    return live_cards(user).filter(FlashcardReview.due_date <= tzutil.local_today()).count()


def prep_snapshot(user):
    """Small summary for the student dashboard."""
    if user.role != 'student':
        return None
    today = tzutil.local_today()
    exams = ExamSubject.query.filter(ExamSubject.user_id == user.id, ExamSubject.exam_date >= today) \
        .order_by(ExamSubject.exam_date).limit(3).all()
    for e in exams:
        e.days_left = (e.exam_date - today).days
    todays = StudySession.query.filter_by(user_id=user.id, date=today).order_by(StudySession.id).all()
    return {'exams': exams, 'today': todays, 'today_done': sum(1 for s in todays if s.done),
            'due_cards': due_card_count(user), 'weak': weak_topics(user, 3)[0]}


# ==========================================================================
# 1-3. PLANNER, COUNTDOWN, SYLLABUS TRACKER
# ==========================================================================
@bp.route('/exam-prep')
@roles('student')
def planner_home():
    today = tzutil.local_today()
    exams = ExamSubject.query.filter_by(user_id=current_user.id).order_by(ExamSubject.exam_date).all()
    upcoming = [e for e in exams if e.exam_date >= today]
    past = [e for e in exams if e.exam_date < today]
    for e in exams:
        e.days_left = (e.exam_date - today).days
    sessions = StudySession.query.filter(StudySession.user_id == current_user.id,
                                         StudySession.date >= today,
                                         StudySession.date < today + timedelta(days=7)) \
        .order_by(StudySession.date, StudySession.id).all()
    todays = [s for s in sessions if s.date == today]
    summary = compute_plan(current_user)['summary']
    subjects = catalog.subjects_for_branch(current_user.branch)
    return render_template('exam_prep.html', upcoming=upcoming, past=past, today=today,
                           week=_group_by_date(sessions), todays=todays, settings=_settings(current_user),
                           summary=summary, subjects=subjects, due_cards=due_card_count(current_user),
                           tomorrow=(today + timedelta(days=1)).isoformat(),
                           weak=weak_topics(current_user, 3)[0])


@bp.route('/exam-prep/exams', methods=['POST'])
@roles('student')
def add_exam():
    name = (request.form.get('name') or '').strip()[:120]
    exam_date = _parse_date(request.form.get('exam_date'))
    subject_id = request.form.get('subject_id', type=int)
    if subject_id and not name:
        sub = db.session.get(Subject, subject_id)
        name = sub.name if sub else ''
    if not name or not exam_date:
        flash('Please enter a subject name and an exam date.', 'danger')
        return redirect(url_for('prep.planner_home'))
    if exam_date <= tzutil.local_today():
        flash('The exam date must be in the future.', 'danger')
        return redirect(url_for('prep.planner_home'))
    diff = min(3, max(1, request.form.get('difficulty', 2, type=int)))
    exam = ExamSubject(user_id=current_user.id, name=name, exam_date=exam_date, difficulty=diff,
                       subject_id=subject_id or None)
    db.session.add(exam)
    db.session.flush()
    for pos, line in enumerate(_lines(request.form.get('syllabus'))):
        db.session.add(SyllabusItem(exam_id=exam.id, title=line, position=pos))
    db.session.commit()
    summary = regenerate(current_user)
    flash(f'Added {name}. Timetable updated: {summary["sessions"]} sessions, {summary["hours"]} study hours.', 'success')
    return redirect(url_for('prep.planner_home'))


def _lines(text):
    out = []
    for ln in (text or '').splitlines():
        ln = re.sub(r'^\s*(?:[-*\u2022]|\d+[\).:])\s*', '', ln).strip()[:200]
        if ln:
            out.append(ln)
    return out[:60]


@bp.route('/exam-prep/exams/<int:exam_id>/delete', methods=['POST'])
@roles('student')
def delete_exam(exam_id):
    e = _own_exam(exam_id)
    db.session.delete(e)
    db.session.commit()
    regenerate(current_user)
    flash('Exam removed and timetable updated.', 'info')
    return redirect(url_for('prep.planner_home'))


@bp.route('/exam-prep/settings', methods=['POST'])
@roles('student')
def save_settings():
    s = _settings(current_user)
    s.daily_hours = min(12.0, max(0.5, request.form.get('daily_hours', 3, type=float)))
    rest = request.form.get('rest_weekday', '')
    s.rest_weekday = int(rest) if rest.isdigit() and 0 <= int(rest) <= 6 else None
    db.session.commit()
    summary = regenerate(current_user)
    flash(f'Saved. {summary["hours"]} study hours planned across {summary["sessions"]} sessions.', 'success')
    return redirect(url_for('prep.planner_home'))


@bp.route('/exam-prep/generate', methods=['POST'])
@roles('student')
def generate():
    summary = regenerate(current_user)
    if summary['exams'] == 0:
        flash('Add an upcoming exam first, then generate your timetable.', 'warning')
    elif summary['feasible']:
        flash(f'Timetable rebuilt: {summary["sessions"]} sessions, {summary["hours"]} study hours.', 'success')
    else:
        flash('Timetable rebuilt, but time is tight. See the warning on the planner.', 'warning')
    return redirect(request.referrer or url_for('prep.planner_home'))


@bp.route('/exam-prep/exams/<int:exam_id>')
@roles('student')
def syllabus(exam_id):
    e = _own_exam(exam_id)
    e.days_left = (e.exam_date - tzutil.local_today()).days
    notes = Note.query.filter(Note.subject_id == e.subject_id, Note.is_approved == True, access.live_clause()).order_by(Note.title).all() if e.subject_id else []
    weak = [w for w in weak_topics(current_user)[0] if w['note_id'] in {n.id for n in notes}]
    return render_template('exam_syllabus.html', exam=e, notes=notes, weak=weak)


@bp.route('/exam-prep/exams/<int:exam_id>/items', methods=['POST'])
@roles('student')
def add_items(exam_id):
    e = _own_exam(exam_id)
    start = len(e.items)
    new = _lines(request.form.get('items'))
    for i, line in enumerate(new):
        db.session.add(SyllabusItem(exam_id=e.id, title=line, position=start + i))
    db.session.commit()
    regenerate(current_user)
    flash(f'Added {len(new)} topic(s). Timetable updated.' if new else 'Nothing to add.', 'success' if new else 'warning')
    return redirect(url_for('prep.syllabus', exam_id=e.id))


@bp.route('/exam-prep/exams/<int:exam_id>/suggest', methods=['POST'])
@roles('student')
def suggest_items(exam_id):
    """Fill the syllabus from the AI-detected important topics of the linked subject's notes."""
    e = _own_exam(exam_id)
    if not e.subject_id:
        flash('Link this exam to a subject to import topics from its notes.', 'warning')
        return redirect(url_for('prep.syllabus', exam_id=e.id))
    import json
    have = {i.title.lower() for i in e.items}
    added = 0
    for n in Note.query.filter(Note.subject_id == e.subject_id, Note.is_approved == True, access.live_clause()).order_by(Note.unit, Note.id):
        try:
            topics = json.loads(n.important_topics) if n.important_topics else []
        except ValueError:
            topics = []
        label = n.unit or n.title
        for t in topics[:4]:
            if t.lower() == 'content analysis pending':
                continue
            title = f'{label}: {t}'[:200]
            if title.lower() not in have:
                db.session.add(SyllabusItem(exam_id=e.id, title=title, position=len(e.items) + added))
                have.add(title.lower())
                added += 1
    db.session.commit()
    if added:
        regenerate(current_user)
    flash(f'Imported {added} topics from your notes.' if added else 'No new topics found in the notes.',
          'success' if added else 'info')
    return redirect(url_for('prep.syllabus', exam_id=e.id))


def _own_item(item_id):
    it = db.session.get(SyllabusItem, item_id) or abort(404)
    if it.exam.user_id != current_user.id:
        abort(403)
    return it


@bp.route('/exam-prep/items/<int:item_id>/toggle', methods=['POST'])
@roles('student')
def toggle_item(item_id):
    it = _own_item(item_id)
    it.done = not it.done
    db.session.commit()
    regenerate(current_user)
    return jsonify({'done': it.done, 'progress': it.exam.progress})


@bp.route('/exam-prep/items/<int:item_id>/delete', methods=['POST'])
@roles('student')
def delete_item(item_id):
    it = _own_item(item_id)
    eid = it.exam_id
    db.session.delete(it)
    db.session.commit()
    regenerate(current_user)
    return redirect(url_for('prep.syllabus', exam_id=eid))


@bp.route('/exam-prep/sessions/<int:sid>/toggle', methods=['POST'])
@roles('student')
def toggle_session(sid):
    s = db.session.get(StudySession, sid) or abort(404)
    if s.user_id != current_user.id:
        abort(403)
    s.done = not s.done
    item_done = None
    if s.item_id:
        it = db.session.get(SyllabusItem, s.item_id)
        if it:
            sess = StudySession.query.filter_by(item_id=it.id).all()
            base_min = planner.BLOCKS_BY_DIFFICULTY.get(it.exam.difficulty, 3) * planner.BLOCK
            all_done = all(x.done for x in sess) and sum(x.minutes for x in sess if x.done) >= base_min
            it.done = all_done if s.done else False
            item_done = it.done
    db.session.commit()
    exam = db.session.get(ExamSubject, s.exam_id)
    return jsonify({'done': s.done, 'item_done': item_done, 'progress': exam.progress if exam else 0})


@bp.route('/exam-prep/timetable')
@roles('student')
def timetable():
    sessions = StudySession.query.filter_by(user_id=current_user.id).order_by(StudySession.date, StudySession.id).all()
    exams = {e.id: e for e in ExamSubject.query.filter_by(user_id=current_user.id).all()}
    total = sum(s.minutes for s in sessions)
    done = sum(s.minutes for s in sessions if s.done)
    return render_template('timetable.html', days=_group_by_date(sessions), exams=exams, today=tzutil.local_today(),
                           total_hours=round(total / 60, 1), done_hours=round(done / 60, 1),
                           upcoming_exams=sorted([e for e in exams.values() if e.exam_date >= tzutil.local_today()],
                                                 key=lambda e: e.exam_date))


def _ics_escape(t):
    return str(t).replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\n', '\\n')


@bp.route('/exam-prep/timetable.ics')
@roles('student')
def timetable_ics():
    now = tzutil.utc_now().strftime('%Y%m%dT%H%M%SZ')
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//CampusNotes//Exam Planner//EN', 'CALSCALE:GREGORIAN']

    def event(uid, d, summary, desc=''):
        lines.extend(['BEGIN:VEVENT', f'UID:{uid}@campusnotes', f'DTSTAMP:{now}',
                      f'DTSTART;VALUE=DATE:{d:%Y%m%d}', f'DTEND;VALUE=DATE:{d + timedelta(days=1):%Y%m%d}',
                      f'SUMMARY:{_ics_escape(summary)}'] + ([f'DESCRIPTION:{_ics_escape(desc)}'] if desc else []) + ['END:VEVENT'])

    exams = {e.id: e for e in ExamSubject.query.filter_by(user_id=current_user.id).all()}
    for e in exams.values():
        event(f'exam-{e.id}', e.exam_date, f'EXAM: {e.name}', 'Good luck!')
    for s in StudySession.query.filter_by(user_id=current_user.id).order_by(StudySession.date):
        ex = exams.get(s.exam_id)
        event(f'session-{s.id}', s.date, f'Study {ex.name if ex else ""}: {s.topic} ({s.minutes} min)',
              f'{s.minutes} minutes. {"Revision" if s.kind == "revision" else "New topic"}.')
    lines.append('END:VCALENDAR')
    return Response('\r\n'.join(lines) + '\r\n', mimetype='text/calendar',
                    headers={'Content-Disposition': 'attachment; filename="exam-timetable.ics"'})


# ==========================================================================
# 4. REVISION REMINDERS (spaced repetition)
# ==========================================================================
@bp.route('/revise')
@roles('student')
def revise():
    today = tzutil.local_today()
    q = live_cards(current_user)
    total = q.count()
    due = q.filter(FlashcardReview.due_date <= today).count()
    upcoming = db.session.query(FlashcardReview.due_date, db.func.count(FlashcardReview.id)) \
        .join(Note, FlashcardReview.note_id == Note.id) \
        .filter(FlashcardReview.user_id == current_user.id, FlashcardReview.due_date > today, access.live_clause()) \
        .group_by(FlashcardReview.due_date).order_by(FlashcardReview.due_date).limit(7).all()
    mastered = q.filter(FlashcardReview.box >= 4).count()
    return render_template('revise.html', total=total, due=due, upcoming=upcoming, mastered=mastered, today=today)


@bp.route('/api/revise/due')
@roles('student')
def api_due():
    cards = live_cards(current_user).filter(FlashcardReview.due_date <= tzutil.local_today()) \
        .order_by(FlashcardReview.due_date, FlashcardReview.id).limit(40).all()
    return jsonify({'cards': [{'id': c.id, 'q': c.question, 'a': c.answer, 'note_id': c.note_id,
                               'note': c.note.title if c.note else '', 'box': c.box} for c in cards]})


@bp.route('/api/revise/answer', methods=['POST'])
@roles('student')
def api_answer():
    data = request.get_json(silent=True) or {}
    card = db.session.get(FlashcardReview, data.get('id') or 0)
    if not card or card.user_id != current_user.id or data.get('rating') not in ('again', 'hard', 'good', 'easy'):
        return jsonify({'error': 'bad request'}), 400
    card.box, card.due_date = planner.next_review(card.box, data['rating'], tzutil.local_today())
    card.reps += 1
    db.session.commit()
    return jsonify({'box': card.box, 'due': card.due_date.isoformat()})


@bp.route('/api/notes/<int:note_id>/revise/enroll', methods=['POST'])
@login_required
def api_enroll(note_id):
    if current_user.role != 'student':
        return jsonify({'error': 'Students only'}), 403
    note = db.session.get(Note, note_id) or abort(404)
    if not access.can_view(note, current_user):
        abort(404)
    key = (note.id, 'cards', str(note.updated_at), ai_engine.llm_available())
    cards = ai_engine.cached(key, lambda: ai_engine.generate_flashcards(note.extracted_text))['cards']
    import hashlib
    added = 0
    for c in cards:
        ck = hashlib.sha1((c['q'] + c['a']).encode('utf-8')).hexdigest()[:20]
        if not FlashcardReview.query.filter_by(user_id=current_user.id, note_id=note.id, card_key=ck).first():
            db.session.add(FlashcardReview(user_id=current_user.id, note_id=note.id, card_key=ck,
                                           question=c['q'], answer=c['a'], box=0, due_date=tzutil.local_today()))
            added += 1
    db.session.commit()
    return jsonify({'added': added, 'total': len(cards)})


# ==========================================================================
# 5. FOCUS AREAS
# ==========================================================================
@bp.route('/weak-topics')
@roles('student')
def weak_topics_page():
    weak, strong = weak_topics(current_user)
    quizzes = QuizAttempt.query.filter_by(user_id=current_user.id).count()
    return render_template('weak_topics.html', weak=weak, strong=strong, quizzes=quizzes)


# ==========================================================================
# 6. MOCK TESTS
# ==========================================================================
def _visible_notes():
    q = access.visible(Note.query.filter_by(is_approved=True), current_user)
    if current_user.role == 'student' and current_user.branch:
        q = q.filter(or_(Note.branch == current_user.branch, Note.branch == None, Note.branch == ''))
    return q


@bp.route('/mock-test')
@roles('student')
def mock_test():
    notes = [n for n in _visible_notes().order_by(Note.title).all() if len(n.extracted_text or '') >= 150]
    subject_ids = {n.subject_id for n in notes if n.subject_id}
    subjects = Subject.query.filter(Subject.id.in_(subject_ids)).order_by(Subject.name).all() if subject_ids else []
    return render_template('mock_test.html', notes=notes, subjects=subjects)


@bp.route('/api/mock-test/build')
@roles('student')
def api_mock_build():
    n = min(30, max(3, request.args.get('n', 10, type=int)))
    note_id, subject_id = request.args.get('note_id', type=int), request.args.get('subject_id', type=int)
    q = _visible_notes()
    if note_id:
        q = q.filter(Note.id == note_id)
    elif subject_id:
        q = q.filter(Note.subject_id == subject_id)
    notes = [x for x in q.all() if len(x.extracted_text or '') >= 150][:12]
    pool = []
    for note in notes:
        key = (note.id, 'quiz12', str(note.updated_at), ai_engine.llm_available())
        qs = ai_engine.cached(key, lambda note=note: ai_engine.generate_quiz(note.extracted_text, 12))['questions']
        for item in qs:
            pool.append(dict(item, note_id=note.id, note_title=note.title))
    random.shuffle(pool)
    return jsonify({'questions': pool[:n], 'available': len(pool)})


@bp.route('/api/mock-test/submit', methods=['POST'])
@roles('student')
def api_mock_submit():
    data = request.get_json(silent=True) or {}
    results = (data.get('results') or [])[:30]
    if not results:
        return jsonify({'error': 'No results'}), 400
    score = sum(1 for r in results if r.get('correct'))
    db.session.add(QuizAttempt(user_id=current_user.id, note_id=None, score=score, total=len(results)))
    for r in results:
        topic = str(r.get('topic') or '').strip()[:120]
        if topic:
            nid = r.get('note_id')
            db.session.add(QuizAnswer(user_id=current_user.id, note_id=nid if isinstance(nid, int) else None,
                                      topic=topic, correct=bool(r.get('correct'))))
    db.session.commit()
    return jsonify({'xp': score * 10})


# ==========================================================================
# 7. PREVIOUS-YEAR PAPERS (+ most repeated questions)
# ==========================================================================
_Q_START = re.compile(r'^(explain|define|discuss|describe|write|what|how|why|differentiate|compare|list|state|'
                      r'derive|illustrate|distinguish|elaborate|give|explain|briefly|with|draw|prove)\b', re.I)


def extract_questions(text):
    out = []
    for ln in re.split(r'\n+', text or ''):
        ln = re.sub(r'^\s*(?:Q\.?\s*)?\(?\d+[\).:\-]?\s*|^\s*\(?[a-z][\).]\s+', '', ln.strip(), flags=re.I).strip()
        if 20 <= len(ln) <= 300 and (ln.endswith('?') or _Q_START.match(ln)):
            out.append(ln)
    return out


def repeated_questions(papers):
    """Group near-identical questions that appear in different papers."""
    clusters = []
    for p in papers:
        for q in extract_questions(p.extracted_text):
            toks = set(ai_engine.tokens(q))
            if len(toks) < 3:
                continue
            for c in clusters:
                inter = len(toks & c['tokens'])
                if inter / max(1, len(toks | c['tokens'])) >= 0.6:
                    c['papers'].add(p.id)
                    c['years'].add(p.year)
                    break
            else:
                clusters.append({'text': q, 'tokens': toks, 'papers': {p.id}, 'years': {p.year}})
    hits = [c for c in clusters if len(c['papers']) >= 2]
    hits.sort(key=lambda c: -len(c['papers']))
    return [{'text': c['text'], 'count': len(c['papers']),
             'years': sorted(y for y in c['years'] if y)} for c in hits[:15]]


EXAM_WORDS = set("""paper papers previous question questions explain define discuss describe write example examples
briefly following marks mark answer answers state give list differentiate compare concept concepts suitable
between year term model end mid semester exam examination section part attempt each carry total time
hours maximum minimum using used with without their there which about under also any all not are the and for""".split())


def frequent_topics(papers):
    """Words (real forms, not stems) that show up in several papers, ignoring exam boilerplate."""
    if len(papers) < 2:
        return []
    from collections import Counter
    df, surface = Counter(), {}
    for p in papers:
        seen = set()
        for w in re.findall(r'[a-zA-Z]{5,}', (p.extracted_text or '').lower()):
            if w in EXAM_WORDS or w in ai_engine.STOPWORDS:
                continue
            st = ai_engine.stem(w)
            seen.add(st)
            surface.setdefault(st, Counter())[w] += 1
        df.update(seen)
    out = [(surface[st].most_common(1)[0][0], c) for st, c in df.most_common(40) if c >= 2]
    return out[:12]


def _extract_text(path, ftype):
    from ai_module import extract_text_from_pdf, extract_text_from_docx, extract_text_from_pptx
    try:
        if ftype == 'pdf':
            return extract_text_from_pdf(path)
        if ftype == 'docx':
            return extract_text_from_docx(path)
        if ftype == 'pptx':
            return extract_text_from_pptx(path)
        if ftype == 'txt':
            with open(path, 'r', encoding='utf-8', errors='ignore') as f:
                return f.read()
    except Exception:
        pass
    return ''


@bp.route('/papers')
@admin_excluded
def papers():
    subject_id = request.args.get('subject_id', type=int)
    q = PreviousPaper.query
    if subject_id:
        q = q.filter_by(subject_id=subject_id)
    items = q.order_by(PreviousPaper.year.desc(), PreviousPaper.id.desc()).all()
    subjects = Subject.query.order_by(Subject.name).all()
    repeated, topics = [], []
    if subject_id and len(items) >= 2:
        repeated, topics = repeated_questions(items), frequent_topics(items)
    return render_template('papers.html', papers=items, subjects=subjects, subject_id=subject_id,
                           repeated=repeated, topics=topics, year_now=tzutil.local_today().year)


@bp.route('/papers/upload', methods=['POST'])
@roles('faculty')
def upload_paper():
    f = request.files.get('file')
    subject_id = request.form.get('subject_id', type=int)
    year = request.form.get('year', type=int)
    if not f or not f.filename or not subject_id:
        flash('Choose a subject and a file.', 'danger')
        return redirect(url_for('prep.papers'))
    ext = f.filename.rsplit('.', 1)[-1].lower() if '.' in f.filename else ''
    if ext not in current_app.config['ALLOWED_EXTENSIONS']:
        flash('Invalid file type. Allowed: PDF, DOC, DOCX, PPT, PPTX, TXT', 'danger')
        return redirect(url_for('prep.papers'))
    folder = os.path.join(current_app.config['UPLOAD_FOLDER'], 'papers')
    os.makedirs(folder, exist_ok=True)
    name = f"{tzutil.timestamp_name()}_{secure_filename(f.filename)}"
    path = os.path.join(folder, name)
    f.save(path)
    sub = db.session.get(Subject, subject_id)
    title = (request.form.get('title') or '').strip()[:200] or f"{sub.name if sub else 'Paper'} {year or ''}".strip()
    paper = PreviousPaper(subject_id=subject_id, title=title, year=year, filename=name, file_type=ext,
                          exam_type=(request.form.get('exam_type') or '')[:40],
                          extracted_text=_extract_text(path, ext)[:60000], uploader_id=current_user.id)
    db.session.add(paper)
    db.session.commit()
    flash('Question paper uploaded.', 'success')
    return redirect(url_for('prep.papers', subject_id=subject_id))


@bp.route('/papers/<int:pid>/download')
@admin_excluded
def download_paper(pid):
    """Generated 12-page practice-paper PDF in previous-paper style, built
    from the subject's important topics and note topics.  Falls back to the
    original uploaded file if generation ever fails."""
    p = db.session.get(PreviousPaper, pid) or abort(404)
    p.downloads = (p.downloads or 0) + 1
    db.session.commit()
    topics = [q.question for q in ImportantQuestion.query
              .filter_by(subject_id=p.subject_id).limit(8).all()]
    if len(topics) < 8:
        for note in Note.query.filter_by(subject_id=p.subject_id).limit(6).all():
            topics += pdf_gen._json_list(note.important_topics)
    try:
        data = pdf_gen.paper_pdf(p, topics=topics)
    except Exception:
        current_app.logger.exception('Paper PDF generation failed for paper %s', pid)
        return send_from_directory(os.path.join(current_app.config['UPLOAD_FOLDER'], 'papers'),
                                   p.filename, as_attachment=True,
                                   download_name=f"{secure_filename(p.title)}.{p.file_type}")
    fname = secure_filename(p.title) or f'paper-{p.id}'
    return Response(data, mimetype='application/pdf', headers={
        'Content-Disposition': f'attachment; filename="{fname}.pdf"'})


@bp.route('/papers/<int:pid>/delete', methods=['POST'])
@roles('faculty')
def delete_paper(pid):
    p = db.session.get(PreviousPaper, pid) or abort(404)
    if current_user.role != 'admin' and p.uploader_id != current_user.id:
        abort(403)
    try:
        os.remove(os.path.join(current_app.config['UPLOAD_FOLDER'], 'papers', p.filename))
    except OSError:
        pass
    sid = p.subject_id
    db.session.delete(p)
    db.session.commit()
    flash('Paper deleted.', 'info')
    return redirect(url_for('prep.papers', subject_id=sid))


# ==========================================================================
# 8. IMPORTANT TOPICS
# ==========================================================================
@bp.route('/important-questions')
@admin_excluded
def important():
    subject_id = request.args.get('subject_id', type=int)
    q = ImportantQuestion.query
    if subject_id:
        q = q.filter_by(subject_id=subject_id)
    items = q.order_by(ImportantQuestion.subject_id, ImportantQuestion.marks.desc(), ImportantQuestion.id.desc()).all()
    prepared = {p.question_id for p in QuestionPrep.query.filter_by(user_id=current_user.id).all()}
    by_subject = defaultdict(list)
    for it in items:
        by_subject[it.subject].append(it)
    return render_template('important_questions.html', groups=sorted(by_subject.items(), key=lambda kv: kv[0].name),
                           prepared=prepared, subjects=Subject.query.order_by(Subject.name).all(),
                           subject_id=subject_id)


@bp.route('/important-questions/add', methods=['POST'])
@roles('faculty')
def add_important():
    text = (request.form.get('question') or '').strip()
    subject_id = request.form.get('subject_id', type=int)
    if not text or not subject_id:
        flash('Choose a subject and write the topic.', 'danger')
        return redirect(url_for('prep.important'))
    db.session.add(ImportantQuestion(subject_id=subject_id, question=text[:1000], marks=request.form.get('marks', type=int),
                                     hint=(request.form.get('hint') or '').strip()[:500] or None,
                                     creator_id=current_user.id))
    db.session.commit()
    flash('Important topic added.', 'success')
    return redirect(url_for('prep.important', subject_id=subject_id))


@bp.route('/important-questions/<int:qid>/delete', methods=['POST'])
@roles('faculty')
def delete_important(qid):
    q = db.session.get(ImportantQuestion, qid) or abort(404)
    if current_user.role != 'admin' and q.creator_id != current_user.id:
        abort(403)
    sid = q.subject_id
    db.session.delete(q)
    db.session.commit()
    return redirect(url_for('prep.important', subject_id=sid))


@bp.route('/api/important/<int:qid>/toggle', methods=['POST'])
@roles('student')
def toggle_prepared(qid):
    q = db.session.get(ImportantQuestion, qid) or abort(404)
    row = QuestionPrep.query.filter_by(user_id=current_user.id, question_id=q.id).first()
    if row:
        db.session.delete(row)
    else:
        db.session.add(QuestionPrep(user_id=current_user.id, question_id=q.id))
    db.session.commit()
    return jsonify({'prepared': row is None})


# ==========================================================================
# 9. STUDY STATS
# ==========================================================================
@bp.route('/api/focus', methods=['POST'])
@login_required
def api_focus():
    # Focus timer is a student/faculty feature, not shown to admin.
    if current_user.role == 'admin':
        return jsonify({'error': 'The focus timer is available for students and faculty.'}), 403
    minutes = (request.get_json(silent=True) or {}).get('minutes')
    try:
        minutes = int(minutes)
    except (TypeError, ValueError):
        return jsonify({'error': 'bad minutes'}), 400
    if not 1 <= minutes <= 180:
        return jsonify({'error': 'bad minutes'}), 400
    db.session.add(FocusSession(user_id=current_user.id, minutes=minutes, source='timer'))
    db.session.commit()
    return jsonify({'ok': True})


@bp.route('/study-stats')
@roles('student')
def stats():
    by_day = focus_minutes_by_day(current_user)
    today = tzutil.local_today()
    week = [today - timedelta(days=i) for i in range(6, -1, -1)]
    # heat-map: last 12 weeks, Monday-first columns
    start = today - timedelta(days=today.weekday() + 7 * 11)
    cells = []
    for w in range(12):
        col = []
        for d in range(7):
            day = start + timedelta(days=w * 7 + d)
            m = by_day.get(day, 0) if day <= today else None
            lvl = None if m is None else 0 if m == 0 else 1 if m < 30 else 2 if m < 60 else 3 if m < 120 else 4
            col.append({'date': day.strftime('%d %b'), 'minutes': m or 0, 'level': lvl})
        cells.append(col)
    sessions = StudySession.query.filter(StudySession.user_id == current_user.id, StudySession.done == True,
                                         StudySession.date >= today - timedelta(days=6)).all()
    planner_week = round(sum(s.minutes for s in sessions) / 60, 1)
    total_min = sum(r.minutes for r in FocusSession.query.filter_by(user_id=current_user.id).all())
    return render_template('study_stats.html',
                           labels=[d.strftime('%a') for d in week],
                           hours=[round(by_day.get(d, 0) / 60, 2) for d in week],
                           cells=cells, today_min=by_day.get(today, 0), week_min=sum(by_day.get(d, 0) for d in week),
                           total_hours=round(total_min / 60, 1), streak=study_streak(by_day),
                           planner_week=planner_week, due_cards=due_card_count(current_user))


@bp.route('/study-stats/log', methods=['POST'])
@roles('student')
def log_time():
    m = request.form.get('minutes', type=int)
    if not m or not 1 <= m <= 720:
        flash('Enter minutes between 1 and 720.', 'danger')
    else:
        db.session.add(FocusSession(user_id=current_user.id, minutes=m, source='manual'))
        db.session.commit()
        flash(f'Logged {m} minutes of study. Nice work!', 'success')
    return redirect(url_for('prep.stats'))


# ==========================================================================
# 10. DOUBT BOARD
# ==========================================================================
@bp.route('/doubts')
@admin_excluded
def doubts():
    status = request.args.get('status', 'open')
    q = Doubt.query
    if status == 'open':
        q = q.filter_by(is_resolved=False)
    elif status == 'resolved':
        q = q.filter_by(is_resolved=True)
    elif status == 'mine':
        q = q.filter_by(user_id=current_user.id)
    if not access.is_staff(current_user):          # hide doubts that belong to expired notes
        q = q.join(Note, Doubt.note_id == Note.id).filter(access.live_clause())
    items = q.order_by(Doubt.created_at.desc()).limit(60).all()
    notes = access.visible(Note.query.filter_by(is_approved=True), current_user).order_by(Note.title).all()
    return render_template('doubts.html', doubts=items, status=status, notes=notes,
                           preselect=request.args.get('note_id', type=int))


@bp.route('/notes/<int:note_id>/doubts', methods=['POST'])
@admin_excluded
def add_doubt(note_id):
    note = db.session.get(Note, note_id) or abort(404)
    if not access.can_view(note, current_user):
        abort(404)
    body = (request.form.get('body') or '').strip()
    if len(body) < 8:
        flash('Please describe your doubt in a bit more detail.', 'warning')
    else:
        d = Doubt(note_id=note.id, user_id=current_user.id, body=body[:2000])
        db.session.add(d)
        db.session.flush()
        if note.uploader_id != current_user.id:
            _notify(note.uploader_id, 'New doubt on your note',
                    f'{current_user.full_name} asked a doubt on "{note.title}".', url_for('prep.doubts'))
        db.session.commit()
        flash('Doubt posted. Classmates and faculty can reply.', 'success')
    return redirect(request.form.get('next') or url_for('note_detail', note_id=note.id) + '#doubts')


def _doubt(did):
    return db.session.get(Doubt, did) or abort(404)


@bp.route('/doubts/<int:did>/reply', methods=['POST'])
@admin_excluded
def reply_doubt(did):
    d = _doubt(did)
    body = (request.form.get('body') or '').strip()
    if body:
        db.session.add(DoubtReply(doubt_id=d.id, user_id=current_user.id, body=body[:2000]))
        if d.user_id != current_user.id:
            _notify(d.user_id, 'Someone replied to your doubt',
                    f'{current_user.full_name} replied on "{d.note.title}".', url_for('prep.doubts', status='mine'))
        db.session.commit()
    return redirect(request.form.get('next') or url_for('prep.doubts'))


@bp.route('/doubts/<int:did>/resolve', methods=['POST'])
@admin_excluded
def resolve_doubt(did):
    d = _doubt(did)
    if current_user.id != d.user_id and current_user.role not in ('faculty', 'admin'):
        abort(403)
    d.is_resolved = not d.is_resolved
    db.session.commit()
    return redirect(request.form.get('next') or url_for('prep.doubts'))


@bp.route('/doubts/<int:did>/ai-answer', methods=['POST'])
@admin_excluded
def ai_answer_doubt(did):
    d = _doubt(did)
    res = ai_engine.answer_question(d.note.extracted_text, d.body, d.note.title)
    db.session.add(DoubtReply(doubt_id=d.id, user_id=None, body=res['answer'], is_ai=True))
    db.session.commit()
    return redirect(request.form.get('next') or url_for('prep.doubts'))


@bp.route('/doubts/<int:did>/delete', methods=['POST'])
@admin_excluded
def delete_doubt(did):
    d = _doubt(did)
    if current_user.id != d.user_id and current_user.role != 'admin':
        abort(403)
    db.session.delete(d)
    db.session.commit()
    return redirect(request.form.get('next') or url_for('prep.doubts'))
