import os
import json
from datetime import datetime, timedelta, date
from functools import wraps

from flask import (Flask, render_template, redirect, url_for, flash, request,
                   send_from_directory, jsonify, abort, Response, session)
from flask_login import (LoginManager, login_user, logout_user, login_required,
                         current_user)
from werkzeug.utils import secure_filename
from sqlalchemy import or_, func

from config import Config
from models import (db, User, Subject, Note, Assignment, Submission, Rating,
                    Bookmark, Comment, Announcement, Notification,
                    QuizAttempt, QuizAnswer, Doubt, PreviousPaper, FacultySubject,
                    FocusSession, ImportantQuestion)
import access
import backup
import catalog
import demo_seed
import imported_seed
import rich_seed
import branch_seed
import pdf_gen
import tzutil
from admin_panel import bp as admin_bp, overview as admin_overview
from class_schedule import bp as sched_bp, next_class_for, entries_for_class, class_of
from exam_prep import bp as exam_prep_bp, prep_snapshot, focus_minutes_by_day
from ai_module import process_note_ai
import ai_engine

app = Flask(__name__)
app.config.from_object(Config)

db.init_app(app)
app.register_blueprint(exam_prep_bp)
app.register_blueprint(sched_bp)
app.register_blueprint(admin_bp)


def my_subject_ids():
    """Subjects the logged-in faculty member teaches (used to list them first in forms)."""
    if not current_user.is_authenticated:
        return set()
    return {l.subject_id for l in FacultySubject.query.filter_by(user_id=current_user.id)}


app.jinja_env.filters.update(localdt=tzutil.format_local, walldt=tzutil.format_wall)
app.jinja_env.globals.update(expiry_info=access.expiry_info, EXPIRY_CHOICES=access.EXPIRY_CHOICES,
                             branch_names=catalog.branch_names, my_subject_ids=my_subject_ids)


@app.before_request
def explain_deactivated_users():
    """Flask-Login already treats a deactivated account as logged out on its next request.
    This just tells them why instead of silently sending them to the login page."""
    uid = session.get('_user_id')
    if uid and not current_user.is_authenticated and not request.path.startswith('/static/'):
        user = db.session.get(User, int(uid)) if str(uid).isdigit() else None
        if user is not None and not user.is_active:
            session.pop('_user_id', None)
            flash('Your account has been deactivated. Please contact the administrator.', 'danger')
            return redirect(url_for('login'))



@app.before_request
def protect_uploaded_files():
    """Uploaded notes/papers/timetables are only served through the permission-checked routes,
    so a student can't dodge an expired note by typing the file's /static/... URL."""
    p = request.path
    if p.startswith(('/static/uploads/notes/', '/static/uploads/papers/', '/static/uploads/timetables/')):
        if not access.is_staff(current_user):
            abort(404)
@app.after_request
def schedule_neon_backup(response):
    """SQLite is primary; Neon is a secondary snapshot backup (backup.py).
    After a successful write, queue a debounced background snapshot.
    No-op when NEON_DATABASE_URL/BACKUP_DATABASE_URL is not set, and it
    never blocks or fails the request."""
    try:
        if (request.method in ('POST', 'PUT', 'PATCH', 'DELETE')
                and response.status_code < 400):
            backup.schedule_backup(app.config['SQLITE_DB_PATH'])
    except Exception:
        pass
    return response


login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message_category = 'info'

# Ensure all required folders exist (fixes Windows errors)
os.makedirs(os.path.join(os.path.dirname(__file__), 'instance'), exist_ok=True)
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'notes'), exist_ok=True)
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'assignments'), exist_ok=True)
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'submissions'), exist_ok=True)

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']

def role_required(*roles):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated or current_user.role not in roles:
                flash('You do not have permission to access this page.', 'danger')
                return redirect(url_for('dashboard'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator

def admin_excluded(f):
    """Study features (notes, assignments, AI Study Studio, previous papers,
    important topics, doubt board) are for students and faculty; the admin
    manages people, subjects, branches and AI settings instead."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if current_user.is_authenticated and current_user.role == 'admin':
            flash('That study feature is for students and faculty. '
                  'Use the Admin Control Centre for people, subjects and branches.', 'info')
            return redirect(url_for('dashboard'))
        return f(*args, **kwargs)
    return decorated_function

def admin_api_excluded(f):
    """JSON variant of admin_excluded for study-feature APIs."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if current_user.is_authenticated and current_user.role == 'admin':
            return jsonify({'error': 'This study feature is available for students and faculty.'}), 403
        return f(*args, **kwargs)
    return decorated_function

def create_notification(user_id, title, message, link=None):
    notif = Notification(user_id=user_id, title=title, message=message, link=link)
    db.session.add(notif)
    db.session.commit()

def get_note(note_id):
    """Fetch a note the current user is allowed to see, otherwise explain and go back to the list."""
    note = db.session.get(Note, note_id) or abort(404)
    if not access.can_view(note, current_user):
        flash('This note has expired and is no longer available to students.' if note.is_expired
              else 'That note is not available.', 'warning')
        abort(redirect(url_for('notes_list')))
    return note


def notify_note_audience(note):
    """Tell the students this note is for that it is available for a limited time."""
    students = User.query.filter_by(role='student').all()
    until = tzutil.format_wall(note.expires_at, '%d %b, %I:%M %p')  # expiry is local wall time
    for st in students:
        if (not note.branch or st.branch == note.branch) and (not note.semester or st.semester == note.semester):
            db.session.add(Notification(user_id=st.id, title='Timed note posted',
                                        message=f'"{note.title}" is available until {until}. Read it before it disappears.',
                                        link=url_for('note_detail', note_id=note.id)))
    db.session.commit()

# ==================== AUTH ROUTES ====================

@app.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    stats = {
        'notes': Note.query.filter(access.live_clause()).count(),
        'learners': User.query.filter_by(role='student').count(),
        'papers': PreviousPaper.query.count(),
        'assignments': Assignment.query.count(),
    }
    top_notes = Note.query.filter(Note.is_approved == True, access.live_clause()) \
        .order_by(Note.views.desc()).limit(3).all()
    return render_template('index.html', stats=stats, top_notes=top_notes)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        full_name = request.form.get('full_name', '').strip()
        role = 'student'          # faculty accounts are created by the administrator only
        branch = request.form.get('branch', '')
        semester = request.form.get('semester') or None
        if branch not in catalog.branch_names():
            branch = ''
        
        if User.query.filter_by(username=username).first():
            flash('Username already exists.', 'danger')
            return render_template('register.html')
        if User.query.filter_by(email=email).first():
            flash('Email already registered.', 'danger')
            return render_template('register.html')
        
        user = User(username=username, email=email, full_name=full_name,
                    role=role, branch=branch, semester=int(semester) if semester else None)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        flash('Registration successful! Please login.', 'success')
        return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        user = User.query.filter_by(username=username).first()
        if user and user.check_password(password) and user.is_active:
            login_user(user, remember=True)
            flash(f'Welcome back, {user.full_name}!', 'success')
            next_page = request.args.get('next')
            return redirect(next_page or url_for('dashboard'))
        flash('Invalid username or password.', 'danger')
    return render_template('login.html')

DEMO_ACCOUNTS = {'admin', 'faculty1', 'student1', 'student2'}


@app.route('/login/demo', methods=['POST'])
def demo_login():
    """One-tap demo login from the login page role buttons."""
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    username = request.form.get('username', '').strip()
    user = User.query.filter_by(username=username).first() if username in DEMO_ACCOUNTS else None
    if user and user.is_active:
        login_user(user, remember=True)
        flash(f'Welcome back, {user.full_name}!', 'success')
        return redirect(url_for('dashboard'))
    flash('That demo account is not available right now.', 'danger')
    return redirect(url_for('login'))


@app.errorhandler(404)
def page_not_found(error):
    return render_template('404.html'), 404


@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('index'))

# ==================== DASHBOARD ====================

@app.route('/dashboard')
@login_required
def dashboard():
    if current_user.role == 'admin':
        # UI redesign: extra read-only context for the "system activity" feed (no schema change)
        activity = []
        for n in Note.query.order_by(Note.created_at.desc()).limit(5).all():
            activity.append({'when': n.created_at, 'icon': 'bi-cloud-arrow-up', 'text': f'{n.uploader.full_name if n.uploader else "Someone"} uploaded "{n.title}"',
                             'url': None})
        for u in User.query.filter_by(role='student').order_by(User.created_at.desc()).limit(4).all():
            activity.append({'when': u.created_at, 'icon': 'bi-person-plus', 'text': f'{u.full_name} joined as a student', 'url': url_for('admin.students')})
        for a in Announcement.query.order_by(Announcement.created_at.desc()).limit(3).all():
            activity.append({'when': a.created_at, 'icon': 'bi-megaphone', 'text': f'Announcement: {a.title}', 'url': url_for('announcements_list')})
        for a in Assignment.query.order_by(Assignment.created_at.desc()).limit(3).all():
            activity.append({'when': a.created_at, 'icon': 'bi-clipboard2-check', 'text': f'Assignment created: {a.title}', 'url': None})
        activity.sort(key=lambda x: x['when'] or datetime.min, reverse=True)
        return render_template('dashboard_admin.html', activity=activity[:8], ai_on=ai_engine.llm_available(),
                               **admin_overview())
    
    elif current_user.role == 'faculty':
        my_notes = Note.query.filter_by(uploader_id=current_user.id).order_by(Note.created_at.desc()).limit(5).all()
        my_assignments = Assignment.query.filter_by(creator_id=current_user.id).order_by(Assignment.created_at.desc()).limit(5).all()
        pending_subs = db.session.query(Submission).join(Assignment).filter(
            Assignment.creator_id == current_user.id,
            Submission.status == 'submitted'
        ).count()
        total_views = db.session.query(func.sum(Note.views)).filter(Note.uploader_id == current_user.id).scalar() or 0
        total_downloads = db.session.query(func.sum(Note.downloads)).filter(Note.uploader_id == current_user.id).scalar() or 0
        my_subjects = Subject.query.join(FacultySubject, FacultySubject.subject_id == Subject.id).filter(FacultySubject.user_id == current_user.id).order_by(Subject.name).all()
        # UI redesign: extra read-only context (no schema change)
        total_notes = Note.query.filter_by(uploader_id=current_user.id).count()
        total_assignments = Assignment.query.filter_by(creator_id=current_user.id).count()
        recent_subs = db.session.query(Submission).join(Assignment).filter(
            Assignment.creator_id == current_user.id).order_by(Submission.submitted_at.desc()).limit(6).all()
        recent_announcements = Announcement.query.order_by(Announcement.created_at.desc()).limit(4).all()
        top_notes = Note.query.filter_by(uploader_id=current_user.id).order_by(Note.views.desc()).limit(6).all()
        perf = {'assignments': [{'title': a.title[:22], 'submitted': a.submissions.count(),
                                 'graded': a.submissions.filter_by(status='graded').count()} for a in my_assignments],
                'notes': [{'title': n.title[:22], 'views': n.views, 'downloads': n.downloads} for n in top_notes]}
        return render_template('dashboard_faculty.html', my_notes=my_notes, my_subjects=my_subjects,
                               my_assignments=my_assignments, pending_subs=pending_subs,
                               total_views=total_views, total_downloads=total_downloads,
                               total_notes=total_notes, total_assignments=total_assignments,
                               recent_subs=recent_subs, recent_announcements=recent_announcements, perf=perf,
                               next_class=None)
    
    else:  # student
        notes_count = access.visible(Note.query.filter_by(is_approved=True), current_user).count()
        my_bookmarks = Bookmark.query.filter_by(user_id=current_user.id).count()
        pending_assignments = Assignment.query.filter(
            or_(Assignment.branch == current_user.branch, Assignment.branch == None),
            or_(Assignment.semester == current_user.semester, Assignment.semester == None),
            Assignment.deadline > tzutil.local_naive_now()  # deadlines are local wall times
        ).count()
        recent_notes = access.visible(Note.query.filter_by(is_approved=True), current_user) \
            .order_by(Note.created_at.desc()).limit(6).all()
        announcements = Announcement.query.filter(
            or_(Announcement.target_role == 'all', Announcement.target_role == 'student'),
            or_(Announcement.branch == current_user.branch, Announcement.branch == None)
        ).order_by(Announcement.created_at.desc()).limit(5).all()
        unread_notifs = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
        # UI redesign: extra read-only context (no schema change)
        submitted_ids = {s.assignment_id for s in Submission.query.filter_by(student_id=current_user.id)}
        upcoming_deadlines = [a for a in Assignment.query.filter(
            or_(Assignment.branch == current_user.branch, Assignment.branch == None),
            or_(Assignment.semester == current_user.semester, Assignment.semester == None),
            Assignment.deadline > tzutil.local_naive_now()).order_by(Assignment.deadline.asc()).limit(10).all()
            if a.id not in submitted_ids][:5]
        popular_notes = access.visible(Note.query.filter_by(is_approved=True), current_user) \
            .order_by(Note.views.desc()).limit(4).all()
        by_day = focus_minutes_by_day(current_user)
        week_days = [tzutil.local_today() - timedelta(days=i) for i in range(6, -1, -1)]
        week = {'labels': [d.strftime('%a') for d in week_days],
                'hours': [round(by_day.get(d, 0) / 60, 2) for d in week_days]}
        today_classes = []
        c_branch, c_sem = class_of(current_user)
        if c_branch and c_sem:
            today_classes = [e for e in entries_for_class(c_branch, c_sem) if e.day == tzutil.local_naive_now().weekday()]
        return render_template('dashboard_student.html', notes_count=notes_count,
                               upcoming_deadlines=upcoming_deadlines, popular_notes=popular_notes,
                               week=week, today_classes=today_classes, submitted_ids=submitted_ids,
                               my_bookmarks=my_bookmarks, pending_assignments=pending_assignments,
                               recent_notes=recent_notes, announcements=announcements,
                               unread_notifs=unread_notifs,
                               progress=study_stats(current_user), board=leaderboard(),
                               prep=prep_snapshot(current_user),
                               next_class=next_class_for(current_user))

# ==================== NOTES MODULE ====================

@app.route('/notes')
@login_required
@admin_excluded
def notes_list():
    q = request.args.get('q', '')
    branch = request.args.get('branch', '')
    semester = request.args.get('semester', '')
    subject_id = request.args.get('subject', '')
    unit = request.args.get('unit', '')
    
    query = access.visible(Note.query.filter_by(is_approved=True), current_user)
    
    if q:
        query = query.filter(or_(Note.title.ilike(f'%{q}%'), Note.description.ilike(f'%{q}%')))
    if branch:
        query = query.filter(Note.branch == branch)
    if semester:
        query = query.filter(Note.semester == int(semester))
    if subject_id:
        query = query.filter(Note.subject_id == int(subject_id))
    if unit:
        query = query.filter(Note.unit.ilike(f'%{unit}%'))
    
    notes = query.order_by(Note.created_at.desc()).all()
    subjects = access.visible_subjects(current_user).order_by(Subject.name).all()
    branches = catalog.branch_names()
    
    bookmarked_ids = set()
    if current_user.is_authenticated:
        bookmarked_ids = {b.note_id for b in Bookmark.query.filter_by(user_id=current_user.id).all()}
    
    return render_template('notes_list.html', notes=notes, subjects=subjects,
                           branches=branches, bookmarked_ids=bookmarked_ids,
                           filters={'q': q, 'branch': branch, 'semester': semester,
                                    'subject': subject_id, 'unit': unit})

@app.route('/notes/upload', methods=['GET', 'POST'])
@login_required
@admin_excluded
@role_required('faculty')
def upload_note():
    subjects = access.visible_subjects(current_user).order_by(Subject.name).all()
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        description = request.form.get('description', '')
        subject_id = request.form.get('subject_id')
        unit = request.form.get('unit', '')
        branch = request.form.get('branch', '')
        semester = request.form.get('semester') or None
        file = request.files.get('file')
        expires_at, expiry_error = access.parse_expiry(request.form.get('expiry'), request.form.get('expiry_custom'))
        
        if not title or not file or file.filename == '':
            flash('Title and file are required.', 'danger')
            return render_template('upload_note.html', subjects=subjects)
        if expiry_error:
            flash(expiry_error, 'danger')
            return render_template('upload_note.html', subjects=subjects)
        if current_user.role == 'faculty' and (not subject_id or int(subject_id) not in {x.id for x in subjects}):
            flash('You can only upload notes for subjects assigned to you.', 'danger')
            return render_template('upload_note.html', subjects=subjects)
        
        if not allowed_file(file.filename):
            flash('Invalid file type. Allowed: PDF, DOC, DOCX, PPT, PPTX, TXT', 'danger')
            return render_template('upload_note.html', subjects=subjects)
        
        filename = secure_filename(file.filename)
        timestamp = tzutil.timestamp_name()
        unique_name = f"{timestamp}_{filename}"
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], 'notes', unique_name)
        file.save(filepath)
        
        file_type = filename.rsplit('.', 1)[1].lower()
        file_size = os.path.getsize(filepath)
        
        note = Note(
            title=title, description=description, filename=unique_name,
            file_type=file_type, file_size=file_size, unit=unit,
            subject_id=int(subject_id) if subject_id else None,
            uploader_id=current_user.id, branch=branch,
            semester=int(semester) if semester else None,
            expires_at=expires_at
        )
        db.session.add(note)
        db.session.commit()
        if expires_at:
            notify_note_audience(note)
        
        # AI Processing
        try:
            ai_result = process_note_ai(filepath, file_type)
            note.extracted_text = ai_result['extracted_text']
            note.summary = ai_result['summary']
            note.important_topics = ai_result['important_topics']
            note.exam_questions = ai_result['exam_questions']
            db.session.commit()
            flash('Note uploaded successfully with AI analysis!', 'success')
        except Exception as e:
            flash(f'Note uploaded, but AI processing had issues: {str(e)}', 'warning')
        
        return redirect(url_for('note_detail', note_id=note.id))
    
    return render_template('upload_note.html', subjects=subjects)

@app.route('/notes/<int:note_id>')
@login_required
@admin_excluded
def note_detail(note_id):
    note = get_note(note_id)
    note.views += 1
    db.session.commit()
    
    is_bookmarked = Bookmark.query.filter_by(note_id=note_id, user_id=current_user.id).first() is not None
    user_rating = Rating.query.filter_by(note_id=note_id, user_id=current_user.id).first()
    comments = Comment.query.filter_by(note_id=note_id).order_by(Comment.created_at.desc()).all()
    
    topics = []
    questions = {}
    try:
        if note.important_topics:
            topics = json.loads(note.important_topics)
        if note.exam_questions:
            questions = json.loads(note.exam_questions)
    except:
        pass
    
    related = []
    if note.subject_id:
        related = access.visible(Note.query.filter(Note.subject_id == note.subject_id, Note.id != note.id,
                                                   Note.is_approved == True), current_user) \
            .order_by(Note.views.desc()).limit(4).all()
    return render_template('note_detail.html', note=note, is_bookmarked=is_bookmarked,
                           user_rating=user_rating, comments=comments,
                           topics=topics, questions=questions, related=related,
                           doubts=Doubt.query.filter_by(note_id=note.id).order_by(Doubt.created_at.desc()).all(),
                           ai_mode=ai_engine.mode_label())

def _note_pdf_response(note, as_attachment):
    """Generated 12-page PDF for a note; falls back to the original file."""
    try:
        data = pdf_gen.note_pdf(note)
    except Exception:
        app.logger.exception('Note PDF generation failed for note %s', note.id)
        return send_from_directory(
            os.path.join(app.config['UPLOAD_FOLDER'], 'notes'),
            note.filename, as_attachment=as_attachment)
    disposition = 'attachment' if as_attachment else 'inline'
    fname = secure_filename(note.title) or f'note-{note.id}'
    return Response(data, mimetype='application/pdf', headers={
        'Content-Disposition': f'{disposition}; filename="{fname}.pdf"'})


@app.route('/notes/<int:note_id>/download')
@login_required
@admin_excluded
def download_note(note_id):
    note = get_note(note_id)
    note.downloads += 1
    db.session.commit()
    return _note_pdf_response(note, as_attachment=True)

@app.route('/notes/<int:note_id>/view')
@login_required
@admin_excluded
def view_note_file(note_id):
    """Inline generated PDF used by the in-page reader (same permission check
    as download; does not change the download counter)."""
    note = get_note(note_id)
    return _note_pdf_response(note, as_attachment=False)

@app.route('/notes/<int:note_id>/rate', methods=['POST'])
@login_required
def rate_note(note_id):
    note = get_note(note_id)
    score = int(request.form.get('score', 0))
    if score < 1 or score > 5:
        flash('Invalid rating.', 'danger')
        return redirect(url_for('note_detail', note_id=note_id))
    
    existing = Rating.query.filter_by(note_id=note_id, user_id=current_user.id).first()
    if existing:
        existing.score = score
    else:
        rating = Rating(note_id=note_id, user_id=current_user.id, score=score)
        db.session.add(rating)
    db.session.commit()
    flash('Rating submitted!', 'success')
    return redirect(url_for('note_detail', note_id=note_id))

@app.route('/notes/<int:note_id>/bookmark', methods=['POST'])
@login_required
def toggle_bookmark(note_id):
    note = get_note(note_id)
    existing = Bookmark.query.filter_by(note_id=note_id, user_id=current_user.id).first()
    if existing:
        db.session.delete(existing)
        flash('Bookmark removed.', 'info')
    else:
        bm = Bookmark(note_id=note_id, user_id=current_user.id)
        db.session.add(bm)
        flash('Note bookmarked!', 'success')
    db.session.commit()
    return redirect(url_for('note_detail', note_id=note_id))

@app.route('/notes/<int:note_id>/comment', methods=['POST'])
@login_required
def add_comment(note_id):
    note = get_note(note_id)
    content = request.form.get('content', '').strip()
    if content:
        comment = Comment(note_id=note_id, user_id=current_user.id, content=content)
        db.session.add(comment)
        db.session.commit()
        flash('Comment added!', 'success')
    return redirect(url_for('note_detail', note_id=note_id))

@app.route('/bookmarks')
@login_required
def my_bookmarks():
    bookmarks = Bookmark.query.filter_by(user_id=current_user.id).order_by(Bookmark.created_at.desc()).all()
    bookmarks = [b for b in bookmarks if access.can_view(b.note, current_user)]
    return render_template('bookmarks.html', bookmarks=bookmarks)

# ==================== ASSIGNMENTS ====================

@app.route('/assignments')
@login_required
@admin_excluded
def assignments_list():
    if current_user.role == 'faculty' or current_user.role == 'admin':
        if current_user.role == 'admin':
            assignments = Assignment.query.order_by(Assignment.deadline.desc()).all()
        else:
            assignments = Assignment.query.filter_by(creator_id=current_user.id).order_by(Assignment.deadline.desc()).all()
    else:
        assignments = Assignment.query.filter(
            or_(Assignment.branch == current_user.branch, Assignment.branch == None),
            or_(Assignment.semester == current_user.semester, Assignment.semester == None)
        ).order_by(Assignment.deadline.asc()).all()
    
    # Get submission status for students
    submitted_ids = set()
    if current_user.role == 'student':
        submitted_ids = {s.assignment_id for s in Submission.query.filter_by(student_id=current_user.id).all()}
    
    return render_template('assignments_list.html', assignments=assignments, submitted_ids=submitted_ids)

@app.route('/assignments/create', methods=['GET', 'POST'])
@login_required
@admin_excluded
@role_required('faculty')
def create_assignment():
    subjects = access.visible_subjects(current_user).order_by(Subject.name).all()
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        description = request.form.get('description', '')
        subject_id = request.form.get('subject_id')
        branch = request.form.get('branch', '')
        semester = request.form.get('semester') or None
        deadline_str = request.form.get('deadline')
        max_marks = request.form.get('max_marks', 10)
        file = request.files.get('file')
        
        if not title or not deadline_str:
            flash('Title and deadline are required.', 'danger')
            return render_template('create_assignment.html', subjects=subjects)
        
        try:
            deadline = datetime.strptime(deadline_str, '%Y-%m-%dT%H:%M')
        except:
            flash('Invalid deadline format.', 'danger')
            return render_template('create_assignment.html', subjects=subjects)
        
        attachment_name = None
        if file and file.filename and allowed_file(file.filename):
            filename = secure_filename(file.filename)
            timestamp = tzutil.timestamp_name()
            attachment_name = f"{timestamp}_{filename}"
            file.save(os.path.join(app.config['UPLOAD_FOLDER'], 'assignments', attachment_name))
        
        assignment = Assignment(
            title=title, description=description,
            subject_id=int(subject_id) if subject_id else None,
            creator_id=current_user.id, branch=branch,
            semester=int(semester) if semester else None,
            deadline=deadline, max_marks=int(max_marks),
            attachment=attachment_name
        )
        db.session.add(assignment)
        db.session.commit()
        
        # Notify students
        students = User.query.filter_by(role='student')
        if branch:
            students = students.filter_by(branch=branch)
        if semester:
            students = students.filter_by(semester=int(semester))
        for s in students.all():
            create_notification(s.id, f'New Assignment: {title}',
                                f'Deadline: {tzutil.format_wall(deadline, "%d %b %Y, %I:%M %p")}',
                                url_for('assignment_detail', assignment_id=assignment.id))
        
        flash('Assignment created successfully!', 'success')
        return redirect(url_for('assignment_detail', assignment_id=assignment.id))
    
    return render_template('create_assignment.html', subjects=subjects)

@app.route('/assignments/<int:assignment_id>')
@login_required
@admin_excluded
def assignment_detail(assignment_id):
    assignment = db.session.get(Assignment, assignment_id) or abort(404)
    submission = None
    if current_user.role == 'student':
        submission = Submission.query.filter_by(
            assignment_id=assignment_id, student_id=current_user.id
        ).first()
    
    submissions = []
    if current_user.role in ['faculty', 'admin'] and (
        current_user.role == 'admin' or assignment.creator_id == current_user.id
    ):
        submissions = Submission.query.filter_by(assignment_id=assignment_id).all()
    
    return render_template('assignment_detail.html', assignment=assignment,
                           submission=submission, submissions=submissions)

@app.route('/assignments/<int:assignment_id>/submit', methods=['POST'])
@login_required
@role_required('student')
def submit_assignment(assignment_id):
    assignment = db.session.get(Assignment, assignment_id) or abort(404)
    
    if assignment.is_past_deadline:
        flash('Deadline has passed. Submissions are closed.', 'danger')
        return redirect(url_for('assignment_detail', assignment_id=assignment_id))
    
    existing = Submission.query.filter_by(
        assignment_id=assignment_id, student_id=current_user.id
    ).first()
    if existing:
        flash('You have already submitted this assignment.', 'warning')
        return redirect(url_for('assignment_detail', assignment_id=assignment_id))
    
    file = request.files.get('file')
    if not file or file.filename == '':
        flash('Please select a file to submit.', 'danger')
        return redirect(url_for('assignment_detail', assignment_id=assignment_id))
    
    if not allowed_file(file.filename):
        flash('Invalid file type.', 'danger')
        return redirect(url_for('assignment_detail', assignment_id=assignment_id))
    
    filename = secure_filename(file.filename)
    timestamp = tzutil.timestamp_name()
    unique_name = f"{timestamp}_{current_user.username}_{filename}"
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], 'submissions', unique_name)
    file.save(filepath)
    
    is_late = tzutil.local_naive_now() > assignment.deadline
    submission = Submission(
        assignment_id=assignment_id, student_id=current_user.id,
        filename=unique_name, is_late=is_late,
        status='late' if is_late else 'submitted'
    )
    db.session.add(submission)
    db.session.commit()
    
    create_notification(assignment.creator_id, 'New Submission',
                        f'{current_user.full_name} submitted: {assignment.title}',
                        url_for('assignment_detail', assignment_id=assignment_id))
    
    flash('Assignment submitted successfully!', 'success')
    return redirect(url_for('assignment_detail', assignment_id=assignment_id))

@app.route('/assignments/submission/<int:sub_id>/grade', methods=['POST'])
@login_required
@role_required('faculty', 'admin')
def grade_submission(sub_id):
    submission = db.session.get(Submission, sub_id) or abort(404)
    marks = request.form.get('marks')
    feedback = request.form.get('feedback', '')
    
    try:
        submission.marks = float(marks)
        submission.feedback = feedback
        submission.status = 'graded'
        db.session.commit()
        
        create_notification(submission.student_id, 'Assignment Graded',
                            f'Your submission for "{submission.assignment.title}" has been graded.',
                            url_for('assignment_detail', assignment_id=submission.assignment_id))
        flash('Submission graded!', 'success')
    except:
        flash('Invalid marks value.', 'danger')
    
    return redirect(url_for('assignment_detail', assignment_id=submission.assignment_id))

@app.route('/assignments/<int:assignment_id>/attachment.pdf')
@login_required
@admin_excluded
def download_assignment_pdf(assignment_id):
    """Generated 10-page assignment brief PDF (brief, tasks, rubric, checklist)."""
    assignment = db.session.get(Assignment, assignment_id) or abort(404)
    try:
        data = pdf_gen.assignment_pdf(assignment)
    except Exception:
        app.logger.exception('Assignment PDF generation failed for %s', assignment_id)
        if assignment.attachment:
            return send_from_directory(
                os.path.join(app.config['UPLOAD_FOLDER'], 'assignments'),
                assignment.attachment, as_attachment=True)
        abort(500)
    fname = secure_filename(assignment.title) or f'assignment-{assignment.id}'
    return Response(data, mimetype='application/pdf', headers={
        'Content-Disposition': f'attachment; filename="{fname}.pdf"'})


@app.route('/download/submission/<int:sub_id>')
@login_required
def download_submission(sub_id):
    submission = db.session.get(Submission, sub_id) or abort(404)
    # Only faculty of that assignment or the student themselves
    if current_user.role == 'student' and submission.student_id != current_user.id:
        abort(403)
    if current_user.role == 'faculty' and submission.assignment.creator_id != current_user.id:
        abort(403)
    return send_from_directory(
        os.path.join(app.config['UPLOAD_FOLDER'], 'submissions'),
        submission.filename, as_attachment=True
    )

# ==================== ANNOUNCEMENTS ====================

@app.route('/announcements')
@login_required
def announcements_list():
    query = Announcement.query
    if current_user.role == 'student':
        query = query.filter(
            or_(Announcement.target_role == 'all', Announcement.target_role == 'student'),
            or_(Announcement.branch == current_user.branch, Announcement.branch == None)
        )
    announcements = query.order_by(Announcement.created_at.desc()).all()
    return render_template('announcements.html', announcements=announcements)

@app.route('/announcements/create', methods=['GET', 'POST'])
@login_required
@role_required('faculty', 'admin')
def create_announcement():
    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        content = request.form.get('content', '').strip()
        target_role = request.form.get('target_role', 'all')
        branch = request.form.get('branch', '') or None
        semester = request.form.get('semester') or None
        is_important = request.form.get('is_important') == 'on'
        
        if not title or not content:
            flash('Title and content required.', 'danger')
            return render_template('create_announcement.html')
        
        ann = Announcement(
            title=title, content=content, author_id=current_user.id,
            target_role=target_role, branch=branch,
            semester=int(semester) if semester else None,
            is_important=is_important
        )
        db.session.add(ann)
        db.session.commit()
        
        # Notify relevant users
        users = User.query
        if target_role != 'all':
            users = users.filter_by(role=target_role)
        if branch:
            users = users.filter_by(branch=branch)
        for u in users.all():
            create_notification(u.id, f'Announcement: {title}', content[:100],
                                url_for('announcements_list'))
        
        flash('Announcement published!', 'success')
        return redirect(url_for('announcements_list'))
    
    return render_template('create_announcement.html')

# ==================== ANALYTICS ====================

@app.route('/analytics')
@login_required
@role_required('faculty', 'admin')
def analytics():
    """Engagement analytics. Admin sees the whole campus; faculty see their
    own notes/assignments plus class-wide student activity, so the page
    always shows real work: views, submissions, grades, quizzes, focus
    time, doubts and a recent-activity feed (times shown in IST)."""
    is_admin = current_user.role == 'admin'
    notes = Note.query.all() if is_admin else Note.query.filter_by(
        uploader_id=current_user.id).all()
    notes = sorted(notes, key=lambda n: n.views or 0, reverse=True)
    total_views = sum(n.views or 0 for n in notes)
    total_downloads = sum(n.downloads or 0 for n in notes)
    note_data = [{'title': n.title[:30], 'views': n.views or 0,
                  'downloads': n.downloads or 0} for n in notes[:10]]

    assignments = (Assignment.query.all() if is_admin else
                   Assignment.query.filter_by(creator_id=current_user.id).all())
    assignment_stats = []
    for a in sorted(assignments, key=lambda x: x.submissions.count(), reverse=True)[:10]:
        assignment_stats.append({
            'title': a.title[:30],
            'submissions': a.submissions.count(),
            'graded': a.submissions.filter_by(status='graded').count(),
        })

    # Campus-wide activity (visible to admin and faculty).
    submissions = Submission.query.all()
    graded = [s for s in submissions if s.status == 'graded' and s.marks is not None]
    quiz_attempts = QuizAttempt.query.all()
    focus_rows = FocusSession.query.all()
    doubts = Doubt.query.all()
    kpis = {
        'students': User.query.filter_by(role='student').count(),
        'faculty': User.query.filter_by(role='faculty').count(),
        'notes': len(notes),
        'views': total_views,
        'downloads': total_downloads,
        'assignments': len(assignments),
        'submissions': len(submissions),
        'graded': len(graded),
        'avg_marks_pct': round(100 * sum(
            s.marks / s.assignment.max_marks for s in graded
            if s.assignment and s.assignment.max_marks) / len(graded)) if graded else 0,
        'quiz_attempts': len(quiz_attempts),
        'quiz_avg': round(100 * sum(a.score for a in quiz_attempts)
                          / max(1, sum(a.total for a in quiz_attempts))) if quiz_attempts else 0,
        'focus_hours': round(sum(r.minutes for r in focus_rows) / 60, 1),
        'doubts': len(doubts),
        'doubts_resolved': sum(1 for d in doubts if d.is_resolved),
        'papers': PreviousPaper.query.count(),
        'important_topics': ImportantQuestion.query.count(),
        'bookmarks': Bookmark.query.count(),
        'ratings': Rating.query.count(),
    }

    # Subject-wise activity: notes + views + submissions per subject
    # (top 12 so the chart stays readable as branches grow).
    subject_data = []
    for sub in Subject.query.order_by(Subject.name).all():
        sub_notes = [n for n in Note.query.filter_by(subject_id=sub.id).all()]
        sub_assignments = Assignment.query.filter_by(subject_id=sub.id).all()
        subject_data.append({
            'title': (sub.code or sub.name)[:18],
            'notes': len(sub_notes),
            'views': sum(n.views or 0 for n in sub_notes),
            'submissions': sum(a.submissions.count() for a in sub_assignments),
        })
    subject_data.sort(key=lambda s: s['views'] + s['submissions'], reverse=True)
    subject_data = subject_data[:12]

    # Branch-wise activity: every branch's people and work at a glance.
    branch_data = []
    for branch in catalog.branch_names():
        b_notes = Note.query.filter_by(branch=branch).all()
        b_assignments = Assignment.query.filter_by(branch=branch).all()
        branch_data.append({
            'branch': branch,
            'students': User.query.filter_by(role='student', branch=branch).count(),
            'faculty': User.query.filter_by(role='faculty', branch=branch).count(),
            'subjects': Subject.query.filter_by(branch=branch).count(),
            'notes': len(b_notes),
            'views': sum(n.views or 0 for n in b_notes),
            'submissions': sum(a.submissions.count() for a in b_assignments),
            'doubts': sum(1 for d in doubts if d.note and d.note.branch == branch),
        })

    # Activity over the last 14 days (IST calendar days).
    today = tzutil.local_today()
    days = [today - timedelta(days=i) for i in range(13, -1, -1)]
    def per_day(rows, attr='created_at'):
        counts = {d: 0 for d in days}
        for r in rows:
            d = tzutil.local_date_of(getattr(r, attr))
            if d in counts:
                counts[d] += 1
        return [counts[d] for d in days]
    activity_data = {
        'labels': [d.strftime('%d %b') for d in days],
        'submissions': per_day(submissions, 'submitted_at'),
        'quizzes': per_day(quiz_attempts),
        'focus': per_day(focus_rows),
        'doubts': per_day(doubts),
    }

    # Recent activity feed.
    feed = []
    for s in sorted(submissions, key=lambda x: x.submitted_at or datetime.min, reverse=True)[:5]:
        feed.append({'when': s.submitted_at, 'icon': 'bi-clipboard2-check',
                     'text': f'{s.student.full_name if s.student else "A student"} submitted '
                             f'"{s.assignment.title if s.assignment else "an assignment"}"'
                             + (f' — graded {s.marks:g}/{s.assignment.max_marks}'
                                if s.status == 'graded' and s.marks is not None and s.assignment else '')})
    for n in sorted(Note.query.all(), key=lambda x: x.created_at or datetime.min, reverse=True)[:4]:
        feed.append({'when': n.created_at, 'icon': 'bi-cloud-arrow-up',
                     'text': f'{n.uploader.full_name if n.uploader else "Faculty"} uploaded "{n.title}" '
                             f'({n.views or 0} views, {n.downloads or 0} downloads)'})
    for d in sorted(doubts, key=lambda x: x.created_at or datetime.min, reverse=True)[:3]:
        feed.append({'when': d.created_at, 'icon': 'bi-question-circle',
                     'text': f'{d.author.full_name if d.author else "A student"} asked a doubt: '
                             f'"{d.body[:70]}…"'
                             + (' (resolved)' if d.is_resolved else '')})
    for a in Announcement.query.order_by(Announcement.created_at.desc()).limit(3).all():
        feed.append({'when': a.created_at, 'icon': 'bi-megaphone',
                     'text': f'Announcement: {a.title}'})
    feed.sort(key=lambda x: x['when'] or datetime.min, reverse=True)

    return render_template('analytics.html', total_views=total_views,
                           total_downloads=total_downloads, note_data=note_data,
                           assignment_stats=assignment_stats, notes_count=len(notes),
                           kpis=kpis, subject_data=subject_data,
                           branch_data=branch_data,
                           activity_data=activity_data, feed=feed[:10])

# ==================== NOTIFICATIONS ====================

@app.route('/notifications')
@login_required
def notifications():
    notifs = Notification.query.filter_by(user_id=current_user.id).order_by(
        Notification.created_at.desc()
    ).limit(50).all()
    # Mark all as read
    for n in notifs:
        n.is_read = True
    db.session.commit()
    return render_template('notifications.html', notifications=notifs)

# ==================== ADMIN ====================

# ==================== PROFILE ====================

@app.route('/profile')
@login_required
def profile():
    return render_template('profile.html')

@app.route('/profile/edit', methods=['GET', 'POST'])
@login_required
def edit_profile():
    if request.method == 'POST':
        current_user.full_name = request.form.get('full_name', current_user.full_name).strip()
        current_user.branch = request.form.get('branch', current_user.branch)
        semester = request.form.get('semester')
        if semester:
            current_user.semester = int(semester)
        new_pass = request.form.get('new_password')
        if new_pass:
            current_user.set_password(new_pass)
        db.session.commit()
        flash('Profile updated!', 'success')
        return redirect(url_for('profile'))
    return render_template('edit_profile.html')


# ==================== TEMPLATE CONTEXT ====================

@app.context_processor
def inject_globals():
    unread = 0
    if current_user.is_authenticated:
        unread = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
    due = 0
    if current_user.is_authenticated and current_user.role == 'student':
        from models import FlashcardReview
        due = FlashcardReview.query.filter(FlashcardReview.user_id == current_user.id,
                                           FlashcardReview.due_date <= tzutil.local_today()).count()
    return {'unread_count': unread, 'ai_mode_label': ai_engine.mode_label(), 'due_cards': due}

# ==================== AI FEATURES ====================

def _cached(note, kind, builder):
    """Cache generated flashcards/quizzes per note version (avoids repeat LLM calls)."""
    return ai_engine.cached((note.id, kind, str(note.updated_at), ai_engine.llm_available()), builder)

def _note_or_404(note_id):
    note = db.session.get(Note, note_id) or abort(404)
    if not access.can_view(note, current_user):
        abort(404)
    return note

@app.route('/ai-tools')
@login_required
@admin_excluded
def ai_tools():
    notes = access.visible(Note.query.filter_by(is_approved=True), current_user).order_by(Note.title).all()
    return render_template('ai_tools.html', notes=notes)

@app.route('/api/notes/<int:note_id>/chat', methods=['POST'])
@login_required
@admin_api_excluded
def api_note_chat(note_id):
    note = _note_or_404(note_id)
    data = request.get_json(silent=True) or {}
    return jsonify(ai_engine.answer_question(note.extracted_text, data.get('question'),
                                             note.title, data.get('history')))

@app.route('/api/notes/<int:note_id>/flashcards')
@login_required
@admin_api_excluded
def api_note_flashcards(note_id):
    note = _note_or_404(note_id)
    return jsonify(_cached(note, 'cards', lambda: ai_engine.generate_flashcards(note.extracted_text)))

@app.route('/api/notes/<int:note_id>/quiz')
@login_required
@admin_api_excluded
def api_note_quiz(note_id):
    note = _note_or_404(note_id)
    return jsonify(_cached(note, 'quiz', lambda: ai_engine.generate_quiz(note.extracted_text)))

@app.route('/api/notes/<int:note_id>/quiz/submit', methods=['POST'])
@login_required
@admin_api_excluded
def api_quiz_submit(note_id):
    note = _note_or_404(note_id)
    data = request.get_json(silent=True) or {}
    try:
        score, total = int(data.get('score')), int(data.get('total'))
    except (TypeError, ValueError):
        return jsonify({'error': 'Invalid score'}), 400
    if not (0 <= score <= total <= 20 and total > 0):
        return jsonify({'error': 'Invalid score'}), 400
    db.session.add(QuizAttempt(user_id=current_user.id, note_id=note.id, score=score, total=total))
    for r in (data.get('results') or [])[:20]:
        topic = str(r.get('topic') or '').strip()[:120]
        if topic:
            db.session.add(QuizAnswer(user_id=current_user.id, note_id=note.id, topic=topic,
                                      correct=bool(r.get('correct'))))
    db.session.commit()
    return jsonify({'xp': score * 10, 'stats': study_stats(current_user)})

@app.route('/api/notes/<int:note_id>/text')
@login_required
@admin_api_excluded
def api_note_text(note_id):
    note = _note_or_404(note_id)
    return jsonify({'text': (note.extracted_text or '')[:10000], 'title': note.title})

@app.route('/api/ai/text', methods=['POST'])
@login_required
@admin_api_excluded
def api_ai_text():
    data = request.get_json(silent=True) or {}
    result = ai_engine.run_text_tool(data.get('mode'), data.get('text'), allow_llm=True)
    return jsonify(result), (400 if 'error' in result else 200)

@app.route('/api/ai/demo', methods=['POST'])
def api_ai_demo():
    """Public landing-page demo: offline engine only, so it costs nothing and needs no login."""
    data = request.get_json(silent=True) or {}
    result = ai_engine.run_text_tool(data.get('mode'), (data.get('text') or '')[:4000], allow_llm=False)
    return jsonify(result), (400 if 'error' in result else 200)

@app.route('/api/assistant', methods=['POST'])
@login_required
def api_assistant():
    # Chatbot is a student/faculty feature; admin manages AI settings instead.
    if current_user.role == 'admin':
        return jsonify({'error': 'The AI chatbot is available for students and faculty.'}), 403
    data = request.get_json(silent=True) or {}
    q = access.visible(Note.query.filter_by(is_approved=True), current_user)
    if current_user.role == 'student' and current_user.branch:
        q = q.filter(or_(Note.branch == current_user.branch, Note.branch == None, Note.branch == ''))
    notes = []
    for n in q.order_by(Note.views.desc()).limit(60).all():
        try:
            topics = ' '.join(json.loads(n.important_topics)) if n.important_topics else ''
        except ValueError:
            topics = ''
        notes.append({'id': n.id, 'title': n.title, 'text': n.extracted_text or '',
                      'subject': n.subject.name if n.subject else '', 'topics': topics})
    return jsonify(ai_engine.campus_assistant(data.get('question'), notes, data.get('history')))

@app.route('/notes/<int:note_id>/study-kit.md')
@login_required
@admin_excluded
def download_study_kit(note_id):
    note = _note_or_404(note_id)
    try:
        topics = json.loads(note.important_topics) if note.important_topics else []
        questions = json.loads(note.exam_questions) if note.exam_questions else {}
    except ValueError:
        topics, questions = [], {}
    cards = _cached(note, 'cards', lambda: ai_engine.generate_flashcards(note.extracted_text))['cards']
    md = ai_engine.study_kit_markdown(note, topics, questions, cards)
    fname = secure_filename(note.title) or 'study-kit'
    return Response(md, mimetype='text/markdown',
                    headers={'Content-Disposition': f'attachment; filename="{fname}-study-kit.md"'})

# ==================== STUDY PROGRESS / SEARCH ====================

def study_stats(user):
    attempts = QuizAttempt.query.filter_by(user_id=user.id).order_by(QuizAttempt.created_at.desc()).all()
    xp = sum(a.score for a in attempts) * 10
    pct = round(100 * sum(a.score for a in attempts) / max(1, sum(a.total for a in attempts)))
    days = {tzutil.local_date_of(a.created_at) for a in attempts}  # created_at is UTC
    streak, day = 0, tzutil.local_today()
    if day not in days:
        day -= timedelta(days=1)
    while day in days:
        streak += 1
        day -= timedelta(days=1)
    return {'quizzes': len(attempts), 'xp': xp, 'avg': pct if attempts else 0, 'streak': streak,
            'level': xp // 100 + 1, 'level_progress': xp % 100}

def leaderboard(limit=5):
    rows = db.session.query(User.full_name, func.sum(QuizAttempt.score).label('s')) \
        .join(QuizAttempt, QuizAttempt.user_id == User.id).group_by(User.id) \
        .order_by(func.sum(QuizAttempt.score).desc()).limit(limit).all()
    return [{'name': r[0], 'xp': int(r[1]) * 10} for r in rows]

@app.route('/api/search')
@login_required
def api_search():
    q = (request.args.get('q') or '').strip()
    if len(q) < 2:
        return jsonify({'results': []})
    like = f'%{q}%'
    results = []
    if current_user.role == 'admin':
        return jsonify({'results': results})  # notes/assignments are faculty/student areas
    note_q = access.visible(Note.query.outerjoin(Subject).filter(Note.is_approved == True, or_(
        Note.title.ilike(like), Note.description.ilike(like), Subject.name.ilike(like))), current_user)
    for n in note_q.limit(6):
        results.append({'type': 'Note', 'title': n.title, 'sub': n.subject.name if n.subject else n.file_type.upper(),
                        'url': url_for('note_detail', note_id=n.id), 'icon': 'bi-file-earmark-text'})
    for a in Assignment.query.filter(Assignment.title.ilike(like)).limit(4):
        results.append({'type': 'Assignment', 'title': a.title, 'sub': 'Due ' + tzutil.format_wall(a.deadline, '%d %b'),
                        'url': url_for('assignment_detail', assignment_id=a.id), 'icon': 'bi-clipboard-check'})
    return jsonify({'results': results})

@app.route('/notes/<int:note_id>/delete', methods=['POST'])
@login_required
@role_required('faculty', 'admin')
def delete_note(note_id):
    """Permanently delete a note, its uploaded file and everything attached to it."""
    from models import FlashcardReview
    note = db.session.get(Note, note_id) or abort(404)
    if current_user.role != 'admin' and note.uploader_id != current_user.id:
        abort(403)
    title, filename = note.title, note.filename
    # rows that reference the note but have no cascade configured
    for model in (QuizAttempt, QuizAnswer, FlashcardReview):
        model.query.filter_by(note_id=note.id).delete(synchronize_session=False)
    db.session.delete(note)          # ratings, bookmarks, comments, doubts cascade automatically
    db.session.commit()
    if filename:
        try:
            os.remove(os.path.join(app.config['UPLOAD_FOLDER'], 'notes', filename))
        except OSError:
            pass
    flash(f'"{title}" was deleted.', 'success')
    return redirect(url_for('notes_list'))

@app.route('/notes/<int:note_id>/expiry', methods=['POST'])
@login_required
@role_required('faculty', 'admin')
def set_note_expiry(note_id):
    note = db.session.get(Note, note_id) or abort(404)
    if current_user.role != 'admin' and note.uploader_id != current_user.id:
        abort(403)
    action = request.form.get('action', 'set')
    if action == 'expire_now':
        note.expires_at = access.now()
        flash('The note is now hidden from students. You can bring it back by setting a new time.', 'info')
    else:
        when, err = access.parse_expiry(request.form.get('expiry'), request.form.get('expiry_custom'))
        if err:
            flash(err, 'danger')
            return redirect(url_for('note_detail', note_id=note.id))
        was_hidden = note.is_expired
        note.expires_at = when
        flash('Note is now permanent.' if when is None else
              f'Students can see this note until {tzutil.format_wall(when)}.', 'success')
        if when and was_hidden:
            db.session.commit()
            notify_note_audience(note)
    db.session.commit()
    return redirect(url_for('note_detail', note_id=note.id))

@app.route('/admin/backup-now', methods=['POST'])
@login_required
@role_required('admin')
def admin_backup_now():
    """Manual Neon snapshot of the SQLite DB (admin only). Also available
    as a CLI: python backup.py backup"""
    if not backup.enabled():
        return jsonify(ok=False, error='NEON_DATABASE_URL is not set; '
                       'Neon backup is disabled'), 400
    result = backup.backup_now(app.config['SQLITE_DB_PATH'])
    return jsonify(result), (200 if result.get('ok') else 502)


@app.route('/admin/backup-status')
@login_required
@role_required('admin')
def admin_backup_status():
    return jsonify(backup.status())


# ==================== INIT DB ====================

def ensure_schema():
    """Small, safe upgrade step for databases created by an older version."""
    from sqlalchemy import inspect, text
    cols = {c['name'] for c in inspect(db.engine).get_columns('notes')}
    if 'expires_at' not in cols:
        db.session.execute(text('ALTER TABLE notes ADD COLUMN expires_at DATETIME'))
    # notifications that pointed at the removed study-group pages would now be dead links
    db.session.execute(text("DELETE FROM notifications WHERE link LIKE '%study-groups%'"))
    db.session.commit()


def init_db():
    # Ensure folders exist before touching the database
    os.makedirs(os.path.join(os.path.dirname(__file__), 'instance'), exist_ok=True)
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'notes'), exist_ok=True)
    os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'assignments'), exist_ok=True)
    os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'submissions'), exist_ok=True)
    
    # Restore BEFORE create_all/demo_seed: if this host wiped the SQLite
    # file (fresh/empty/missing) and Neon holds a snapshot, bring the real
    # data back first. demo_seed below is idempotent/keyed, so it then only
    # fills in what is missing and never overwrites restored data.
    # No-op when NEON_DATABASE_URL/BACKUP_DATABASE_URL is not set.
    restore = backup.restore_if_needed(app.config['SQLITE_DB_PATH'])

    with app.app_context():
        db.create_all()
        ensure_schema()
        catalog.seed_branches()
        catalog.remove_computer_science_branch()
        
        # Create default admin if not exists
        if not User.query.filter_by(username='admin').first():
            admin = User(username='admin', email='admin@campusnotes.edu',
                         full_name='System Administrator', role='admin')
            admin.set_password('admin123')
            db.session.add(admin)
        
        # Sample faculty
        if not User.query.filter_by(username='faculty1').first():
            fac = User(username='faculty1', email='faculty1@campusnotes.edu',
                       full_name='Dr. Priya Sharma', role='faculty',
                       branch='MCA')
            fac.set_password('faculty123')
            db.session.add(fac)
        
        # Sample student
        if not User.query.filter_by(username='student1').first():
            stu = User(username='student1', email='student1@campusnotes.edu',
                       full_name='Rohistan Pinto', role='student',
                       branch='MCA', semester=3)
            stu.set_password('student123')
            db.session.add(stu)
        
        if not User.query.filter_by(username='student2').first():
            stu2 = User(username='student2', email='student2@campusnotes.edu',
                        full_name='Winol Fernandes', role='student',
                        branch='MCA', semester=3)
            stu2.set_password('student123')
            db.session.add(stu2)
        
        # Sample subjects
        sample_subjects = [
            ('Python Programming', 'MCA301', 'MCA', 3),
            ('Database Management Systems', 'MCA302', 'MCA', 3),
            ('Web Technologies', 'MCA303', 'MCA', 3),
            ('Software Engineering', 'MCA304', 'MCA', 3),
            ('Machine Learning', 'MCA305', 'MCA', 3),
        ]
        for name, code, branch, sem in sample_subjects:
            if not Subject.query.filter_by(code=code).first():
                s = Subject(name=name, code=code, branch=branch, semester=sem)
                db.session.add(s)
        
        db.session.commit()
        # Rich demo content on every boot (idempotent, keyed inserts only),
        # so the public demo never shows empty pages after a restart.
        try:
            demo_seed.seed_demo_content(app.config['UPLOAD_FOLDER'])
        except Exception as exc:  # never let demo seeding stop the site booting
            db.session.rollback()
            print(f'[demo_seed] seeding failed, continuing without it: {exc!r}')
        # Sanitized data imported from the original project database
        # (users/subjects/notes/assignment/real timetable), idempotent.
        try:
            imported_seed.seed_imported_content(app.config['UPLOAD_FOLDER'])
        except Exception as exc:
            db.session.rollback()
            print(f'[imported_seed] seeding failed, continuing without it: {exc!r}')
        # Rich campus activity: more students/faculty, content in every
        # section and analytics-visible work (idempotent, keyed).
        try:
            rich_seed.seed_rich_content(app.config['UPLOAD_FOLDER'])
        except Exception as exc:
            db.session.rollback()
            print(f'[rich_seed] seeding failed, continuing without it: {exc!r}')
        # Same rich treatment for IT, Electronics, Mechanical and Civil:
        # people, subjects, content in every section, analytics activity.
        try:
            branch_seed.seed_branch_content(app.config['UPLOAD_FOLDER'])
        except Exception as exc:
            db.session.rollback()
            print(f'[branch_seed] seeding failed, continuing without it: {exc!r}')
        # Final sweep: nothing may recreate the removed Computer Science
        # branch (people/content belong to MCA now).
        try:
            catalog.remove_computer_science_branch()
        except Exception as exc:
            db.session.rollback()
            print(f'[branch_migration] failed, continuing: {exc!r}')
        # Periodic Neon snapshots + one soon after boot, so a first snapshot
        # exists even before the next write. If a Neon snapshot existed but
        # restore failed onto a fresh DB, do NOT overwrite it with demo-only
        # data; write-triggered/periodic backups still keep the last 10.
        backup.start_periodic_backup(app.config['SQLITE_DB_PATH'])
        if (restore['restored'] or restore['local_state'] == 'nonempty'
                or not restore['had_snapshot']):
            backup.schedule_backup(app.config['SQLITE_DB_PATH'], delay=5)
        print("Database initialized with sample data.")
        print("Login credentials:")
        print("  Admin   -> admin / admin123")
        print("  Faculty -> faculty1 / faculty123")
        print("  Student -> student1 / student123")
        print("  Student -> student2 / student123")

if __name__ == '__main__':
    init_db()
    app.run(debug=True, host='0.0.0.0', port=5000)
