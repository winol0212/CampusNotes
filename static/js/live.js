// CampusNotes live behaviour: class alerts (pop-up + desktop), note countdowns, small form helpers
(function () {
    'use strict';
    const $ = (s, r = document) => r.querySelector(s);
    const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));

    // ---------- toast pop-ups ----------
    function stack() {
        let s = $('.toast-stack');
        if (!s) { s = document.createElement('div'); s.className = 'toast-stack'; s.setAttribute('aria-live', 'polite'); document.body.appendChild(s); }
        return s;
    }
    function toast(title, message, link, icon) {
        const t = document.createElement(link ? 'a' : 'div');
        t.className = 'cn-toast'; if (link) t.href = link;
        const ic = document.createElement('div'); ic.className = 'cn-toast-icon'; ic.innerHTML = `<i class="bi ${icon || 'bi-bell-fill'}"></i>`;
        const body = document.createElement('div'); body.className = 'flex-grow-1';
        const h = document.createElement('strong'); h.textContent = title;
        const p = document.createElement('div'); p.className = 'small'; p.textContent = message;
        body.append(h, p);
        const x = document.createElement('button'); x.type = 'button'; x.className = 'btn-close btn-close-sm'; x.setAttribute('aria-label', 'Dismiss');
        x.addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); t.remove(); });
        t.append(ic, body, x); stack().appendChild(t);
        setTimeout(() => t.remove(), 20000);
    }
    window.cnToast = toast;

    // ---------- class alerts (students and teachers) ----------
    function bumpBell(n) {
        $$('a.icon-btn[aria-label="Notifications"]').forEach(a => {
            let b = $('.badge-dot', a);
            if (!b) { b = document.createElement('span'); b.className = 'badge-dot'; b.textContent = '0'; a.appendChild(b); }
            b.textContent = (parseInt(b.textContent, 10) || 0) + n;
        });
    }
    function desktop(a) {
        if ('Notification' in window && Notification.permission === 'granted') {
            try { new Notification(a.title, { body: a.message }); } catch (_) {}
        }
    }
    async function poll() {
        try {
            const r = await fetch('/api/class-alerts', { headers: { 'Accept': 'application/json' } });
            if (!r.ok) return;
            const d = await r.json();
            (d.alerts || []).forEach(a => { toast(a.title, a.message, a.link, a.kind === 'lab' ? 'bi-pc-display' : 'bi-bell-fill'); desktop(a); });
            const fresh = (d.alerts || []).filter(a => !a.in_bell).length; if (fresh) bumpBell(fresh);
        } catch (_) { /* offline: try again next minute */ }
    }
    if (window.CN_STUDENT || window.CN_FACULTY) { poll(); setInterval(poll, 60000); }

    const enableBtn = $('#enableAlerts');
    if (enableBtn) {
        const paint = () => {
            if (!('Notification' in window)) { enableBtn.disabled = true; enableBtn.textContent = 'Desktop alerts not supported'; return; }
            if (Notification.permission === 'granted') { enableBtn.innerHTML = '<i class="bi bi-bell-fill"></i> Desktop alerts on'; enableBtn.classList.add('btn-success'); enableBtn.classList.remove('btn-outline-primary'); }
            else if (Notification.permission === 'denied') { enableBtn.innerHTML = '<i class="bi bi-bell-slash"></i> Blocked in browser settings'; enableBtn.disabled = true; }
        };
        paint();
        enableBtn.addEventListener('click', () => Notification.requestPermission().then(paint));
    }

    // ---------- note countdowns (timed notes) ----------
    function fmt(s) {
        s = Math.abs(Math.floor(s));
        const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
        if (d >= 2) return d + ' days';
        if (d === 1) return h ? `1 day ${h}h` : '1 day';
        if (h) return m ? `${h}h ${m}m` : `${h}h`;
        return Math.max(m, 1) + ' min';
    }
    const timers = $$('[data-expires-ms]').map(el => ({ el, end: Date.now() + parseInt(el.dataset.expiresMs, 10), done: false }));
    if (timers.length) {
        const tick = () => timers.forEach(t => {
            if (t.done) return;
            const left = (t.end - Date.now()) / 1000, label = $('.expiry-text', t.el) || t.el;
            if (left > 0) {
                label.textContent = t.el.classList.contains('exp-badge') ? fmt(left) + ' left' : fmt(left);
                if (t.el.classList.contains('exp-badge')) { t.el.classList.toggle('state-danger', left < 3600); t.el.classList.toggle('state-warn', left >= 3600 && left < 86400); }
                return;
            }
            t.done = true;
            if (t.el.dataset.hideOnExpiry === '1') {                       // student list: the note vanishes
                const col = t.el.closest('[data-note-col]'); if (col) col.remove();
                toast('A note just expired', 'It has been removed from your notes list.', null, 'bi-hourglass-bottom');
            } else if (t.el.dataset.reloadOnExpiry) {                      // note page: reload (server explains)
                setTimeout(() => location.reload(), 800);
            } else { label.textContent = 'Expired'; t.el.classList.remove('state-ok', 'state-warn', 'state-danger'); t.el.classList.add('state-expired'); }
        });
        tick(); setInterval(tick, 5000);
    }


    // ---------- branch-aware subject picker (upload note / new assignment) ----------
    $$('select[data-subject-select]').forEach(sel => {
        const branchSel = $(sel.dataset.branchSelect), semSel = $(sel.dataset.semesterSelect);
        function filter() {
            const b = branchSel ? branchSel.value : '';
            $$('option[data-branch]', sel).forEach(o => { const hide = !!b && o.dataset.branch !== '' && o.dataset.branch !== b; o.hidden = hide; o.disabled = hide; });
            $$('optgroup', sel).forEach(g => { g.hidden = !$$('option:not([hidden])', g).length; });
            if (sel.selectedOptions[0] && sel.selectedOptions[0].hidden) sel.value = '';
        }
        if (branchSel) branchSel.addEventListener('change', filter);
        sel.addEventListener('change', () => {                      // choosing a subject fills in its branch and semester
            const o = sel.selectedOptions[0]; if (!o || !o.value) return;
            if (o.dataset.branch && branchSel) { branchSel.value = o.dataset.branch; filter(); sel.value = o.value; }
            if (o.dataset.semester && semSel) semSel.value = o.dataset.semester;
        });
        filter();
    });
    // ---------- small helpers ----------
    $$('select[data-expiry-auto]').forEach(sel => sel.addEventListener('change', () => {
        const inp = sel.closest('form').querySelector('[name=expiry_custom]'), c = sel.value === 'custom';
        if (inp) { inp.classList.toggle('d-none', !c); inp.required = c; }
    }));
    const modal = $('#editModal');
    if (modal) modal.addEventListener('show.bs.modal', e => {
        const b = e.relatedTarget; if (!b || !b.dataset.action) return;
        $('#editForm').action = b.dataset.action;
        const set = (id, v) => { const el = $(id); if (el) el.value = v || ''; };
        set('#ef-day', b.dataset.day); set('#ef-start', b.dataset.start); set('#ef-end', b.dataset.end); set('#ef-subject', b.dataset.subject);
        set('#ef-kind', b.dataset.kind); set('#ef-room', b.dataset.room); set('#ef-teacher', b.dataset.teacher); set('#ef-reminder', b.dataset.reminder);
    });
})();
