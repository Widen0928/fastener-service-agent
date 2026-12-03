import assert from 'node:assert/strict';
import test from 'node:test';
import worker from './worker.js';
const BASE = 'https://mobile.example', BACKEND = 'https://fastener-service-agent.vercel.app';
async function mock(handler, check) {
  const previous = globalThis.fetch, calls = [];
  globalThis.fetch = async (url, options) => { calls.push({ url, options }); return handler(url, options); };
  try { await check(calls); } finally { globalThis.fetch = previous; }
}
const post = (path, body = '{}', headers = {}) => new Request(BASE + path, { method: 'POST', body, headers });

test('existing UI and assets use a fixed upstream and no-store', async () => {
  await mock(() => new Response('page'), async calls => {
    const response = await worker.fetch(new Request(BASE + '/assets/pilot.js?v=cloud12'));
    assert.equal(await response.text(), 'page');
    assert.equal(calls[0].url, BACKEND + '/assets/pilot.js?v=cloud12');
    assert.equal(calls[0].options.headers.get('accept-encoding'), 'identity');
    assert.equal(response.headers.get('cache-control'), 'no-store');
    assert.equal(response.headers.get('x-frame-options'), 'DENY');
  });
});
test('only the visitor cookie reaches the backend; platform credentials are excluded', async () => {
  await mock(() => Response.json({}), async calls => {
    const body = '{"question":"你好"}';
    await worker.fetch(post('/api/ask', body, {
      cookie: 'sites_session=private; equipment_pilot=visitor_A; another=private',
      authorization: 'Bearer secret', 'oai-authenticated-user-email': 'private@example.invalid',
      'x-forwarded-for': 'not-an-identity', origin: BASE, 'content-type': 'application/json',
    }));
    const sent = calls[0].options;
    assert.equal(sent.headers.get('cookie'), 'equipment_pilot=visitor_A');
    assert.equal(sent.headers.get('origin'), BACKEND);
    for (const key of ['authorization', 'oai-authenticated-user-email', 'x-forwarded-for', 'host']) assert.equal(sent.headers.get(key), null);
    assert.equal(sent.headers.get('content-length'), String(new TextEncoder().encode(body).byteLength));
    assert.equal(new TextDecoder().decode(sent.body), body);
  });
});
test('different visitors never share a gateway identity', async () => {
  await mock((url, options) => Response.json({ cookie: options.headers.get('cookie') }), async () => {
    const a = await worker.fetch(new Request(BASE + '/api/me', { headers: { cookie: 'equipment_pilot=visitor_A' } }));
    const b = await worker.fetch(new Request(BASE + '/api/me', { headers: { cookie: 'equipment_pilot=visitor_B' } }));
    assert.notDeepEqual(await a.json(), await b.json());
  });
});
test('only the app cookie is returned and it remains host-only with security flags', async () => {
  const headers = new Headers();
  headers.append('set-cookie', 'equipment_pilot=visitor; Domain=backend.example; Path=/; Secure; HttpOnly; SameSite=strict');
  headers.append('set-cookie', 'admin_session=must-not-leak; Path=/');
  await mock(() => Response.json({}, { headers }), async () => {
    const response = await worker.fetch(new Request(BASE + '/api/me'));
    const cookies = response.headers.getSetCookie();
    assert.equal(cookies.length, 1);
    assert.match(cookies[0], /^equipment_pilot=/);
    assert.doesNotMatch(cookies[0], /Domain=|admin_session/i);
    assert.match(cookies[0], /Secure; HttpOnly; SameSite=strict/);
  });
});
test('logout cookie with Expires comma is preserved', async () => {
  await mock(() => Response.json({}, { headers: { 'set-cookie': 'equipment_pilot=""; Max-Age=0; Expires=Wed, 01 Jan 2030 00:00:00 GMT; Path=/; Secure; HttpOnly' } }), async () => {
    const response = await worker.fetch(post('/api/logout'));
    assert.match(response.headers.get('set-cookie'), /Max-Age=0/);
  });
});
test('cross-origin writes fail before fetch, including null and malformed origins', async () => {
  await mock(() => { throw Error('unexpected'); }, async calls => {
    for (const origin of ['https://other.example', 'null', BASE + '/path']) assert.equal((await worker.fetch(post('/api/login', '{}', { origin }))).status, 403);
    assert.equal(calls.length, 0);
  });
});
test('ticket confirmation forwards only the explicit POST with visitor identity', async () => {
  await mock(() => Response.json({ demo: true, status: 'created' }), async calls => {
    const body = JSON.stringify({ thread: 'a'.repeat(32), draft_id: 'b'.repeat(32), context_token: 'c'.repeat(32), confirmed: true });
    const response = await worker.fetch(post('/api/business/confirm', body, { origin: BASE, cookie: 'equipment_pilot=visitor_A', 'content-type': 'application/json' }));
    assert.equal(response.status, 200);
    assert.equal(calls[0].url, BACKEND + '/api/business/confirm');
    assert.equal(calls[0].options.headers.get('cookie'), 'equipment_pilot=visitor_A');
    assert.equal(new TextDecoder().decode(calls[0].options.body), body);
    assert.equal((await worker.fetch(post('/api/business/confirm', body, { origin: 'https://other.example' }))).status, 403);
    assert.equal((await worker.fetch(new Request(BASE + '/api/business/confirm'))).status, 405);
    assert.equal((await worker.fetch(post('/api/business/create', body))).status, 404);
    assert.equal(calls.length, 1);
  });
});
test('admin paths, arbitrary targets, encoded slashes and wrong methods stay unavailable', async () => {
  await mock(() => { throw Error('unexpected'); }, async calls => {
    for (const path of ['/docs', '/api/jobs', '/api/laifu/original', '/api/feedback/export', '/https://evil.example', '/api%2Fask']) assert.equal((await worker.fetch(new Request(BASE + path))).status, 404);
    assert.equal((await worker.fetch(new Request(BASE + '/api/ask'))).status, 405);
    assert.equal(calls.length, 0);
  });
});
test('declared and actual oversized bodies are stopped before forwarding', async () => {
  await mock(() => { throw Error('unexpected'); }, async calls => {
    assert.equal((await worker.fetch(post('/api/ask', '{}', { 'content-length': '16385' }))).status, 413);
    const stream = new ReadableStream({ start(c) { c.enqueue(new Uint8Array(16385)); c.close(); } });
    assert.equal((await worker.fetch(new Request(BASE + '/api/ask', { method: 'POST', body: stream, duplex: 'half', headers: { 'content-length': '1' } }))).status, 413);
    assert.equal((await worker.fetch(post('/api/images/analyze', '{}', { 'content-length': String(4 * 1024 * 1024 + 1) }))).status, 413);
    assert.equal(calls.length, 0);
  });
});
test('multipart bytes, boundary and exact body length are preserved', async () => {
  const bytes = new Uint8Array([0, 1, 13, 10, 255]);
  await mock(() => Response.json({}), async calls => {
    await worker.fetch(post('/api/images/analyze', bytes, { 'content-type': 'multipart/form-data; boundary=fixture' }));
    assert.deepEqual(calls[0].options.body, bytes);
    assert.equal(calls[0].options.headers.get('content-length'), '5');
    assert.equal(calls[0].options.headers.get('content-type'), 'multipart/form-data; boundary=fixture');
  });
});
test('redirects are not followed and do not expose location or cookies', async () => {
  await mock(() => new Response(null, { status: 302, headers: { location: 'https://evil.example', 'set-cookie': 'equipment_pilot=private' } }), async calls => {
    const response = await worker.fetch(new Request(BASE + '/'));
    assert.equal(response.status, 502);
    assert.equal(calls[0].options.redirect, 'manual');
    assert.equal(response.headers.get('location'), null);
    assert.equal(response.headers.get('set-cookie'), null);
  });
});
test('network exceptions never echo their messages', async () => {
  await mock(() => { throw Error('credential-secret'); }, async () => {
    const response = await worker.fetch(new Request(BASE + '/'));
    assert.equal(response.status, 502);
    assert.doesNotMatch(await response.text(), /credential-secret/);
  });
});
test('history query stays attached to the requesting visitor; malformed cookies are omitted', async () => {
  await mock(() => Response.json([]), async calls => {
    const path = '/api/history?thread=' + 'a'.repeat(32) + '&owner=not-authoritative';
    await worker.fetch(new Request(BASE + path, { headers: { cookie: 'equipment_pilot=visitor_A' } }));
    assert.equal(calls[0].url, BACKEND + path);
    assert.equal(calls[0].options.headers.get('cookie'), 'equipment_pilot=visitor_A');
    for (const cookie of ['equipment_pilot=a; equipment_pilot=b', 'equipment_pilot=' + 'a'.repeat(101), 'equipment_pilot="invalid"']) await worker.fetch(new Request(BASE + '/api/me', { headers: { cookie } }));
    assert.ok(calls.slice(1).every(c => c.options.headers.get('cookie') === null));
  });
});
