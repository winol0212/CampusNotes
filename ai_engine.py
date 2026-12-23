"""
CampusNotes AI Engine
=====================
Powers the AI tutor chat, flashcards, quizzes, the AI Tools page and the
floating campus assistant.

Two modes, chosen automatically:

  * Gemini mode   -> an admin saves a free Google Gemini API key on the
                     Admin -> AI Chatbot page (or set GEMINI_API_KEY). Every
                     feature then uses Gemini. An optional BACKUP key
                     (admin page, or GEMINI_API_KEY_BACKUP) is tried
                     automatically if the primary key hits its quota/rate
                     limit or is rejected.
  * Offline mode  -> no key needed. A built-in retrieval / extractive engine
                     keeps every feature working (lower quality, zero cost).

If a Gemini call ever fails (network, quota, bad JSON) the engine silently falls
back to offline mode so the UI never breaks. Key values are never logged or
returned; only the labels "Primary"/"Backup" and masked forms are shown.
"""

import os
import re
import json
import time
import random
import urllib.request
import urllib.error
from collections import Counter

from ai_module import (clean_text, generate_summary, identify_important_topics,
                       generate_exam_questions)

LLM_LABEL = "Gemini AI"
API_BASE = os.environ.get("GEMINI_API_BASE", "https://generativelanguage.googleapis.com/v1beta")
# gemini-2.5-flash has a free tier (no billing needed). Flash-Lite has the most generous free quota,
# so it is used automatically if the chosen model is rate-limited or unavailable.
DEFAULT_MODEL = "gemini-2.5-flash"
FALLBACK_MODELS = ["gemini-2.5-flash-lite"]
MAX_CONTEXT_CHARS = 12000
MODEL_RE = re.compile(r"^[A-Za-z0-9._-]{3,80}$")

STOPWORDS = set("""
a an the and or but if then else of to in on at by for with from as is are was were be been being
this that these those it its into than so such not no nor can could should would will shall may might
do does did done have has had having what which who whom whose when where why how also more most some
any each other their there them they you your yours we our ours he she his her him i me my about over
under after before between during while very just only same both few many much per via using use used
""".split())


class AIError(Exception):
    def __init__(self, message, status=None, raw=""):
        super().__init__(message)
        self.status = status
        self.raw = raw or ""      # Google's own wording (never contains the key)


_cache = {}


def cached(key, builder):
    """Tiny in-memory cache so repeated requests don't re-run the LLM."""
    if key not in _cache:
        if len(_cache) > 300:
            _cache.clear()
        _cache[key] = builder()
    return _cache[key]


# ------------------------------------------------------------ settings
_S = {"t": 0.0, "cfg": None}
_last = {"ok": None, "msg": "", "at": None, "model": "", "key_role": ""}


def clean_model(name):
    name = (name or "").strip()
    if name.startswith("models/"):
        name = name[len("models/"):]
    return name if MODEL_RE.match(name) else ""


def refresh_settings():
    """Forget the cached settings (call after the admin saves)."""
    _S["t"] = 0.0
    _cache.clear()


def get_config():
    """{key, model, enabled, source} - database value first, then environment variable."""
    if _S["cfg"] is not None and time.time() - _S["t"] < 20:
        return _S["cfg"]
    rows = {}
    try:
        from models import AppSetting
        rows = {r.key: r.value for r in AppSetting.query.filter(AppSetting.key.like("ai_%")).all()}
    except Exception:
        if _S["cfg"] is not None:
            return _S["cfg"]          # DB hiccup: keep using the last known settings
    env_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or ""
    db_key = (rows.get("ai_api_key") or "").strip()
    env_backup = os.environ.get("GEMINI_API_KEY_BACKUP") or ""
    db_backup = (rows.get("ai_api_key_backup") or "").strip()
    try:
        failover_at = float(rows.get("ai_last_failover_at") or 0) or None
    except (TypeError, ValueError):
        failover_at = None
    cfg = {
        "key": db_key or env_key,
        "source": "database" if db_key else ("environment" if env_key else "none"),
        "backup_key": db_backup or env_backup,
        "backup_source": "database" if db_backup else ("environment" if env_backup else "none"),
        "model": clean_model(rows.get("ai_model")) or clean_model(os.environ.get("GEMINI_MODEL")) or DEFAULT_MODEL,
        "enabled": rows.get("ai_enabled", "1") != "0",
        "last_failover_at": failover_at,
        "last_failover_reason": (rows.get("ai_last_failover_reason") or "").strip(),
    }
    _S["cfg"], _S["t"] = cfg, time.time()
    return cfg


def last_status():
    return dict(_last)


def active_key_label(cfg=None):
    """Which key is serving AI right now: 'Primary', 'Backup' or 'Offline'."""
    cfg = cfg or get_config()
    if not cfg["enabled"] or not (cfg["key"] or cfg.get("backup_key")):
        return "Offline"
    if not cfg["key"]:
        return "Backup"
    if _last.get("ok") and _last.get("key_role") == "backup":
        return "Backup"
    return "Primary"


def _record_failover(reason):
    """Remember (in memory + app_settings) that the backup key took over.
    Best-effort: never let bookkeeping break the AI answer. No key values stored."""
    at = time.time()
    _S["t"] = 0.0                       # re-read settings so Status shows it
    try:
        from sqlalchemy import text
        from models import db
        with db.engine.begin() as conn:
            for k, v in (("ai_last_failover_at", repr(at)),
                         ("ai_last_failover_reason", reason[:200])):
                conn.execute(text(
                    "INSERT INTO app_settings (key, value) VALUES (:k, :v) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value"),
                    {"k": k, "v": v})
    except Exception:
        pass


def mask_key(key):
    key = key or ""
    return (key[:4] + "\u2022" * 8 + key[-4:]) if len(key) > 10 else ("\u2022" * len(key))


# ---------------------------------------------------------------- LLM layer
def llm_available():
    cfg = get_config()
    return bool(cfg["key"] or cfg.get("backup_key")) and cfg["enabled"]


def mode_label():
    return LLM_LABEL if llm_available() else "Offline engine"


def _friendly_error(status, message):
    m = (message or "").lower()
    if status == 429:
        return "Quota or rate limit reached for this model (the free tier has daily and per-minute limits). Wait a bit or pick another model."
    if status == 400 and ("api key" in m or "api_key" in m):
        return "The API key is not valid. Copy it again from Google AI Studio."
    if status in (401, 403):
        return "The key was rejected (invalid, restricted, or the Generative Language API is not allowed for it)."
    if status == 404:
        return "That model name was not found for this key. Use 'Load models' to see valid names."
    if status == 400 and "location" in m:
        return "Gemini free tier is not available in your region."
    return message or "Unexpected error from Gemini."


def _gemini_request(url, key, payload, timeout):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if data else "GET",
                                 headers={"content-type": "application/json", "x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read().decode("utf-8")).get("error", {})
            msg = err.get("message", "")
            raw = (str(err.get("status", "")) + " " + msg).strip()
        except Exception:
            msg, raw = "", ""
        raise AIError(_friendly_error(e.code, msg), e.code, raw)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise AIError("Could not reach Google (check the internet connection): " + str(getattr(e, "reason", e)))


def _contents(user, history):
    """Gemini wants alternating 'user' / 'model' turns, starting with 'user'."""
    msgs = []
    for m in (history or [])[-8:]:
        role = "model" if m.get("role") == "assistant" else "user"
        content = str(m.get("content", ""))[:2000]
        if content.strip():
            if msgs and msgs[-1]["role"] == role:
                msgs[-1]["parts"][0]["text"] += "\n" + content
            else:
                msgs.append({"role": role, "parts": [{"text": content}]})
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    if msgs and msgs[-1]["role"] == "user":
        msgs[-1]["parts"][0]["text"] += "\n" + user
    else:
        msgs.append({"role": "user", "parts": [{"text": user}]})
    return msgs


def _generate(model, key, system, user, max_tokens, history, timeout):
    gen = {"maxOutputTokens": max_tokens, "temperature": 0.4}
    if "2.5-flash" in model:
        gen["thinkingConfig"] = {"thinkingBudget": 0}      # answers only, no hidden "thinking" tokens
    else:
        gen["maxOutputTokens"] = max_tokens + 2048         # headroom for models that always think
    payload = {"contents": _contents(user, history), "generationConfig": gen}
    if system:
        payload["systemInstruction"] = {"parts": [{"text": system}]}
    data = _gemini_request(f"{API_BASE}/models/{model}:generateContent", key, payload, timeout)
    cands = data.get("candidates") or []
    if not cands:
        reason = (data.get("promptFeedback") or {}).get("blockReason")
        raise AIError("The request was blocked by Gemini's safety filter." if reason else "Empty response")
    parts = (cands[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
    if not text:
        raise AIError("Empty response (finish reason: %s)" % cands[0].get("finishReason", "unknown"))
    return text


def _is_quota_error(e):
    blob = (str(e) + " " + getattr(e, "raw", "")).lower()
    return e.status == 429 or "resource_exhausted" in blob or "quota" in blob


def _is_key_error(e):
    """Primary key invalid/rejected: a backup key may still work, so fail over."""
    blob = (str(e) + " " + getattr(e, "raw", "")).lower()
    if e.status in (401, 403):
        return True
    return e.status == 400 and ("api key" in blob or "api_key" in blob)


def call_llm(system, user, max_tokens=1200, history=None, timeout=45, key=None, model=None, fallback=True):
    """One chat completion with Gemini (REST, stdlib only).

    Normal calls try, in order (max 3 attempts):
      1. Primary key + chosen model
      2. if quota/rate-limit or the primary key is rejected:
         Backup key + chosen model, then Backup key + flash-lite
         (if the model itself was missing/unavailable, flash-lite on the
         primary key is tried first, as before, then the backup key)
    An explicitly passed `key` (Test connection) is used alone, with no
    failover, so each key can be tested separately. Raises AIError when
    every attempt fails; callers then use the offline engine."""
    cfg = get_config()
    model = clean_model(model) or cfg["model"]
    lite = [m for m in FALLBACK_MODELS if m != model] if fallback else []
    if key:                                    # explicit key: test exactly this one
        attempts = [("primary", key, model)] + [("primary", key, m) for m in lite]
        backup = ""
    else:
        primary, backup = cfg["key"], cfg.get("backup_key") or ""
        if backup == primary:
            backup = ""                        # same key twice gains nothing
        first = ("primary", primary, model) if primary else ("backup", backup, model)
        if not first[1]:
            raise AIError("No API key configured")
        attempts = [first]
    err = None
    failover_reason = ""
    i = 0
    while i < len(attempts):
        role, k, m = attempts[i]
        i += 1
        try:
            text = _generate(m, k, system, user, max_tokens, history, timeout)
            _last.update(ok=True, msg="OK", at=time.time(), model=m, key_role=role)
            if role == "backup" and failover_reason:
                _record_failover(failover_reason)
            return text
        except AIError as e:
            err = e
            if key:
                if e.status not in (404, 429, 500, 503):
                    break
                continue
            quota, key_bad = _is_quota_error(e), _is_key_error(e)
            queued = {(r, mm) for r, _, mm in attempts}
            def queue(r, kk, mm):
                if (r, mm) not in queued and len(attempts) < 3:
                    attempts.append((r, kk, mm)); queued.add((r, mm))
            if role == "primary" and (quota or key_bad) and backup:
                failover_reason = ("Primary key quota/rate limit reached"
                                   if quota else "Primary key was rejected")
                queue("backup", backup, model)
                for lm in lite:
                    queue("backup", backup, lm)
            elif role == "primary" and e.status in (404, 500, 503) and lite:
                queue("primary", k, lite[0])
                if backup:
                    failover_reason = failover_reason or "Primary key/model unavailable"
                    queue("backup", backup, lite[0])
            elif role == "primary" and (quota or key_bad) and lite and not backup:
                queue("primary", k, lite[0])   # old behaviour, no backup saved
            elif role == "backup" and lite and (quota or e.status in (404, 500, 503)):
                for lm in lite:
                    queue("backup", k, lm)     # backup-only setup: still try flash-lite
            # other failures / network errors: no further attempts
    _last.update(ok=False, msg=str(err), at=time.time(), model=model,
                 key_role=attempts[-1][0] if attempts else "")
    raise err

def list_models(key, timeout=20):
    """Model ids this key can use for chat (generateContent)."""
    data = _gemini_request(f"{API_BASE}/models?pageSize=200", key, None, timeout)
    out = []
    for m in data.get("models", []):
        name = (m.get("name") or "").replace("models/", "")
        if "generateContent" in (m.get("supportedGenerationMethods") or []) and name.startswith("gemini"):
            out.append(name)
    return sorted(set(out))


def _json_from(text):
    """Pull the first JSON array/object out of an LLM reply."""
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    m = re.search(r"(\[.*\]|\{.*\})", text, re.S)
    if not m:
        raise AIError("No JSON found")
    try:
        return json.loads(m.group(1))
    except ValueError as e:
        raise AIError(str(e))


# ------------------------------------------------------------ text helpers
def split_sentences(text):
    text = re.sub(r"[ \t]+", " ", text or "")
    text = re.sub(r"\n+", ". ", text)
    parts = re.split(r"(?<=[.!?])\s+", text)
    out = []
    for p in parts:
        p = p.strip(" .\u2022-")
        if 25 <= len(p) <= 320:
            out.append(p)
    return out


def stem(w):
    """Very light suffix stripping so 'functions' matches 'function'."""
    if w.endswith("ies") and len(w) > 5:
        return w[:-3] + "y"
    for suf in ("ing", "es", "ed", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            return w[: -len(suf)]
    return w


def tokens(text):
    return [stem(w) for w in re.findall(r"[a-zA-Z][a-zA-Z0-9+#]{2,}", (text or "").lower())
            if w not in STOPWORDS]


def retrieve(text, query, k=3):
    """Return the k sentences most relevant to the query, in document order."""
    sentences = split_sentences(text)
    q = set(tokens(query))
    if not sentences or not q:
        return []
    df = Counter()
    sent_tokens = []
    for s in sentences:
        t = set(tokens(s))
        sent_tokens.append(t)
        df.update(t)
    n = len(sentences)
    scored = []
    for i, t in enumerate(sent_tokens):
        overlap = q & t
        if not overlap:
            continue
        score = sum(1.0 + (n / (1 + df[w])) ** 0.5 for w in overlap)
        scored.append((score, i))
    scored.sort(reverse=True)
    top = sorted(i for _, i in scored[:k])
    return [sentences[i] for i in top]


def _title_case(word):
    return word if any(c.isupper() for c in word[1:]) else word.capitalize()


# ------------------------------------------------------------- chat / Q&A
def answer_question(note_text, question, title="this note", history=None):
    """Answer a question about one note. Returns {answer, mode}."""
    question = (question or "").strip()[:1000]
    if not question:
        return {"answer": "Ask me anything about this note.", "mode": mode_label()}
    if not note_text or len(note_text) < 40:
        return {"answer": "I can't read any text from this file (scanned PDFs, images and legacy "
                          ".doc/.ppt files can't be analysed). Try a PDF, DOCX, PPTX or TXT upload.",
                "mode": mode_label()}
    if llm_available():
        try:
            system = ("You are CampusNotes AI, a friendly and precise university tutor. Answer the "
                      "student's question using ONLY the study material provided. If the material "
                      "does not cover it, say so briefly and then give a short, clearly-labelled "
                      "general explanation. Keep answers under 180 words. Use short paragraphs or "
                      "bullet points. For exam-style questions, structure the answer with a "
                      "definition, key points and an example.")
            user = f"STUDY MATERIAL ({title}):\n{note_text[:MAX_CONTEXT_CHARS]}\n\nQUESTION: {question}"
            return {"answer": call_llm(system, user, 700, history), "mode": LLM_LABEL}
        except AIError:
            pass
    hits = retrieve(note_text, question, 3)
    if not hits:
        topics = identify_important_topics(note_text, 5)
        return {"answer": "I couldn't find that in this note. Try different keywords, or ask about: "
                          + ", ".join(topics) + ".", "mode": "Offline engine"}
    answer = "Here's what the note says:\n" + "\n".join(f"- {h}" for h in hits)
    return {"answer": answer, "mode": "Offline engine"}


FAQ = [
    (("upload", "add note", "share note"), "Faculty and admins can upload notes from **Notes → Upload**. "
     "PDF, DOCX, PPTX and TXT files get instant AI summaries, flashcards and quizzes."),
    (("submit", "assignment"), "Open **Assignments**, pick one and use the submit box. Late submissions are "
     "flagged automatically, so watch the deadline."),
    (("deadline", "due"), "Deadlines are listed in **Assignments**; anything due soon is highlighted in red."),
    (("bookmark", "save note"), "Click **Bookmark** on any note. Find them again under your profile menu → Bookmarks."),
    (("timetable", "time table", "class schedule", "lab today", "next class"), "Open **Campus → Class timetable** to see your weekly classes. You get an alert up to an hour before each period, including lab reminders."),
    (("expire", "disappear", "gone", "timer"), "Faculty can set a timer on a note. When it ends, the note disappears from the student section, so read or download it in time. Look for the hourglass badge on a note."),
    (("quiz", "flashcard"), "Open any note and use the **Flashcards** or **Quiz** tabs. Finished quizzes earn XP and "
     "build your streak."),
    (("pomodoro", "timer", "focus"), "Use the timer button at the bottom-right for a Pomodoro session (25 min focus, 5 min break)."),
    (("dark", "theme"), "Use the moon/sun button in the top bar to switch dark mode."),
    (("shortcut", "search"), "Press **Ctrl/Cmd + K** anywhere to search notes, assignments and pages."),
]


def campus_assistant(question, notes, history=None):
    """
    Global assistant. `notes` is a list of dicts: id, title, subject, text.
    Returns {answer, sources:[{id,title}], mode}.
    """
    question = (question or "").strip()[:1000]
    if not question:
        return {"answer": "Ask me about your notes, assignments or how to use CampusNotes.",
                "sources": [], "mode": mode_label()}

    q_low = question.lower()
    if re.fullmatch(r"(hi+|hello|hey+|namaste|good (morning|afternoon|evening))[\s!.]*", q_low):
        return {"answer": "Hi! 👋 I'm CampusNotes AI. Ask me about your notes, assignments, "
                          "timetable or exam prep — for example, \"Explain normalisation from my notes\".",
                "sources": [], "mode": mode_label()}
    q_tokens = set(tokens(question))

    scored = []
    for n in notes:
        blob = f"{n['title']} {n.get('subject') or ''} {n.get('topics') or ''}"
        score = 3 * len(q_tokens & set(tokens(blob))) + len(q_tokens & set(tokens(n["text"][:6000])))
        if score:
            scored.append((score, n))
    scored.sort(key=lambda x: -x[0])
    best = [n for _, n in scored[:3]]
    sources = [{"id": n["id"], "title": n["title"]} for n in best]
    faq_hit = next((reply for keys, reply in FAQ if any(k in q_low for k in keys)), None)
    strong_note_match = bool(scored) and scored[0][0] >= 3   # title/subject/topic hit, not a stray word

    if llm_available():
        try:
            ctx = ""
            for n in best:
                snippets = retrieve(n["text"], question, 4) or split_sentences(n["text"])[:3]
                ctx += f"\n### {n['title']}\n" + " ".join(snippets)[:2500] + "\n"
            system = ("You are CampusNotes AI, a helpful campus study assistant inside a notes-sharing "
                      "platform (features: notes with AI summaries/flashcards/quizzes, assignments, "
                      "announcements, class timetable with alerts, timed notes, exam planner, bookmarks, analytics). Use the provided note excerpts "
                      "when relevant and mention the note title you used. Be concise (under 150 words).")
            user = f"NOTE EXCERPTS:{ctx or ' (none matched)'}\n\nQUESTION: {question}"
            return {"answer": call_llm(system, user, 600, history), "sources": sources, "mode": LLM_LABEL}
        except AIError:
            pass

    if faq_hit and not strong_note_match:
        return {"answer": faq_hit, "sources": [], "mode": "Offline engine"}
    if best:
        top = best[0]
        hits = retrieve(top["text"], question, 2)
        if hits:
            ans = f"From **{top['title']}**:\n" + "\n".join(f"- {h}" for h in hits)
            if len(best) > 1:
                ans += "\n\nAlso relevant: " + ", ".join(n["title"] for n in best[1:])
            return {"answer": ans, "sources": sources, "mode": "Offline engine"}
    if faq_hit:
        return {"answer": faq_hit, "sources": [], "mode": "Offline engine"}
    return {"answer": "I couldn't find a match in your notes. Try different keywords, browse **Notes**, "
                      "or ask how to upload, submit an assignment, join a group or use the quiz.",
            "sources": [], "mode": "Offline engine"}


# -------------------------------------------------------------- flashcards
_DEF_RE = re.compile(r"^(?P<subj>[A-Z][\w\s\-/()+#]{2,60}?)\s+(?P<verb>is|are|refers to|means|can be defined as)\s+(?P<rest>.+)$")


def _offline_flashcards(text, n):
    sentences = split_sentences(text)
    cards, seen = [], set()
    for s in sentences:                                   # 1) definition-style sentences
        m = _DEF_RE.match(s)
        if m and len(m.group("subj").split()) <= 6:
            subj = m.group("subj").strip()
            if subj.lower() in seen or subj.lower().split()[0] in STOPWORDS:
                continue
            seen.add(subj.lower())
            cards.append({"q": f"{'What are' if m.group('verb') == 'are' else 'What is'} {subj}?", "a": s})
            if len(cards) >= n:
                return cards
    for topic in identify_important_topics(text, 12):    # 2) topic -> best sentence
        if topic.lower() in seen:
            continue
        hit = retrieve(text, topic, 1)
        if hit and len(hit[0]) > 40:
            seen.add(topic.lower())
            cards.append({"q": f"Explain: {topic}", "a": hit[0]})
            if len(cards) >= n:
                break
    return cards


def generate_flashcards(text, n=8):
    if not text or len(text) < 100:
        return {"cards": [], "mode": mode_label()}
    if llm_available():
        try:
            system = ("You create study flashcards. Return ONLY a JSON array of objects with keys "
                      "\"q\" (short question) and \"a\" (answer under 35 words). No markdown.")
            raw = call_llm(system, f"Create {n} flashcards from this material:\n{text[:MAX_CONTEXT_CHARS]}", 1500)
            data = _json_from(raw)
            cards = [{"q": str(c["q"])[:240], "a": str(c["a"])[:500]} for c in data
                     if isinstance(c, dict) and c.get("q") and c.get("a")]
            if cards:
                return {"cards": cards[:n], "mode": LLM_LABEL}
        except (AIError, KeyError, TypeError):
            pass
    return {"cards": _offline_flashcards(text, n), "mode": "Offline engine"}


# -------------------------------------------------------------------- quiz
def _offline_quiz(text, n):
    topics = identify_important_topics(text, 14)
    topics = [t for t in topics if len(t) > 3 and " " not in t.strip()]
    sentences = split_sentences(text)
    rng = random.Random(len(text))
    questions, used = [], set()
    for topic in topics:
        if len(questions) >= n:
            break
        pat = re.compile(r"\b" + re.escape(topic) + r"\b", re.I)
        sent = next((s for s in sentences if pat.search(s) and 45 <= len(s) <= 240 and s not in used), None)
        if not sent:
            continue
        distractors = [t for t in topics if t.lower() != topic.lower()]
        if len(distractors) < 3:
            continue
        opts = rng.sample(distractors, 3) + [topic]
        rng.shuffle(opts)
        used.add(sent)
        questions.append({
            "question": "Fill in the blank: " + pat.sub("_____", sent),
            "options": opts,
            "answer": opts.index(topic),
            "explanation": sent,
            "topic": topic,
        })
    return questions


def generate_quiz(text, n=5):
    if not text or len(text) < 150:
        return {"questions": [], "mode": mode_label()}
    if llm_available():
        try:
            system = ("You write university multiple-choice quizzes. Return ONLY a JSON array. Each item: "
                      "{\"question\": str, \"options\": [4 strings], \"answer\": index 0-3, "
                      "\"explanation\": one sentence, \"topic\": 1-3 word topic name}. Make distractors plausible. No markdown.")
            raw = call_llm(system, f"Write {n} questions from this material:\n{text[:MAX_CONTEXT_CHARS]}", 2200)
            data = _json_from(raw)
            qs = []
            for q in data:
                opts = [str(o)[:200] for o in q["options"]][:4]
                ans = int(q["answer"])
                if len(opts) == 4 and 0 <= ans < 4:
                    qs.append({"question": str(q["question"])[:400], "options": opts, "answer": ans,
                               "explanation": str(q.get("explanation", ""))[:400],
                               "topic": str(q.get("topic") or " ".join(str(q["question"]).split()[:5]))[:100]})
            if qs:
                return {"questions": qs[:n], "mode": LLM_LABEL}
        except (AIError, KeyError, TypeError, ValueError):
            pass
    return {"questions": _offline_quiz(text, n), "mode": "Offline engine"}


# ---------------------------------------------------- AI Tools (free text)
def run_text_tool(mode, text, allow_llm=True):
    """Dispatcher used by the AI Tools page and the public landing demo."""
    text = (text or "").strip()[:MAX_CONTEXT_CHARS]
    if len(text) < 80:
        return {"error": "Please paste at least a few sentences (80+ characters)."}

    use_llm = allow_llm and llm_available()
    if mode == "summary":
        if use_llm:
            try:
                out = call_llm("You summarise study material for students. Give a 4-6 sentence summary "
                               "followed by 3-5 bullet 'key takeaways'. Be faithful to the text.",
                               text, 700)
                return {"kind": "text", "text": out, "mode": LLM_LABEL}
            except AIError:
                pass
        return {"kind": "text", "text": generate_summary(text, 5), "mode": "Offline engine"}

    if mode == "topics":
        return {"kind": "topics", "topics": identify_important_topics(text, 10), "mode": "Offline engine"}

    if mode == "questions":
        if use_llm:
            try:
                raw = call_llm("Return ONLY JSON: {\"4_mark\":[3 short questions],\"7_mark\":[3 questions],"
                               "\"10_mark\":[2 long questions]} for this study material.", text, 1200)
                data = _json_from(raw)
                if isinstance(data, dict) and data.get("4_mark"):
                    return {"kind": "questions", "questions": data, "mode": LLM_LABEL}
            except (AIError, TypeError):
                pass
        return {"kind": "questions", "questions": generate_exam_questions(text), "mode": "Offline engine"}

    if mode == "flashcards":
        r = generate_flashcards(text, 8) if use_llm else {"cards": _offline_flashcards(text, 8), "mode": "Offline engine"}
        return {"kind": "flashcards", "cards": r["cards"], "mode": r["mode"]}

    if mode == "quiz":
        r = generate_quiz(text, 5) if use_llm else {"questions": _offline_quiz(text, 5), "mode": "Offline engine"}
        return {"kind": "quiz", "questions": r["questions"], "mode": r["mode"]}

    return {"error": "Unknown tool."}


def study_kit_markdown(note, topics, questions, cards):
    """Build a downloadable Markdown study kit."""
    lines = [f"# Study Kit: {note.title}", ""]
    if note.subject:
        lines.append(f"*{note.subject.name}*  ")
    lines += [f"*Generated by CampusNotes AI*", ""]
    if note.summary:
        lines += ["## Summary", "", note.summary, ""]
    if topics:
        lines += ["## Important topics", ""] + [f"- {t}" for t in topics] + [""]
    if questions:
        lines += ["## Exam questions", ""]
        for key, label in (("4_mark", "4 marks"), ("7_mark", "7 marks"), ("10_mark", "10 marks")):
            if questions.get(key):
                lines += [f"### {label}", ""] + [f"{i}. {q}" for i, q in enumerate(questions[key], 1)] + [""]
    if cards:
        lines += ["## Flashcards", ""]
        for c in cards:
            lines += [f"**Q:** {c['q']}  ", f"**A:** {c['a']}", ""]
    return "\n".join(lines)
