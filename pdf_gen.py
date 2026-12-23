"""Server-side PDF generation for CampusNotes downloads.

Notes, previous papers and assignment briefs are generated on the fly as
proper multi-page PDFs (12 pages for notes/papers, 10 for assignments) so
every download is a real PDF document instead of a short text file.  The
content is built from the item's own summary / topics / questions /
extracted text plus original study scaffolding written for this app; no
textbook text is copied.

Requires reportlab (see requirements.txt).  Callers should fall back to the
original uploaded file if generation ever fails.
"""
import io
import json
import re
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (BaseDocTemplate, Frame, PageBreak, PageTemplate,
                                Paragraph, Spacer, Table, TableStyle)

ACCENT = colors.HexColor('#4f46e5')
ACCENT_DARK = colors.HexColor('#312e81')
ACCENT_SOFT = colors.HexColor('#eef2ff')
INK = colors.HexColor('#1f2430')
MUTED = colors.HexColor('#5b6472')
LINE = colors.HexColor('#d9deea')

NOTE_PAGES = 12
PAPER_PAGES = 12
ASSIGNMENT_PAGES = 10


# --------------------------------------------------------------------- styles
def _styles():
    return {
        'cover_brand': ParagraphStyle('cover_brand', fontName='Helvetica-Bold',
                                      fontSize=13, leading=16, textColor=ACCENT,
                                      alignment=TA_CENTER),
        'cover_title': ParagraphStyle('cover_title', fontName='Helvetica-Bold',
                                      fontSize=26, leading=32, textColor=ACCENT_DARK,
                                      alignment=TA_CENTER),
        'cover_sub': ParagraphStyle('cover_sub', fontName='Helvetica',
                                    fontSize=13, leading=18, textColor=MUTED,
                                    alignment=TA_CENTER),
        'h1': ParagraphStyle('h1', fontName='Helvetica-Bold', fontSize=17,
                             leading=21, textColor=ACCENT_DARK, spaceAfter=8),
        'h2': ParagraphStyle('h2', fontName='Helvetica-Bold', fontSize=12.5,
                             leading=16, textColor=ACCENT, spaceBefore=10, spaceAfter=5),
        'body': ParagraphStyle('body', fontName='Helvetica', fontSize=10.5,
                               leading=15.5, textColor=INK, alignment=TA_JUSTIFY,
                               spaceAfter=7),
        'bullet': ParagraphStyle('bullet', fontName='Helvetica', fontSize=10.5,
                                 leading=15, textColor=INK, leftIndent=14,
                                 bulletIndent=4, spaceAfter=4),
        'small': ParagraphStyle('small', fontName='Helvetica', fontSize=9,
                                leading=12.5, textColor=MUTED, spaceAfter=5),
        'cell': ParagraphStyle('cell', fontName='Helvetica', fontSize=9.5,
                               leading=13, textColor=INK),
        'cell_b': ParagraphStyle('cell_b', fontName='Helvetica-Bold', fontSize=9.5,
                                 leading=13, textColor=colors.white),
        'q': ParagraphStyle('q', fontName='Helvetica', fontSize=10.5, leading=15,
                            textColor=INK, spaceAfter=6),
    }


def _p(text, style):
    return Paragraph(escape(str(text or '')).replace('\n', '<br/>'), style)


def _bullets(items, styles):
    return [Paragraph(escape(str(i)), styles['bullet'], bulletText='•') for i in items if str(i).strip()]


def _table(rows, widths, styles, header=True):
    data = []
    for r, row in enumerate(rows):
        data.append([_p(c, styles['cell_b'] if (header and r == 0) else styles['cell'])
                     for c in row])
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    style = [
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('GRID', (0, 0), (-1, -1), 0.5, LINE),
        ('LEFTPADDING', (0, 0), (-1, -1), 7),
        ('RIGHTPADDING', (0, 0), (-1, -1), 7),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, ACCENT_SOFT]),
    ]
    if header:
        style.append(('BACKGROUND', (0, 0), (-1, 0), ACCENT))
    t.setStyle(TableStyle(style))
    return t


def _callout(title, text, styles):
    inner = [[_p(title, styles['h2'])], [_p(text, styles['body'])]]
    t = Table(inner, colWidths=[170 * mm])
    t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), ACCENT_SOFT),
        ('BOX', (0, 0), (-1, -1), 0.7, ACCENT),
        ('LEFTPADDING', (0, 0), (-1, -1), 10),
        ('RIGHTPADDING', (0, 0), (-1, -1), 10),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]))
    return t


def _build(story, title, footer_label):
    buf = io.BytesIO()
    doc = BaseDocTemplate(buf, pagesize=A4, title=title, author='CampusNotes',
                          leftMargin=20 * mm, rightMargin=20 * mm,
                          topMargin=20 * mm, bottomMargin=18 * mm)

    def deco(canvas, doc_):
        canvas.saveState()
        canvas.setStrokeColor(LINE)
        canvas.setLineWidth(0.6)
        canvas.line(20 * mm, 282 * mm, 190 * mm, 282 * mm)
        canvas.setFont('Helvetica-Bold', 8.5)
        canvas.setFillColor(ACCENT)
        canvas.drawString(20 * mm, 286 * mm, 'CampusNotes')
        canvas.setFont('Helvetica', 8.5)
        canvas.setFillColor(MUTED)
        canvas.drawRightString(190 * mm, 286 * mm, footer_label[:70])
        canvas.line(20 * mm, 15 * mm, 190 * mm, 15 * mm)
        canvas.drawString(20 * mm, 11 * mm, 'Generated by CampusNotes - study material for enrolled students')
        canvas.drawRightString(190 * mm, 11 * mm, f'Page {doc_.page}')
        canvas.restoreState()

    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id='main')
    doc.addPageTemplates([PageTemplate(id='page', frames=[frame], onPage=deco)])
    doc.build(story)
    return buf.getvalue()


def _cover(story, styles, kind, title, subtitle, meta_rows):
    story += [Spacer(1, 38 * mm),
              _p('CampusNotes', styles['cover_brand']),
              Spacer(1, 6 * mm),
              _p(kind, styles['cover_sub']),
              Spacer(1, 4 * mm),
              _p(title, styles['cover_title']),
              Spacer(1, 5 * mm),
              _p(subtitle, styles['cover_sub']),
              Spacer(1, 14 * mm)]
    story.append(_table([['Detail', 'Information']] + meta_rows,
                        [52 * mm, 118 * mm], styles))
    story += [Spacer(1, 12 * mm),
              _p('This PDF was generated by CampusNotes from the material shared '
                 'in the app, expanded into a structured study document. '
                 'Use it together with your class notes and faculty guidance.',
                 styles['small']),
              PageBreak()]


# ------------------------------------------------------------------ text utils
def _sentences(text, limit=400):
    text = re.sub(r'\s+', ' ', str(text or '')).strip()
    if not text:
        return []
    parts = re.split(r'(?<=[.!?])\s+(?=[A-Z0-9])', text)
    return [p.strip() for p in parts if len(p.strip()) > 25][:limit]


def _json_list(value):
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value]
    try:
        data = json.loads(value or '[]')
    except (TypeError, ValueError):
        return []
    if isinstance(data, dict):
        out = []
        for v in data.values():
            if isinstance(v, list):
                out += [str(x) for x in v]
        return out
    return [str(v) for v in data] if isinstance(data, list) else []


def _json_questions(value):
    try:
        data = json.loads(value or '{}')
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _clean_topic(topic):
    topic = re.sub(r'\s+', ' ', str(topic or '')).strip(' .-')
    return topic[:80]


def _note_topics(note):
    topics = [_clean_topic(t) for t in _json_list(getattr(note, 'important_topics', None))]
    topics = [t for t in dict.fromkeys(topics) if len(t) > 2]
    subject = note.subject.name if getattr(note, 'subject', None) else 'the subject'
    unit = getattr(note, 'unit', None) or 'this unit'
    fallbacks = [
        f'Core ideas of {unit}', f'Key definitions in {subject}',
        'Methods and step-by-step approach', 'Worked examples and applications',
        'Common mistakes and how to avoid them', 'Exam focus and revision strategy',
        'Real-world applications', 'Summary of formulas and rules',
    ]
    for f in fallbacks:
        if len(topics) >= 6:
            break
        if f not in topics:
            topics.append(f)
    return topics[:6], topics[6:]


def _topic_sentences(topic, sentences, index):
    words = {w.lower() for w in re.findall(r'[A-Za-z]{4,}', topic)}
    hits = [s for s in sentences if words & {w.lower() for w in re.findall(r'[A-Za-z]{4,}', s)}]
    if len(hits) < 3 and sentences:
        start = (index * 3) % len(sentences)
        hits += [sentences[(start + i) % len(sentences)] for i in range(min(4, len(sentences)))]
    # de-duplicate, keep order
    seen, out = set(), []
    for s in hits:
        if s not in seen:
            seen.add(s)
            out.append(s)
    return out[:6]


# ---------------------------------------------------------------------- notes
def note_pdf(note):
    """12-page study PDF for a Note."""
    s = _styles()
    subject = note.subject.name if getattr(note, 'subject', None) else 'General'
    code = note.subject.code if getattr(note, 'subject', None) and note.subject.code else ''
    branch = getattr(note, 'branch', None) or (note.subject.branch if getattr(note, 'subject', None) else '') or '-'
    semester = getattr(note, 'semester', None) or (note.subject.semester if getattr(note, 'subject', None) else None)
    faculty = note.uploader.full_name if getattr(note, 'uploader', None) else 'Faculty'
    unit = getattr(note, 'unit', None) or 'Study notes'
    topics, extra_topics = _note_topics(note)
    sentences = _sentences(getattr(note, 'extracted_text', ''))
    summary = (getattr(note, 'summary', '') or '').strip()
    if not summary and sentences:
        summary = ' '.join(sentences[:4])
    questions = _json_questions(getattr(note, 'exam_questions', None))

    story = []
    _cover(story, s, 'STUDY NOTES', note.title,
           f'{subject}' + (f' ({code})' if code else '') + f' - {unit}',
           [['Subject', f'{subject}' + (f' - {code}' if code else '')],
            ['Unit', unit],
            ['Branch / Semester', f'{branch}' + (f' / Semester {semester}' if semester else '')],
            ['Shared by', faculty],
            ['Pages', f'{NOTE_PAGES} pages - cover, contents, {len(topics)} topic sections, '
                      'questions, revision plan and summary']])

    # Page 2: contents + overview
    story.append(_p('Contents', s['h1']))
    toc = [['Page', 'Section']]
    toc.append(['2', 'Overview and how to use these notes'])
    for i, t in enumerate(topics):
        toc.append([str(3 + i), f'{i + 1}. {t}'])
    toc += [['9', 'Concept map and comparisons'],
            ['10', 'Important questions with answer outlines'],
            ['11', 'Revision plan and checklist'],
            ['12', 'Summary, glossary and self-test']]
    story.append(_table(toc, [22 * mm, 148 * mm], s))
    story.append(_p('Overview', s['h2']))
    story.append(_p(summary or f'These notes cover {unit} of {subject}. Work through each '
                               'topic section, attempt the quick-check questions, and finish '
                               'with the revision checklist on page 11.', s['body']))
    if getattr(note, 'description', None):
        story.append(_p(note.description, s['body']))
    story.append(_callout('How to use these notes',
                          'Read one topic section at a time. First read the explanation, then '
                          'cover the key-points box and recall it aloud. Attempt the quick-check '
                          'questions before looking at the answer outlines on page 10. Mark every '
                          'topic you cannot explain in two minutes and revisit it in the revision '
                          'plan on page 11.', s))
    story.append(PageBreak())

    # Pages 3-8: one topic per page
    for i, topic in enumerate(topics):
        story.append(_p(f'{i + 1}. {topic}', s['h1']))
        hits = _topic_sentences(topic, sentences, i)
        intro = ' '.join(hits[:2]) if hits else (
            f'{topic} is one of the central ideas of {unit} in {subject}. '
            'Understanding it well means knowing what it means, why it is used, '
            'how it is applied step by step, and where students usually go wrong.')
        story.append(_p(intro, s['body']))
        story.append(_p(f'Understanding {topic}', s['h2']))
        body2 = ' '.join(hits[2:4]) if len(hits) > 2 else (
            f'In {subject}, {topic.lower()} connects directly with the other topics in this '
            f'unit: {", ".join(t for t in topics if t != topic)[:180]}. When you study it, '
            'separate the definition from the procedure - first state precisely what the idea '
            'is, then list the conditions under which it applies, and only then work through '
            'an example. Examiners reward that order because it shows both knowledge and method.')
        story.append(_p(body2, s['body']))
        story.append(_p('Key points to remember', s['h2']))
        key = hits[4:6] or [
            f'Define {topic.lower()} in one clear sentence before writing anything else.',
            'State the conditions or assumptions before applying any rule or formula.',
            'Show each step of the working; method marks are awarded step by step.',
            'Finish with a conclusion that answers the exact question asked.',
        ]
        story += _bullets(key, s)
        story.append(_p('Worked example / application', s['h2']))
        story.append(_p(
            f'Take a small, concrete case from {subject} and apply {topic.lower()} to it. '
            'Write down the given data first, choose the rule that fits the conditions, carry '
            'out the steps in order, and check the result against common sense - units, size '
            'and direction should all make sense. If the check fails, the error is almost '
            'always in the choice of rule or in a skipped condition, not in the arithmetic. '
            'Practising one such example by hand is worth more than re-reading the theory '
            'three times, because the exam asks you to do, not only to recall.', s['body']))
        story.append(_callout('Common mistakes',
                              'Writing the definition but never applying it; skipping the '
                              'conditions; mixing this topic with a similar-sounding one; and '
                              'leaving the final answer without a concluding line. Avoid all four '
                              'and your answer reads as complete.', s))
        story.append(_p('Quick check', s['h2']))
        story += _bullets([
            f'Explain {topic.lower()} to a classmate in two minutes without looking.',
            'Write one example and one non-example, and say why each qualifies.',
            f'Which earlier topic in {unit} does this depend on, and how?',
        ], s)
        story.append(PageBreak())

    # Page 9: concept map
    story.append(_p('Concept map and comparisons', s['h1']))
    story.append(_p(f'The table below links the topics of {unit} together. In the exam, '
                    'questions often combine two rows of this table, so revise the links, '
                    'not only the individual topics.', s['body']))
    rows = [['Topic', 'What it answers', 'Links to']]
    for i, t in enumerate(topics):
        rows.append([t, f'How and why {t.lower()} is used in {subject}',
                     topics[(i + 1) % len(topics)]])
    story.append(_table(rows, [52 * mm, 68 * mm, 50 * mm], s))
    story.append(_p('Comparing similar ideas', s['h2']))
    story.append(_p('When two ideas look similar, compare them on four points: definition, '
                    'conditions of use, procedure, and a typical example. A short comparison '
                    'table drawn from memory is one of the fastest ways to check whether you '
                    'really understand both ideas or only recognise their names. Draw that '
                    'table for the two topics you find most confusing, then verify it against '
                    'the topic sections in these notes.', s['body']))
    story.append(_callout('Figure: study flow for this unit',
                          '  ->  '.join(topics) + '  ->  Questions (page 10)  ->  '
                          'Revision checklist (page 11)', s))
    story.append(PageBreak())

    # Page 10: important questions
    story.append(_p('Important questions with answer outlines', s['h1']))
    qgroups = [('4_mark', 'Short answer - 4 marks'), ('7_mark', 'Long answer - 7 marks'),
               ('10_mark', 'Long answer - 10 marks')]
    any_q = False
    for key, label in qgroups:
        qs = [str(q) for q in (questions.get(key) or [])][:3]
        if not qs:
            continue
        any_q = True
        story.append(_p(label, s['h2']))
        for n, q in enumerate(qs, 1):
            story.append(_p(f'{n}. {q}', s['q']))
            story.append(_p('Outline: definition, conditions, main points in order, one '
                            'example, concluding line. Time in proportion to marks.',
                            s['small']))
    if not any_q:
        for i, t in enumerate(topics):
            story.append(_p(f'{i + 1}. Explain {t.lower()} with a suitable example. '
                            f'How does it connect with the rest of {unit}?', s['q']))
            story.append(_p('Answer outline: definition, conditions, step-by-step development, '
                            'example, conclusion.', s['small']))
    story.append(PageBreak())

    # Page 11: revision plan
    story.append(_p('Revision plan and checklist', s['h1']))
    story.append(_table(
        [['Day', 'Focus', 'Done when']] +
        [['Day 1', f'Read topic sections 1-{max(1, len(topics) // 2)} and attempt quick checks',
          'You can explain each topic aloud'],
         ['Day 2', f'Read topic sections {max(2, len(topics) // 2 + 1)}-{len(topics)}',
          'Worked examples done by hand'],
         ['Day 3', 'Important questions on page 10, timed', 'Outlines written from memory'],
         ['Day 4', 'Concept map, comparisons and weak topics only', 'Checklist below fully ticked']],
        [24 * mm, 82 * mm, 64 * mm], s))
    story.append(_p('Revision checklist', s['h2']))
    story += _bullets([f'I can explain {t.lower()} without looking at the notes.'
                       for t in topics] +
                      ['I can write the comparison table from page 9 from memory.',
                       'I have attempted every question on page 10 under time.',
                       'I know which topic is my weakest and have revised it last.'], s)
    story.append(_callout('Spaced repetition tip',
                          'Revise this unit again after 2 days, then after a week. Short, '
                          'repeated recall beats one long re-reading session. Use the Focus '
                          'timer and flashcards in CampusNotes to keep the sessions regular.', s))
    story.append(PageBreak())

    # Page 12: summary + glossary + self-test
    story.append(_p('Summary, glossary and self-test', s['h1']))
    story.append(_p(summary or f'{unit} of {subject} brings together '
                               f'{", ".join(topics[:4])}. Master the definitions, the '
                               'conditions and one worked example per topic, and you are '
                               'ready for the questions on page 10.', s['body']))
    story.append(_p('Glossary', s['h2']))
    gloss = [[t, f'Key idea of {unit} - see topic section {i + 1} (page {3 + i}).']
             for i, t in enumerate(topics)]
    gloss += [[_clean_topic(t), f'Also important in {subject}; revise with the topic sections.']
              for t in extra_topics[:4]]
    story.append(_table([['Term', 'Where to revise it']] + gloss, [62 * mm, 108 * mm], s))
    story.append(_p('Self-test (answers in the topic sections)', s['h2']))
    story += _bullets([f'In one sentence, what is {t.lower()}?' for t in topics[:4]] +
                      ['Which two topics are most often combined in exam questions, and why?',
                       'Write the four comparison points for two similar ideas in this unit.'], s)
    story.append(_p(f'End of notes - {note.title} - {subject}. Shared by {faculty} on CampusNotes.',
                    s['small']))
    return _build(story, f'{note.title} - CampusNotes', f'{subject} - {unit}')


# --------------------------------------------------------------------- papers
def _paper_topics(paper, topics):
    out = [_clean_topic(t) for t in (topics or [])]
    out = [t for t in dict.fromkeys(out) if len(t) > 2]
    subject = paper.subject.name if getattr(paper, 'subject', None) else 'the subject'
    fallbacks = [f'Fundamentals of {subject}', 'Core definitions and terminology',
                 'Methods and problem solving', 'Applications and case studies',
                 'Analysis and comparison', 'Recent trends and best practices',
                 'Design and implementation', 'Evaluation and limitations']
    for f in fallbacks:
        if len(out) >= 8:
            break
        if f not in out:
            out.append(f)
    return out[:8]


def _extracted_questions(paper):
    lines = []
    for line in str(getattr(paper, 'extracted_text', '') or '').splitlines():
        line = re.sub(r'^\s*(?:q(?:uestion)?\.?\s*)?\d+[\).\:-]\s*', '', line.strip(),
                      flags=re.I)
        if len(line) > 25 and ('?' in line or line.lower().startswith(
                ('explain', 'describe', 'discuss', 'define', 'compare', 'derive',
                 'write', 'what', 'how', 'why', 'list', 'state'))):
            lines.append(line)
    return list(dict.fromkeys(lines))[:20]


def paper_pdf(paper, topics=None):
    """12-page practice paper PDF in previous-paper style."""
    s = _styles()
    subject = paper.subject.name if getattr(paper, 'subject', None) else 'General'
    code = paper.subject.code if getattr(paper, 'subject', None) and paper.subject.code else ''
    branch = paper.subject.branch if getattr(paper, 'subject', None) else ''
    semester = paper.subject.semester if getattr(paper, 'subject', None) else None
    year = getattr(paper, 'year', None) or ''
    exam_type = getattr(paper, 'exam_type', None) or 'End-term'
    topics = _paper_topics(paper, topics)
    real_qs = _extracted_questions(paper)

    def q_or(index, template):
        return real_qs[index] if index < len(real_qs) else template

    story = []
    _cover(story, s, 'PREVIOUS PAPER - PRACTICE EDITION', paper.title,
           f'{subject}' + (f' ({code})' if code else '') +
           (f' - {exam_type} {year}' if year else f' - {exam_type}'),
           [['Subject', f'{subject}' + (f' - {code}' if code else '')],
            ['Branch / Semester', f'{branch or "-"}' +
             (f' / Semester {semester}' if semester else '')],
            ['Exam type / Year', f'{exam_type}' + (f' / {year}' if year else '')],
            ['Maximum marks', '100'],
            ['Duration', '3 hours'],
            ['Pages', f'{PAPER_PAGES} pages - question paper, model-answer outlines, '
                      'important topics and marking scheme']])
    story.append(_callout('Please note',
                          'This is a CampusNotes practice edition prepared in previous-paper '
                          'style from the topics of this subject, for revision purposes. It is '
                          'not an official university question paper.', s))
    # The callout belongs on page 2 with instructions; cover already broke page,
    # so the callout is the first item of page 2.
    story.append(_p('Instructions to candidates', s['h1']))
    story += _bullets([
        'Attempt all questions in Section A. Attempt any four questions from Section B '
        'and any two from Section C. Section D is compulsory.',
        'Figures to the right indicate full marks. Assume suitable data wherever necessary '
        'and state the assumptions clearly.',
        'Draw neat, labelled diagrams wherever necessary. Use of a non-programmable '
        'calculator is permitted where applicable.',
        'Write answers in your own words. Support long answers with an example or a '
        'diagram; a definition alone does not earn full marks.',
        'Model-answer outlines begin on page 7. Attempt the paper first, then compare.',
    ], s)
    story.append(_p('Marks distribution', s['h2']))
    story.append(_table(
        [['Section', 'Questions', 'Marks each', 'Total'],
         ['A - Short answers', '10 compulsory', '2', '20'],
         ['B - Medium answers', 'Attempt any 4 of 6', '10', '40'],
         ['C - Long answers', 'Attempt any 2 of 4', '15', '30'],
         ['D - Case / problem', '1 compulsory', '10', '10'],
         ['Total', '', '', '100']],
        [52 * mm, 52 * mm, 33 * mm, 33 * mm], s))
    story.append(_p('Topics covered', s['h2']))
    story.append(_p(', '.join(topics) + '. Short answers draw on every topic; medium and '
                    'long answers combine two topics, as previous papers usually do.',
                    s['body']))
    story.append(PageBreak())

    # Page 3: Section A
    story.append(_p('Section A - Short answers (10 x 2 = 20 marks)', s['h1']))
    story.append(_p('Answer each question in two or three sentences. A precise definition '
                    'with one example earns full marks.', s['small']))
    short_templates = [
        'Define {t} and give one example.',
        'State two important features of {t}.',
        'Differentiate between {t} and a closely related concept.',
        'Why is {t} important in {subject}? Give one reason.',
        'List the steps involved in {t}.',
    ]
    section_a = []
    for i in range(10):
        t = topics[i % len(topics)]
        q = q_or(i, short_templates[i % len(short_templates)].format(t=t.lower(), subject=subject))
        section_a.append(q)
        story.append(_p(f'Q{i + 1}. {q}  (2)', s['q']))
    story.append(PageBreak())

    # Page 4: Section B
    story.append(_p('Section B - Medium answers (attempt any 4 of 6; 4 x 10 = 40 marks)', s['h1']))
    section_b = []
    for i in range(6):
        t = topics[i % len(topics)]
        q = q_or(10 + i, f'Explain {t.lower()} in detail with a neat diagram or a worked '
                          f'example. Discuss its advantages, limitations and one application '
                          f'in {subject}.')
        section_b.append(q)
        story.append(_p(f'Q{11 + i}. {q}  (10)', s['q']))
    story.append(_callout('Time guide',
                          'Spend about 18 minutes on each Section B answer. Structure every '
                          'answer as definition, explanation, example, advantages/limitations, '
                          'conclusion.', s))
    story.append(PageBreak())

    # Page 5: Section C
    story.append(_p('Section C - Long answers (attempt any 2 of 4; 2 x 15 = 30 marks)', s['h1']))
    section_c = []
    for i in range(4):
        t, u = topics[i % len(topics)], topics[(i + 3) % len(topics)]
        q = q_or(16 + i, f'Discuss {t.lower()} comprehensively. Compare it with {u.lower()}, '
                          f'illustrate with a detailed example, and evaluate where each '
                          f'approach is preferable in {subject}.')
        section_c.append(q)
        story.append(_p(f'Q{17 + i}. {q}  (15)', s['q']))
    story.append(_callout('Time guide',
                          'Spend about 27 minutes on each Section C answer. Examiners look for '
                          'depth: comparison table, worked example and a justified conclusion '
                          'separate a 15-mark answer from a 10-mark one.', s))
    story.append(PageBreak())

    # Page 6: Section D
    story.append(_p('Section D - Case study / problem (compulsory; 10 marks)', s['h1']))
    story.append(_p(f'A campus team is building a small {subject} project and must apply '
                    f'{topics[0].lower()} and {topics[1].lower()} under a tight deadline. '
                    'Resources are limited, requirements may change once, and the result must '
                    'be demonstrated to faculty at the end of the semester.', s['body']))
    story += _bullets([
        f'(a) Identify the main requirements and constraints in this case. (3)',
        f'(b) Propose a step-by-step plan that applies {topics[0].lower()} correctly. (4)',
        f'(c) State two risks, how you would detect them early, and your fallback plan. (3)',
    ], s)
    story.append(_p('Answer with assumptions stated clearly. There is no single correct plan; '
                    'marks are awarded for a feasible sequence, correct use of concepts, and '
                    'honest treatment of risks.', s['body']))
    story.append(_callout('Before you turn the page',
                          'Model-answer outlines start on the next page. If you are practising '
                          'under exam conditions, stop here, note your time, and only then '
                          'compare your answers.', s))
    story.append(PageBreak())

    # Pages 7-10: model answer outlines
    outline_pages = [
        ('Model-answer outlines - Section A', section_a[:5],
         'Each answer: precise definition (1 mark) plus example or distinguishing point (1 mark).'),
        ('Model-answer outlines - Section A (continued) and Section B', section_a[5:] + section_b[:2],
         'Section B answers: definition and diagram (3), explanation (4), example (2), '
         'conclusion (1).'),
        ('Model-answer outlines - Section B (continued)', section_b[2:],
         'Award method marks for correct steps even if the final value differs. '
         'Advantages and limitations must both appear for full marks.'),
        ('Model-answer outlines - Sections C and D', section_c,
         'Section C: introduction (2), detailed discussion (6), comparison table (4), '
         'example and conclusion (3). Section D: requirements (3), feasible plan (4), '
         'risks and fallback (3).'),
    ]
    for title, qs, marking in outline_pages:
        story.append(_p(title, s['h1']))
        story.append(_p(marking, s['small']))
        for q in qs:
            story.append(_p(q, s['q']))
            story.append(_p('Outline: definition and conditions first; main points in logical '
                            'order, one idea per paragraph; labelled diagram or worked example; '
                            'limitations/comparison where asked; concluding line answering the '
                            f'question. Use {subject} key terms accurately.', s['body']))
        story.append(PageBreak())

    # Page 11: important topics
    story.append(_p('Important topics for this subject', s['h1']))
    story.append(_p('These topics carry the most weight in this paper and in recent '
                    'previous papers. Revise them first.', s['body']))
    story.append(_table([['Topic', 'Revise by']] +
                        [[t, 'Definition, diagram/example, one previous question']
                         for t in topics],
                        [85 * mm, 85 * mm], s))
    story.append(_callout('Revision strategy',
                          'Attempt this paper once under time. Then revise only the topics '
                          'where you lost marks, using the notes in CampusNotes, and re-attempt '
                          'those questions after two days.', s))
    story.append(PageBreak())

    # Page 12: marking scheme / self assessment
    story.append(_p('Marking scheme and self-assessment', s['h1']))
    story.append(_table(
        [['Section', 'Full marks', 'Your score', 'Weak topic to revise'],
         ['A - Short answers', '20', '', ''],
         ['B - Medium answers', '40', '', ''],
         ['C - Long answers', '30', '', ''],
         ['D - Case / problem', '10', '', ''],
         ['Total', '100', '', '']],
        [55 * mm, 35 * mm, 35 * mm, 45 * mm], s))
    story.append(_p('How examiners award marks', s['h2']))
    story += _bullets([
        'Correct definition and conditions stated at the start.',
        'Logical order: one idea per paragraph, steps shown for problems.',
        'A labelled diagram or a concrete example supporting the theory.',
        'Comparison or limitations discussed where the question demands it.',
        'A concluding line that answers the exact question asked.',
        'Neat presentation: headings, underlined key terms, no overwriting.',
    ], s)
    story.append(_p(f'End of paper - {paper.title} - {subject}. '
                    'Practice edition generated by CampusNotes for revision.', s['small']))
    return _build(story, f'{paper.title} - CampusNotes', f'{subject} - Previous paper')


# ----------------------------------------------------------------- assignments
def assignment_pdf(assignment):
    """10-page assignment brief PDF."""
    s = _styles()
    subject = assignment.subject.name if getattr(assignment, 'subject', None) else 'General'
    code = assignment.subject.code if getattr(assignment, 'subject', None) and assignment.subject.code else ''
    branch = getattr(assignment, 'branch', None) or '-'
    semester = getattr(assignment, 'semester', None)
    faculty = assignment.creator.full_name if getattr(assignment, 'creator', None) else 'Faculty'
    deadline = getattr(assignment, 'deadline', None)
    deadline_text = deadline.strftime('%d %b %Y, %I:%M %p') if deadline else '-'
    marks = getattr(assignment, 'max_marks', None) or 10
    desc = (getattr(assignment, 'description', '') or '').strip()
    sentences = _sentences(desc)

    story = []
    _cover(story, s, 'ASSIGNMENT BRIEF', assignment.title,
           f'{subject}' + (f' ({code})' if code else ''),
           [['Subject', f'{subject}' + (f' - {code}' if code else '')],
            ['Branch / Semester', f'{branch}' + (f' / Semester {semester}' if semester else '')],
            ['Given by', faculty],
            ['Deadline', deadline_text],
            ['Maximum marks', str(marks)],
            ['Pages', f'{ASSIGNMENT_PAGES} pages - brief, tasks, guidance, rubric and checklist']])

    story.append(_p('Assignment brief', s['h1']))
    story.append(_p(desc or f'Complete the tasks below for {subject} and submit your work '
                            'through CampusNotes before the deadline.', s['body']))
    story.append(_p('Learning outcomes', s['h2']))
    story += _bullets([
        f'Apply the core concepts of {subject} to a concrete problem.',
        'Present working and reasoning clearly, step by step.',
        'Support conclusions with examples, diagrams or data where relevant.',
        'Submit neat, original work in the required format and on time.',
    ], s)
    story.append(_callout('Deadline and submission',
                          f'Submit through CampusNotes before {deadline_text}. Late submissions '
                          'may lose marks. Keep a copy of your file until the assignment is '
                          'graded.', s))
    story.append(PageBreak())

    task_pages = [
        ('Task 1 - Understand the problem',
         'Read the brief twice. List the given data, the expected output and every '
         'assumption you need to make. Identify which concepts from the subject apply and '
         'note the relevant unit and topics from your class notes.'),
        ('Task 2 - Plan your approach',
         'Write a short plan before starting: the sequence of steps, the method or formula '
         'for each step, and how you will check the result. A clear plan prevents most '
         'midway confusion and shows the examiner your method.'),
        ('Task 3 - Carry out the work',
         'Execute the plan step by step, showing all working. Label diagrams, state units, '
         'and keep each step on its own line so the logic is easy to follow and award marks.'),
        ('Task 4 - Analyse and conclude',
         'Compare your result with expectations. Discuss limitations, possible improvements '
         'and one real-world application. End with a conclusion that answers the brief '
         'directly.'),
    ]
    for title, text in task_pages:
        story.append(_p(title, s['h1']))
        story.append(_p(text, s['body']))
        if sentences:
            story.append(_p('From the assignment description: ' +
                            ' '.join(sentences[:2]), s['body']))
        story.append(_p('What to include', s['h2']))
        story += _bullets([
            'Clear headings for each part of the task.',
            'Definitions stated before they are used.',
            'Working shown step by step, not only the final answer.',
            'One example or diagram supporting the explanation.',
            'A concluding line for this task.',
        ], s)
        story.append(_callout('Quality check',
                              'Read this section as an examiner would: could a classmate follow '
                              'it without asking you anything? If not, add the missing step or '
                              'definition before moving on.', s))
        story.append(PageBreak())

    story.append(_p('Guidance and common mistakes', s['h1']))
    story += _bullets([
        'Starting without a plan, then rewriting everything at the end.',
        'Copying definitions without applying them to the given problem.',
        'Skipping steps in calculations or omitting units and labels.',
        'No conclusion, or a conclusion that does not answer the brief.',
        'Submitting an unreadable scan or the wrong file format.',
        'Leaving submission to the last minute and missing the deadline.',
    ], s)
    story.append(_p('Academic integrity', s['h2']))
    story.append(_p('Submit your own work. You may discuss concepts with classmates and use '
                    'the notes in CampusNotes, but the writing, working and conclusions must '
                    'be yours. Mention any source you relied on at the end of your submission.',
                    s['body']))
    story.append(PageBreak())

    story.append(_p('Marking rubric', s['h1']))
    story.append(_table(
        [['Criterion', 'Weight', 'Excellent work shows'],
         ['Understanding of concepts', '30%', 'Correct definitions and conditions'],
         ['Method and working', '30%', 'Logical steps, all working shown'],
         ['Analysis and conclusion', '20%', 'Limitations, application, clear conclusion'],
         ['Presentation', '10%', 'Headings, labelled diagrams, neat layout'],
         ['Timeliness and format', '10%', 'Submitted before deadline in required format']],
        [55 * mm, 25 * mm, 90 * mm], s))
    story.append(_p(f'Total: {marks} marks. Method marks are awarded for correct steps even '
                    'if the final value differs, so never leave a task blank.', s['body']))
    story.append(PageBreak())

    story.append(_p('Submission checklist', s['h1']))
    story += _bullets([
        'Name, branch, semester and subject written on the first page.',
        'Every task attempted, with headings matching this brief.',
        'Diagrams labelled; units stated; conclusion included.',
        'File is readable, in PDF/DOCX/PPTX/TXT format, and named clearly.',
        f'Submitted on CampusNotes before {deadline_text}.',
        'A personal copy kept until grading is complete.',
    ], s)
    story.append(_callout('After submission',
                          'Watch CampusNotes notifications for grading and feedback. If feedback '
                          'points out a weak topic, revise it using the notes and Important '
                          'Topics for this subject.', s))
    story.append(PageBreak())

    story.append(_p('Summary', s['h1']))
    story.append(_p(f'{assignment.title} for {subject} is due on {deadline_text} and carries '
                    f'{marks} marks. Plan first, show your working, analyse the result and '
                    'conclude clearly. That sequence - not length alone - is what earns '
                    'full marks.', s['body']))
    story.append(_table(
        [['Item', 'Detail'],
         ['Assignment', assignment.title],
         ['Subject', f'{subject}' + (f' ({code})' if code else '')],
         ['Given by', faculty],
         ['Deadline', deadline_text],
         ['Maximum marks', str(marks)]],
        [52 * mm, 118 * mm], s))
    story.append(_p('End of assignment brief - generated by CampusNotes.', s['small']))
    return _build(story, f'{assignment.title} - CampusNotes', f'{subject} - Assignment')
