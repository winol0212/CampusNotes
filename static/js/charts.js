// CampusNotes charts: one place for Chart.js styling so every chart matches the design system
// and re-draws when the theme is switched.
(function () {
    'use strict';
    if (typeof Chart === 'undefined') return;
    const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
    const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
    const PALETTE = () => [css('--accent') || '#8B7CFF', '#34D399', '#FBBF24', '#60A5FA', '#F87171', '#A99DFF'];
    const registry = [];

    function styleDefaults() {
        Chart.defaults.color = css('--text-2') || '#A1A8B8';
        Chart.defaults.font.family = "'Inter', system-ui, sans-serif";
        Chart.defaults.font.size = 12;
        Chart.defaults.borderColor = css('--border-soft') || '#272E3F';
        Chart.defaults.plugins.legend.labels.usePointStyle = true;
        Chart.defaults.plugins.legend.labels.boxWidth = 8;
        Chart.defaults.plugins.tooltip.backgroundColor = css('--card-2') || '#232B3E';
        Chart.defaults.plugins.tooltip.titleColor = css('--text') || '#F5F6FA';
        Chart.defaults.plugins.tooltip.bodyColor = css('--text-2') || '#A1A8B8';
        Chart.defaults.plugins.tooltip.borderColor = css('--border') || '#30384A';
        Chart.defaults.plugins.tooltip.borderWidth = 1;
        Chart.defaults.plugins.tooltip.padding = 10;
        Chart.defaults.plugins.tooltip.cornerRadius = 10;
    }

    // build(canvas) -> Chart config; re-run on theme change
    function register(canvas, build) {
        const entry = { canvas, build, chart: null };
        registry.push(entry);
        draw(entry);
    }
    function draw(e) {
        styleDefaults();
        if (e.chart) e.chart.destroy();
        e.chart = new Chart(e.canvas, e.build(e.canvas));
    }
    window.addEventListener('cn-theme', () => registry.forEach(draw));

    const grid = () => ({ color: css('--border-soft') });
    const base = (extra = {}) => Object.assign({ responsive: true, maintainAspectRatio: false, animation: { duration: 700 } }, extra);

    function init() {
        // Weekly study hours (student dashboard + study stats)
        const w = document.getElementById('weekChart');
        if (w) register(w, c => ({
            type: 'bar',
            data: { labels: JSON.parse(c.dataset.labels), datasets: [{ data: JSON.parse(c.dataset.values), backgroundColor: css('--accent'), hoverBackgroundColor: css('--accent-2'), borderRadius: 8, borderSkipped: false, maxBarThickness: 40 }] },
            options: base({ plugins: { legend: { display: false }, tooltip: { callbacks: { label: x => ` ${x.parsed.y} h` } } },
                scales: { y: { beginAtZero: true, grid: grid(), border: { display: false }, ticks: { callback: v => v + 'h' } }, x: { grid: { display: false }, border: { display: false } } } })
        }));

        // Admin: people & subjects by branch
        const b = document.getElementById('branchChart');
        if (b) register(b, c => {
            const d = JSON.parse(c.dataset.chart), p = PALETTE();
            return { type: 'bar', data: { labels: d.labels, datasets: [
                { label: 'Students', data: d.students, backgroundColor: p[0], borderRadius: 6 },
                { label: 'Faculty', data: d.faculty, backgroundColor: p[1], borderRadius: 6 },
                { label: 'Subjects', data: d.subjects, backgroundColor: p[2], borderRadius: 6 }] },
                options: base({ plugins: { legend: { position: 'bottom' } }, scales: { y: { beginAtZero: true, ticks: { precision: 0 }, grid: grid(), border: { display: false } }, x: { grid: { display: false } } } }) };
        });

        // Generic: <canvas data-cn-chart='{"type":"bar","labels":[],"datasets":[{"label":"","data":[]}],"stacked":false,"horizontal":false}'>
        $$('canvas[data-cn-chart]').forEach(cv => register(cv, c => {
            const d = JSON.parse(c.dataset.cnChart), p = PALETTE();
            const sets = d.datasets.map((s, i) => Object.assign({ backgroundColor: p[i % p.length], borderColor: p[i % p.length], borderRadius: d.type === 'bar' ? 6 : 0, maxBarThickness: 34, tension: .35 }, s));
            return { type: d.type || 'bar', data: { labels: d.labels, datasets: sets },
                options: base({ indexAxis: d.horizontal ? 'y' : 'x', plugins: { legend: { display: sets.length > 1, position: 'bottom' } },
                    scales: d.type === 'doughnut' ? {} : { y: { beginAtZero: true, stacked: !!d.stacked, ticks: { precision: 0 }, grid: grid(), border: { display: false } }, x: { stacked: !!d.stacked, grid: { display: false } } } }) };
        }));
    }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
