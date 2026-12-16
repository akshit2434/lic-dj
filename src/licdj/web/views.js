// Everything that draws. Text always goes in as text, never as HTML: song titles come from the internet.
const TYPE_COLOR = { drop: '#ff3d7f', blend: '#3dd6ff', loop: '#ffd60a', stutter: '#ff9e00', move: '#b68cf0', egg: '#38e07b', solo: '#ff6b8f', rewind: '#f15bb5',
  riser: '#00f5d4', gap: '#ffffff', fill: '#c77dff', 'echo-out': '#48cae4', cut: '#ff6b6b', tease: '#80ed99', edit: '#adb5bd', drums: '#ffb703', filter: '#90e0ef', note: '#adb5bd' };
const PHASE = { build: 'Building up', lift: 'Lifting', peak: 'Peak', release: 'Coming down', soft: 'Soft pocket', rebuild: 'Rebuilding' };
const FIT = { smooth: ['smooth', 'Same tempo and key'], ok: ['fits', 'Tempo within 13%'], jump: ['jump', 'Big tempo change: hard cuts or a dissolve'], playing: ['playing', 'Newest song in the mix'] };

export const $ = s => document.querySelector(s);
export const el = (tag, props = {}, ...children) => {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...children.filter(c => c != null && c !== false));
  return e;
};
export const fmt = s => { s = Math.max(0, s); return `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`; };
export const nice = d => (d || '').replace(/_/g, ' ');
const hue = slug => { let h = 7; for (const c of slug) h = (h * 31 + c.charCodeAt(0)) % 360; return h; };
const tint = (slug, l) => `hsl(${hue(slug)} 48% ${l}%)`;

// Rebuild a part of the page only when what it shows has changed (an open dropdown would close otherwise).
const shown = new WeakMap();
function changed(node, ...what) {
  const key = JSON.stringify(what);
  if (shown.get(node) === key) return false;
  shown.set(node, key);
  return true;
}

export function fillSongs(select, library) {
  if (!changed(select, library.map(s => s.slug))) return;
  const was = select.value;
  select.replaceChildren(select.options[0], ...library.map(s => new Option(s.title, s.slug)));
  select.value = library.some(s => s.slug === was) ? was : '';
}

export function drawQueue(S, titles, on) {
  const box = $('#queue');
  if (!changed(box, S.queue, S.from, S.library.length)) return;
  if (!S.queue.length) return box.replaceChildren(el('p', { className: 'empty', textContent: 'Nothing queued: the DJ will choose.' }));
  box.replaceChildren(...S.queue.map((it, i) => {
    const allowed = S.library.find(s => s.slug === it.slug)?.allowed;
    const pick = el('select', { title: 'Transition into this song', onchange: () => on.device(i, pick.value) }, new Option('Any transition', ''),
      ...S.devices.map(d => Object.assign(new Option(nice(d.id), d.id, false, d.id === it.device), { title: d.info, disabled: i === 0 && allowed && !allowed.includes(d.id) })));
    const button = (text, label, act, off) => Object.assign(el('button', { textContent: text, title: label, onclick: act, disabled: !!off }), { ariaLabel: label });
    return el('div', { className: 'queued' }, el('span', { className: 'n', textContent: i + 1 }), el('span', { className: 'name', textContent: titles(it.slug) }), pick,
      button('↑', 'Move up', () => on.move(i, i - 1), i === 0), button('↓', 'Move down', () => on.move(i, i + 1), i === S.queue.length - 1), button('✕', 'Remove', () => on.remove(i)));
  }));
}

const SORT = {
  title: (a, b) => a.title.localeCompare(b.title),
  bpm: (a, b) => a.bpm - b.bpm,
  energy: (a, b) => (b.arousal ?? 0) - (a.arousal ?? 0),
  fit: (a, b) => Object.keys(FIT).indexOf(a.compat) - Object.keys(FIT).indexOf(b.compat) || SORT.title(a, b),
};

export function drawLibrary(S, filter, sort, on) {
  const box = $('#library'), started = S.started && S.blocks.length > 0;
  if (!changed(box, filter, sort, started, S.from, S.library, S.queue.map(q => q.slug))) return;
  const want = filter.toLowerCase().split(/\s+/).filter(Boolean);
  const hits = S.library.filter(s => { const t = `${s.title} ${s.artist} ${s.labels.join(' ')} ${s.bpm} ${s.camelot}`.toLowerCase(); return want.every(w => t.includes(w)); }).sort(SORT[sort]);
  box.replaceChildren(...hits.map(s => {
    const n = S.queue.filter(q => q.slug === s.slug).length, fit = FIT[s.compat];
    const button = (text, title, act) => el('button', { textContent: text, title, onclick: act, disabled: !started });
    return el('article', { className: 'song' },
      fit && el('span', { className: `fit ${s.compat}`, textContent: fit[0], title: `${fit[1]} (compared with ${S.library.find(x => x.slug === S.from)?.title})` }),
      el('h3', { textContent: s.title }), el('div', { className: 'by', textContent: s.artist || ' ' }),
      el('div', { className: 'facts', textContent: [`${s.bpm} BPM`, s.camelot, ...s.labels.slice(0, 2)].join(' · ') }),
      el('div', { className: 'energy', title: `Energy ${Math.round(100 * (s.arousal ?? 0))}%` }, el('i', { style: `width:${100 * (s.arousal ?? 0)}%` })),
      el('div', { className: 'acts' }, button(n ? `Queued${n > 1 ? ` ×${n}` : ''}` : 'Queue', 'Add to the end of the queue', () => on.add(s.slug)),
        button('Next', 'Put it first in the queue', () => on.add(s.slug, true)), button('⚡ Now', 'Transition into this song right now', () => on.now(s.slug))));
  }), ...(hits.length ? [] : [el('p', { className: 'empty', textContent: S.library.length ? 'No song matches.' : 'No songs yet. Add some, or import a music zip (see the README).' })]));
}

export function drawHistory(S, titles) {
  const box = $('#history'), past = S.blocks.slice(-12).reverse();
  if (!changed(box, past.map(b => b.uid))) return;
  box.replaceChildren(...past.map(b => el('div', { title: `${b.renderSec} s to mix` }, b.from ? `${titles(b.from)} → ` : '', el('b', { textContent: b.title }),
    ` · ${b.device ? nice(b.device) : 'opener'}${b.auto ? ' · DJ pick' : ''}${b.egg ? ` · teases ${titles(b.egg.teases)}` : ''}`)));
}

export function drawAdding(A) {
  const box = $('#adding');
  if (!changed(box, A)) return;
  box.replaceChildren(...(A.current ? [el('div', { className: 'busy' }, el('b', { textContent: `Adding ${A.current}` }), A.waiting.length ? ` (${A.waiting.length} more waiting)` : ''),
    el('div', { className: 'hint', textContent: A.log.at(-1) || 'starting…' })] : []), ...A.failed.map(f => el('div', { className: 'failed', textContent: f })));
}

// The set from two songs back up to the newest mixed audio.
export const windowOf = P => { const l = P.locate(); return l ? [P.startOf(Math.max(0, l.k - 2)), P.total] : null; };

export function drawScrub(P, pos, range) {
  const box = $('#scrub'), w = Math.max(1, range[1] - range[0]), pc = x => 100 * (x - range[0]) / w;
  if (changed(box, P.session, range[0].toFixed(1), P.blocks.map(b => [b.uid, b.playDur]))) {
    let off = 0;
    box.replaceChildren(...P.blocks.flatMap(b => {
      const at = off; off += b.playDur;
      if (off <= range[0] + 0.01) return [];
      return [el('div', { className: 'part', style: `left:${pc(at)}%;width:${100 * b.playDur / w}%;background:${tint(b.song, 34)}`, title: b.from ? `${nice(b.device)} into ${b.title}` : b.title },
        b.from && el('div', { className: 'stripes', style: `width:${Math.min(100, 100 * b.landsAt / b.playDur)}%` }), el('span', { textContent: b.from ? `→ ${b.title}` : b.title }))];
    }), el('div', { className: 'shade' }), el('div', { className: 'head' }));
  }
  const x = `${Math.min(100, Math.max(0, pc(pos)))}%`;
  box.querySelector('.shade').style.width = box.querySelector('.head').style.left = x;
  box.ariaValueMax = Math.round(P.total); box.ariaValueNow = Math.round(pos); box.ariaValueText = fmt(pos);
}

export function drawNow(S, P, pos, titles) {
  const { k, t } = P.locate(pos), light = P.blocks[k], after = P.blocks[k + 1];
  const b = { events: [], lyrics: [], ...P.details.get(light.uid), ...light, dur: light.playDur }, song = S.library.find(s => s.slug === b.song);
  const mixing = b.from && t < b.landsAt;
  $('#title').textContent = mixing ? `${titles(b.from)} → ${b.title}` : b.title;
  $('#meta').textContent = mixing ? `${nice(b.device)}, lands in ${fmt(b.landsAt - t)}`
    : [song?.artist, song && `${song.bpm} BPM`, song?.camelot, `next transition in ${fmt(b.dur - t)}`].filter(Boolean).join(' · ');
  const nx = after ? { slug: after.song, device: after.device } : b.plan, stale = !after && S.queue.length && b.plan && S.queue[0].slug !== b.plan.slug;
  $('#flow').textContent = b.phase ? `${PHASE[b.phase] || b.phase}${nx && !stale ? ` · then ${titles(nx.slug)} (${nice(nx.device)})` : ''}` : '';

  const ln = b.lyrics.find(l => t >= l.t - 0.2 && t <= l.end + 0.4), lyric = $('#lyric');
  if (changed(lyric, b.uid, ln?.t)) lyric.replaceChildren(...(ln ? ln.words.flatMap(w => [el('span', { textContent: w.w }), ' ']) : []));
  if (ln) [...lyric.children].forEach((e, i) => e.classList.toggle('on', t >= ln.words[i].t));

  const line = $('#timeline');
  if (changed(line, P.session, b.uid, b.dur, b.events.length)) {
    const rows = [0, 0, 0];
    line.replaceChildren(...b.events.filter(e => e.t < b.dur).map(e => {
      const x = 100 * e.t / b.dur, w = Math.max(0.8, Math.min(100 - x, 100 * ((e.end ?? e.t + 1) - e.t) / b.dur));
      let row = rows.findIndex(r => r <= x); if (row < 0) row = 2;
      rows[row] = x + w;
      return el('div', { className: 'ev', title: e.label, textContent: e.label, style: `left:${x}%;width:${w}%;top:${row * 16}px;background:${TYPE_COLOR[e.type] || '#ccc'}` });
    }), el('div', { className: 'head' }));
  }
  line.lastChild.style.left = `${100 * t / b.dur}%`;

  const near = b.events.filter(e => e.t > t - 6 && e.t < b.dur).slice(0, 6), box = $('#events');
  if (changed(box, b.uid, near.map(e => [e.t, Math.ceil(e.t - t)])))
    box.replaceChildren(...near.map(e => el('div', { className: e.t < t ? 'event past' : 'event' }, el('span', { className: 'when', textContent: e.t >= t ? `in ${Math.ceil(e.t - t)}s` : 'now' }),
      el('span', { className: 'tag', textContent: e.type, style: `background:${TYPE_COLOR[e.type] || '#ccc'}` }), el('span', { textContent: e.label }))));
  return { left: b.dur - t, after };
}
