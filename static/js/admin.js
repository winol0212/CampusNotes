// Admin panel: modals, branch-aware subject lists, copy credentials, dashboard chart
(function () {
    'use strict';
    const $ = (s, r = document) => r.querySelector(s);
    const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
    const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

    // ---- check lists follow the chosen branch (shows that branch + "all branches" items, plus anything ticked) ----
    function filterChecks(box, branch) {
        if (!box) return;
        let shown = 0;
        $$('.form-check', box).forEach(row => {
            const b = row.dataset.branch || '', cb = $('input', row);
            const show = !branch || b === '' || b === branch || cb.checked;
            row.classList.toggle('d-none', !show);
            if (show) shown++;
        });
        const empty = $('.checks-empty', box); if (empty) empty.classList.toggle('d-none', shown > 0);
    }
    $$('select[data-filter-target]').forEach(sel => {
        const box = $(sel.dataset.filterTarget);
        sel.addEventListener('change', () => filterChecks(box, sel.value));
        if (box) box.addEventListener('change', () => filterChecks(box, sel.value));
        filterChecks(box, sel.value);
    });
    const setChecks = (box, ids) => { $$('input[type=checkbox]', box).forEach(cb => { cb.checked = ids.includes(cb.value); }); };

    // ---- add faculty ----
    const gen = $('#genPw');
    if (gen) gen.addEventListener('click', () => {
        const a = 'abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789', v = new Uint32Array(9); crypto.getRandomValues(v);
        const input = $('#af-password'); input.value = Array.from(v, n => a[n % a.length]).join(''); input.type = 'text';
    });

    // ---- edit faculty ----
    const ef = $('#editFacultyModal');
    if (ef) ef.addEventListener('show.bs.modal', e => {
        const b = e.relatedTarget; if (!b) return;
        $('#editFacultyForm').action = b.dataset.action;
        $('#ef-name').value = b.dataset.name; $('#ef-email').value = b.dataset.email; $('#ef-branch').value = b.dataset.branch;
        const box = $('#ef-subjects'); setChecks(box, (b.dataset.subjects || '').split(',').filter(Boolean));
        filterChecks(box, b.dataset.branch);
    });

    // ---- remove person ----
    const du = $('#deleteUserModal');
    if (du) {
        const confirmInput = $('#du-confirm'), submit = $('#du-submit');
        confirmInput.addEventListener('input', () => { submit.disabled = confirmInput.value.trim() !== du.dataset.username; });
        du.addEventListener('show.bs.modal', e => {
            const b = e.relatedTarget; if (!b) return;
            du.dataset.username = b.dataset.username;
            $('#deleteUserForm').action = b.dataset.action;
            $('#du-name').textContent = b.dataset.name; $('#du-username').textContent = b.dataset.username;
            confirmInput.value = ''; submit.disabled = true;
            const isFaculty = b.dataset.role === 'faculty';
            $('#du-faculty').classList.toggle('d-none', !isFaculty);
            if (isFaculty) {
                const im = JSON.parse(b.dataset.impact || '{}');
                const rows = [['notes', 'note'], ['assignments', 'assignment'], ['papers', 'question paper'], ['questions', 'important topic'], ['announcements', 'announcement'], ['periods', 'timetable period']]
                    .filter(([k]) => im[k]).map(([k, w]) => `<span class="chip">${im[k]} ${w}${im[k] === 1 ? '' : 's'}</span>`);
                $('#du-impact').innerHTML = rows.length ? rows.join(' ') : '<span class="text-muted">They have not created anything yet.</span>';
                $$('#du-heir option').forEach(o => { o.hidden = o.disabled = o.value === b.dataset.uid; });
                const sel = $('#du-heir'); if (sel.selectedOptions[0] && sel.selectedOptions[0].hidden) sel.selectedIndex = [...sel.options].findIndex(o => !o.hidden);
            }
        });
    }

    // ---- add / edit subject ----
    const sm = $('#subjectModal');
    if (sm) {
        const form = $('#subjectForm'), branchSel = $('#sm-branch'), box = $('#sm-faculty');
        sm.addEventListener('show.bs.modal', e => {
            const b = e.relatedTarget, edit = b && b.dataset.mode === 'edit';
            form.action = edit ? b.dataset.action : form.dataset.addAction;
            $('#sm-title').textContent = edit ? 'Edit subject' : 'Add a subject';
            $('#sm-submit').textContent = edit ? 'Save changes' : 'Add subject';
            $('#sm-name').value = edit ? b.dataset.name : ''; $('#sm-code').value = edit ? b.dataset.code : '';
            $('#sm-desc').value = edit ? b.dataset.desc : ''; $('#sm-sem').value = edit ? b.dataset.semester : '';
            branchSel.value = b ? (b.dataset.branch || '') : '';
            setChecks(box, edit ? (b.dataset.faculty || '').split(',').filter(Boolean) : []);
            filterChecks(box, branchSel.value);
        });
    }

    // ---- remove subject ----
    const ds = $('#deleteSubjectModal');
    if (ds) ds.addEventListener('show.bs.modal', e => {
        const b = e.relatedTarget; if (!b) return;
        $('#deleteSubjectForm').action = b.dataset.action; $('#ds-name').textContent = b.dataset.name;
        const im = JSON.parse(b.dataset.impact || '{}');
        const parts = [['notes', 'note'], ['assignments', 'assignment'], ['papers', 'question paper'], ['questions', 'important topic']]
            .filter(([k]) => im[k]).map(([k, w]) => `<strong>${im[k]}</strong> ${w}${im[k] === 1 ? '' : 's'}`);
        $('#ds-impact').innerHTML = parts.length ? 'This subject currently has: ' + parts.join(', ') + '.' : 'Nothing uses this subject yet, so it can be removed safely.';
        $$('#ds-move option').forEach(o => { o.hidden = o.disabled = o.value === b.dataset.sid; });
        $('#ds-move').value = '';
    });

    // ---- copy login details ----
    const copy = $('#copyCreds');
    if (copy) copy.addEventListener('click', () => navigator.clipboard.writeText(copy.dataset.text).then(() => {
        copy.innerHTML = '<i class="bi bi-check2"></i> Copied'; setTimeout(() => copy.innerHTML = '<i class="bi bi-clipboard"></i> Copy both', 1800);
    }));

    // ---- open "Add" straight away when arriving from a shortcut (?add=1) ----
    const params = new URLSearchParams(location.search);
    if (params.get('add')) {
        const m = $('[data-auto-add]');
        if (m && window.bootstrap) {
            const fake = document.createElement('button'); fake.dataset.mode = 'add'; fake.dataset.branch = params.get('branch') || '';
            const inst = bootstrap.Modal.getOrCreateInstance(m); inst.show(fake);
        }
    }

})();

// ---- AI Chatbot settings: show/hide key, test connection, load models ----
(function () {
    'use strict';
    const $ = s => document.querySelector(s);
    const key = $('#apiKey'), backupKey = $('#apiKeyBackup'), testBtn = $('#testBtn');
    if (!key || !testBtn) return;
    const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    const alertBox = (ok, html) => `<div class="alert alert-${ok ? 'success' : 'danger'} mb-0 d-flex gap-2"><i class="bi ${ok ? 'bi-check-circle-fill' : 'bi-x-circle-fill'}"></i><div>${html}</div></div>`;

    const wireToggle = (btn, input) => {
        if (!btn || !input) return;
        btn.addEventListener('click', () => {
            const show = input.type === 'password';
            input.type = show ? 'text' : 'password';
            btn.innerHTML = `<i class="bi ${show ? 'bi-eye-slash' : 'bi-eye'}"></i>`;
        });
    };
    wireToggle($('#toggleKey'), key);
    wireToggle($('#toggleBackupKey'), backupKey);

    async function post(url, body) {
        const r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
        if (!r.ok) throw new Error('Server error ' + r.status);
        return r.json();
    }
    const payload = () => ({ api_key: key.value.trim(), api_key_backup: backupKey ? backupKey.value.trim() : '', model: $('#modelInput').value.trim() });

    testBtn.addEventListener('click', async () => {
        const out = $('#testResult');
        testBtn.disabled = true;
        out.innerHTML = '<div class="text-muted"><span class="spinner-border spinner-border-sm"></span> Contacting Gemini…</div>';
        try {
            const r = await post(testBtn.dataset.url || '/admin/ai/test', payload());
            const lines = (r.results && r.results.length)
                ? r.results.map(x => `<div class="small mt-1"><strong>${esc(x.label)} key</strong>${x.masked ? ' <code>' + esc(x.masked) + '</code>' : ''}: ${x.ok ? 'working' : 'not working'} &mdash; ${esc(x.detail)}</div>`).join('')
                : '';
            const unsaved = (key.value.trim() || (backupKey && backupKey.value.trim()))
                ? '<div class="small mt-1">Typed keys are not saved yet &mdash; press <em>Save settings</em> to keep them.</div>' : '';
            out.innerHTML = alertBox(r.ok, `<strong>${esc(r.title)}.</strong> ${esc(r.detail)}${lines}${unsaved}`);
        } catch (e) { out.innerHTML = alertBox(false, esc(e.message)); }
        testBtn.disabled = false;
    });

    // Save in the background (same way Test works) so the real result or error is always shown
    $('#aiSettingsForm').addEventListener('submit', async e => {
        e.preventDefault();
        const out = $('#testResult'), btn = e.submitter || e.target.querySelector('button:not([type=button])');
        if (btn) btn.disabled = true;
        out.innerHTML = '<div class="text-muted"><span class="spinner-border spinner-border-sm"></span> Saving…</div>';
        try {
            const r = await post('/admin/ai/save-json', Object.assign(payload(), { enabled: $('#enabled').checked }));
            out.innerHTML = alertBox(r.ok, `<strong>${r.ok ? 'Saved.' : 'Not saved.'}</strong> ${esc(r.detail)}`);
            if (r.ok) setTimeout(() => location.reload(), 1200);
        } catch (err) { out.innerHTML = alertBox(false, 'Could not save: ' + esc(err.message)); }
        if (btn) btn.disabled = false;
    });

    $('#loadModels').addEventListener('click', async () => {
        const out = $('#modelResult'), btn = $('#loadModels');
        btn.disabled = true;
        out.innerHTML = '<div class="text-muted small"><span class="spinner-border spinner-border-sm"></span> Loading models…</div>';
        try {
            const r = await post('/admin/ai/models', payload());
            if (!r.ok) { out.innerHTML = alertBox(false, esc(r.detail)); }
            else {
                $('#modelList').innerHTML = r.models.map(m => `<option value="${esc(m)}">`).join('');
                out.innerHTML = `<div class="small text-muted mb-1">${r.models.length} models available &mdash; click one to use it:</div>` +
                    r.models.map(m => `<button type="button" class="btn btn-sm btn-outline-secondary me-1 mb-1 font-monospace model-pick">${esc(m)}</button>`).join('');
                out.querySelectorAll('.model-pick').forEach(b => b.addEventListener('click', () => { $('#modelInput').value = b.textContent; }));
            }
        } catch (e) { out.innerHTML = alertBox(false, esc(e.message)); }
        btn.disabled = false;
    });
})();
