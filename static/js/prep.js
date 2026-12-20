// CampusNotes exam-prep JS: tick-boxes, spaced-repetition review, mock test, stats chart
(function () {
    'use strict';
    const $ = (s, r = document) => r.querySelector(s);
    const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
    const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    const post = (url, body) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) })
        .then(r => r.json().then(d => ({ ok: r.ok, d })));

    // ---------- generic tick-boxes (sessions, syllabus topics, prepared questions) ----------
    function initTicks() {
        document.addEventListener('change', async e => {
            const box = e.target.closest('input[data-post]'); if (!box) return;
            const row = box.closest('.session-row');
            try {
                const { ok, d } = await post(box.dataset.post);
                if (!ok) throw new Error();
                if (row) row.classList.toggle('done', box.checked);
                if (typeof d.progress === 'number') {
                    const bar = $(box.dataset.progressBar || ''), txt = $(box.dataset.progressText || '');
                    if (bar) bar.style.width = d.progress + '%';
                    if (txt) txt.textContent = d.progress + '%';
                }
                const card = box.closest('.card'), cnt = card && $('[id^="iq-count-"]', card);
                if (cnt) { const all = $$('input[data-post]', card); cnt.textContent = `${all.filter(x => x.checked).length}/${all.length} prepared`; }
            } catch (_) { box.checked = !box.checked; alert('Could not save. Please try again.'); }
        });
        const sub = $('#examSubject'), name = $('#examName');
        if (sub && name) sub.addEventListener('change', () => {
            const o = sub.selectedOptions[0];
            if (o && o.dataset.name && !name.value.trim()) name.value = o.dataset.name;
        });
    }

    // ---------- "Add to revision schedule" on a note ----------
    function initEnroll() {
        const b = $('#enrollBtn'); if (!b) return;
        b.addEventListener('click', async () => {
            b.disabled = true;
            const { ok, d } = await post(b.dataset.url);
            $('#enrollMsg').textContent = ok ? (d.added ? `Added ${d.added} new card${d.added === 1 ? '' : 's'}. First review is today.` : 'These cards are already in your schedule.') : 'Could not add cards.';
            b.disabled = false;
        });
    }

    // ---------- Spaced-repetition review session ----------
    const BOX = [0, 1, 3, 7, 14, 30, 60];
    const hint = (box, r) => {
        const d = r === 'again' ? 0 : r === 'hard' ? Math.max(1, BOX[Math.max(1, box)] >> 1) : BOX[Math.min(6, box + (r === 'easy' ? 2 : 1))];
        return d === 0 ? 'today' : d + 'd';
    };
    function initRevise() {
        const start = $('#startReview'), box = $('#reviewBox'); if (!start) return;
        let queue = [], total = 0, reviewed = 0, flipped = false;
        start.addEventListener('click', async () => {
            const r = await fetch('/api/revise/due'); const d = await r.json();
            queue = d.cards; total = queue.length; reviewed = 0; show();
        });
        function show() {
            if (!queue.length) return finish();
            const c = queue[0]; flipped = false;
            box.innerHTML = `
              <div class="d-flex justify-content-between small text-muted mb-1"><span>${reviewed} of ${total} done</span><span>${esc(c.note)}</span></div>
              <div class="xp-bar mb-3"><div style="width:${(reviewed / total) * 100}%"></div></div>
              <div class="fc-scene"><div class="fc-card" tabindex="0"><div class="fc-face fc-front"><div class="fc-tag">Question</div><div>${esc(c.q)}</div><small class="text-muted mt-3">Think of your answer, then flip (Space)</small></div>
                <div class="fc-face fc-back"><div class="fc-tag">Answer</div><div>${esc(c.a)}</div></div></div></div>
              <div class="rate-row d-none mt-4">
                ${['again', 'hard', 'good', 'easy'].map((r, i) => `<button class="btn rate rate-${r}" data-r="${r}"><span class="d-block fw-bold">${r[0].toUpperCase() + r.slice(1)}</span><small>${hint(c.box, r)} · key ${i + 1}</small></button>`).join('')}
              </div>`;
            const card = $('.fc-card', box);
            card.addEventListener('click', flip);
            $$('.rate', box).forEach(b => b.addEventListener('click', () => rate(b.dataset.r)));
        }
        function flip() { flipped = true; $('.fc-card', box).classList.add('flipped'); $('.rate-row', box).classList.remove('d-none'); }
        async function rate(r) {
            const c = queue[0];
            await post('/api/revise/answer', { id: c.id, rating: r });
            if (r === 'again') queue.push(queue.shift()); else { queue.shift(); reviewed++; }
            show();
        }
        function finish() {
            const n = $('#dueNum'); if (n) n.textContent = '0';
            box.innerHTML = `<div class="text-center py-4"><div class="display-4">🎉</div><h5 class="fw-bold mt-2">Revision complete!</h5><p class="text-muted mb-3">You reviewed ${total} card${total === 1 ? '' : 's'}. They'll come back at the right time.</p><a href="/exam-prep" class="btn btn-primary">Back to planner</a></div>`;
        }
        document.addEventListener('keydown', e => {
            if (!$('.fc-card', box) || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
            if (e.key === ' ') { e.preventDefault(); if (!flipped) flip(); }
            else if (flipped && '1234'.includes(e.key)) rate(['again', 'hard', 'good', 'easy'][+e.key - 1]);
        });
    }

    // ---------- Mock test ----------
    function initMock() {
        const root = $('#mock'); if (!root) return;
        const setup = $('#mockSetup'), run = $('#mockRun'), report = $('#mockReport');
        let qs = [], ans = [], flags = [], idx = 0, left = 0, total = 0, tick = null;
        const fmt = s => String(Math.floor(s / 60)).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0');

        $('#mockCount') && $('#mockCount').addEventListener('change', e => { $('#mockMinutes').value = Math.round(+e.target.value * 1.5); });
        $('#mockStart') && $('#mockStart').addEventListener('click', async () => {
            const scope = $('#mockScope').value, n = $('#mockCount').value, err = $('#mockErr');
            err.classList.add('d-none');
            let url = `/api/mock-test/build?n=${n}`;
            if (scope.startsWith('subject:')) url += '&subject_id=' + scope.split(':')[1];
            if (scope.startsWith('note:')) url += '&note_id=' + scope.split(':')[1];
            const btn = $('#mockStart'); btn.disabled = true; btn.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span>Building your test…';
            const d = await (await fetch(url)).json();
            btn.disabled = false; btn.innerHTML = '<i class="bi bi-play-fill"></i> Start test';
            if (!d.questions || d.questions.length < 3) { err.textContent = 'Not enough content to build a test from that choice. Try "All my notes".'; err.classList.remove('d-none'); return; }
            qs = d.questions; ans = qs.map(() => null); flags = qs.map(() => false); idx = 0;
            total = Math.max(1, +$('#mockMinutes').value) * 60; left = total;
            setup.classList.add('d-none'); run.classList.remove('d-none'); report.classList.add('d-none');
            document.documentElement.setAttribute('data-focus', '1');
            clearInterval(tick); tick = setInterval(() => { left--; paintTimer(); if (left <= 0) finish(true); }, 1000);
            paint();
        });
        function paintTimer() { const t = $('#mockTimer'); t.textContent = fmt(Math.max(0, left)); t.classList.toggle('low', left <= 60); }
        function paint() {
            const q = qs[idx];
            $('#mockPos').textContent = `Question ${idx + 1} of ${qs.length}`;
            $('#mockAnswered').textContent = `· ${ans.filter(a => a !== null).length} answered`;
            $('#mockQ').textContent = q.question;
            $('#mockOpts').innerHTML = q.options.map((o, k) => `<button class="qz-opt ${ans[idx] === k ? 'sel' : ''}" data-k="${k}"><span class="k">${'ABCD'[k]}</span><span>${esc(o)}</span></button>`).join('');
            $$('#mockOpts .qz-opt').forEach(b => b.onclick = () => { ans[idx] = +b.dataset.k; paint(); });
            $('#mockPrev').disabled = idx === 0;
            $('#mockNext').innerHTML = idx === qs.length - 1 ? 'Finish <i class="bi bi-check2"></i>' : 'Next <i class="bi bi-arrow-right"></i>';
            $('#mockFlag').classList.toggle('active', flags[idx]);
            $('#mockPalette').innerHTML = qs.map((_, i) => `<button class="pal ${i === idx ? 'cur' : ''} ${ans[i] !== null ? 'ans' : ''} ${flags[i] ? 'flag' : ''}" data-i="${i}">${i + 1}</button>`).join('');
            $$('#mockPalette .pal').forEach(b => b.onclick = () => { idx = +b.dataset.i; paint(); });
            paintTimer();
        }
        $('#mockPrev').onclick = () => { if (idx > 0) { idx--; paint(); } };
        $('#mockNext').onclick = () => { if (idx < qs.length - 1) { idx++; paint(); } else finish(false); };
        $('#mockFlag').onclick = () => { flags[idx] = !flags[idx]; paint(); };
        $('#mockFinish').onclick = () => finish(false);

        async function finish(auto) {
            const unanswered = ans.filter(a => a === null).length;
            if (!auto && !confirm(unanswered ? `You have ${unanswered} unanswered question${unanswered === 1 ? '' : 's'}. Submit anyway?` : 'Submit your test now? You cannot change answers afterwards.')) return;
            document.documentElement.removeAttribute('data-focus');
            clearInterval(tick);
            const used = total - Math.max(0, left);
            const results = qs.map((q, i) => ({ topic: q.topic || q.question.slice(0, 60), correct: ans[i] === q.answer, note_id: q.note_id }));
            const score = results.filter(r => r.correct).length, pct = Math.round(100 * score / qs.length);
            run.classList.add('d-none'); report.classList.remove('d-none');
            const col = pct >= 80 ? '#10b981' : pct >= 50 ? '#f59e0b' : '#ef4444';
            const byTopic = {};
            results.forEach(r => { const t = byTopic[r.topic] = byTopic[r.topic] || { c: 0, n: 0 }; t.n++; if (r.correct) t.c++; });
            const weak = Object.entries(byTopic).filter(([, v]) => v.c < v.n);
            report.innerHTML = `
              <div class="card mb-4"><div class="card-body text-center p-4">
                ${auto ? '<div class="badge bg-warning text-dark mb-2">Time is up. Test submitted automatically</div>' : ''}
                <div class="score-ring" style="background:conic-gradient(${col} ${pct}%, var(--surface-2) 0)"><div class="d-flex align-items-center justify-content-center rounded-circle" style="width:100px;height:100px;background:var(--surface)">${pct}%</div></div>
                <h4 class="fw-bold mt-3 mb-1">${score} of ${qs.length} correct</h4>
                <p class="text-muted mb-1">Time used: ${fmt(used)} of ${fmt(total)} · <strong>+${score * 10} XP</strong></p>
                <p class="small text-muted" id="mockSaved">Saving your result…</p>
                <div class="d-flex gap-2 justify-content-center flex-wrap"><button class="btn btn-primary" onclick="location.reload()"><i class="bi bi-arrow-repeat"></i> New test</button>
                <a class="btn btn-outline-danger" href="/weak-topics"><i class="bi bi-bullseye"></i> See weak topics</a></div>
              </div></div>
              ${weak.length ? `<div class="card mb-4"><div class="card-header"><i class="bi bi-exclamation-octagon text-danger"></i> Revise these</div><div class="card-body">${weak.map(([t, v]) => `<span class="topic-badge">${esc(t)} <small>(${v.c}/${v.n})</small></span>`).join('')}</div></div>` : ''}
              <h5 class="fw-bold mb-3">Review</h5>
              ${qs.map((q, i) => `<div class="card mb-3"><div class="card-body">
                  <div class="d-flex justify-content-between"><strong>Q${i + 1}. ${esc(q.question)}</strong>${results[i].correct ? '<span class="badge bg-success">Correct</span>' : ans[i] === null ? '<span class="badge bg-secondary">Skipped</span>' : '<span class="badge bg-danger">Wrong</span>'}</div>
                  <div class="small mt-2">${ans[i] !== null && !results[i].correct ? `<div class="text-danger">Your answer: ${esc(q.options[ans[i]])}</div>` : ''}<div class="text-success">Correct answer: ${esc(q.options[q.answer])}</div>${q.explanation ? `<div class="text-muted mt-1"><i class="bi bi-lightbulb text-warning"></i> ${esc(q.explanation)}</div>` : ''}</div></div></div>`).join('')}`;
            window.scrollTo({ top: 0, behavior: 'smooth' });
            try { const { ok } = await post(root.dataset.submit, { results }); $('#mockSaved').textContent = ok ? 'Result saved to your progress.' : 'Could not save the result.'; }
            catch (_) { $('#mockSaved').textContent = 'Could not save the result.'; }
        }
        window.addEventListener('beforeunload', e => { if (tick && left > 0 && !run.classList.contains('d-none')) { e.preventDefault(); e.returnValue = ''; } });
    }

    document.addEventListener('DOMContentLoaded', () => { initTicks(); initEnroll(); initRevise(); initMock(); });
})();
