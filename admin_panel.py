"""
Admin control center (blueprint)
================================
Faculty  : add (auto password), edit, reset password, deactivate, remove
Students : search, deactivate, remove
Subjects : add per branch / semester, assign faculty, edit, remove
Branches : one managed list used by every form in the app
AI Chatbot: Gemini API key, model, on/off and a 'test connection' button

Removing people is done carefully:
  * Things a faculty member CREATED for the class (notes, assignments, announcements,
    question papers, important topics, timetable periods, answers on the doubt board)
    are TRANSFERRED to another faculty/admin, never deleted.
  * Things that are only that person's own (bookmarks, ratings, notifications, quiz history,
    exam plans, submissions...) are deleted with them.
"""
import os
import re
import secrets
from collections import defaultdict
from datetime import datetime
from functools import wraps

from flask import (Blueprint, render_template, redirect, url_for, flash, request, session,
                   abort, current_app, jsonify)
from flask_login import login_required, current_user
from sqlalchemy import func, or_

import access
import ai_engine
import catalog
import tzutil
from models import (db, User, Subject, Note, Assignment, Announcement, Branch, FacultySubject,
                    PreviousPaper, ImportantQuestion, ExamSubject, TimetableEntry, TimetableFile,
                    Submission, Doubt, DoubtReply, AppSetting)

bp = Blueprint('admin', __name__)

USERNAME_RE = re.compile(r'^[A-Za-z0-9_.]{3,30}$')
EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
# Content the faculty member made for others: moved to the heir when the account is removed.
REASSIGN = {'announcements.author_id', 'assignments.creator_id', 'important_questions.creator_id',
            'notes.uploader_id', 'previous_papers.uploader_id', 'timetable_entries.created_by',
            'timetable_files.created_by', 'doubt_replies.user_id'}
PASSWORD_ALPHABET = 'abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789'


def admin_only(f):
    @wraps(f)
    @login_required
    def wrapper(*a, **kw):
        if current_user.role != 'admin':
            flash('You do not have permission to access this page.', 'danger')
            return redirect(url_for('dashboard'))
        return f(*a, **kw)
    return wrapper


def gen_password(n=9):
    return ''.join(secrets.choice(PASSWORD_ALPHABET) for _ in range(n))


def _show_credentials(user, password, what):
    """Remember the new password for ONE page view so the admin can hand it over."""
    session['new_credentials'] = {'name': user.full_name, 'username': user.username,
                                  'password': password, 'what': what}


def _grouped_count(model, column):
    return dict(db.session.query(column, func.count(model.id)).group_by(column).all())


# ====================================================================== overview
def overview():
    """Numbers for the admin dashboard (called from the /dashboard route)."""
    branches = catalog.branch_names()
    stu_by = dict(db.session.query(User.branch, func.count(User.id)).filter(User.role == 'student').group_by(User.branch))
    fac_by = dict(db.session.query(User.branch, func.count(User.id)).filter(User.role == 'faculty').group_by(User.branch))
    sub_by = dict(db.session.query(Subject.branch, func.count(Subject.id)).group_by(Subject.branch))
    taught = {l.subject_id for l in FacultySubject.query.all()}
    no_faculty = [s for s in Subject.query.order_by(Subject.name).all() if s.id not in taught]
    busy = {l.user_id for l in FacultySubject.query.all()}
    idle = [u for u in User.query.filter_by(role='faculty', is_active=True).order_by(User.full_name).all() if u.id not in busy]
    return {
        'stats': {
            'faculty': User.query.filter_by(role='faculty').count(),
            'students': User.query.filter_by(role='student').count(),
            'branches': len(branches),
            'subjects': Subject.query.count(),
            'notes': Note.query.count(),
            'assignments': Assignment.query.count(),
        },
        'chart': {'labels': branches,
                  'students': [stu_by.get(b, 0) for b in branches],
                  'faculty': [fac_by.get(b, 0) for b in branches],
                  'subjects': [sub_by.get(b, 0) for b in branches]},
        'no_faculty': no_faculty, 'idle_faculty': idle,
        'inactive': User.query.filter_by(is_active=False).count(),
        'expired_notes': Note.query.filter(Note.expires_at.isnot(None), Note.expires_at <= access.now()).count(),
        'recent_faculty': User.query.filter_by(role='faculty').order_by(User.created_at.desc()).limit(5).all(),
        'recent_notes': Note.query.order_by(Note.created_at.desc()).limit(5).all(),
    }


@bp.route('/admin')
@admin_only
def home():
    return redirect(url_for('dashboard'))


@bp.route('/admin/users')           # old address kept so bookmarks keep working
@admin_only
def users_redirect():
    return redirect(url_for('admin.faculty'))


# ======================================================================= faculty
def _subject_ids_from_form():
    ids = []
    for raw in request.form.getlist('subjects'):
        if raw.isdigit():
            ids.append(int(raw))
    return {s.id for s in Subject.query.filter(Subject.id.in_(ids)).all()} if ids else set()


def _set_teaching(user, subject_ids):
    FacultySubject.query.filter_by(user_id=user.id).delete()
    for sid in subject_ids:
        db.session.add(FacultySubject(user_id=user.id, subject_id=sid))


def _validate_person(name, username, email, branch, user_id=None, check_username=True):
    if not name or len(name) < 2:
        return 'Please enter the full name.'
    if check_username:
        if not USERNAME_RE.match(username or ''):
            return 'Username must be 3-30 characters: letters, numbers, dot or underscore.'
        clash = User.query.filter(func.lower(User.username) == username.lower())
        if user_id:
            clash = clash.filter(User.id != user_id)
        if clash.first():
            return f'The username "{username}" is already taken.'
    if not EMAIL_RE.match(email or ''):
        return 'Please enter a valid email address.'
    clash = User.query.filter(func.lower(User.email) == email.lower())
    if user_id:
        clash = clash.filter(User.id != user_id)
    if clash.first():
        return f'The email {email} is already registered.'
    if branch not in catalog.branch_names():
        return 'Choose a branch from the list. Add it under Branches first if it is new.'
    return None


@bp.route('/admin/faculty')
@admin_only
def faculty():
    q = (request.args.get('q') or '').strip()
    branch = (request.args.get('branch') or '').strip()
    query = User.query.filter_by(role='faculty')
    if q:
        like = f'%{q}%'
        query = query.filter(or_(User.full_name.ilike(like), User.username.ilike(like), User.email.ilike(like)))
    if branch:
        query = query.filter_by(branch=branch)
    people = query.order_by(User.full_name).all()
    notes_by = _grouped_count(Note, Note.uploader_id)
    impact = {}
    for p in people:
        impact[p.id] = {
            'notes': notes_by.get(p.id, 0),
            'assignments': Assignment.query.filter_by(creator_id=p.id).count(),
            'papers': PreviousPaper.query.filter_by(uploader_id=p.id).count(),
            'questions': ImportantQuestion.query.filter_by(creator_id=p.id).count(),
            'announcements': Announcement.query.filter_by(author_id=p.id).count(),
            'periods': TimetableEntry.query.filter_by(created_by=p.id).count(),
        }
    heirs = User.query.filter(User.role.in_(['faculty', 'admin']), User.is_active == True).order_by(User.role, User.full_name).all()
    return render_template('admin_faculty.html', people=people, q=q, branch=branch, impact=impact,
                           branches=catalog.branch_names(), subjects=Subject.query.order_by(Subject.branch, Subject.semester, Subject.name).all(),
                           heirs=heirs, creds=session.pop('new_credentials', None), total=User.query.filter_by(role='faculty').count())


@bp.route('/admin/faculty/add', methods=['POST'])
@admin_only
def add_faculty():
    f = request.form
    name, username = (f.get('full_name') or '').strip(), (f.get('username') or '').strip()
    email, branch = (f.get('email') or '').strip().lower(), (f.get('branch') or '').strip()
    password = (f.get('password') or '').strip()
    err = _validate_person(name, username, email, branch)
    if not err and password and len(password) < 6:
        err = 'A password you type must be at least 6 characters (or leave it blank to generate one).'
    if err:
        flash(err, 'danger')
        return redirect(url_for('admin.faculty'))
    generated = not password
    password = password or gen_password()
    user = User(username=username, email=email, full_name=name, role='faculty', branch=branch)
    user.set_password(password)
    db.session.add(user)
    db.session.flush()
    _set_teaching(user, _subject_ids_from_form())
    db.session.commit()
    _show_credentials(user, password, 'Faculty account created' + (' (password generated for you)' if generated else ''))
    return redirect(url_for('admin.faculty'))


@bp.route('/admin/faculty/<int:uid>/edit', methods=['POST'])
@admin_only
def edit_faculty(uid):
    user = db.session.get(User, uid) or abort(404)
    if user.role != 'faculty':
        abort(404)
    f = request.form
    name, email, branch = (f.get('full_name') or '').strip(), (f.get('email') or '').strip().lower(), (f.get('branch') or '').strip()
    err = _validate_person(name, user.username, email, branch, user_id=user.id, check_username=False)
    if err:
        flash(err, 'danger')
    else:
        user.full_name, user.email, user.branch = name, email, branch
        _set_teaching(user, _subject_ids_from_form())
        db.session.commit()
        flash(f'Updated {user.full_name}.', 'success')
    return redirect(url_for('admin.faculty'))


# ============================================================ people (both roles)
def _person(uid):
    user = db.session.get(User, uid) or abort(404)
    if user.role not in ('faculty', 'student'):
        abort(403)
    return user


def _back(user):
    return redirect(url_for('admin.faculty' if user.role == 'faculty' else 'admin.students'))


@bp.route('/admin/users/<int:uid>/toggle', methods=['POST'])
@admin_only
def toggle_user(uid):
    user = _person(uid)
    user.is_active = not user.is_active
    db.session.commit()
    flash(f'{user.full_name} was {"activated" if user.is_active else "deactivated. They can no longer log in"}.',
          'success' if user.is_active else 'warning')
    return _back(user)


@bp.route('/admin/users/<int:uid>/reset-password', methods=['POST'])
@admin_only
def reset_password(uid):
    user = _person(uid)
    pw = gen_password()
    user.set_password(pw)
    db.session.commit()
    _show_credentials(user, pw, 'Password reset')
    return _back(user)


def purge_user(user, heir):
    """Delete `user` for good. Content they made for others goes to `heir`; their own data is deleted."""
    mappers = [m for m in db.Model.registry.mappers if m.local_table is not None]
    hooks = []
    for m in mappers:
        for col in m.local_table.columns:
            if any(fk.column.table.name == 'users' for fk in col.foreign_keys):
                hooks.append((m.class_, col, m.get_property_by_column(col).key))
    for cls, col, attr in hooks:                                    # 1) hand over created content
        if f'{col.table.name}.{col.name}' in REASSIGN:
            cls.query.filter(getattr(cls, attr) == user.id).update({attr: heir.id}, synchronize_session=False)
    db.session.flush()
    for cls, col, attr in hooks:                                    # 2) delete personal data (ORM cascades handle children)
        if f'{col.table.name}.{col.name}' not in REASSIGN:
            for obj in cls.query.filter(getattr(cls, attr) == user.id).all():
                db.session.delete(obj)
            db.session.flush()
    db.session.expire_all()
    db.session.delete(db.session.get(User, user.id))


@bp.route('/admin/users/<int:uid>/delete', methods=['POST'])
@admin_only
def delete_user(uid):
    user = _person(uid)
    if request.form.get('confirm', '').strip() != user.username:
        flash(f'Removal cancelled: type the username "{user.username}" to confirm.', 'warning')
        return _back(user)
    heir = db.session.get(User, request.form.get('heir', type=int) or current_user.id)
    if not heir or heir.role not in ('faculty', 'admin') or heir.id == user.id or not heir.is_active:
        flash('Choose an active faculty member or admin to receive their content.', 'danger')
        return _back(user)
    name, role = user.full_name, user.role
    try:
        purge_user(user, heir)
        db.session.commit()
    except Exception as exc:                                         # never leave a half-deleted account
        db.session.rollback()
        current_app.logger.exception('purge_user failed')
        flash(f'Could not remove {name}: {exc.__class__.__name__}. Nothing was changed.', 'danger')
        return redirect(url_for('admin.faculty' if role == 'faculty' else 'admin.students'))
    flash(f'{name} was removed.' + (f' Their notes, assignments and other content now belong to {heir.full_name}.' if role == 'faculty' else ''), 'success')
    return redirect(url_for('admin.faculty' if role == 'faculty' else 'admin.students'))


# ====================================================================== students
@bp.route('/admin/students')
@admin_only
def students():
    q = (request.args.get('q') or '').strip()
    branch = (request.args.get('branch') or '').strip()
    sem = request.args.get('semester', type=int)
    query = User.query.filter_by(role='student')
    if q:
        like = f'%{q}%'
        query = query.filter(or_(User.full_name.ilike(like), User.username.ilike(like), User.email.ilike(like)))
    if branch:
        query = query.filter_by(branch=branch)
    if sem:
        query = query.filter_by(semester=sem)
    people = query.order_by(User.branch, User.semester, User.full_name).limit(300).all()
    heirs = User.query.filter(User.role.in_(['faculty', 'admin']), User.is_active == True).all()
    return render_template('admin_students.html', people=people, q=q, branch=branch, semester=sem,
                           branches=catalog.branch_names(), total=User.query.filter_by(role='student').count(),
                           heirs=heirs, creds=session.pop('new_credentials', None))


# ====================================================================== subjects
def _read_subject_form(subject_id=None):
    f = request.form
    name = (f.get('name') or '').strip()[:100]
    branch = (f.get('branch') or '').strip()
    sem = f.get('semester', type=int)
    code = (f.get('code') or '').strip()[:20] or None
    err = None
    if not name:
        err = 'Please enter the subject name.'
    elif branch and branch not in catalog.branch_names():
        err = 'Choose a branch from the list.'
    elif sem is not None and not 1 <= sem <= 8:
        err = 'Semester must be between 1 and 8.'
    if not err:
        dup = Subject.query.filter(func.lower(Subject.name) == name.lower(),
                                   func.coalesce(Subject.branch, '') == (branch or ''), Subject.semester == sem)
        if subject_id:
            dup = dup.filter(Subject.id != subject_id)
        if dup.first():
            err = f'"{name}" already exists for that branch and semester.'
    if not err and code:
        clash = Subject.query.filter(func.lower(Subject.code) == code.lower())
        if subject_id:
            clash = clash.filter(Subject.id != subject_id)
        if clash.first():
            err = f'The subject code "{code}" is already used.'
    return dict(name=name, branch=branch or None, semester=sem, code=code,
                description=(f.get('description') or '').strip()[:1000] or None), err


def _set_teachers(subject, faculty_ids):
    FacultySubject.query.filter_by(subject_id=subject.id).delete()
    ok = {u.id for u in User.query.filter(User.id.in_(faculty_ids), User.role == 'faculty').all()} if faculty_ids else set()
    for uid in ok:
        db.session.add(FacultySubject(user_id=uid, subject_id=subject.id))


def _faculty_ids_from_form():
    return [int(x) for x in request.form.getlist('faculty') if x.isdigit()]


@bp.route('/admin/subjects')
@admin_only
def subjects():
    q = (request.args.get('q') or '').strip()
    branch = request.args.get('branch', '')
    sem = request.args.get('semester', type=int)
    query = Subject.query
    if q:
        like = f'%{q}%'
        query = query.filter(or_(Subject.name.ilike(like), Subject.code.ilike(like)))
    if branch == '__common__':
        query = query.filter(or_(Subject.branch.is_(None), Subject.branch == ''))
    elif branch:
        query = query.filter_by(branch=branch)
    if sem:
        query = query.filter_by(semester=sem)
    items = query.order_by(Subject.semester, Subject.name).all()
    notes_by, assign_by = _grouped_count(Note, Note.subject_id), _grouped_count(Assignment, Assignment.subject_id)
    papers_by, qs_by = _grouped_count(PreviousPaper, PreviousPaper.subject_id), _grouped_count(ImportantQuestion, ImportantQuestion.subject_id)
    usage = {s.id: {'notes': notes_by.get(s.id, 0), 'assignments': assign_by.get(s.id, 0),
                    'papers': papers_by.get(s.id, 0), 'questions': qs_by.get(s.id, 0)} for s in items}
    groups = defaultdict(list)
    for s in items:
        groups[s.branch or ''].append(s)
    order = [b for b in catalog.branch_names() if b in groups] + [b for b in groups if b and b not in catalog.branch_names()] + ([''] if '' in groups else [])
    return render_template('admin_subjects.html', groups=[(b, groups[b]) for b in order], usage=usage, q=q, branch=branch,
                           semester=sem, branches=catalog.branch_names(), total=Subject.query.count(), shown=len(items),
                           faculty=User.query.filter_by(role='faculty', is_active=True).order_by(User.full_name).all(),
                           all_subjects=Subject.query.order_by(Subject.name).all())


@bp.route('/admin/subjects/add', methods=['POST'])
@admin_only
def add_subject():
    data, err = _read_subject_form()
    if err:
        flash(err, 'danger')
        return redirect(url_for('admin.subjects'))
    if not data['code']:
        data['code'] = catalog.make_code(data['branch'], data['semester'], data['name'])
    s = Subject(**data)
    db.session.add(s)
    db.session.flush()
    _set_teachers(s, _faculty_ids_from_form())
    db.session.commit()
    flash(f'Added {s.name} ({s.branch or "all branches"}{", Sem " + str(s.semester) if s.semester else ""}). Code: {s.code}.', 'success')
    return redirect(url_for('admin.subjects', branch=s.branch or '__common__'))


@bp.route('/admin/subjects/<int:sid>/edit', methods=['POST'])
@admin_only
def edit_subject(sid):
    s = db.session.get(Subject, sid) or abort(404)
    data, err = _read_subject_form(subject_id=s.id)
    if err:
        flash(err, 'danger')
    else:
        if not data['code']:
            data['code'] = s.code or catalog.make_code(data['branch'], data['semester'], data['name'])
        for k, v in data.items():
            setattr(s, k, v)
        _set_teachers(s, _faculty_ids_from_form())
        db.session.commit()
        flash(f'Saved {s.name}.', 'success')
    return redirect(request.referrer or url_for('admin.subjects'))


@bp.route('/admin/subjects/<int:sid>/delete', methods=['POST'])
@admin_only
def delete_subject(sid):
    s = db.session.get(Subject, sid) or abort(404)
    target = None
    move_to = request.form.get('move_to', type=int)
    if move_to:
        target = db.session.get(Subject, move_to)
        if not target or target.id == s.id:
            flash('Pick a different subject to move the content to.', 'danger')
            return redirect(url_for('admin.subjects'))
    name = s.name
    counts = {'notes': Note.query.filter_by(subject_id=s.id).count(), 'assignments': Assignment.query.filter_by(subject_id=s.id).count(),
              'papers': PreviousPaper.query.filter_by(subject_id=s.id).count(),
              'questions': ImportantQuestion.query.filter_by(subject_id=s.id).count()}
    try:
        if target:
            for model in (Note, Assignment, PreviousPaper, ImportantQuestion, ExamSubject):
                model.query.filter_by(subject_id=s.id).update({'subject_id': target.id}, synchronize_session=False)
        else:
            for model in (Note, Assignment, ExamSubject):             # these can live without a subject
                model.query.filter_by(subject_id=s.id).update({'subject_id': None}, synchronize_session=False)
            for paper in PreviousPaper.query.filter_by(subject_id=s.id).all():   # these belong to a subject
                try:
                    os.remove(os.path.join(current_app.config['UPLOAD_FOLDER'], 'papers', paper.filename))
                except OSError:
                    pass
                db.session.delete(paper)
            for iq in ImportantQuestion.query.filter_by(subject_id=s.id).all():
                db.session.delete(iq)
        db.session.flush()
        db.session.expire_all()
        db.session.delete(db.session.get(Subject, sid))
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        current_app.logger.exception('delete_subject failed')
        flash(f'Could not remove {name}: {exc.__class__.__name__}. Nothing was changed.', 'danger')
        return redirect(url_for('admin.subjects'))
    msg = f'Removed {name}.'
    if target:
        msg += f' Its content was moved to {target.name}.'
    elif counts['notes'] or counts['assignments']:
        msg += f' {counts["notes"]} note(s) and {counts["assignments"]} assignment(s) are now uncategorised.'
    if not target and (counts['papers'] or counts['questions']):
        msg += f' Deleted {counts["papers"]} paper(s) and {counts["questions"]} important topic(s) that belonged to it.'
    flash(msg, 'success')
    return redirect(url_for('admin.subjects'))


# ====================================================================== branches
@bp.route('/admin/branches')
@admin_only
def branches():
    rows = []
    for b in Branch.query.order_by(Branch.name).all():
        u = catalog.branch_usage(b.name)
        rows.append({'branch': b, 'usage': u, 'removable': not any(u.values())})
    return render_template('admin_branches.html', rows=rows)


@bp.route('/admin/branches/add', methods=['POST'])
@admin_only
def add_branch():
    name = re.sub(r'\s+', ' ', (request.form.get('name') or '').strip())[:50]
    if len(name) < 2:
        flash('Enter the branch name (at least 2 letters).', 'danger')
    elif Branch.query.filter(func.lower(Branch.name) == name.lower()).first():
        flash(f'"{name}" already exists.', 'warning')
    else:
        db.session.add(Branch(name=name))
        db.session.commit()
        flash(f'Branch "{name}" added. It now appears in every form, and you can add subjects to it.', 'success')
    return redirect(url_for('admin.branches'))


@bp.route('/admin/branches/<int:bid>/delete', methods=['POST'])
@admin_only
def delete_branch(bid):
    b = db.session.get(Branch, bid) or abort(404)
    if any(catalog.branch_usage(b.name).values()):
        flash(f'"{b.name}" is still in use by students, faculty, subjects or notes, so it cannot be removed.', 'danger')
    else:
        db.session.delete(b)
        db.session.commit()
        flash(f'Branch "{b.name}" removed.', 'info')
    return redirect(url_for('admin.branches'))


# ===================================================================== AI chatbot
KEY_RE = re.compile(r'^[A-Za-z0-9_.~+/=\-]{20,300}$')   # Google key formats vary (newer ones contain dots)
MODEL_SUGGESTIONS = [('gemini-2.5-flash', 'Gemini 2.5 Flash - free, good quality (recommended)'),
                     ('gemini-2.5-flash-lite', 'Gemini 2.5 Flash-Lite - free, highest daily limit')]


def _setting(key, value):
    row = db.session.get(AppSetting, key)
    if row is None:
        db.session.add(AppSetting(key=key, value=value))
    else:
        row.value = value


@bp.route('/admin/ai')
@admin_only
def ai_settings():
    AppSetting.__table__.create(db.engine, checkfirst=True)
    ai_engine.refresh_settings()
    cfg = ai_engine.get_config()
    last = ai_engine.last_status()
    fmt = lambda ts: datetime.fromtimestamp(ts, tzutil.APP_TZ).strftime('%d %b %Y, %I:%M %p') if ts else None
    return render_template('admin_ai.html', cfg=cfg, masked=ai_engine.mask_key(cfg['key']),
                           masked_backup=ai_engine.mask_key(cfg.get('backup_key') or ''),
                           active_key=ai_engine.active_key_label(cfg),
                           suggestions=MODEL_SUGGESTIONS, last=last,
                           last_time=fmt(last['at']),
                           failover_time=fmt(cfg.get('last_failover_at')))


def _clean_key(key):
    return (key or '').strip().strip('\'"')


def _save_ai(key, model, enabled, backup_key=None):
    """Store the settings. Empty key boxes keep the saved keys. Returns (ok, message)."""
    key, backup_key = _clean_key(key), _clean_key(backup_key)
    model = ai_engine.clean_model(model) or ai_engine.DEFAULT_MODEL
    for label, k in (('primary', key), ('backup', backup_key)):
        if k and not KEY_RE.match(k):
            return False, (f'That does not look like a Gemini API key ({label} key: no spaces or '
                           'quotes; copy it again from Google AI Studio). Nothing was saved.')
    try:
        AppSetting.__table__.create(db.engine, checkfirst=True)   # table is missing on some older databases
        if key:
            _setting('ai_api_key', key)
        if backup_key:
            _setting('ai_api_key_backup', backup_key)
        _setting('ai_model', model)
        _setting('ai_enabled', '1' if enabled else '0')
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return False, f'Could not save the settings: {e}'
    ai_engine.refresh_settings()
    cfg = ai_engine.get_config()
    if not cfg['key'] and not cfg.get('backup_key'):
        return False, 'Settings saved, but no API key is stored yet. Paste your key and press Save again.'
    if not ai_engine.llm_available():
        return True, 'Saved. Gemini is switched off, so the offline engine is used.'
    msg = 'Saved. The chatbot now uses Gemini (' + cfg['model'] + ').'
    if cfg.get('backup_key'):
        msg += ' Backup key is set: it activates automatically if the primary key runs out of quota.'
    return True, msg


@bp.route('/admin/ai/save', methods=['POST'])
@admin_only
def ai_save():
    ok, msg = _save_ai(request.form.get('api_key'), request.form.get('model'),
                       request.form.get('enabled'), request.form.get('api_key_backup'))
    flash(msg, 'success' if ok else 'danger')
    return redirect(url_for('admin.ai_settings'))


@bp.route('/admin/ai/save-json', methods=['POST'])
@admin_only
def ai_save_json():
    d = request.get_json(silent=True) or {}
    ok, msg = _save_ai(d.get('api_key'), d.get('model'), d.get('enabled'), d.get('api_key_backup'))
    return jsonify(ok=ok, detail=msg)


@bp.route('/admin/ai/remove-key', methods=['POST'])
@admin_only
def ai_remove_key():
    row = db.session.get(AppSetting, 'ai_api_key')
    if row:
        db.session.delete(row)
        db.session.commit()
    ai_engine.refresh_settings()
    if ai_engine.get_config().get('backup_key'):
        flash('Primary API key removed. The backup key will be used for Gemini.', 'info')
    else:
        flash('Primary API key removed. The chatbot now uses the built-in offline engine.', 'info')
    return redirect(url_for('admin.ai_settings'))


@bp.route('/admin/ai/remove-backup-key', methods=['POST'])
@admin_only
def ai_remove_backup_key():
    row = db.session.get(AppSetting, 'ai_api_key_backup')
    if row:
        db.session.delete(row)
        db.session.commit()
    ai_engine.refresh_settings()
    flash('Backup API key removed. Only the primary key will be used.', 'info')
    return redirect(url_for('admin.ai_settings'))


def _keys_from_request():
    """Keys typed in the form (not yet saved) win, otherwise the saved keys.
    Returns (primary, backup, data). Values are never returned to the browser."""
    data = request.get_json(silent=True) or {}
    cfg = ai_engine.get_config()
    primary = _clean_key(data.get('api_key')) or cfg['key']
    backup = _clean_key(data.get('api_key_backup')) or (cfg.get('backup_key') or '')
    return primary, backup, data


def _key_from_request():
    primary, _backup, data = _keys_from_request()
    return primary, data


@bp.route('/admin/ai/test', methods=['POST'])
@admin_only
def ai_test():
    """Test primary and backup keys separately (no failover during the test)."""
    primary, backup, data = _keys_from_request()
    model = ai_engine.clean_model(data.get('model')) or ai_engine.get_config()['model']
    candidates = [('Primary', primary), ('Backup', backup)]
    if not primary and not backup:
        return jsonify(ok=False, title='No API key', detail='Paste a Gemini API key first.',
                       results=[])
    results = []
    for label, key in candidates:
        if not key:
            results.append({'label': label, 'ok': False, 'configured': False,
                            'detail': 'Not set.'})
            continue
        if not KEY_RE.match(key):
            results.append({'label': label, 'ok': False, 'configured': True,
                            'masked': ai_engine.mask_key(key),
                            'detail': 'Invalid key format (no spaces or quotes). Copy it again '
                                      'from Google AI Studio using the copy button.'})
            continue
        if label == 'Backup' and backup == primary:
            results.append({'label': label, 'ok': False, 'configured': True,
                            'masked': ai_engine.mask_key(key),
                            'detail': 'Same as the primary key, so it gives no extra quota. '
                                      'Use a key from a different Google account/project.'})
            continue
        t0 = tzutil.utc_now()
        try:
            ai_engine.call_llm('You are a connection tester. Reply with exactly: OK',
                               'Say OK.', 20, key=key, model=model, fallback=False, timeout=25)
        except ai_engine.AIError as e:
            results.append({'label': label, 'ok': False, 'configured': True,
                            'masked': ai_engine.mask_key(key), 'model': model,
                            'status': e.status, 'detail': str(e)})
            continue
        ms = int((tzutil.utc_now() - t0).total_seconds() * 1000)
        results.append({'label': label, 'ok': True, 'configured': True,
                        'masked': ai_engine.mask_key(key), 'model': model, 'ms': ms,
                        'detail': f'Gemini answered in {ms} ms using {model}.'})
    tested = [r for r in results if r['configured']]
    ok = bool(tested) and all(r['ok'] for r in tested)
    summary = '; '.join(f"{r['label']}: {'working' if r['ok'] else 'not working'}"
                        for r in tested)
    return jsonify(ok=ok, title='Working' if ok else 'Check the keys', model=model,
                   detail=summary + '.', results=results)


@bp.route('/admin/ai/models', methods=['POST'])
@admin_only
def ai_models():
    key, _ = _key_from_request()
    if not key or not KEY_RE.match(key):
        return jsonify(ok=False, detail='Enter a valid API key first.')
    try:
        return jsonify(ok=True, models=ai_engine.list_models(key))
    except ai_engine.AIError as e:
        return jsonify(ok=False, detail=str(e))
