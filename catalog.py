"""
Shared lists: branches, subject codes
=====================================
One managed list of branches (Admin -> Branches) used by every form, instead of the
hand-typed lists that used to differ from page to page.
"""
import re

from sqlalchemy import or_

from models import db, Branch, User, Subject, Note

DEFAULT_BRANCHES = ['Computer Science', 'Information Technology', 'Electronics', 'Mechanical', 'Civil', 'MCA']


def branch_names():
    return [b.name for b in Branch.query.order_by(Branch.name).all()]


def seed_branches():
    """First start only: the six classic branches plus any branch already used by existing data."""
    if Branch.query.count():
        return
    names = list(DEFAULT_BRANCHES)
    for model in (User, Subject, Note):
        for (v,) in db.session.query(model.branch).distinct():
            if v and v.strip() and v.strip() not in names:
                names.append(v.strip())
    for n in names:
        db.session.add(Branch(name=n))
    db.session.commit()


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
    b = (words[0][:4] if len(words) == 1 else ''.join(w[0] for w in words)[:4]).upper()   # MCA -> MCA, Computer Science -> CS
    base = f'{b}{semester or ""}-{initials}'.strip('-')
    code, n = base, 2
    while Subject.query.filter_by(code=code).first():
        code, n = f'{base}{n}', n + 1
    return code
