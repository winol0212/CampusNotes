from datetime import datetime

import tzutil
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()

class User(UserMixin, db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    role = db.Column(db.String(20), nullable=False, default='student')  # admin, faculty, student
    branch = db.Column(db.String(50))
    semester = db.Column(db.Integer)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=tzutil.utc_naive_now)
    profile_pic = db.Column(db.String(200), default='default.png')
    
    # Relationships
    notes = db.relationship('Note', backref='uploader', lazy='dynamic')
    assignments = db.relationship('Assignment', backref='creator', lazy='dynamic')
    submissions = db.relationship('Submission', backref='student', lazy='dynamic')
    ratings = db.relationship('Rating', backref='user', lazy='dynamic')
    bookmarks = db.relationship('Bookmark', backref='user', lazy='dynamic')
    comments = db.relationship('Comment', backref='user', lazy='dynamic')
    notifications = db.relationship('Notification', backref='user', lazy='dynamic')
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def __repr__(self):
        return f'<User {self.username}>'

class Subject(db.Model):
    __tablename__ = 'subjects'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    code = db.Column(db.String(20), unique=True)
    branch = db.Column(db.String(50))
    semester = db.Column(db.Integer)
    description = db.Column(db.Text)
    
    notes = db.relationship('Note', backref='subject', lazy='dynamic')
    assignments = db.relationship('Assignment', backref='subject', lazy='dynamic')

    @property
    def label(self):
        """Readable name for dropdowns, e.g. 'DBMS (MCA, Sem 3)'. Common subjects have no branch."""
        extra = ', '.join(x for x in (self.branch, f'Sem {self.semester}' if self.semester else '') if x)
        return f'{self.name} ({extra})' if extra else self.name

    @property
    def teachers(self):
        return [l.user for l in self.faculty_links if l.user and l.user.is_active]

class Note(db.Model):
    __tablename__ = 'notes'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    filename = db.Column(db.String(255), nullable=False)
    file_type = db.Column(db.String(20))
    file_size = db.Column(db.Integer)
    unit = db.Column(db.String(50))
    subject_id = db.Column(db.Integer, db.ForeignKey('subjects.id'))
    uploader_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    branch = db.Column(db.String(50))
    semester = db.Column(db.Integer)
    views = db.Column(db.Integer, default=0)
    downloads = db.Column(db.Integer, default=0)
    is_approved = db.Column(db.Boolean, default=True)
    extracted_text = db.Column(db.Text)  # For AI processing
    summary = db.Column(db.Text)
    important_topics = db.Column(db.Text)  # JSON string
    exam_questions = db.Column(db.Text)  # JSON string
    expires_at = db.Column(db.DateTime, nullable=True)  # after this moment students can no longer see the note
    created_at = db.Column(db.DateTime, default=tzutil.utc_naive_now)
    updated_at = db.Column(db.DateTime, default=tzutil.utc_naive_now, onupdate=tzutil.utc_naive_now)

    @property
    def is_expired(self):
        return bool(self.expires_at and self.expires_at <= tzutil.local_naive_now())  # expires_at is local wall time

    @property
    def seconds_left(self):
        return None if not self.expires_at else int((self.expires_at - tzutil.local_naive_now()).total_seconds())
    
    ratings = db.relationship('Rating', backref='note', lazy='dynamic', cascade='all, delete-orphan')
    bookmarks = db.relationship('Bookmark', backref='note', lazy='dynamic', cascade='all, delete-orphan')
    comments = db.relationship('Comment', backref='note', lazy='dynamic', cascade='all, delete-orphan')
    
    @property
    def avg_rating(self):
        ratings = self.ratings.all()
        if not ratings:
            return 0
        return round(sum(r.score for r in ratings) / len(ratings), 1)
    
    @property
    def rating_count(self):
        return self.ratings.count()

class Assignment(db.Model):
    __tablename__ = 'assignments'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    subject_id = db.Column(db.Integer, db.ForeignKey('subjects.id'))
    creator_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    branch = db.Column(db.String(50))
    semester = db.Column(db.Integer)
    deadline = db.Column(db.DateTime, nullable=False)
    max_marks = db.Column(db.Integer, default=10)
    attachment = db.Column(db.String(255))
    created_at = db.Column(db.DateTime, default=tzutil.utc_naive_now)
    
    submissions = db.relationship('Submission', backref='assignment', lazy='dynamic', cascade='all, delete-orphan')
    
    @property
    def is_past_deadline(self):
        return tzutil.local_naive_now() > self.deadline  # deadline is local wall time

class Submission(db.Model):
    __tablename__ = 'submissions'
    id = db.Column(db.Integer, primary_key=True)
    assignment_id = db.Column(db.Integer, db.ForeignKey('assignments.id'))
    student_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    filename = db.Column(db.String(255))
    submitted_at = db.Column(db.DateTime, default=tzutil.utc_naive_now)
    status = db.Column(db.String(20), default='submitted')  # submitted, late, graded
    marks = db.Column(db.Float)
    feedback = db.Column(db.Text)
    is_late = db.Column(db.Boolean, default=False)

class Rating(db.Model):
    __tablename__ = 'ratings'
    id = db.Column(db.Integer, primary_key=True)
    note_id = db.Column(db.Integer, db.ForeignKey('notes.id'))
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    score = db.Column(db.Integer, nullable=False)  # 1-5
    created_at = db.Column(db.DateTime, default=tzutil.utc_naive_now)
    
    __table_args__ = (db.UniqueConstraint('note_id', 'user_id', name='unique_rating'),)

class Bookmark(db.Model):
    __tablename__ = 'bookmarks'
    id = db.Column(db.Integer, primary_key=True)
    note_id = db.Column(db.Integer, db.ForeignKey('notes.id'))
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=tzutil.utc_naive_now)
    
    __table_args__ = (db.UniqueConstraint('note_id', 'user_id', name='unique_bookmark'),)

class Comment(db.Model):
    __tablename__ = 'comments'
    id = db.Column(db.Integer, primary_key=True)
    note_id = db.Column(db.Integer, db.ForeignKey('notes.id'))
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=tzutil.utc_naive_now)

class Announcement(db.Model):
    __tablename__ = 'announcements'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    content = db.Column(db.Text, nullable=False)
    author_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    target_role = db.Column(db.String(20), default='all')  # all, student, faculty
    branch = db.Column(db.String(50))
    semester = db.Column(db.Integer)
    is_important = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=tzutil.utc_naive_now)
    
    author = db.relationship('User', backref='announcements')

class Notification(db.Model):
    __tablename__ = 'notifications'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    title = db.Column(db.String(200))
    message = db.Column(db.Text)
    link = db.Column(db.String(255))
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=tzutil.utc_naive_now)

class QuizAttempt(db.Model):
    """Stores each finished AI quiz so we can show XP, streaks and a leaderboard."""
    __tablename__ = 'quiz_attempts'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    note_id = db.Column(db.Integer, db.ForeignKey('notes.id'), nullable=True)
    score = db.Column(db.Integer, nullable=False)
    total = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, default=tzutil.utc_naive_now)

    user = db.relationship('User', backref=db.backref('quiz_attempts', lazy='dynamic'))
    note = db.relationship('Note', backref=db.backref('quiz_attempts', lazy='dynamic',
                                                      cascade='all, delete-orphan'))


# =====================================================================
# Exam-preparation tables (v3). All NEW tables, so existing data is safe.
# =====================================================================

class ExamSubject(db.Model):
    """One upcoming exam a student is preparing for."""
    __tablename__ = 'exam_subjects'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey('subjects.id'), nullable=True)
    name = db.Column(db.String(120), nullable=False)
    exam_date = db.Column(db.Date, nullable=False)
    difficulty = db.Column(db.Integer, default=2)          # 1 easy, 2 medium, 3 hard
    created_at = db.Column(db.DateTime, default=tzutil.utc_naive_now)

    subject = db.relationship('Subject')
    items = db.relationship('SyllabusItem', backref='exam', cascade='all, delete-orphan',
                            order_by='SyllabusItem.position')
    sessions = db.relationship('StudySession', backref='exam', cascade='all, delete-orphan')

    @property
    def progress(self):
        total = len(self.items)
        return round(100 * sum(1 for i in self.items if i.done) / total) if total else 0


class SyllabusItem(db.Model):
    __tablename__ = 'syllabus_items'
    id = db.Column(db.Integer, primary_key=True)
    exam_id = db.Column(db.Integer, db.ForeignKey('exam_subjects.id'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    done = db.Column(db.Boolean, default=False)
    position = db.Column(db.Integer, default=0)


class PlanSettings(db.Model):
    __tablename__ = 'plan_settings'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), unique=True, nullable=False)
    daily_hours = db.Column(db.Float, default=3.0)
    rest_weekday = db.Column(db.Integer, nullable=True)    # 0=Mon ... 6=Sun, None = no rest day


class StudySession(db.Model):
    """One block in the generated timetable."""
    __tablename__ = 'study_sessions'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    exam_id = db.Column(db.Integer, db.ForeignKey('exam_subjects.id'), nullable=False)
    item_id = db.Column(db.Integer, db.ForeignKey('syllabus_items.id'), nullable=True)
    date = db.Column(db.Date, nullable=False)
    minutes = db.Column(db.Integer, default=60)
    topic = db.Column(db.String(200))
    kind = db.Column(db.String(20), default='study')       # study | revision
    done = db.Column(db.Boolean, default=False)


class FlashcardReview(db.Model):
    """Spaced-repetition state for one flashcard of one student."""
    __tablename__ = 'flashcard_reviews'
    __table_args__ = (db.UniqueConstraint('user_id', 'note_id', 'card_key'),)
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    note_id = db.Column(db.Integer, db.ForeignKey('notes.id'), nullable=False)
    card_key = db.Column(db.String(24), nullable=False)
    question = db.Column(db.Text, nullable=False)
    answer = db.Column(db.Text, nullable=False)
    box = db.Column(db.Integer, default=0)
    due_date = db.Column(db.Date, nullable=False)
    reps = db.Column(db.Integer, default=0)

    note = db.relationship('Note', backref=db.backref('card_reviews', lazy='dynamic',
                                                      cascade='all, delete-orphan'))


class QuizAnswer(db.Model):
    """Per-question result, used to find focus areas."""
    __tablename__ = 'quiz_answers'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    note_id = db.Column(db.Integer, db.ForeignKey('notes.id'), nullable=True)
    topic = db.Column(db.String(120), nullable=False)
    correct = db.Column(db.Boolean, nullable=False)
    created_at = db.Column(db.DateTime, default=tzutil.utc_naive_now)

    note = db.relationship('Note', backref=db.backref('quiz_answers', lazy='dynamic',
                                                      cascade='all, delete-orphan'))


class PreviousPaper(db.Model):
    __tablename__ = 'previous_papers'
    id = db.Column(db.Integer, primary_key=True)
    subject_id = db.Column(db.Integer, db.ForeignKey('subjects.id'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    year = db.Column(db.Integer)
    exam_type = db.Column(db.String(40))                   # Mid-term, End-term, Model ...
    filename = db.Column(db.String(255), nullable=False)
    file_type = db.Column(db.String(10))
    extracted_text = db.Column(db.Text)
    uploader_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    downloads = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=tzutil.utc_naive_now)

    subject = db.relationship('Subject')
    uploader = db.relationship('User')


class ImportantQuestion(db.Model):
    """'Likely in exam' topics posted by faculty."""
    __tablename__ = 'important_questions'
    id = db.Column(db.Integer, primary_key=True)
    subject_id = db.Column(db.Integer, db.ForeignKey('subjects.id'), nullable=False)
    question = db.Column(db.Text, nullable=False)
    marks = db.Column(db.Integer)
    hint = db.Column(db.Text)
    creator_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=tzutil.utc_naive_now)

    subject = db.relationship('Subject')
    creator = db.relationship('User')
    prepared_by = db.relationship('QuestionPrep', backref='question', cascade='all, delete-orphan')


class QuestionPrep(db.Model):
    __tablename__ = 'question_prep'
    __table_args__ = (db.UniqueConstraint('user_id', 'question_id'),)
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    question_id = db.Column(db.Integer, db.ForeignKey('important_questions.id'), nullable=False)


class FocusSession(db.Model):
    __tablename__ = 'focus_sessions'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    minutes = db.Column(db.Integer, nullable=False)
    source = db.Column(db.String(10), default='timer')     # timer | manual
    created_at = db.Column(db.DateTime, default=tzutil.utc_naive_now)


class Doubt(db.Model):
    __tablename__ = 'doubts'
    id = db.Column(db.Integer, primary_key=True)
    note_id = db.Column(db.Integer, db.ForeignKey('notes.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    body = db.Column(db.Text, nullable=False)
    is_resolved = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=tzutil.utc_naive_now)

    note = db.relationship('Note', backref=db.backref('doubts', lazy='dynamic', cascade='all, delete-orphan'))
    author = db.relationship('User')
    replies = db.relationship('DoubtReply', backref='doubt', cascade='all, delete-orphan',
                              order_by='DoubtReply.created_at')


class DoubtReply(db.Model):
    __tablename__ = 'doubt_replies'
    id = db.Column(db.Integer, primary_key=True)
    doubt_id = db.Column(db.Integer, db.ForeignKey('doubts.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    body = db.Column(db.Text, nullable=False)
    is_ai = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=tzutil.utc_naive_now)

    author = db.relationship('User')


# =====================================================================
# Class timetable (v4). Posted by faculty, shown to students, with alerts.
# =====================================================================

class TimetableEntry(db.Model):
    """One period in the weekly timetable of one class (branch + semester)."""
    __tablename__ = 'timetable_entries'
    id = db.Column(db.Integer, primary_key=True)
    branch = db.Column(db.String(50), nullable=False)
    semester = db.Column(db.Integer, nullable=False)
    day = db.Column(db.Integer, nullable=False)            # 0 = Monday ... 6 = Sunday
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    subject = db.Column(db.String(120), nullable=False)
    kind = db.Column(db.String(20), default='lecture')     # lecture | lab | tutorial | other
    room = db.Column(db.String(60))
    teacher = db.Column(db.String(100))
    reminder = db.Column(db.String(255))                   # e.g. "Keep your observation ready"
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=tzutil.utc_naive_now)

    creator = db.relationship('User')


class TimetableFile(db.Model):
    """Optional official timetable document (PDF / image) attached to a class."""
    __tablename__ = 'timetable_files'
    id = db.Column(db.Integer, primary_key=True)
    branch = db.Column(db.String(50), nullable=False)
    semester = db.Column(db.Integer, nullable=False)
    title = db.Column(db.String(200))
    filename = db.Column(db.String(255), nullable=False)
    file_type = db.Column(db.String(10))
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=tzutil.utc_naive_now)

    creator = db.relationship('User')


class TimetableAlert(db.Model):
    """Remembers that a student was already alerted about a period today (no duplicates)."""
    __tablename__ = 'timetable_alerts'
    __table_args__ = (db.UniqueConstraint('user_id', 'entry_id', 'day'),)
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    entry_id = db.Column(db.Integer, db.ForeignKey('timetable_entries.id'), nullable=False)
    day = db.Column(db.Date, nullable=False)


# =====================================================================
# Admin panel (v5): managed branches + which faculty teach which subject
# =====================================================================

class Branch(db.Model):
    """A department / programme (e.g. MCA). One managed list used by every form in the app."""
    __tablename__ = 'branches'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=tzutil.utc_naive_now)


class FacultySubject(db.Model):
    """Faculty member <-> subject they teach."""
    __tablename__ = 'faculty_subjects'
    __table_args__ = (db.UniqueConstraint('user_id', 'subject_id'),)
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    subject_id = db.Column(db.Integer, db.ForeignKey('subjects.id'), nullable=False)

    user = db.relationship('User', backref=db.backref('subject_links', cascade='all, delete-orphan'))
    subject = db.relationship('Subject', backref=db.backref('faculty_links', cascade='all, delete-orphan'))


class AppSetting(db.Model):
    """Small key/value store for settings the admin changes from the web UI (e.g. the Gemini API key)."""
    __tablename__ = 'app_settings'
    key = db.Column(db.String(60), primary_key=True)
    value = db.Column(db.Text)
    updated_at = db.Column(db.DateTime, default=tzutil.utc_naive_now, onupdate=tzutil.utc_naive_now)
