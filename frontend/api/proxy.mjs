/* Same-origin bridge for the independently hosted Render API. The browser
 * never receives a backend secret or needs third-party cookies. Only fixed
 * routes/methods are forwarded; this is not an arbitrary URL proxy. */
const routes = new Map([
  ['health', 'GET'], ['docs', 'GET'], ['openapi.json', 'GET'],
  ['api/history', 'GET'], ['api/orders', 'GET'], ['api/refunds', 'GET'], ['api/observability/model', 'GET'],
  ...['api/chat', 'api/policy/ask', 'api/tools/order_lookup', 'api/tools/eligibility_engine',
    ...['session','preview','invalidate','confirm','chaos','status'].map(name => `api/approvals/${name}`)].map(path => [path, 'POST']),
]);

function failure(res, status, message) {
  res.setHeader('Cache-Control', 'no-store');
  return res.status(status).json({detail: message});
}

export function backendOrigin(value) {
  const url = new URL(value);
  if (url.protocol !== 'https:' || url.username || url.password || url.pathname !== '/' || url.search || url.hash) {
    throw new Error('BACKEND_URL must be a bare HTTPS origin.');
  }
  return url.origin;
}

export default async function handler(req, res) {
  // Vercel rewrite maps /api/<path> onto this function with a route parameter.
  const path = req.query?.route;
  if (typeof path !== 'string' || !routes.has(path)) return failure(res, 404, 'Unknown API route.');
  if (routes.get(path) !== req.method) return failure(res, 405, 'Method not allowed.');
  // Do not accept cross-origin state-changing requests; normal same-origin
  // cookie-backed browser requests and explicit non-browser requests work.
  if (req.method === 'POST' && req.headers.origin) {
    try {
      if (new URL(req.headers.origin).host !== req.headers.host) return failure(res, 403, 'Origin refused.');
    } catch { return failure(res, 403, 'Origin refused.'); }
  }
  let target;
  try { target = new URL(`/${path}`, backendOrigin(process.env.BACKEND_URL)); }
  catch { return failure(res, 503, 'Backend is not configured.'); }
  if (path === 'api/orders' || path === 'api/refunds') {
    for (const key of ['limit', 'offset']) if (typeof req.query[key] === 'string') target.searchParams.set(key, req.query[key]);
  }
  const headers = { Accept: path === 'docs' ? 'text/html' : 'application/json' };
  const session = (req.headers.cookie || '').split(';').map(x => x.trim()).find(x => x.startsWith('opsledger_session='));
  if (session) headers.Cookie = session; // forward only the backend session, not Vercel cookies
  let body;
  if (req.method === 'POST') {
    headers['Content-Type'] = 'application/json';
    body = typeof req.body === 'string' ? req.body : JSON.stringify(req.body ?? {});
    if (Buffer.byteLength(body) > 65536) return failure(res, 413, 'Request too large.');
  }
  try {
    // No blind retry: a lost refund response may have committed. The user
    // must reconcile with the original approval/idempotency pair as before.
    const response = await fetch(target, {method: req.method, headers, body, redirect: 'manual', signal: AbortSignal.timeout(55000)});
    if (response.status >= 300 && response.status < 400) return failure(res, 502, 'Unexpected backend redirect.');
    const cookies = response.headers.getSetCookie().filter(value => value.startsWith('opsledger_session=') && !/;\s*domain=/i.test(value));
    if (cookies.length) res.setHeader('Set-Cookie', cookies.map(value => /;\s*secure(?:;|$)/i.test(value) ? value : `${value}; Secure`));
    res.setHeader('Cache-Control', 'no-store');
    res.setHeader('Content-Type', response.headers.get('content-type') || 'application/json');
    return res.status(response.status).send(Buffer.from(await response.arrayBuffer()));
  } catch { return failure(res, 502, 'Backend response unavailable. Check the operation status before retrying.'); }
}
