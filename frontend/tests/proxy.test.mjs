/* Offline proxy checks: no network, hosted services, credentials or ledger effects. */
import test from 'node:test';
import assert from 'node:assert/strict';
import handler, { backendOrigin } from '../api/proxy.mjs';

function fakeResponse() {
  return { headers: {}, statusCode: null, value: null,
    setHeader(key, value) { this.headers[key] = value; },
    status(code) { this.statusCode = code; return this; },
    json(value) { this.value = value; return this; },
    send(value) { this.value = value; return this; } };
}

test('only bare HTTPS backend origin is accepted', () => {
  assert.equal(backendOrigin('https://example.onrender.com'), 'https://example.onrender.com');
  for (const value of ['http://example.com', 'https://x:y@example.com', 'https://example.com/api', 'https://example.com/?q=x']) assert.throws(() => backendOrigin(value));
});

test('fixed API path preserves session and strips unrelated cookies, forwards Set-Cookie securely', async (t) => {
  const old = process.env.BACKEND_URL; process.env.BACKEND_URL = 'https://example.onrender.com';
  t.after(() => { if (old === undefined) delete process.env.BACKEND_URL; else process.env.BACKEND_URL = old; });
  t.mock.method(globalThis, 'fetch', async (target, options) => {
    assert.equal(target.href, 'https://example.onrender.com/api/approvals/session');
    assert.equal(options.headers.Cookie, 'opsledger_session=synthetic');
    assert.equal(options.method, 'POST'); assert.equal(options.body, '{}'); assert.equal(options.redirect, 'manual');
    return new Response('{"status":"ready"}', {headers: {'content-type':'application/json', 'set-cookie':'opsledger_session=fresh; HttpOnly; Path=/; SameSite=strict'}});
  });
  const res = fakeResponse(); await handler({method:'POST', query:{route:'api/approvals/session'}, headers:{host:'frontend.example',origin:'https://frontend.example',cookie:'other=secret; opsledger_session=synthetic'},body:{}}, res);
  assert.equal(res.statusCode, 200); assert.equal(res.headers['Cache-Control'], 'no-store');
  assert.match(res.headers['Set-Cookie'][0], /HttpOnly.*SameSite=strict; Secure/);
  assert.deepEqual(JSON.parse(res.value), {status:'ready'});
});

test('reject unknown route, wrong method, foreign origin, and missing configuration before contacting backend', async (t) => {
  const old = process.env.BACKEND_URL; delete process.env.BACKEND_URL;
  t.after(() => { if (old !== undefined) process.env.BACKEND_URL = old; });
  const sent = t.mock.method(globalThis, 'fetch', async () => { throw Error('must not send'); });
  for (const [method, route, headers, code] of [
    ['GET','https://attacker.invalid',{},404], ['GET','api/approvals/confirm',{},405],
    ['POST','api/chat',{host:'frontend.example',origin:'https://different.example'},403], ['GET','api/orders',{},503],
  ]) {const res=fakeResponse(); await handler({method,query:{route},headers},res); assert.equal(res.statusCode,code);}
  assert.equal(sent.mock.callCount(),0);
});

test('ledger pagination forwarded; upstream failure sanitized without retry', async (t) => {
  const old = process.env.BACKEND_URL; process.env.BACKEND_URL = 'https://example.onrender.com';
  t.after(() => { if (old === undefined) delete process.env.BACKEND_URL; else process.env.BACKEND_URL = old; });
  const send = t.mock.method(globalThis, 'fetch', async target => { assert.equal(target.href,'https://example.onrender.com/api/orders?limit=50&offset=0'); throw new Error('private diagnostic'); });
  const res=fakeResponse();await handler({method:'GET',query:{route:'api/orders',limit:'50',offset:'0',unexpected:'ignored'},headers:{}},res);
  assert.equal(res.statusCode,502); assert.equal(send.mock.callCount(),1);assert.doesNotMatch(JSON.stringify(res.value),/private diagnostic/);
});
