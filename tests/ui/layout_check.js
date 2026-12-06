() => {
  const vw = window.innerWidth;
  const res = {hscroll: document.documentElement.scrollWidth > vw ? document.documentElement.scrollWidth : false};
  const vis = (e) => { const r = e.getBoundingClientRect(); const cs = getComputedStyle(e); return r.width>0 && r.height>0 && cs.visibility!=='hidden' && cs.opacity!=='0'; };
  const off = [];
  document.querySelectorAll('main *').forEach(e => { const r = e.getBoundingClientRect(); if (r.width>0 && r.right > vw + 2) { let p=e.parentElement, clipped=false; while(p && p!==document.body){ const o=getComputedStyle(p).overflowX; if(o==='auto'||o==='scroll'||o==='hidden'){clipped=true;break;} p=p.parentElement;} if(!clipped) off.push((e.dataset.testid||e.tagName)+':'+String(e.className?.baseVal??e.className).slice(0,40)+':'+Math.round(r.right)); } });
  res.offscreen = off.slice(0,6);
  const tickIssues = [];
  document.querySelectorAll('.recharts-xAxis-tick-labels').forEach((ax, i) => {
    if (Array.from(ax.querySelectorAll('text')).some(x => (x.getAttribute('transform')||'').includes('rotate'))) return; // rotated labels: bbox test gives false positives, use bars_check.js
    const t = Array.from(ax.querySelectorAll('text')).map(x=>x.getBoundingClientRect()).filter(r=>r.width>0).sort((a,b)=>a.left-b.left);
    let n=0; for (let k=1;k<t.length;k++) if (t[k].left < t[k-1].right - 1) n++;
    if (n) { const card = ax.closest('[data-testid]:not([data-testid=bar-chart]):not([data-testid=trend-chart])'); tickIssues.push((card?card.dataset.testid:'chart'+i)+': '+n+'/'+t.length+' ticks overlap'); }
  });
  res.tickOverlap = tickIssues;
  const leaves = Array.from(document.querySelectorAll('main *')).filter(e => e.children.length===0 && e.textContent.trim() && vis(e) && !e.closest('svg'));
  const rects = leaves.map(e=>e.getBoundingClientRect());
  const ov = [];
  for (let a=0;a<leaves.length && ov.length<8;a++) for (let b=a+1;b<leaves.length;b++) {
    const r1=rects[a], r2=rects[b];
    const ix = Math.min(r1.right,r2.right)-Math.max(r1.left,r2.left), iy=Math.min(r1.bottom,r2.bottom)-Math.max(r1.top,r2.top);
    if (ix>3 && iy>3) { ov.push(leaves[a].textContent.trim().slice(0,25)+' <> '+leaves[b].textContent.trim().slice(0,25)); if (ov.length>=8) break; }
  }
  res.textOverlap = ov;
  const clip = [];
  leaves.forEach(e => { const cs=getComputedStyle(e); if (e.scrollWidth > e.clientWidth + 2 && cs.textOverflow!=='ellipsis' && cs.overflow!=='visible') clip.push(e.textContent.trim().slice(0,30)); });
  res.clipped = clip.slice(0,6);
  return res;
}
