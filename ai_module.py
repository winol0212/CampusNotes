"""
AI-Assisted Learning Module for CampusNotes
Generates summaries, important topics, and exam-oriented questions
from uploaded study materials.
"""

import re
import json
from collections import Counter

def extract_text_from_pdf(filepath):
    """Extract text from PDF using PyPDF2 / pdfplumber"""
    text = ""
    try:
        import pdfplumber
        with pdfplumber.open(filepath) as pdf:
            for page in pdf.pages:
                page_text = page.extract_text()
                if page_text:
                    text += page_text + "\n"
    except Exception:
        try:
            try:
                from PyPDF2 import PdfReader
            except ImportError:
                from pypdf import PdfReader
            reader = PdfReader(filepath)
            for page in reader.pages:
                page_text = page.extract_text()
                if page_text:
                    text += page_text + "\n"
        except Exception as e:
            # Don't store error messages as note text - that caused
            # "Insufficient content" summaries. Log and return empty instead.
            print(f"[PDF extraction failed] {e}. Run: pip install -r requirements.txt")
            text = ""
    return text.strip()

def extract_text_from_docx(filepath):
    """Extract text from a .docx file (needs python-docx)"""
    try:
        import docx
        d = docx.Document(filepath)
        parts = [p.text for p in d.paragraphs if p.text.strip()]
        for table in d.tables:
            for row in table.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        return "\n".join(parts).strip()
    except ImportError:
        print("[DOCX extraction failed] Run: pip install python-docx")
        return ""
    except Exception as e:
        print(f"[DOCX extraction failed] {e}")
        return ""

def extract_text_from_pptx(filepath):
    """Extract text from a .pptx file (needs python-pptx)"""
    try:
        from pptx import Presentation
        prs = Presentation(filepath)
        parts = []
        for slide in prs.slides:
            for shape in slide.shapes:
                if getattr(shape, "has_text_frame", False) and shape.text_frame.text.strip():
                    parts.append(shape.text_frame.text.strip())
        return "\n".join(parts).strip()
    except ImportError:
        print("[PPTX extraction failed] Run: pip install python-pptx")
        return ""
    except Exception as e:
        print(f"[PPTX extraction failed] {e}")
        return ""

def clean_text(text):
    """Basic text cleaning"""
    text = re.sub(r'\s+', ' ', text)
    text = re.sub(r'[^\w\s.,;:!?()-]', '', text)
    return text.strip()

def generate_summary(text, max_sentences=5):
    """Generate a concise summary using extractive summarization (frequency-based)"""
    if not text or len(text) < 100:
        return "Insufficient content to generate a meaningful summary."
    
    text = clean_text(text)
    sentences = re.split(r'(?<=[.!?])\s+', text)
    sentences = [s.strip() for s in sentences if len(s.strip()) > 30]
    
    if len(sentences) <= max_sentences:
        return " ".join(sentences)
    
    # Word frequency
    words = re.findall(r'\b[a-zA-Z]{4,}\b', text.lower())
    stopwords = {'this', 'that', 'with', 'from', 'have', 'been', 'were', 'they', 
                 'their', 'which', 'would', 'could', 'should', 'about', 'there',
                 'these', 'those', 'other', 'into', 'than', 'then', 'when', 'what',
                 'where', 'while', 'after', 'before', 'under', 'over', 'also', 'more',
                 'most', 'some', 'such', 'only', 'same', 'both', 'each', 'few', 'many'}
    words = [w for w in words if w not in stopwords]
    freq = Counter(words)
    
    # Score sentences
    scored = []
    for i, sent in enumerate(sentences):
        score = sum(freq.get(w.lower(), 0) for w in re.findall(r'\b[a-zA-Z]{4,}\b', sent))
        scored.append((score, i, sent))
    
    scored.sort(reverse=True)
    top = sorted(scored[:max_sentences], key=lambda x: x[1])
    summary = " ".join([s[2] for s in top])
    return summary[:1500] + ("..." if len(summary) > 1500 else "")

def identify_important_topics(text, top_n=8):
    """Identify important topics using keyword extraction"""
    if not text or len(text) < 50:
        return ["Insufficient content for topic identification"]
    
    text = clean_text(text)
    # Extract potential topic phrases (capitalized words, multi-word)
    words = re.findall(r'\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*\b', text)
    # Also frequent technical terms
    all_words = re.findall(r'\b[a-zA-Z]{5,}\b', text.lower())
    stopwords = {'which', 'there', 'their', 'about', 'would', 'could', 'should',
                 'these', 'those', 'other', 'after', 'before', 'while', 'where',
                 'being', 'having', 'doing', 'using', 'based', 'system', 'method',
                 'example', 'chapter', 'section', 'figure', 'table', 'page'}
    all_words = [w for w in all_words if w not in stopwords]
    
    freq = Counter(all_words)
    topics = [word.title() for word, count in freq.most_common(top_n) if count >= 2]
    
    # Add some multi-word if available
    for phrase in Counter(words).most_common(5):
        if phrase[0] not in topics and len(phrase[0]) > 5:
            topics.append(phrase[0])
    
    return topics[:top_n] if topics else ["General Concepts", "Key Principles"]

def generate_exam_questions(text, topics=None):
    """Generate 4-mark, 7-mark, and 10-mark examination-oriented questions"""
    if not text or len(text) < 100:
        return {
            "4_mark": ["Explain the basic concept covered in this material."],
            "7_mark": ["Discuss the main ideas presented in the study material with examples."],
            "10_mark": ["Critically analyze the key topics and their applications as discussed in the notes."]
        }
    
    if topics is None:
        topics = identify_important_topics(text)
    
    questions = {
        "4_mark": [],
        "7_mark": [],
        "10_mark": []
    }
    
    # Templates for different mark patterns
    templates_4 = [
        "Define and briefly explain {topic}.",
        "List the key characteristics of {topic}.",
        "What is {topic}? Give a short explanation.",
        "State the importance of {topic} in the given context.",
        "Differentiate between related concepts involving {topic}."
    ]
    
    templates_7 = [
        "Explain {topic} in detail with suitable examples.",
        "Discuss the working/principle of {topic}.",
        "Describe the advantages and disadvantages of {topic}.",
        "How does {topic} contribute to the overall system/process?",
        "Illustrate {topic} with a neat diagram/explanation and discuss its applications."
    ]
    
    templates_10 = [
        "Critically analyze {topic} and discuss its significance, applications, and limitations.",
        "Explain {topic} in depth. Include its architecture/process, key components, and real-world use cases.",
        "Compare and contrast different approaches related to {topic}. Support your answer with examples.",
        "Design a solution/scenario involving {topic} and justify your approach with theoretical concepts.",
        "Evaluate the role of {topic} in modern systems. Discuss challenges and future scope."
    ]
    
    used_topics = topics[:5] if topics else ["the main concept"]
    
    for i, topic in enumerate(used_topics):
        if i < len(templates_4):
            questions["4_mark"].append(templates_4[i].format(topic=topic))
        if i < len(templates_7):
            questions["7_mark"].append(templates_7[i].format(topic=topic))
        if i < len(templates_10):
            questions["10_mark"].append(templates_10[i].format(topic=topic))
    
    # Ensure at least 3 of each
    while len(questions["4_mark"]) < 3:
        questions["4_mark"].append(f"Briefly explain an important concept from the study material (Topic {len(questions['4_mark'])+1}).")
    while len(questions["7_mark"]) < 3:
        questions["7_mark"].append(f"Discuss a key topic from the notes with examples (Topic {len(questions['7_mark'])+1}).")
    while len(questions["10_mark"]) < 2:
        questions["10_mark"].append(f"Provide a detailed analysis of a major theme covered in the material.")
    
    return questions

def process_note_ai(filepath, file_type='pdf'):
    """Full AI pipeline for a note file"""
    text = ""
    if file_type in ['pdf']:
        text = extract_text_from_pdf(filepath)
    elif file_type in ['txt']:
        try:
            with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                text = f.read()
        except:
            text = ""
    elif file_type == 'docx':
        text = extract_text_from_docx(filepath)
    elif file_type == 'pptx':
        text = extract_text_from_pptx(filepath)
    else:
        # Legacy .doc / .ppt need external converters
        print("[Extraction skipped] Legacy .doc/.ppt not supported. Upload PDF, DOCX, PPTX or TXT.")
        text = ""
    
    text = (text or "").strip()
    if len(text) < 50:
        return {
            "extracted_text": text[:5000] if text else "",
            "summary": "Unable to generate summary – limited or no extractable text.",
            "important_topics": json.dumps(["Content analysis pending"]),
            "exam_questions": json.dumps({
                "4_mark": ["Review the uploaded material and identify key definitions."],
                "7_mark": ["Discuss the main sections of the study material."],
                "10_mark": ["Prepare a comprehensive review based on the uploaded notes."]
            })
        }
    
    summary = generate_summary(text)
    topics = identify_important_topics(text)
    questions = generate_exam_questions(text, topics)
    
    return {
        "extracted_text": text[:30000],  # limit storage
        "summary": summary,
        "important_topics": json.dumps(topics),
        "exam_questions": json.dumps(questions)
    }
