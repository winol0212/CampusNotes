"""
Shared lists: branches, subject codes
=====================================
One managed list of branches (Admin -> Branches) used by every form, instead of the
hand-typed lists that used to differ from page to page.
"""
import re

from sqlalchemy import or_

from models import (db, Branch, User, Subject, Note, Assignment, Announcement,
                    Notification, TimetableEntry, TimetableFile, TimetableAlert)

DEFAULT_BRANCHES = ['Information Technology', 'Electronics', 'Mechanical', 'Civil', 'MCA']

# Winol asked for the Computer Science branch to be removed (MCA already
# covers it): its people/content move to MCA and the branch is deleted.
REMOVED_BRANCH = 'Computer Science'
MERGE_INTO_BRANCH = 'MCA'


def branch_names():
    return [b.name for b in Branch.query.order_by(Branch.name).all()]


def seed_branches():
    """First start only: the six classic branches plus any branch already used by existing data."""
    if Branch.query.count():
        return
    names = list(DEFAULT_BRANCHES)
    for model in (User, Subject, Note):
        for (v,) in db.session.query(model.branch).distinct():
            if v and v.strip() and v.strip() not in names \
                    and v.strip().lower() != REMOVED_BRANCH.lower():
                names.append(v.strip())
    for n in names:
        db.session.add(Branch(name=n))
    db.session.commit()



def _is_removed_branch(value):
    return (value or '').strip().lower() == REMOVED_BRANCH.lower()


def _clean_branch_text(text):
    """User-facing text must not mention the removed branch any more."""
    if not text:
        return text
    for old, new in (('MCA and Computer Science', 'MCA'),
                     ('MCA and CS', 'MCA'),
                     ('Computer Science', 'MCA')):
        text = text.replace(old, new)
    return text


def remove_computer_science_branch():
    """Move Computer Science people/content to MCA and delete the branch.

    Idempotent boot migration (safe on fresh DB, live DB and Neon-restored
    DB): users keep role/semester/subjects, subjects/notes/assignments/
    announcements/timetable files keep everything except the branch name.
    Timetable periods that would overlap an existing MCA period for the
    same semester/day are duplicates of the MCA timetable and are dropped
    (with their alerts); non-conflicting periods move to MCA, so the MCA
    timetable never has overlapping slots.
    """
    moved = {}
    for model in (User, Subject, Note, Assignment, Announcement, TimetableFile):
        rows = [r for r in model.query.all() if _is_removed_branch(r.branch)]
        for row in rows:
            row.branch = MERGE_INTO_BRANCH
        if rows:
            moved[model.__tablename__] = len(rows)
    db.session.flush()

    kept = dropped = 0
    mca_entries = [e for e in TimetableEntry.query.all()
                   if (e.branch or '').strip().lower() == MERGE_INTO_BRANCH.lower()]
    for entry in [e for e in TimetableEntry.query.all() if _is_removed_branch(e.branch)]:
        clash = any(e.semester == entry.semester and e.day == entry.day
                    and e.start_time < entry.end_time and entry.start_time < e.end_time
                    for e in mca_entries)
        if clash:
            TimetableAlert.query.filter_by(entry_id=entry.id).delete()
            db.session.delete(entry)
            dropped += 1
        else:
            entry.branch = MERGE_INTO_BRANCH
            mca_entries.append(entry)
            kept += 1
    if kept or dropped:
        moved['timetable_entries'] = kept
        moved['timetable_duplicates_dropped'] = dropped

    for row in Announcement.query.all():
        row.title = _clean_branch_text(row.title)
        row.content = _clean_branch_text(row.content)
    for row in Notification.query.all():
        row.title = _clean_branch_text(row.title)
        row.message = _clean_branch_text(row.message)

    if not Branch.query.filter_by(name=MERGE_INTO_BRANCH).first():
        db.session.add(Branch(name=MERGE_INTO_BRANCH))
    for branch in Branch.query.all():
        if _is_removed_branch(branch.name):
            db.session.delete(branch)
            moved['branch_deleted'] = branch.name
    db.session.commit()
    return moved


def branch_usage(name):
    """How many things use this branch (a branch can only be removed when all are zero)."""
    return {
        'students': User.query.filter_by(role='student', branch=name).count(),
        'faculty': User.query.filter_by(role='faculty', branch=name).count(),
        'subjects': Subject.query.filter_by(branch=name).count(),
        'notes': Note.query.filter_by(branch=name).count(),
    }


def subjects_for_branch(branch):
    """Subjects of one branch plus the common ones (no branch)."""
    q = Subject.query
    if branch:
        q = q.filter(or_(Subject.branch == branch, Subject.branch.is_(None), Subject.branch == ''))
    return q.order_by(Subject.semester, Subject.name).all()


def make_code(branch, semester, name):
    """e.g. MCA3-DBM. Always unique."""
    initials = ''.join(w[0] for w in re.findall(r'[A-Za-z0-9]+', name))[:4].upper() or 'SUB'
    words = re.findall(r'[A-Za-z]+', branch or '')
    b = (words[0][:4] if len(words) == 1 else ''.join(w[0] for w in words)[:4]).upper()   # e.g. MCA -> MCA
    base = f'{b}{semester or ""}-{initials}'.strip('-')
    code, n = base, 2
    while Subject.query.filter_by(code=code).first():
        code, n = f'{base}{n}', n + 1
    return code
