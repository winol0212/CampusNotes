// CampusNotes Main JS: theme, command palette, focus timer, animations
(function () {
    'use strict';
    const $ = (s, r = document) => r.querySelector(s);
    const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
    window.$cn = $; window.$$cn = $$;

    // ---------- Theme toggle (dark is the default) ----------
    const root = document.documentElement;
    function applyTheme(t) {
        root.setAttribute('data-bs-theme', t);
        $$('.theme-icon').forEach(i => i.className = 'theme-icon bi ' + (t === 'dark' ? 'bi-sun' : 'bi-moon-stars'));
        const m = document.querySelector('meta[name="theme-color"]'); if (m) m.content = t === 'dark' ? '#10131D' : '#F5F6FA';
        window.dispatchEvent(new CustomEvent('cn-theme', { detail: t }));
    }
    applyTheme(root.getAttribute('data-bs-theme') || 'dark');
    document.addEventListener('click', e => {
        if (e.target.closest('#themeToggle')) {
            const next = root.getAttribute('data-bs-theme') === 'dark' ? 'light' : 'dark';
            try { localStorage.setItem('cn-theme', next); } catch (_) {}
            applyTheme(next);
        }
    });

    // ---------- Body scroll lock (drawer / panels / palette) ----------
    // position:fixed technique: the only reliable way to stop the page
    // behind an overlay from scrolling on iOS Safari. Scroll position is
    // saved on lock and restored exactly on unlock. Ref-counted so nested
    // overlays (e.g. palette over drawer) don't unlock early.
    let lockCount = 0, savedScrollY = 0;
    function lockScroll() {
        if (lockCount++ > 0) return;
        savedScrollY = window.scrollY || window.pageYOffset || 0;
        const b = document.body.style;
        b.position = 'fixed'; b.top = (-savedScrollY) + 'px';
        b.left = '0'; b.right = '0'; b.width = '100%'; b.overflow = 'hidden';
        root.classList.add('cn-scroll-locked');
    }
    function unlockScroll() {
        if (lockCount === 0 || --lockCount > 0) return;
        const b = document.body.style;
        b.position = ''; b.top = ''; b.left = ''; b.right = ''; b.width = ''; b.overflow = '';
        root.classList.remove('cn-scroll-locked');
        window.scrollTo({ top: savedScrollY, left: 0, behavior: 'instant' });
    }
    window.cnLockScroll = lockScroll; window.cnUnlockScroll = unlockScroll;
    // Floating panels (AI / timer) share one lock slot: opening either locks
    // on mobile, closing either unlocks, switching between them stays locked.
    let panelLocked = false;
    window.cnPanelLock = function (open) {
        const want = !!open && window.matchMedia('(max-width: 991.98px)').matches;
        if (want && !panelLocked) { panelLocked = true; lockScroll(); }
        else if (!want && panelLocked) { panelLocked = false; unlockScroll(); }
    };

    // ---------- Sidebar: collapse (desktop) / drawer (mobile) ----------
    const mobile = () => window.matchMedia('(max-width: 991.98px)').matches;
    let drawerLocked = false;
    function openDrawer() {
        root.setAttribute('data-sb-open', '1');
        if (!drawerLocked) { drawerLocked = true; lockScroll(); }
    }
    function closeDrawer() {
        root.removeAttribute('data-sb-open');
        if (drawerLocked) { drawerLocked = false; unlockScroll(); }
    }
    document.addEventListener('click', e => {
        if (e.target.closest('#sbToggle')) {
            if (mobile()) { root.hasAttribute('data-sb-open') ? closeDrawer() : openDrawer(); return; }
            const c = root.getAttribute('data-sb') === 'collapsed';
            c ? root.removeAttribute('data-sb') : root.setAttribute('data-sb', 'collapsed');
            try { localStorage.setItem('cn-sb', c ? 'expanded' : 'collapsed'); } catch (_) {}
            setTimeout(() => window.dispatchEvent(new Event('resize')), 280);   // let charts re-fit
        }
        if (e.target.closest('#sbBackdrop') || (mobile() && e.target.closest('.sb-link'))) closeDrawer();
    });
    document.addEventListener('keydown', e => { if (e.key === 'Escape') closeDrawer(); });
    window.addEventListener('resize', () => { if (!mobile()) { closeDrawer(); window.cnPanelLock(false); } });

    document.addEventListener('DOMContentLoaded', function () {
        // Auto-dismiss alerts
        $$('.alert').forEach(a => setTimeout(() => { try { bootstrap.Alert.getOrCreateInstance(a).close(); } catch (_) {} }, 5000));
        // Confirm dialogs
        $$('[data-confirm]').forEach(el => el.addEventListener('click', e => { if (!confirm(el.dataset.confirm)) e.preventDefault(); }));

        // Scroll reveal
        const io = 'IntersectionObserver' in window ? new IntersectionObserver(es => es.forEach(en => {
            if (en.isIntersecting) { en.target.classList.add('in'); io.unobserve(en.target); }
        }), { threshold: .12 }) : null;
        $$('.reveal').forEach(el => io ? io.observe(el) : el.classList.add('in'));

        // Animated counters
        const cio = 'IntersectionObserver' in window ? new IntersectionObserver(es => es.forEach(en => {
            if (!en.isIntersecting) return;
            const el = en.target, end = parseInt(el.dataset.count, 10) || 0, t0 = performance.now();
            (function tick(t) {
                const p = Math.min(1, (t - t0) / 1100);
                el.textContent = Math.round(end * (1 - Math.pow(1 - p, 3)));
                if (p < 1) requestAnimationFrame(tick);
            })(t0);
            cio.unobserve(el);
        }), { threshold: .5 }) : null;
        $$('[data-count]').forEach(el => cio && cio.observe(el));

        initPalette();
        initTimer();
        initDropzone();
        initViewToggle();
        initTableSearch();
        initSegments();
    });

    // ---------- Notes grid / list view toggle (remembered) ----------
    function initViewToggle() {
        const grid = $('#notesGrid'); if (!grid) return;
        const btns = $$('[data-view]');
        function set(v) {
            grid.classList.toggle('list-view', v === 'list');
            btns.forEach(b => b.classList.toggle('active', b.dataset.view === v));
            try { localStorage.setItem('cn-notes-view', v); } catch (_) {}
        }
        let v = 'grid'; try { v = localStorage.getItem('cn-notes-view') || 'grid'; } catch (_) {}
        set(v); btns.forEach(b => b.addEventListener('click', () => set(b.dataset.view)));
    }

    // ---------- Client-side table search + simple pagination ----------
    function initTableSearch() {
        $$('[data-table]').forEach(box => {
            const rows = $$('tbody tr', box), input = $('[data-table-search]', box), info = $('[data-table-info]', box),
                  pager = $('[data-table-pager]', box), per = parseInt(box.dataset.table, 10) || 10;
            if (!rows.length) return;
            let page = 1;
            function draw() {
                const q = input ? input.value.trim().toLowerCase() : '';
                const match = rows.filter(r => !q || r.textContent.toLowerCase().includes(q));
                const pages = Math.max(1, Math.ceil(match.length / per)); page = Math.min(page, pages);
                rows.forEach(r => r.classList.add('d-none'));
                match.slice((page - 1) * per, page * per).forEach(r => r.classList.remove('d-none'));
                if (info) info.textContent = match.length ? `Showing ${(page - 1) * per + 1}–${Math.min(page * per, match.length)} of ${match.length}` : 'No matching records';
                if (pager) {
                    pager.innerHTML = pages < 2 ? '' : `<ul class="pagination pagination-sm">` +
                        `<li class="page-item ${page === 1 ? 'disabled' : ''}"><a class="page-link" href="#" data-p="${page - 1}">‹</a></li>` +
                        Array.from({ length: pages }, (_, i) => `<li class="page-item ${i + 1 === page ? 'active' : ''}"><a class="page-link" href="#" data-p="${i + 1}">${i + 1}</a></li>`).join('') +
                        `<li class="page-item ${page === pages ? 'disabled' : ''}"><a class="page-link" href="#" data-p="${page + 1}">›</a></li></ul>`;
                }
            }
            if (input) input.addEventListener('input', () => { page = 1; draw(); });
            if (pager) pager.addEventListener('click', e => { const a = e.target.closest('[data-p]'); if (!a) return; e.preventDefault(); page = +a.dataset.p; draw(); });
            draw();
        });
    }

    // ---------- Pill filters (client-side) ----------
    function initSegments() {
        $$('[data-filter-group]').forEach(g => {
            const items = $$(g.dataset.filterGroup);
            $$('[data-filter]', g).forEach(b => b.addEventListener('click', () => {
                $$('[data-filter]', g).forEach(x => x.classList.toggle('active', x === b));
                const f = b.dataset.filter;
                items.forEach(i => i.classList.toggle('d-none', f !== 'all' && i.dataset.cat !== f));
            }));
        });
    }

    // ---------- Command palette (Ctrl/Cmd + K) ----------
    function initPalette() {
        const bd = $('#cmdk'); if (!bd) return;
        const input = $('#cmdkInput'), list = $('#cmdkList');
        let items = [], sel = 0, timer;
        const pages = JSON.parse(bd.dataset.pages || '[]');

        function open() { if (!bd.classList.contains('open')) lockScroll(); bd.classList.add('open'); input.value = ''; render(''); setTimeout(() => input.focus(), 20); }
        function close() { if (bd.classList.contains('open')) unlockScroll(); bd.classList.remove('open'); }
        function esc(s) { return String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); }

        function paint() {
            let html = '', last = '';
            items.forEach((it, i) => {
                if (it.group !== last) { html += `<div class="cmdk-group">${esc(it.group)}</div>`; last = it.group; }
                html += `<a class="cmdk-item ${i === sel ? 'sel' : ''}" href="${esc(it.url)}" data-i="${i}"><i class="bi ${esc(it.icon)}"></i><span>${esc(it.title)}<small>${esc(it.sub || '')}</small></span></a>`;
            });
            list.innerHTML = html || '<div class="text-center text-muted py-4">No results</div>';
            const s = $('.cmdk-item.sel', list); if (s) s.scrollIntoView({ block: 'nearest' });
        }
        function render(q) {
            const ql = q.toLowerCase();
            const local = pages.filter(p => !ql || p.title.toLowerCase().includes(ql)).map(p => ({ ...p, group: 'Go to' }));
            items = local; sel = 0; paint();
            clearTimeout(timer);
            if (q.length < 2) return;
            timer = setTimeout(() => {
                fetch('/api/search?q=' + encodeURIComponent(q)).then(r => r.json()).then(d => {
                    if (input.value !== q) return;
                    items = (d.results || []).map(r => ({ ...r, group: r.type + 's' })).concat(local); sel = 0; paint();
                }).catch(() => {});
            }, 180);
        }
        input.addEventListener('input', () => render(input.value.trim()));
        input.addEventListener('keydown', e => {
            if (e.key === 'ArrowDown') { sel = Math.min(items.length - 1, sel + 1); paint(); e.preventDefault(); }
            else if (e.key === 'ArrowUp') { sel = Math.max(0, sel - 1); paint(); e.preventDefault(); }
            else if (e.key === 'Enter' && items[sel]) { window.location = items[sel].url; }
        });
        bd.addEventListener('click', e => { if (e.target === bd) close(); });
        document.addEventListener('keydown', e => {
            if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); bd.classList.contains('open') ? close() : open(); }
            if (e.key === 'Escape') close();
        });
        $$('[data-open-search]').forEach(b => b.addEventListener('click', open));
    }

    // ---------- Pomodoro focus timer ----------
    function initTimer() {
        const panel = $('#timerPanel'); if (!panel) return;
        const btn = $('#timerBtn'), face = $('#timerFace'), bar = $('#timerBar'), startBtn = $('#timerStart');
        const modes = { focus: 25 * 60, short: 5 * 60, long: 15 * 60 };
        let mode = 'focus', left = modes.focus, tick = null;
        let sessions = 0;
        try { const d = JSON.parse(localStorage.getItem('cn-pomo') || '{}'); if (d.day === new Date().toDateString()) sessions = d.n || 0; } catch (_) {}
        const title = document.title;

        function fmt(s) { return String(Math.floor(s / 60)).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0'); }
        function draw() {
            face.textContent = fmt(left);
            bar.style.width = (100 * (1 - left / modes[mode])) + '%';
            $('#timerCount').textContent = sessions;
            document.title = tick ? `${fmt(left)} · ${title}` : title;
        }
        function beep() {
            try {
                const c = new (window.AudioContext || window.webkitAudioContext)(), o = c.createOscillator(), g = c.createGain();
                o.connect(g); g.connect(c.destination); o.frequency.value = 880; g.gain.setValueAtTime(.2, c.currentTime);
                g.gain.exponentialRampToValueAtTime(.001, c.currentTime + 1.2); o.start(); o.stop(c.currentTime + 1.2);
            } catch (_) {}
        }
        function stop() { clearInterval(tick); tick = null; startBtn.innerHTML = '<i class="bi bi-play-fill"></i> Start'; btn.classList.remove('running'); }
        function start() {
            tick = setInterval(() => {
                left--;
                if (left <= 0) {
                    beep(); stop();
                    if (mode === 'focus') { fetch('/api/focus', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ minutes: modes.focus / 60 }) }).catch(() => {}); sessions++; try { localStorage.setItem('cn-pomo', JSON.stringify({ day: new Date().toDateString(), n: sessions })); } catch (_) {} }
                    left = modes[mode];
                }
                draw();
            }, 1000);
            startBtn.innerHTML = '<i class="bi bi-pause-fill"></i> Pause'; btn.classList.add('running');
        }
        startBtn.addEventListener('click', () => tick ? (stop(), draw()) : (start(), draw()));
        $('#timerReset').addEventListener('click', () => { stop(); left = modes[mode]; draw(); });
        $$('[data-tmode]', panel).forEach(b => b.addEventListener('click', () => {
            mode = b.dataset.tmode; stop(); left = modes[mode];
            $$('[data-tmode]', panel).forEach(x => x.classList.toggle('btn-primary', x === b));
            $$('[data-tmode]', panel).forEach(x => x.classList.toggle('btn-outline-primary', x !== b));
            draw();
        }));
        // Closing the panel never stops a running timer: it keeps counting,
        // the dock button pulses green, and reopening shows the time left.
        function closePanel() { panel.classList.remove('open'); btn.setAttribute('aria-expanded', 'false'); window.cnPanelLock(false); }
        btn.setAttribute('aria-expanded', 'false');
        btn.addEventListener('click', () => {
            const open = panel.classList.toggle('open');
            btn.setAttribute('aria-expanded', String(open));
            if (open) $('#aiPanel')?.classList.remove('open');
            window.cnPanelLock(open);
        });
        $('#timerClose')?.addEventListener('click', closePanel);
        document.addEventListener('click', e => {
            if (panel.classList.contains('open') && !e.target.closest('#timerPanel') && !e.target.closest('#timerBtn')) closePanel();
        });
        document.addEventListener('keydown', e => { if (e.key === 'Escape') closePanel(); });
        draw();
    }

    // ---------- Drag & drop upload ----------
    function initDropzone() {
        const dz = $('#dropzone'), input = $('#fileInput'); if (!dz || !input) return;
        const label = $('#dzLabel');
        const show = f => { label.innerHTML = `<strong>${f.name}</strong><br><small class="text-muted">${(f.size / 1024).toFixed(0)} KB · ready to upload & analyse</small>`; };
        dz.addEventListener('click', () => input.click());
        ['dragenter', 'dragover'].forEach(ev => dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.add('over'); }));
        ['dragleave', 'drop'].forEach(ev => dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.remove('over'); }));
        dz.addEventListener('drop', e => { if (e.dataTransfer.files.length) { input.files = e.dataTransfer.files; show(input.files[0]); } });
        input.addEventListener('change', () => input.files.length && show(input.files[0]));
        const form = input.closest('form');
        form && form.addEventListener('submit', () => {
            const b = form.querySelector('[type=submit]');
            if (b) { b.disabled = true; b.innerHTML = '<span class="spinner-border spinner-border-sm me-2"></span>Uploading & running AI analysis…'; }
        });
    }
})();

// Rating stars (used on note page)
function setRating(score) {
    document.getElementById('rating-score').value = score;
    document.querySelectorAll('.rate-star').forEach(function (star, idx) {
        if (idx < score) { star.classList.remove('bi-star'); star.classList.add('bi-star-fill', 'text-warning'); }
        else { star.classList.remove('bi-star-fill', 'text-warning'); star.classList.add('bi-star'); }
    });
}

    // Bootstrap modals: re-parent to <body> so they always sit above the backdrop
    document.addEventListener('show.bs.modal', function (e) { if (e.target.parentElement !== document.body) document.body.appendChild(e.target); });
