"""Re-run AI text extraction for all existing notes.
Usage (from the CampusNotes folder, venv active):  python reprocess.py
"""
import os
from app import app
from models import db, Note
from ai_module import process_note_ai

with app.app_context():
    for n in Note.query.all():
        path = os.path.join(app.config['UPLOAD_FOLDER'], 'notes', n.filename)
        if not os.path.exists(path):
            print(f"skip (file missing): {n.title}")
            continue
        r = process_note_ai(path, n.file_type)
        n.extracted_text, n.summary = r['extracted_text'], r['summary']
        n.important_topics, n.exam_questions = r['important_topics'], r['exam_questions']
        print(f"reprocessed: {n.title} ({len(n.extracted_text)} chars)")
    db.session.commit()
    print("done")
