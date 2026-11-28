import assert from 'node:assert/strict';
import test from 'node:test';
import http from 'node:http';
import { createGatewayServer } from './server.mjs';

async function run(handler, check) {
  const server = createGatewayServer({ origin: 'https://example.onrender.com', handler });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  try { await check('http://127.0.0.1:' + server.address().port); }
  finally { await new Promise(resolve => server.close(resolve)); }
}
test('HTTP adapter uses provider origin and preserves the streamed POST bytes', async () => {
  const seen = [];
  await run({ async fetch(request) {
    seen.push({ url: request.url, body: await request.text(), origin: request.headers.get('origin') });
    return Response.json({ ok: true }, { headers: { 'set-cookie': 'equipment_pilot=fixture; Secure; HttpOnly; SameSite=strict', 'cache-control': 'no-store' } });
  } }, async base => {
    const response = await fetch(base + '/api/ask?thread=fixture', { method: 'POST', headers: { origin: 'https://example.onrender.com' }, body: '{"question":"你好"}' });
    assert.equal(response.status, 200);
    assert.match(response.headers.get('set-cookie'), /equipment_pilot=fixture; Secure; HttpOnly/);
    assert.deepEqual(seen, [{ url: 'https://example.onrender.com/api/ask?thread=fixture', body: '{"question":"你好"}', origin: 'https://example.onrender.com' }]);
  });
});
test('HTTP adapter returns a generic failure without leaking handler errors', async () => {
  await run({ async fetch() { throw Error('private-value'); } }, async base => {
    const response = await fetch(base + '/');
    assert.equal(response.status, 502);
    assert.doesNotMatch(await response.text(), /private-value/);
  });
});
test('an absolute request target cannot replace the configured public origin', async () => {
  let called = false;
  await run({ async fetch() { called = true; return new Response('unexpected'); } }, async base => {
    const endpoint = new URL(base);
    const status = await new Promise((resolve, reject) => {
      const request = http.request({ hostname: endpoint.hostname, port: endpoint.port, path: 'https://other.example/api/me' }, response => {
        response.resume(); resolve(response.statusCode);
      });
      request.on('error', reject); request.end();
    });
    assert.equal(status, 404); assert.equal(called, false);
  });
});
