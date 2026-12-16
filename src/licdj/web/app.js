// The page: wires the buttons, the player and the server together.
import * as api from '/api.js';
import { SetPlayer } from '/player.js';
import { $, drawAdding, drawHistory, drawLibrary, drawNow, drawQueue, drawScrub, fillSongs, fmt, nice, windowOf } from '/views.js';

let S = null;               // the server's last answer
let drag = null;            // {el, range, pos, wheel} while a bar is being dragged
let wanted = null;          // "transition now" is on its way: {uid: newest block when pressed, at}
let message = null;         // {text, until}: something the person should read
const P = new SetPlayer(() => poll(true));
const titles = slug => S?.library.find(s => s.slug === slug)?.title || slug;
const mine = () => S?.control !== 'other';

// ---------------------------------------------------------------- commands
// Runs something the person asked for. If it fails they see why, and the page catches up with the server either way.
async function act(run) {
  try { await run(); } catch (e) { message = { text: e.message, until: Date.now() + 6000 }; }
  poll(true);
}
async function startSet(slug, seed, restart = false) {
  await P.wake();
  P.pause(); wanted = null;
  await api.start(slug || null, Number(seed) || 0, restart);
  await P.begin();
}
const transitionNow = (slug = null) => act(async () => {
  if (!P.blocks.length) return;
  await P.wake();
  await api.claim();
  P.play();
  wanted = { uid: Math.max(...P.blocks.map(b => b.uid)), at: Date.now() };
  await poll(true);         // the server needs a fresh position to find the nearest bar
  await api.queue('now', { slug, device: $('#nowDevice').value || null });
});
const togglePlay = () => act(async () => {
  if (P.playing) return P.pause();
  await P.wake();
  await api.claim();
  P.play();
});
const queueActions = {
  add: (slug, front = false) => act(() => api.queue('add', { slug, front })),
  now: transitionNow,
  move: (index, to) => act(() => api.queue('move', { index, to })),
  remove: index => act(() => api.queue('remove', { index })),
  device: (index, device) => act(() => api.queue('device', { index, device })),
};

$('#startForm').onsubmit = e => { e.preventDefault(); act(() => startSet($('#firstSong').value, $('#seed').value)); };
$('#restartBtn').onclick = () => { $('#restartSeed').value = S.seed; $('#confirm').returnValue = 'no'; $('#confirm').showModal(); };
$('#confirm').onclose = () => { if ($('#confirm').returnValue === 'yes') act(() => startSet($('#restartSong').value, $('#restartSeed').value, true)); };
$('#takeOver').onclick = () => act(async () => { await P.wake(); await api.claim(true); P.play(); });
$('#playBtn').onclick = togglePlay;
$('#prevBtn').onclick = () => { const l = P.locate(); if (l) P.seek(l.t > 4 || l.k === 0 ? l.off : P.startOf(l.k - 1)); };
$('#nextBtn').onclick = () => { const l = P.locate(); if (l) l.k + 1 < P.blocks.length ? P.seek(P.startOf(l.k + 1)) : transitionNow(); };
$('#nowBtn').onclick = () => transitionNow();
$('#lockBtn').onclick = () => act(() => api.queue('lockIn'));
$('#filter').oninput = $('#sort').onchange = () => draw();
$('#addBtn').onclick = () => { $('#addForm').hidden = !$('#addForm').hidden; if (!$('#addForm').hidden) $('#addNames').focus(); };
$('#addForm').onsubmit = e => {
  e.preventDefault();
  const songs = $('#addNames').value.split('\n').map(s => s.trim()).filter(Boolean);
  if (songs.length) act(async () => { await api.addSongs(songs); $('#addNames').value = ''; $('#addForm').hidden = true; });
};
document.addEventListener('keydown', e => {
  if (e.target.matches('input, select, textarea') || $('#confirm').open || e.metaKey || e.ctrlKey || e.altKey || !P.blocks.length || !mine()) return;
  if (e.code === 'Space' && e.target.tagName !== 'BUTTON') togglePlay();
  else if (e.key === 'ArrowLeft') P.seek(P.position - 5);
  else if (e.key === 'ArrowRight') P.seek(P.position + 5);
  else if (e.key.toLowerCase() === 't' && !e.repeat) transitionNow();
  else return;
  e.preventDefault();
});

// Drag or scroll on a bar. The jump happens on release, so that it doesn't stutter.
function scrubbable(box, rangeOf) {
  let timer = null;
  const usable = () => P.ctx && P.blocks.length && mine();
  const at = (e, r) => { const b = box.getBoundingClientRect(); return r[0] + (r[1] - r[0]) * Math.min(1, Math.max(0, (e.clientX - b.left) / b.width)); };
  box.onpointerdown = e => { if (!usable()) return; const range = rangeOf(); box.setPointerCapture(e.pointerId); drag = { box, range, pos: at(e, range) }; };
  box.onpointermove = e => { if (drag?.box === box && !drag.wheel) drag.pos = at(e, drag.range); };
  box.onpointerup = box.onpointercancel = e => { if (drag?.box !== box || drag.wheel) return; const { pos } = drag; drag = null; if (e.type === 'pointerup') P.seek(pos); };
  box.addEventListener('wheel', e => {
    if (!usable()) return;
    e.preventDefault();
    drag ??= { box, range: rangeOf(), pos: P.position, wheel: true };
    const d = (Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY) * (e.deltaMode === 1 ? 30 : 1);
    drag.pos = Math.min(P.total, Math.max(0, drag.pos + d * 0.08));
    clearTimeout(timer); timer = setTimeout(() => { const pos = drag?.pos; drag = null; if (pos != null) P.seek(pos); }, 220);
  }, { passive: false });
}
scrubbable($('#scrub'), () => windowOf(P));
scrubbable($('#timeline'), () => { const l = P.locate(); return [l.off, l.off + P.blocks[l.k].playDur]; });

// ---------------------------------------------------------------- server polling
let timer = null, polling = false, again = false;
async function poll(soon) {
  if (polling) { again ||= soon; return; }
  polling = true; clearTimeout(timer);
  try {
    S = await api.getState(P.report());
    if (!mine() && P.playing) P.pause();          // another window took over: only one of them may make sound
    await P.adopt(S.session, S.blocks);
    if (!mine() || !P.ctx) P.follow(S.rep);
    $('#offline').hidden = true;
    draw();
  } catch (e) { console.warn(e); $('#offline').hidden = false; }
  polling = false;
  const now = again; again = false;
  timer = setTimeout(poll, now ? 0 : wanted || S?.rendering || (P.stalled && P.playing) ? 300 : 1000);
}

// ---------------------------------------------------------------- drawing
function draw() {
  if (!S) return;
  const has = P.blocks.length > 0, newest = P.blocks.at(-1);
  if (wanted && !S.asap && !S.rendering && (newest?.uid > wanted.uid || Date.now() - wanted.at > 3000)) wanted = null;
  $('#otherWindow').hidden = mine() || !S.started;
  $('#restartBtn').hidden = !S.started || !mine();
  $('#welcome').hidden = S.started;
  for (const id of ['deck', 'now', 'next']) $(`#${id}`).hidden = !S.started;
  $('main').classList.toggle('looking', !mine());
  const enough = S.library.length >= 2;
  $('#startBtn').disabled = !enough;
  $('#welcomeText').textContent = enough ? `${S.library.length} songs to play with. Pick where to start, or let the DJ decide.` : 'The DJ needs at least two songs. Add some below, or import a music zip.';
  fillSongs($('#firstSong'), S.library); fillSongs($('#restartSong'), S.library);
  if ($('#nowDevice').options.length === 1) $('#nowDevice').append(...S.devices.map(d => Object.assign(new Option(nice(d.id), d.id), { title: d.info })));

  const left = has ? P.total - P.position : 0;
  $('#status').className = `status ${S.error || message ? 'bad' : ''}`;
  if (message && message.until < Date.now()) message = null;
  $('#status').textContent = message?.text || S.error || (S.rendering ? `Mixing in ${S.rendering.title}${S.rendering.auto ? ' (DJ pick)' : ''}…` : has ? `${fmt(left)} mixed ahead` : S.started ? 'Starting…' : '');
  $('#lockText').textContent = S.rendering ? `Locked in: ${S.rendering.title}` : has ? left > S.lockS ? `Next song locks in after ${fmt(left - S.lockS)}` : 'Locking in the next song' : '';
  for (const id of ['prevBtn', 'playBtn', 'nextBtn', 'nowBtn', 'lockBtn']) $(`#${id}`).disabled = !has || !mine() || (!P.ctx && (id === 'prevBtn' || id === 'nextBtn'));
  drawQueue(S, titles, queueActions);
  drawLibrary(S, $('#filter').value, $('#sort').value, queueActions);
  drawHistory(S, titles);
  drawAdding(S.adding);
}

function frame() {
  requestAnimationFrame(frame);
  if (!S || !P.blocks.length) return;
  const pos = drag ? drag.pos : P.position;
  drawScrub(P, pos, drag?.box.id === 'scrub' ? drag.range : windowOf(P));
  $('#clock').textContent = `${fmt(pos)} / ${fmt(P.total)}`;
  $('#playBtn').textContent = P.playing ? '⏸' : '▶';
  const { left, after } = drawNow(S, P, pos, titles);
  $('#nowMsg').textContent = wanted ? `Mixing${S.rendering ? ` ${S.rendering.title}` : ''}…` : after && left < 25 ? `${nice(after.device)} into ${after.title} in ${Math.ceil(left)}s`
    : P.playing && P.waitEnd ? 'Waiting for the next mix…' : '';
}
requestAnimationFrame(frame);
poll();

// For looking under the hood from the browser console, and for the tests.
window.licdj = { player: P, get state() { return S; } };
