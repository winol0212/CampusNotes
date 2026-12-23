// CampusNotes AI front-end: flashcards, quiz, chat, assistant, tools, demo
(function () {
    'use strict';
    const $ = (s, r = document) => r.querySelector(s);
    const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
    const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

    // Minimal, safe markdown: escape first, then **bold**, bullets, line breaks
    function md(text) {
        const lines = esc(text).split('\n');
        let html = '', inList = false;
        lines.forEach(l => {
            const m = l.match(/^\s*[-*•]\s+(.*)/);
            if (m) { if (!inList) { html += '<ul>'; inList = true; } html += `<li>${m[1]}</li>`; }
            else { if (inList) { html += '</ul>'; inList = false; } html += l.trim() ? `<div>${l}</div>` : ''; }
        });
        if (inList) html += '</ul>';
        return html.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    }

    const post = (url, body) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
        .then(async r => {
            let d; try { d = await r.json(); } catch (_) { d = { error: r.status === 401 || r.redirected ? 'Your session expired. Please log in again, then resend your message.' : `Server error (${r.status}). Please try again.` }; }
            return { ok: r.ok && !d.error, d };
        });

    // ---------------- Flashcards ----------------
    function renderFlashcards(el, cards) {
        if (!cards || !cards.length) { el.innerHTML = emptyMsg('Not enough text to build flashcards. Upload a PDF, DOCX, PPTX or TXT with more content.'); return; }
        let i = 0, order = cards.map((_, k) => k), known = new Set();
        el.innerHTML = `
          <div class="fc-scene"><div class="fc-card" tabindex="0" aria-label="Flashcard. Press space to flip">
            <div class="fc-face fc-front"><div class="fc-tag">Question</div><div class="fc-q"></div><small class="text-muted mt-3">Tap to flip</small></div>
            <div class="fc-face fc-back"><div class="fc-tag">Answer</div><div class="fc-a"></div></div></div></div>
          <div class="d-flex justify-content-center align-items-center gap-2 mt-3 flex-wrap">
            <button class="btn btn-sm btn-outline-secondary fc-prev"><i class="bi bi-arrow-left"></i></button>
            <span class="small text-muted fc-pos"></span>
            <button class="btn btn-sm btn-outline-secondary fc-next"><i class="bi bi-arrow-right"></i></button>
            <button class="btn btn-sm btn-outline-primary fc-shuffle ms-2"><i class="bi bi-shuffle"></i> Shuffle</button>
            <button class="btn btn-sm btn-outline-success fc-know"><i class="bi bi-check2"></i> I know this</button>
          </div>`;
        const card = $('.fc-card', el);
        function show() {
            const c = cards[order[i]];
            card.classList.remove('flipped');
            $('.fc-q', el).textContent = c.q; $('.fc-a', el).textContent = c.a;
            $('.fc-pos', el).textContent = `${i + 1} / ${cards.length} · ${known.size} known`;
        }
        const go = d => { i = (i + d + cards.length) % cards.length; setTimeout(show, card.classList.contains('flipped') ? 180 : 0); card.classList.remove('flipped'); };
        card.addEventListener('click', () => card.classList.toggle('flipped'));
        card.addEventListener('keydown', e => {
            if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); card.classList.toggle('flipped'); }
            if (e.key === 'ArrowRight') go(1); if (e.key === 'ArrowLeft') go(-1);
        });
        $('.fc-next', el).onclick = () => go(1);
        $('.fc-prev', el).onclick = () => go(-1);
        $('.fc-shuffle', el).onclick = () => { order.sort(() => Math.random() - .5); i = 0; show(); };
        $('.fc-know', el).onclick = () => { known.add(order[i]); if (known.size === cards.length) { $('.fc-pos', el).textContent = '🎉 All cards mastered!'; } else go(1); };
        show();
    }

    // ---------------- Quiz ----------------
    function renderQuiz(el, qs, opts = {}) {
        if (!qs || !qs.length) { el.innerHTML = emptyMsg('Not enough text to build a quiz yet. Upload a PDF, DOCX, PPTX or TXT with more content.'); return; }
        let i = 0, score = 0, answered = false, results = [];
        function ask() {
            const q = qs[i]; answered = false;
            el.innerHTML = `
              <div class="d-flex justify-content-between small text-muted mb-1"><span>Question ${i + 1} of ${qs.length}</span><span><i class="bi bi-lightning-charge-fill text-warning"></i> ${score * 10} XP</span></div>
              <div class="xp-bar mb-3"><div style="width:${(i / qs.length) * 100}%"></div></div>
              <h6 class="fw-semibold mb-3">${esc(q.question)}</h6>
              <div class="qz-opts">${q.options.map((o, k) => `<button class="qz-opt" data-k="${k}"><span class="k">${'ABCD'[k]}</span><span>${esc(o)}</span></button>`).join('')}</div>
              <div class="qz-explain small mt-2"></div>
              <div class="text-end mt-3"><button class="btn btn-primary btn-sm qz-next d-none">${i === qs.length - 1 ? 'See results' : 'Next'} <i class="bi bi-arrow-right"></i></button></div>`;
            $$('.qz-opt', el).forEach(b => b.onclick = () => {
                if (answered) return; answered = true;
                const k = +b.dataset.k, right = q.answer;
                $$('.qz-opt', el).forEach(x => { x.disabled = true; if (+x.dataset.k === right) x.classList.add('correct'); });
                if (k === right) score++; else b.classList.add('wrong');
                results.push({ topic: q.topic || q.question.slice(0, 60), correct: k === right });
                if (q.explanation) $('.qz-explain', el).innerHTML = `<div class="p-2 rounded-3 bg-body-tertiary"><i class="bi bi-lightbulb text-warning"></i> ${esc(q.explanation)}</div>`;
                $('.qz-next', el).classList.remove('d-none');
            });
            $('.qz-next', el).onclick = () => { i++; i < qs.length ? ask() : finish(); };
        }
        function finish() {
            const pct = Math.round(100 * score / qs.length);
            const col = pct >= 80 ? '#10b981' : pct >= 50 ? '#f59e0b' : '#ef4444';
            el.innerHTML = `
              <div class="text-center py-3">
                <div class="score-ring" style="background:conic-gradient(${col} ${pct}%, var(--surface-2) 0)"><div class="d-flex align-items-center justify-content-center rounded-circle" style="width:100px;height:100px;background:var(--surface)">${pct}%</div></div>
                <h5 class="fw-bold mt-3 mb-1">${pct >= 80 ? 'Outstanding! 🎉' : pct >= 50 ? 'Good effort! 💪' : 'Keep practising 📚'}</h5>
                <p class="text-muted mb-1">You got ${score} of ${qs.length} right · <strong>+${score * 10} XP</strong></p>
                <p class="small text-muted qz-saved mb-3"></p>
                <button class="btn btn-outline-primary btn-sm qz-retry"><i class="bi bi-arrow-repeat"></i> Try again</button>
              </div>`;
            $('.qz-retry', el).onclick = () => { i = 0; score = 0; results = []; ask(); };
            if (opts.onFinish) opts.onFinish(score, qs.length, msg => { const s = $('.qz-saved', el); if (s) s.textContent = msg; }, results);
        }
        ask();
    }

    function renderQuestions(el, q) {
        const groups = [['4_mark', '4-Mark', 'mark-badge-4'], ['7_mark', '7-Mark', 'mark-badge-7'], ['10_mark', '10-Mark', 'mark-badge-10']];
        el.innerHTML = groups.filter(g => q[g[0]] && q[g[0]].length).map(g =>
            `<div class="mb-3"><span class="badge ${g[2]} mb-2">${g[1]} Questions</span>` +
            q[g[0]].map((t, k) => `<div class="question-card p-3 mb-2 shadow-sm">${k + 1}. ${esc(t)}</div>`).join('') + '</div>').join('');
    }

    function emptyMsg(t) { return `<div class="text-center text-muted py-4"><i class="bi bi-inbox fs-2 d-block mb-2"></i>${esc(t)}</div>`; }
    function loader(t) { return `<div class="text-center text-muted py-4"><div class="spinner-border spinner-border-sm me-2"></div>${esc(t)}</div>`; }

    // ---------------- Generic chat ----------------
    function chat(cfg) {
        const log = cfg.log, form = cfg.form, input = cfg.input, history = [];
        function add(role, html) {
            const row = document.createElement('div'); row.className = 'chat-row ' + (role === 'user' ? 'me' : 'ai');
            const av = document.createElement('span'); av.className = 'chat-av'; av.innerHTML = role === 'user' ? '<i class="bi bi-person"></i>' : '<i class="bi bi-stars"></i>';
            const d = document.createElement('div');
            d.className = 'chat-bubble ' + (role === 'user' ? 'mine' : 'theirs'); d.innerHTML = html;
            row.append(av, d); log.appendChild(row); log.scrollTop = log.scrollHeight; return d;
        }
        async function send(text) {
            text = text.trim(); if (!text) return;
            add('user', esc(text)); input.value = '';
            const t = add('assistant', '<span class="typing"><span></span><span></span><span></span></span>');
            try {
                const { ok, d } = await post(cfg.url, { question: text, history: history.slice(-6) });
                let html = md(ok ? d.answer : (d.error || 'Something went wrong.'));
                if (d.sources && d.sources.length) html += '<div class="mt-2 small">Sources: ' + d.sources.map(s => `<a href="/notes/${s.id}">${esc(s.title)}</a>`).join(' · ') + '</div>';
                t.innerHTML = html;
                if (ok) history.push({ role: 'user', content: text }, { role: 'assistant', content: d.answer || '' });
                if (cfg.onMode && d.mode) cfg.onMode(d.mode);
            } catch (_) { t.textContent = '⚠️ Could not reach the server. Your message is above — check your connection and send it again.'; }
            log.scrollTop = log.scrollHeight;
        }
        form.addEventListener('submit', e => { e.preventDefault(); send(input.value); });
        (cfg.chips || []).forEach(c => c.addEventListener('click', () => send(c.dataset.q || c.textContent)));
        if (cfg.greeting) add('assistant', cfg.greeting);
        if (cfg.clear) cfg.clear.addEventListener('click', () => { log.innerHTML = ''; history.length = 0; if (cfg.greeting) add('assistant', cfg.greeting); });
        return { send };
    }

    // ---------------- Floating campus assistant ----------------
    function initAssistant() {
        const panel = $('#aiPanel'); if (!panel) return;
        const btn = $('#aiBtn');
        function closePanel() { panel.classList.remove('open'); btn.setAttribute('aria-expanded', 'false'); window.cnPanelLock && window.cnPanelLock(false); }
        btn.setAttribute('aria-expanded', 'false');
        btn.addEventListener('click', () => {
            const open = panel.classList.toggle('open');
            btn.setAttribute('aria-expanded', String(open));
            if (open) { $('#timerPanel')?.classList.remove('open'); $('#aiInput').focus(); }
            window.cnPanelLock && window.cnPanelLock(open);
        });
        $('#aiClose').addEventListener('click', closePanel);
        document.addEventListener('click', e => {
            if (panel.classList.contains('open') && !e.target.closest('#aiPanel') && !e.target.closest('#aiBtn')) closePanel();
        });
        document.addEventListener('keydown', e => { if (e.key === 'Escape') closePanel(); });
        chat({ log: $('#aiLog'), form: $('#aiChatForm'), input: $('#aiInput'), url: '/api/assistant', chips: $$('.sugg', panel),
               greeting: 'Hi! 👋 I can search your notes, explain concepts and help you use CampusNotes. What do you need?',
               onMode: m => { const b = $('#aiMode'); if (b) b.textContent = m; } });
    }

    // ---------------- Note "Study Studio" tabs ----------------
    function initStudio() {
        const studio = $('#studio'); if (!studio) return;
        const id = studio.dataset.noteId, loaded = {};
        const quizEl = $('#quizBox'), cardsEl = $('#cardsBox');
        function load(kind) {
            if (loaded[kind]) return; loaded[kind] = true;
            if (kind === 'cards') {
                cardsEl.innerHTML = loader('Creating flashcards…');
                fetch(`/api/notes/${id}/flashcards`).then(r => r.json()).then(d => { renderFlashcards(cardsEl, d.cards); $('#cardsMode').textContent = d.mode; });
            } else if (kind === 'quiz') {
                quizEl.innerHTML = loader('Writing your quiz…');
                fetch(`/api/notes/${id}/quiz`).then(r => r.json()).then(d => {
                    $('#quizMode').textContent = d.mode;
                    renderQuiz(quizEl, d.questions, { onFinish: (s, t, say, results) => post(`/api/notes/${id}/quiz/submit`, { score: s, total: t, results }).then(({ ok, d }) => {
                        if (ok) say(`Saved · Level ${d.stats.level} · ${d.stats.streak}-day streak 🔥`);
                    }) });
                });
            }
        }
        $$('[data-studio-tab]', studio).forEach(b => b.addEventListener('shown.bs.tab', () => load(b.dataset.studioTab)));
        chat({ log: $('#noteChatLog'), form: $('#noteChatForm'), input: $('#noteChatInput'), url: `/api/notes/${id}/chat`,
               chips: $$('.note-sugg'), clear: $('#noteChatClear'), greeting: 'Ask me anything about this note. I\'ll answer from its content. 📖',
               onMode: m => { const b = $('#chatMode'); if (b) b.textContent = m; } });

        // open a tab straight from the URL, e.g. /notes/3#quiz
        const hashTab = { '#quiz': 'tab-quiz', '#cards': 'tab-cards', '#chat': 'tab-chat' }[location.hash];
        if (hashTab) { const t = $(`[data-bs-target="#${hashTab}"]`); if (t) bootstrap.Tab.getOrCreateInstance(t).show(); }

        // Listen (text-to-speech) + copy summary
        const listen = $('#listenBtn');
        if (listen) {
            if (!('speechSynthesis' in window)) listen.classList.add('d-none');
            listen.addEventListener('click', () => {
                if (speechSynthesis.speaking) { speechSynthesis.cancel(); listen.innerHTML = '<i class="bi bi-volume-up"></i> Listen'; return; }
                const u = new SpeechSynthesisUtterance($('#summaryText').textContent);
                u.onend = () => listen.innerHTML = '<i class="bi bi-volume-up"></i> Listen';
                speechSynthesis.speak(u); listen.innerHTML = '<i class="bi bi-stop-circle"></i> Stop';
            });
            window.addEventListener('beforeunload', () => speechSynthesis.cancel());
        }
        const copy = $('#copyBtn');
        copy && copy.addEventListener('click', () => navigator.clipboard.writeText($('#summaryText').textContent).then(() => {
            copy.innerHTML = '<i class="bi bi-check2"></i> Copied'; setTimeout(() => copy.innerHTML = '<i class="bi bi-clipboard"></i> Copy', 1500); }));
    }

    // ---------------- Free-text tools (AI Tools page + landing demo) ----------------
    function renderTool(out, r) {
        if (r.error) { out.innerHTML = `<div class="text-danger"><i class="bi bi-exclamation-circle"></i> ${esc(r.error)}</div>`; return; }
        const badge = `<div class="mb-2"><span class="ai-badge ${r.mode === 'Gemini AI' ? 'live' : ''}"><i class="bi bi-circle-fill"></i> ${esc(r.mode)}</span></div>`;
        out.innerHTML = badge + '<div class="tool-body"></div>';
        const body = $('.tool-body', out);
        if (r.kind === 'text') body.innerHTML = md(r.text);
        else if (r.kind === 'topics') body.innerHTML = r.topics.map(t => `<span class="topic-badge">${esc(t)}</span>`).join('');
        else if (r.kind === 'questions') renderQuestions(body, r.questions);
        else if (r.kind === 'flashcards') renderFlashcards(body, r.cards);
        else if (r.kind === 'quiz') renderQuiz(body, r.questions);
    }
    function initTool(root, endpoint) {
        const text = $('.tool-text', root), out = $('.tool-out', root); let mode = 'summary', busy = 0;
        async function run() {
            const val = text.value.trim();
            if (val.length < 80) {
                out.innerHTML = `<div class="text-muted"><i class="bi bi-info-circle"></i> Paste at least a few sentences (80+ characters) or load a note, then your ${esc(mode)} will be generated.</div>`;
                return;
            }
            const ticket = ++busy;                       // ignore stale responses when the user switches tools quickly
            const myMode = mode;
            out.innerHTML = loader('Thinking…');
            try {
                const r = await fetch(endpoint, { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                                  body: JSON.stringify({ mode: myMode, text: text.value }) });
                let d; try { d = await r.json(); } catch (_) { d = { error: `Server error (${r.status}). Please try again.` }; }
                if (ticket === busy) renderTool(out, d);
            } catch (_) { if (ticket === busy) out.innerHTML = '<span class="text-danger">Network error.</span>'; }
        }
        $$('[data-tool]', root).forEach(b => b.addEventListener('click', () => {
            mode = b.dataset.tool;
            $$('[data-tool]', root).forEach(x => x.classList.toggle('active', x === b));
            run();                                        // run immediately: no separate Generate click needed
        }));
        $('.tool-run', root).addEventListener('click', run);
        const sample = $('.tool-sample', root);
        sample && sample.addEventListener('click', () => { text.value = sample.dataset.text; });
        const pick = $('.tool-note', root);
        pick && pick.addEventListener('change', () => {
            if (!pick.value) return;
            fetch(`/api/notes/${pick.value}/text`).then(r => r.json()).then(d => { text.value = d.text || ''; });
        });
    }

    document.addEventListener('DOMContentLoaded', () => {
        initAssistant(); initStudio();
        const tools = $('#aiTools'); if (tools) initTool(tools, '/api/ai/text');
        const demo = $('#liveDemo'); if (demo) initTool(demo, '/api/ai/demo');
    });
})();
