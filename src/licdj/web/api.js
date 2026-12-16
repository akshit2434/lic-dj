// Talking to the player's server. Every page load is its own "window" with its own id; only one window at a time is in control.
const client = crypto.randomUUID();

export class ApiError extends Error { constructor(message, status) { super(message); this.status = status; } }

async function call(path, options) {
  const r = await fetch(path, options);
  if (!r.ok) throw new ApiError((await r.json().catch(() => ({}))).error || `${path}: ${r.status}`, r.status);
  return r.json();
}
const post = (path, body, more = {}) => call(path, { method: 'POST', body: JSON.stringify(body), headers: { 'Content-Type': 'application/json', 'X-LICDJ': client }, ...more });

export const getState = where => call('/api/state?' + new URLSearchParams({ client, ...where }));
export const getBlock = uid => call(`/api/block?uid=${uid}`);
export const claim = (takeOver = false) => post('/api/claim', { takeOver });
export const addSongs = songs => post('/api/add', { songs });

// Commands. Pressing a button in a window takes control if nobody has it, but never takes it away from another window.
async function command(path, body) { await claim(); return post(path, body); }
export const start = (slug, seed, restart) => command('/api/start', { slug, seed, restart });
export const queue = (action, body = {}) => command('/api/queue', { action, ...body });
export const cut = (uid, playDur) => command('/api/cut', { uid, playDur });

addEventListener('pagehide', () => { post('/api/release', {}, { keepalive: true }).catch(() => {}); });
