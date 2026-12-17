// Plays the set. The server mixes it in blocks; this schedules them end to end, sample-accurately, and owns the clock.
// Set position = anchor.pos + (audio clock - anchor.at) while playing.
import { cut, getBlock } from '/api.js';

export class SetPlayer {
  constructor(onChange) {
    this.onChange = onChange;         // called when the server should hear about a new position
    this.ctx = null;
    this.session = null;
    this.blocks = [];
    this.details = new Map();         // uid -> full block (events, lyrics, bars)
    this.buffers = new Map();         // uid -> AudioBuffer, only around the playhead
    this.loading = new Map();         // uid -> promise
    this.nodes = new Map();           // uid -> {src, gain, begin, end}
    this.anchor = { pos: 0, at: 0 };
    this.playing = false;
    this.stalled = true;              // playing, but waiting for audio
    this.waitEnd = false;             // ... because the next block isn't mixed yet
    setInterval(() => this.sync(), 200);
  }

  // ---- where we are
  get total() { return this.blocks.reduce((a, b) => a + b.playDur, 0); }
  startOf(k) { return this.blocks.slice(0, k).reduce((a, b) => a + b.playDur, 0); }
  get position() {
    const p = this.playing && !this.stalled ? this.anchor.pos + (this.ctx.currentTime - this.anchor.at) : this.anchor.pos;
    return Math.min(Math.max(0, p), this.total);
  }
  locate(pos = this.position) {
    let off = 0;
    for (let k = 0; k < this.blocks.length; k++) {
      const d = this.blocks[k].playDur;
      if (pos < off + d || k === this.blocks.length - 1) return { k, t: Math.min(pos - off, d), off };
      off += d;
    }
    return null;
  }
  // what the server needs to know: {uid, t, playing}
  report() {
    const l = this.ctx && this.locate();
    return l ? { uid: this.blocks[l.k].uid, t: l.t.toFixed(3), playing: this.playing && !this.stalled ? 1 : 0 } : {};
  }

  // ---- controls
  async wake() {                      // call it first thing after a click: browsers only allow sound then
    this.ctx ??= new AudioContext({ sampleRate: 44100, latencyHint: 'playback' });     // a big buffer: no dropouts on a busy computer
    await this.ctx.resume();
  }
  async begin() { await this.wake(); this.#stopAll(); this.playing = true; this.stalled = true; this.anchor.pos = 0; }
  // Not playing here: show where the set was last heard, so that play (after a reload, or a take-over) goes on from there.
  follow(rep) {
    const i = this.playing ? -1 : this.blocks.findIndex(b => b.uid === rep?.uid);
    if (i >= 0) this.anchor.pos = this.startOf(i) + rep.t;
  }
  play() {
    if (this.playing) return;
    this.playing = true; this.stalled = true;
    this.sync(); this.onChange();
  }
  pause() {
    if (!this.playing) return;
    this.anchor.pos = this.position; this.playing = false;
    this.#stopAll(); this.onChange();
  }
  seek(pos) {
    if (!this.ctx || !this.blocks.length) return;
    const first = this.startOf(Math.max(0, this.blocks.findIndex(b => b.url)));       // very old blocks are no longer kept
    this.#stopAll();
    this.anchor.pos = Math.min(Math.max(first, pos), Math.max(0, this.total - 6));     // leave room to mix what follows
    this.stalled = true; this.waitEnd = false;
    this.sync(); this.onChange();
  }

  // ---- the server's block list, taken over without disturbing what is audible
  async adopt(session, blocks) {
    if (this.session !== session) {
      this.#stopAll();
      Object.assign(this, { session, blocks: [], stalled: true, waitEnd: false, anchor: { pos: 0, at: 0 } });
      this.details.clear(); this.buffers.clear();
    }
    const same = blocks.length === this.blocks.length && blocks.every((b, i) => b.uid === this.blocks[i].uid && Math.abs(b.playDur - this.blocks[i].playDur) < 0.001);
    if (same) { this.blocks = blocks; return; }
    const cur = this.blocks.length ? this.blocks[this.locate().k] : null;
    const i = cur ? blocks.findIndex(b => b.uid === cur.uid) : -1;
    if (this.ctx && blocks[i + 1]?.url) await this.#load(blocks[i + 1]);     // decode first, so that the swap below is instant
    if (this.session !== session) return;
    if (i >= 0) {
      const here = this.locate(), running = this.playing && !this.stalled;
      const lengthTo = n => blocks.slice(0, n).reduce((a, b) => a + b.playDur, 0);
      if (this.blocks[here.k].uid === cur.uid) {
        const b = blocks[i];
        if (b.playDur < cur.playDur - 0.001 && here.t > b.playDur - 0.08) {
          // the cut already went by (slow mix, or a seek): leave from the next bar instead
          const bars = (this.details.get(cur.uid)?.bars || []).map(x => x[0]);
          b.playDur = bars.find(x => x > here.t + 0.15 && x < cur.dur - 0.5) ?? Math.min(cur.dur, here.t + 0.3);
          cut(b.uid, b.playDur).catch(console.warn);
        }
        this.anchor.pos = lengthTo(i) + here.t;
      } else this.anchor.pos = Math.min(this.position, lengthTo(blocks.length));
      if (running) this.anchor.at = this.ctx.currentTime;
    }
    this.blocks = blocks;
    this.sync();
  }

  // ---- make the scheduled audio match the clock and the block list. Safe to call at any time.
  sync() {
    if (!this.ctx || !this.playing || !this.blocks.length) return;
    const now = this.ctx.currentTime;
    if (!this.stalled && this.anchor.pos + (now - this.anchor.at) >= this.total) { this.anchor.pos = this.total; this.stalled = this.waitEnd = true; }
    const at = this.locate();
    if (this.stalled) {
      if (this.waitEnd && this.anchor.pos >= this.total - 0.001) return;
      if (!this.buffers.has(this.blocks[at.k].uid)) return this.#loadThenSync(this.blocks[at.k]);
      this.stalled = this.waitEnd = false; this.anchor.at = now + 0.06;
    }
    const keep = new Set();
    for (let k = at.k; k < Math.min(this.blocks.length, at.k + 3); k++) {
      const b = this.blocks[k], begin = this.anchor.at + (this.startOf(k) - this.anchor.pos), end = begin + b.playDur;
      if (end <= now) continue;
      keep.add(b.uid);
      if (!this.buffers.has(b.uid)) {
        if (k === at.k) { this.anchor.pos = this.position; this.stalled = true; this.#stopAll(); }     // freeze the clock until it's here
        this.#loadThenSync(b);
        if (k === at.k) return;
        break;
      }
      const n = this.nodes.get(b.uid);
      if (n && Math.abs(n.begin - begin) < 0.002) { if (Math.abs(n.end - end) > 0.002) this.#endAt(n, end); }
      else { if (n) this.#stop(b.uid); this.#schedule(b.uid, begin, end); }
    }
    for (const uid of [...this.nodes.keys()]) if (!keep.has(uid)) this.#stop(uid);
    for (const uid of [...this.buffers.keys()]) {               // keep memory small
      const i = this.blocks.findIndex(b => b.uid === uid);
      if (i < at.k - 1 || i > at.k + 2) this.buffers.delete(uid);
    }
  }

  #schedule(uid, begin, end) {
    const { ctx } = this, now = ctx.currentTime, src = ctx.createBufferSource(), gain = ctx.createGain();
    src.buffer = this.buffers.get(uid); src.connect(gain).connect(ctx.destination);
    const when = Math.max(begin, now + 0.005), offset = when - begin;
    src.start(when, offset);
    const node = { src, gain, begin };
    this.nodes.set(uid, node); this.#endAt(node, end);
    if (offset > 0.01) { gain.gain.setValueAtTime(0, now); gain.gain.setValueAtTime(0, when); gain.gain.linearRampToValueAtTime(1, when + 0.01); }
  }
  #endAt(n, end) {                    // a tiny fade, so that a cut never clicks
    n.end = end;
    const g = n.gain.gain, now = this.ctx.currentTime, f = Math.max(now, end - 0.006);
    g.cancelScheduledValues(0); g.setValueAtTime(1, now); g.setValueAtTime(1, f); g.linearRampToValueAtTime(0, Math.max(f + 0.001, end));
    n.src.stop(end + 0.01);
  }
  #stop(uid) {
    const n = this.nodes.get(uid), when = this.ctx.currentTime;
    this.nodes.delete(uid);
    n.gain.gain.cancelScheduledValues(when); n.gain.gain.setTargetAtTime(0, when, 0.004); n.src.stop(when + 0.04);
  }
  #stopAll() { for (const uid of [...this.nodes.keys()]) this.#stop(uid); }
  #loadThenSync(b) { if (b.url) this.#load(b).then(ok => ok && this.sync()); }
  #load(b) {
    if (this.buffers.has(b.uid) && this.details.has(b.uid)) return Promise.resolve(true);
    if (!this.loading.has(b.uid)) this.loading.set(b.uid, this.#fetch(b).finally(() => this.loading.delete(b.uid)));
    return this.loading.get(b.uid);
  }
  async #fetch(b) {
    try {
      const session = this.session;
      const [info, buf] = await Promise.all([this.details.get(b.uid) || getBlock(b.uid),
        fetch(b.url).then(r => { if (!r.ok) throw new Error(`audio ${r.status}`); return r.arrayBuffer(); }).then(a => this.ctx.decodeAudioData(a))]);
      if (this.session !== session) return false;
      this.details.set(b.uid, info); this.buffers.set(b.uid, buf);
      return true;
    } catch (e) { console.warn('could not load block', b.uid, e); return false; }
  }
}
