() => {
  // KpiTile check: sparkline must sit below caption text, flat series must draw no filled area (iteration_10)
  return Array.from(document.querySelectorAll('.kpi-tile')).map(t => {
    const sp = t.querySelector('[data-testid=kpi-sparkline]');
    const tr = t.getBoundingClientRect();
    const leaves = Array.from(t.querySelectorAll('*')).filter(e => e.children.length === 0 && e.textContent.trim() && !e.closest('svg'));
    const textBottom = Math.max(...leaves.map(e => e.getBoundingClientRect().bottom));
    const res = { id: t.dataset.testid, h: Math.round(tr.height), text: leaves.map(e => e.textContent.trim()).join(' / ').slice(0, 60) };
    if (sp) {
      const sr = sp.getBoundingClientRect();
      // highest drawn point of the curve
      const curve = sp.querySelector('.recharts-area-curve');
      const cr = curve ? curve.getBoundingClientRect() : sr;
      const area = sp.querySelector('.recharts-area-area');
      res.sparkTop = Math.round(sr.top - tr.top); res.curveTop = Math.round(cr.top - tr.top); res.textBottom = Math.round(textBottom - tr.top);
      res.overlap = cr.top < textBottom - 1;
      res.areaFillOpacity = area ? area.getAttribute('fill-opacity') : null;
      res.sparkInsideTile = sr.bottom <= tr.bottom + 0.5;
    } else res.spark = false;
    return res;
  });
}
