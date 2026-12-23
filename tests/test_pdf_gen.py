"""PDF generation tests: notes/papers are 10-15 pages, assignments 10.

Run: python -m unittest tests.test_pdf_gen
"""
import io
import json
import unittest
from datetime import datetime
from types import SimpleNamespace as NS

from pypdf import PdfReader

import pdf_gen


def pages_and_text(data):
    reader = PdfReader(io.BytesIO(data))
    return len(reader.pages), ' '.join(p.extract_text() or '' for p in reader.pages)


def sample_note():
    body = ' '.join(
        f'Concept {i} explains an important idea with clear definitions and '
        'examples for students to revise carefully before examinations.'
        for i in range(40))
    return NS(
        title='Unit 3 - Database Design and Normalisation',
        description='Designing good tables.', filename='x.txt', file_type='txt',
        unit='Unit 3', branch='MCA', semester=3,
        subject=NS(name='Database Management Systems', code='MCA302',
                   branch='MCA', semester=3),
        uploader=NS(full_name='Dr. Test Faculty'), extracted_text=body,
        summary='Functional dependencies, normal forms and decomposition.',
        important_topics=json.dumps(['Functional dependencies', 'BCNF',
                                     'Lossless decomposition']),
        exam_questions=json.dumps({'4_mark': ['Define BCNF with an example.']}))


class PdfGenTests(unittest.TestCase):
    def test_note_pdf_is_12_pages_with_content(self):
        count, text = pages_and_text(pdf_gen.note_pdf(sample_note()))
        self.assertEqual(count, 12)
        self.assertIn('Database Design', text)
        self.assertIn('Revision plan', text)
        self.assertGreater(len(text.split()), 1500)

    def test_minimal_note_pdf_still_12_pages(self):
        note = NS(title='Short Note', description='', filename='y.txt',
                  file_type='txt', unit='', branch='', semester=None,
                  subject=None, uploader=None, extracted_text='', summary='',
                  important_topics='[]', exam_questions='{}')
        count, _ = pages_and_text(pdf_gen.note_pdf(note))
        self.assertTrue(10 <= count <= 15)

    def test_paper_pdf_is_12_pages_and_labelled_practice(self):
        paper = NS(title='DBMS End-term 2025', year=2025, exam_type='End-term',
                   extracted_text='1. Define normalisation and explain its need '
                                  'in database design?',
                   subject=NS(name='Database Management Systems', code='MCA302',
                              branch='MCA', semester=3))
        count, text = pages_and_text(
            pdf_gen.paper_pdf(paper, topics=['Normalisation', 'SQL queries']))
        self.assertEqual(count, 12)
        self.assertIn('practice edition', text.lower())
        self.assertIn('Section A', text)
        self.assertIn('Model-answer', text)

    def test_assignment_pdf_is_10_pages(self):
        assignment = NS(
            title='Normalisation Assignment',
            description='Normalise the given schema and justify each step.',
            branch='MCA', semester=3, deadline=datetime(2026, 12, 30, 23, 59),
            max_marks=10,
            subject=NS(name='Database Management Systems', code='MCA302'),
            creator=NS(full_name='Dr. Test'))
        count, text = pages_and_text(pdf_gen.assignment_pdf(assignment))
        self.assertEqual(count, 10)
        self.assertIn('Marking rubric', text)


if __name__ == '__main__':
    unittest.main()
