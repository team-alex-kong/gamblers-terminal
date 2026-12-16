/* Shared helpers for periodic terminal dashboards: refresh, timestamps, synced Chart.js panels, range slider. */
window.GT = (() => {
  const $ = id => document.getElementById(id);

  function initPage(apiBase, busyText = 'Refreshing…') {
    const btn = $('refresh-btn');
    if (btn) {
      btn.onclick = async () => {
        const orig = btn.textContent;
        btn.disabled = true; btn.textContent = busyText;
        let msg = 'Failed';
        try { const r = await fetch(apiBase + '/refresh', { method: 'POST' }); if (r.ok) return location.reload(); if (r.status === 409) msg = 'Busy'; } catch {}
        btn.disabled = false; btn.textContent = msg; setTimeout(() => { btn.textContent = orig; }, 3000);
      };
    }
    const tsEl = $('ts');
    if (tsEl && tsEl.dataset.ts) {
      const d = new Date(tsEl.dataset.ts), o = -d.getTimezoneOffset(), a = Math.abs(o), p = n => String(n).padStart(2, '0');
      if (!Number.isNaN(d.getTime())) tsEl.textContent = new Date(d.getTime() + o * 6e4).toISOString().slice(0, 19) + (o >= 0 ? '+' : '-') + p(Math.floor(a / 60)) + ':' + p(a % 60);
    }
  }

  function logTicks(axis) {
    const { min, max } = axis;
    if (!(min > 0 && Number.isFinite(max) && max > min)) return;
    const steps = max / min > 20 ? [1, 2, 5] : max / min > 4 ? [1, 2, 3, 5, 7] : [1, 1.5, 2, 3, 4, 5, 6, 8];
    let out = [];
    for (let p = Math.floor(Math.log10(min)); p <= Math.ceil(Math.log10(max)); p++)
      for (const s of steps) {
        const v = +(s * 10 ** p).toPrecision(6);
        if (v >= min && v <= max) out.push({ value: v });
      }
    if (out.length < 2) {
      out = [];
      const raw = (max - min) / 4, mag = 10 ** Math.floor(Math.log10(raw));
      const step = (raw / mag <= 1 ? 1 : raw / mag <= 2 ? 2 : raw / mag <= 5 ? 5 : 10) * mag;
      for (let k = Math.ceil(min / step); k * step <= max; k++) out.push({ value: +(k * step).toPrecision(10) });
    }
    if (out.length >= 2) axis.ticks = out;
  }

  function dashLine(ctx, x1, y1, x2, y2, color, dash) {
    ctx.save(); ctx.strokeStyle = color; ctx.lineWidth = 1; ctx.setLineDash(dash);
    ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke(); ctx.restore();
  }

  function createChartGroup(beforeDraw) {
    const charts = [], grid = { color: 'rgba(255,255,255,0.08)' }, ticks = { color: '#9ca3af', maxTicksLimit: 12 };
    let hoverIdx = null;
    function syncHover(src, idx) {
      if (idx === hoverIdx) return;
      hoverIdx = idx;
      for (const c of charts) {
        if (c === src) continue;
        const active = idx === null || idx >= c.data.labels.length ? [] : c.data.datasets.map((_, di) => ({ datasetIndex: di, index: idx })).filter(el => c.isDatasetVisible(el.datasetIndex) && c.data.datasets[el.datasetIndex].data[idx] != null);
        const pos = !active.length ? { x: 0, y: 0 } : { x: c.scales.x.getPixelForValue(idx), y: (c.chartArea.top + c.chartArea.bottom) / 2 };
        c.setActiveElements(active);
        c.tooltip.setActiveElements(active, pos);
        c.update('none');
      }
    }
    const guides = {
      id: 'guides',
      beforeDatasetsDraw(c) { if (beforeDraw) beforeDraw(c, dashLine); },
      afterDatasetsDraw(c) {
        if (hoverIdx === null || hoverIdx >= c.data.labels.length) return;
        const { ctx, chartArea: a, scales: { x } } = c, px = x.getPixelForValue(hoverIdx);
        dashLine(ctx, px, a.top, px, a.bottom, 'rgba(255,158,27,0.6)', [3, 3]);
      },
    };
    const line = (label, borderColor, extra) => ({ label, data: [], borderColor, pointRadius: 0, borderWidth: 1.5, ...extra });
    function add(id, datasets, scales, plugins) {
      if (typeof Chart === 'undefined') return null;
      const el = $(id);
      el.addEventListener('mouseleave', () => syncHover(null, null));
      const c = new Chart(el, {
        type: 'line', data: { labels: [], datasets }, plugins: [guides],
        options: {
          responsive: true, maintainAspectRatio: false, interaction: { mode: 'index', intersect: false },
          onHover: (_e, els, ch) => syncHover(ch, els.length ? els[0].index : null),
          plugins: { legend: { labels: { color: '#d1d5db' } }, ...plugins }, scales: { x: { ticks, grid }, ...scales },
        },
      });
      charts.push(c);
      return c;
    }
    function setData(c, labels, series) {
      if (!c) return;
      c.data.labels = labels;
      series.forEach((d, i) => { c.data.datasets[i].data = d; });
      c.update('none');
    }
    document.addEventListener('touchstart', e => { if (!charts.some(c => c.canvas.contains(e.target))) syncHover(null, null); }, { passive: true });
    return { add, setData, clearHover: () => syncHover(null, null), charts, grid, ticks, line, pinW: w => a => { a.width = w; } };
  }

  function bindRange({ getRows, dateKey, unit, presets, defaultSpan, onRender }) {
    const startEl = $('range-start'), endEl = $('range-end'), fillEl = $('range-fill'), labelEl = $('range-label'), scaleBtn = $('scale-toggle');
    let isLog = true, activeId = (presets.find(([, n]) => n === defaultSpan) || [])[0] || null;
    function syncPresets() {
      for (const [id] of presets) {
        const b = $(id), on = id === activeId;
        b.classList.toggle('active', on); b.setAttribute('aria-pressed', String(on));
      }
    }
    function apply(lo, hi) {
      const list = getRows(), maxIdx = Math.max(0, list.length - 1), gap = maxIdx ? 1 : 0;
      startEl.min = endEl.min = 0; startEl.max = endEl.max = maxIdx;
      lo = Math.max(0, Math.min(lo, maxIdx - gap));
      hi = Math.max(lo + gap, Math.min(hi, maxIdx));
      startEl.value = lo; endEl.value = hi;
      const span = maxIdx || 1, sub = list.slice(lo, hi + 1);
      fillEl.style.left = `${(lo / span) * 100}%`;
      fillEl.style.width = `${((hi - lo) / span) * 100}%`;
      labelEl.textContent = `${sub[0][dateKey]} – ${sub[sub.length - 1][dateKey]} (${sub.length} ${unit})`;
      syncPresets();
      onRender(sub, isLog);
    }
    startEl.oninput = () => { activeId = null; startEl.style.zIndex = 2; endEl.style.zIndex = 1; apply(Math.min(+startEl.value, +endEl.value - 1), +endEl.value); };
    endEl.oninput = () => { activeId = null; endEl.style.zIndex = 2; startEl.style.zIndex = 1; apply(+startEl.value, Math.max(+endEl.value, +startEl.value + 1)); };
    if (scaleBtn) {
      scaleBtn.onclick = () => {
        isLog = !isLog;
        scaleBtn.textContent = isLog ? 'Log' : 'Lin';
        scaleBtn.classList.toggle('active', isLog);
        scaleBtn.setAttribute('aria-pressed', String(isLog));
        apply(+startEl.value, +endEl.value);
      };
    }
    for (const [id, n] of presets) {
      $(id).onclick = () => { activeId = id; const len = getRows().length; apply(n === null ? 0 : Math.max(0, len - n), len - 1); };
    }
    const len = getRows().length;
    apply(Math.max(0, len - defaultSpan), len - 1);
    return { reapply: () => apply(+startEl.value, +endEl.value) };
  }

  return { initPage, logTicks, dashLine, createChartGroup, bindRange };
})();
