() => {
  // Bars x-axis tick check that handles rotated labels (iteration_10)
  const out = [];
  document.querySelectorAll('[data-testid=bar-chart]').forEach((bc, i) => {
    const card = bc.closest('[data-testid]:not([data-testid=bar-chart])');
    const id = card ? card.dataset.testid : 'bars' + i;
    const svg = bc.querySelector('svg.recharts-surface');
    const texts = Array.from(bc.querySelectorAll('.recharts-xAxis-tick-labels text'));
    const tr = texts.map(t => t.getAttribute('transform') || '');
    const angled = tr.some(s => s.includes('rotate'));
    const rects = texts.map(t => t.getBoundingClientRect());
    const labels = texts.map(t => t.textContent);
    let overlaps = 0;
    if (angled) {
      const xs = texts.map(t => parseFloat(t.getAttribute('x'))).sort((a, b) => a - b);
      let minSep = 1e9;
      for (let k = 1; k < xs.length; k++) minSep = Math.min(minSep, (xs[k] - xs[k - 1]) * Math.sin(35 * Math.PI / 180));
      if (minSep < 12) overlaps = 'perpSep=' + minSep.toFixed(1);
    } else {
      const s = rects.slice().sort((a, b) => a.left - b.left);
      for (let k = 1; k < s.length; k++) if (s[k].left < s[k - 1].right - 1) overlaps++;
    }
    const sr = svg ? svg.getBoundingClientRect() : null;
    const outside = sr ? rects.filter(r => r.left < sr.left - 1 || r.bottom > sr.bottom + 1).length : 0;
    const leg = bc.querySelector('.recharts-legend-wrapper');
    let legendHit = 0;
    if (leg) { const lr = leg.getBoundingClientRect(); legendHit = rects.filter(r => r.bottom > lr.top + 1 && r.right > lr.left && r.left < lr.right).length; }
    const legendOrder = leg ? Array.from(leg.querySelectorAll('.recharts-legend-item-text')).map(e => e.textContent) : [];
    out.push({ id, w: Math.round(bc.getBoundingClientRect().width), h: Math.round(bc.getBoundingClientRect().height), angled, n: texts.length, overlaps, outside, legendHit, legendOrder, labels: labels.join('|').slice(0, 140) });
  });
  return out;
}
