"""
Who can see which note
======================
One place for the "disappearing notes" rule so that every page, download and AI
endpoint treats expired notes the same way:

  * Faculty and admins always see their notes (expired ones are marked "Expired"
    and can be extended or made permanent).
  * Students only see notes that are approved AND not expired.

Expiry times are stored as naive *app-local wall* times (Asia/Kolkata by
default, see tzutil.py) so "1 hour from now" and a custom date/time mean what
the faculty member sees on their own clock, even though Render runs in UTC.
"""
import re
from datetime import datetime, timedelta

from sqlalchemy import or_, and_

from models import Note, Subject
import tzutil

# (value, label) pairs for the "how long should this note stay visible" selector
EXPIRY_CHOICES = [
    ('never', 'Never expires (stays until I remove it)'),
    ('1h', '1 hour'), ('3h', '3 hours'), ('6h', '6 hours'), ('12h', '12 hours'),
    ('1d', '1 day'), ('2d', '2 days'), ('3d', '3 days'),
    ('7d', '1 week'), ('14d', '2 weeks'), ('30d', '30 days'),
    ('custom', 'Pick an exact date & time…'),
]


def now():
    """Current app-local wall time (expiry values are local wall times)."""
    return tzutil.local_naive_now()


def is_staff(user):
    return bool(user and user.is_authenticated and user.role in ('faculty', 'admin'))


def live_clause():
    """SQL condition: the note has no expiry or its expiry is still in the future."""
    return or_(Note.expires_at.is_(None), Note.expires_at > now())


def _student_filters(user):
    """SQL conditions: the note is for the student's own branch and semester."""
    conds = [live_clause()]
    if user.branch:
        conds.append(or_(Note.branch.is_(None), Note.branch == '', Note.branch == user.branch))
    if user.semester:
        sem_subjects = [i for (i,) in Subject.query.with_entities(Subject.id).filter(
            or_(Subject.semester == user.semester, Subject.semester.is_(None))).all()]
        conds.append(or_(
            Note.semester == user.semester,
            and_(Note.semester.is_(None),
                 or_(Note.subject_id.is_(None), Note.subject_id.in_(sem_subjects)))))
    return conds


def can_view(note, user):
    """
    admin   -> every note
    faculty -> only the notes they uploaded themselves
    student -> approved, not expired, and only for their own branch and semester
    """
    if not (user and user.is_authenticated):
        return False
    if user.role == 'admin':
        return True
    if user.role == 'faculty':
        return note.uploader_id == user.id
    if not (note.is_approved and not note.is_expired):
        return False
    if user.branch and note.branch and note.branch != user.branch:
        return False
    if user.semester:
        sem = note.semester or (note.subject.semester if note.subject else None)
        if sem and sem != user.semester:
            return False
    return True


def visible(query, user):
    """Restrict a Note query to what `user` may see (see can_view for the rules)."""
    if user is None or not user.is_authenticated:
        return query.filter(live_clause())
    if user.role == 'admin':
        return query
    if user.role == 'faculty':
        return query.filter(Note.uploader_id == user.id)
    return query.filter(*_student_filters(user))


def visible_subjects(user):
    """Subjects a user may pick or filter by: faculty -> the ones they teach, students -> their semester."""
    from models import FacultySubject
    q = Subject.query
    if user.role == 'faculty':
        return q.join(FacultySubject, FacultySubject.subject_id == Subject.id).filter(FacultySubject.user_id == user.id)
    if user.role == 'student':
        if user.branch:
            q = q.filter(or_(Subject.branch.is_(None), Subject.branch == '', Subject.branch == user.branch))
        if user.semester:
            q = q.filter(or_(Subject.semester == user.semester, Subject.semester.is_(None)))
    return q


def parse_expiry(choice, custom_value=None):
    """
    Turn the form selection into a datetime (or None = never).
    Returns (expires_at, error_message). A choice is REQUIRED.
    """
    choice = (choice or '').strip()
    if not choice:
        return None, 'Please choose how long this note should stay visible to students.'
    if choice == 'never':
        return None, None
    if choice == 'custom':
        try:
            when = datetime.strptime((custom_value or '').strip(), '%Y-%m-%dT%H:%M')
        except ValueError:
            return None, 'Pick a valid date and time for the expiry.'
        if when <= now():
            return None, 'The expiry must be in the future.'
        return when, None
    m = re.fullmatch(r'(\d{1,3})([hd])', choice)
    if not m:
        return None, 'Unknown expiry option.'
    n, unit = int(m.group(1)), m.group(2)
    return now() + (timedelta(hours=n) if unit == 'h' else timedelta(days=n)), None


def _fmt(seconds):
    seconds = abs(int(seconds))
    d, rem = divmod(seconds, 86400)
    h, rem = divmod(rem, 3600)
    m = rem // 60
    if d >= 2:
        return f'{d} days'
    if d == 1:
        return f'1 day {h}h' if h else '1 day'
    if h:
        return f'{h}h {m}m' if m else f'{h}h'
    return f'{max(m, 1)} min'


def expiry_info(note):
    """Small dict for templates: {text, state, ms}. state: none | ok | warn | danger | expired."""
    if not note.expires_at:
        return {'text': '', 'state': 'none', 'ms': None}
    left = (note.expires_at - now()).total_seconds()
    if left <= 0:
        return {'text': f'Expired {_fmt(left)} ago', 'state': 'expired', 'ms': 0}
    state = 'danger' if left < 3600 else 'warn' if left < 86400 else 'ok'
    return {'text': f'{_fmt(left)} left', 'state': state, 'ms': int(left * 1000)}
