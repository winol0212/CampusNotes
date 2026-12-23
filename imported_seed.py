"""
Imported project-database content
=================================
Sanitized, idempotent seed of the useful data from Winol's original
CampusNotes project database ZIP (users, subjects, faculty-subject links,
two notes, one assignment and the real class timetable).

Deliberately NOT imported: the raw .db file, app settings / API keys,
password hashes, private e-mail addresses, notifications, timetable
alerts and plan settings. Imported users get fresh demo-pattern passwords.
The two original notes were textbook PDFs, so the seeded versions are
short original text summaries (AI summary/flashcards/quiz still work);
the original PDFs are not committed to GitHub.
"""
import json
import os
from datetime import timedelta, time

from models import (db, User, Subject, Note, Assignment, TimetableEntry,
                    TimetableAlert, FacultySubject)
import ai_module
import demo_seed
import tzutil

# username, display name, role, branch, semester, fresh password
USERS = [
    ('sweedle', 'Sweedle', 'faculty', 'Computer Science', None, 'faculty123'),
    ('akshatha', 'Akshatha', 'faculty', 'MCA', None, 'faculty123'),
    ('sucheth', 'Sucheth', 'student', 'MCA', 3, 'student123'),
]

# name, code, branch, semester, description
SUBJECTS = [
    ('Principles of Cybersecurity', 'MCACB103', 'Computer Science', 3,
     'Security policies, cryptography, compliance and protecting information systems.'),
    ('Cloud Computing', 'MCADB202', 'MCA', 3,
     'Cloud service and deployment models, virtualisation and cloud platforms.'),
]

# faculty username -> subject codes they teach (from the source database)
FACULTY_SUBJECTS = [
    ('sweedle', 'MCACB103'),
    ('akshatha', 'MCA302'),
    ('akshatha', 'MCADB202'),
]

# title, unit, subject code, uploader username, branch, semester, description, body
NOTES = [
    ('Unit 1 - Machine Learning', 'Unit 1', 'MCA305', 'faculty1', 'MCA', 3,
     'Imported from the original project database: classification, regression and generalisation.',
     """Machine learning is a way for computers to learn patterns from examples instead of following only hand-written rules. Classification is a supervised learning task where the model predicts a category, such as spam or not spam. Binary classification has exactly two possible classes, while multiclass classification chooses one label from three or more classes. Logistic regression estimates the probability that an example belongs to a class and is a common first classification model. K-nearest neighbours classifies a new example by looking at the labels of the closest examples in the training data. A support vector machine separates classes with the widest possible margin, and kernel methods let it draw curved boundaries. Naive Bayes uses probability and an independence assumption, which makes it fast for text classification. A decision tree asks a sequence of questions about features, and a random forest combines many decision trees to make the prediction more reliable. Regression is a supervised learning task where the model predicts a continuous number, such as a price or a mark. Simple linear regression uses one input variable, multiple linear regression uses several inputs, and polynomial regression fits curved relationships. Generalisation means a model performs well on new unseen data, not only on the training examples it has already seen. A model that memorises training data but fails on new data is overfitting, so training and test data must always be kept separate. Linear models are valued because they are fast, simple to explain and a strong baseline before trying complex algorithms."""),
    ('Unit-1 (Introduction to Cyber Security)', 'Unit 1', 'MCACB103', 'sweedle', 'Computer Science', 3,
     'Imported from the original project database: security policies, procedures, cryptography and compliance.',
     """Cyber security is the practice of protecting systems, networks and data from unauthorised access, damage or disruption. Data security focuses narrowly on securing databases, files and storage systems, while information security protects information in every form, including printed and spoken information. A security policy is an official guideline that states how an organisation protects its IT infrastructure and data. Security procedures are the step-by-step instructions that turn a policy into daily practice and help the organisation stay compliant. Compliance means following the laws, standards and internal rules that apply to handling information. Encryption converts readable data into coded form so only authorised people with the right key can read it. Cryptography is the science behind encryption, digital signatures and secure communication. Authentication verifies who a user is, and authorisation decides what that verified user is allowed to do. A firewall filters network traffic, antivirus software detects malicious programs, and regular updates close known vulnerabilities. Ongoing maintenance matters because threats keep changing, so policies, systems and controls must be reviewed and improved continuously. Backups, strong passwords and multi-factor authentication reduce the damage when an attack succeeds. Security awareness training helps people recognise phishing and social engineering, which target human behaviour rather than technology."""),
]

# (branch, semester, day 0=Mon, start, end, subject, kind, room, reminder)
# Exact periods from the source database; teacher names were not imported.
TIMETABLE = [
    ('Computer Science', 1, 3, '15:01', '16:01', 'Cyber Security', 'lecture', 'LH-4', 'Keep your assignments ready'),
    ('Computer Science', 3, 0, '09:00', '10:00', 'PCS', 'lecture', None, None),
    ('Computer Science', 3, 0, '10:00', '11:00', 'ML', 'lecture', None, None),
    ('Computer Science', 3, 0, '11:15', '12:15', 'DE', 'lecture', None, None),
    ('Computer Science', 3, 0, '12:15', '13:15', 'CC', 'lecture', None, None),
    ('Computer Science', 3, 0, '14:00', '16:00', 'ML LAB', 'lab', None, 'Keep your observation / record book ready'),
    ('Computer Science', 3, 1, '09:00', '10:00', 'PCS', 'lecture', None, None),
    ('Computer Science', 3, 1, '10:00', '11:00', 'CC', 'lecture', None, None),
    ('Computer Science', 3, 1, '11:15', '13:15', 'CN LAB', 'lab', None, 'Keep your observation / record book ready'),
    ('Computer Science', 3, 1, '14:00', '15:00', 'ML', 'lecture', None, None),
    ('Computer Science', 3, 1, '15:00', '16:00', 'CN', 'lecture', None, None),
    ('Computer Science', 3, 2, '09:00', '10:00', 'ML', 'lecture', None, None),
    ('Computer Science', 3, 2, '10:00', '11:00', 'CC', 'lecture', None, None),
    ('Computer Science', 3, 2, '12:15', '13:15', 'CN', 'lecture', None, None),
    ('Computer Science', 3, 2, '16:00', '17:00', 'Cyber Security', 'lecture', 'LH-4', 'Keep your assignments ready'),
    ('Computer Science', 3, 3, '09:00', '10:00', 'ML', 'lecture', None, None),
    ('Computer Science', 3, 3, '10:00', '11:00', 'CN', 'lecture', None, None),
    ('Computer Science', 3, 3, '14:00', '15:00', 'PCS', 'lecture', None, None),
    ('Computer Science', 3, 3, '15:00', '16:00', 'LIBRARY', 'other', None, None),
    ('Computer Science', 3, 3, '16:00', '17:00', 'Cyber Security', 'lecture', 'LH-4', 'Keep your assignments ready'),
    ('Computer Science', 3, 4, '12:15', '13:15', 'CC', 'lecture', None, None),
    ('Computer Science', 3, 4, '14:00', '15:00', 'PCA', 'lecture', 'LH-4', 'Keep your assignments ready'),
    ('Computer Science', 3, 4, '16:00', '17:00', 'Project', 'lecture', 'LH-4', None),
    ('Computer Science', 3, 5, '09:00', '10:00', 'CN', 'lecture', None, None),
    ('Computer Science', 3, 5, '10:00', '11:00', 'PCS', 'lecture', None, None),
    ('MCA', 3, 0, '09:00', '10:00', 'PCS', 'lecture', None, None),
    ('MCA', 3, 0, '10:00', '11:00', 'ML', 'lecture', None, None),
    ('MCA', 3, 0, '11:15', '12:15', 'DE', 'lecture', None, None),
    ('MCA', 3, 0, '12:15', '13:15', 'CC', 'lecture', None, None),
    ('MCA', 3, 0, '14:00', '16:00', 'ML LAB', 'lab', None, 'Keep your observation / record book ready'),
    ('MCA', 3, 1, '09:00', '10:00', 'PCS', 'lecture', None, None),
    ('MCA', 3, 1, '10:00', '11:00', 'CC', 'lecture', None, None),
    ('MCA', 3, 1, '11:15', '13:15', 'CN LAB', 'lab', None, 'Keep your observation / record book ready'),
    ('MCA', 3, 1, '14:00', '15:00', 'ML', 'lecture', None, None),
    ('MCA', 3, 1, '15:00', '16:00', 'CN', 'lecture', None, None),
    ('MCA', 3, 2, '09:00', '10:00', 'ML', 'lecture', None, None),
    ('MCA', 3, 2, '10:00', '11:00', 'CC', 'lecture', None, None),
    ('MCA', 3, 2, '12:15', '13:15', 'CN', 'lecture', None, None),
    ('MCA', 3, 3, '09:00', '10:00', 'ML', 'lecture', None, None),
    ('MCA', 3, 3, '10:00', '11:00', 'CN', 'lecture', None, None),
    ('MCA', 3, 3, '14:00', '15:00', 'PCS', 'lecture', None, None),
    ('MCA', 3, 3, '15:00', '16:00', 'LIBRARY', 'other', None, None),
    ('MCA', 3, 4, '12:15', '13:15', 'CC', 'lecture', None, None),
    ('MCA', 3, 4, '14:00', '15:00', 'PCA', 'lecture', 'LH-4', 'Keep your assignments ready'),
    ('MCA', 3, 4, '15:00', '16:00', 'LIBRARY', 'lab', 'LH-4', None),
    ('MCA', 3, 5, '09:00', '10:00', 'CN', 'lecture', None, None),
    ('MCA', 3, 5, '10:00', '11:00', 'PCS', 'lecture', None, None),
    ('MCA', 3, 6, '19:00', '20:00', 'Extra Class', 'lecture', None, None),
]


def _write_file(folder, filename, text):
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, filename)
    if not os.path.exists(path):
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)


def seed_imported_content(upload_folder):
    """Insert any missing imported rows. Safe to run on every boot."""
    users = {}
    for username, display, role, branch, semester, password in USERS:
        user = User.query.filter_by(username=username).first()
        if not user:
            user = User(username=username, email=f'{username}@campusnotes.edu',
                        full_name=display, role=role, branch=branch, semester=semester)
            user.set_password(password)
            db.session.add(user)
            db.session.flush()
        users[username] = user
    for username in ('faculty1', 'student1', 'student2'):
        users[username] = User.query.filter_by(username=username).first()

    subjects = {s.code: s for s in Subject.query.filter(Subject.code.isnot(None)).all()}
    for name, code, branch, semester, description in SUBJECTS:
        if code not in subjects:
            sub = Subject(name=name, code=code, branch=branch, semester=semester,
                          description=description)
            db.session.add(sub)
            db.session.flush()
            subjects[code] = sub

    for username, code in FACULTY_SUBJECTS:
        user, sub = users.get(username), subjects.get(code)
        if user and sub and not FacultySubject.query.filter_by(
                user_id=user.id, subject_id=sub.id).first():
            db.session.add(FacultySubject(user_id=user.id, subject_id=sub.id))

    for title, unit, code, uploader_name, branch, semester, desc, body in NOTES:
        sub, uploader = subjects.get(code), users.get(uploader_name)
        if not sub or not uploader:
            continue
        filename = 'imported-' + title.lower().replace(' ', '-').replace('(', '').replace(')', '')[:60] + '.txt'
        _write_file(os.path.join(upload_folder, 'notes'), filename, title + '\n\n' + body + '\n')
        if not Note.query.filter_by(title=title).first():
            db.session.add(Note(
                title=title, description=desc, filename=filename, file_type='txt',
                file_size=len(body), unit=unit, subject_id=sub.id, uploader_id=uploader.id,
                branch=branch, semester=semester, is_approved=True, extracted_text=body,
                summary=ai_module.generate_summary(body),
                important_topics=json.dumps(ai_module.identify_important_topics(body)),
                exam_questions=json.dumps(ai_module.generate_exam_questions(body))))

    # PCA assignment from the source database. Its original deadline
    # (10 Dec 2026) has passed, so the seeded deadline is refreshed like
    # the other demo assignments; the original date is stated in the text.
    creator = users.get('sweedle')
    if creator:
        desc = ('Submission of the assignment on December 10. Imported from the original '
                'project database (original deadline: 10 Dec 2026); the original PDF '
                'attachment is not stored in GitHub.')
        _write_file(os.path.join(upload_folder, 'assignments'),
                    'imported-pca-assignment-1.txt',
                    'PCA ASSIGNMENT-1\n\n' + desc + '\n')
        now = tzutil.local_naive_now()
        deadline = (now + timedelta(days=14)).replace(hour=23, minute=59, second=0, microsecond=0)
        row = Assignment.query.filter_by(title='PCA ASSIGNMENT-1').first()
        if not row:
            db.session.add(Assignment(
                title='PCA ASSIGNMENT-1', description=desc, subject_id=None,
                creator_id=creator.id, branch='MCA', semester=3, deadline=deadline,
                max_marks=10, attachment='imported-pca-assignment-1.txt'))
        elif row.deadline and row.deadline < now:
            row.deadline = deadline

    # Real timetable from the source database replaces the invented MCA
    # Sem 3 demo periods (exact demo tuples only, so user edits survive).
    for day, start, _end, subject, _kind, _room, _teacher, _reminder in demo_seed.TIMETABLE:
        demo_rows = TimetableEntry.query.filter_by(
            branch='MCA', semester=3, day=day,
            start_time=time.fromisoformat(start), subject=subject).all()
        for demo_row in demo_rows:
            TimetableAlert.query.filter_by(entry_id=demo_row.id).delete()
            db.session.delete(demo_row)
    db.session.flush()

    creator = users.get('sweedle')
    for branch, semester, day, start, end, subject, kind, room, reminder in TIMETABLE:
        st = time.fromisoformat(start)
        exists = TimetableEntry.query.filter_by(
            branch=branch, semester=semester, day=day, start_time=st, subject=subject).first()
        if not exists:
            db.session.add(TimetableEntry(
                branch=branch, semester=semester, day=day, start_time=st,
                end_time=time.fromisoformat(end), subject=subject, kind=kind, room=room,
                teacher=None, reminder=reminder,
                created_by=creator.id if creator else None))

    db.session.commit()
