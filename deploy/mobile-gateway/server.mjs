import http from 'node:http';
import { Readable } from 'node:stream';
import { pathToFileURL } from 'node:url';
import worker from './worker.js';

export function createGatewayServer({ origin = process.env.RENDER_EXTERNAL_URL, handler = worker } = {}) {
  if (process.env.RENDER && !origin) throw Error('RENDER_EXTERNAL_URL must be configured');
  const fixedOrigin = origin ? new URL(origin).origin : null;
  const server = http.createServer({ maxHeaderSize: 16384 }, async (incoming, outgoing) => {
    const abort = new AbortController();
    incoming.on('aborted', () => abort.abort());
    outgoing.on('close', () => { if (!outgoing.writableEnded) abort.abort(); });
    try {
      const method = incoming.method || 'GET';
      if (!incoming.url?.startsWith('/') || incoming.url.startsWith('//')) {
        outgoing.writeHead(404, { 'cache-control': 'no-store' }); outgoing.end(); return;
      }
      if (!['GET', 'HEAD', 'POST'].includes(method)) {
        outgoing.writeHead(405, { 'cache-control': 'no-store' }); outgoing.end(); return;
      }
      const base = fixedOrigin || 'http://127.0.0.1:' + server.address().port;
      const headers = new Headers();
      for (const [name, value] of Object.entries(incoming.headers)) {
        if (value !== undefined) headers.set(name, Array.isArray(value) ? value.join(', ') : value);
      }
      const request = new Request(new URL(incoming.url, base), {
        method, headers, signal: abort.signal,
        ...(method === 'POST' ? { body: Readable.toWeb(incoming), duplex: 'half' } : {}),
      });
      const response = await handler.fetch(request);
      outgoing.statusCode = response.status;
      response.headers.forEach((value, name) => { if (name.toLowerCase() !== 'set-cookie') outgoing.setHeader(name, value); });
      const cookies = response.headers.getSetCookie();
      if (cookies.length) outgoing.setHeader('set-cookie', cookies);
      if (!response.body || method === 'HEAD') outgoing.end();
      else Readable.fromWeb(response.body).on('error', () => outgoing.destroy()).pipe(outgoing);
    } catch {
      if (outgoing.headersSent) { outgoing.destroy(); return; }
      outgoing.writeHead(502, { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store' });
      outgoing.end(JSON.stringify({ detail: '服务暂时无法连接，请稍后重试。' }));
    }
  });
  server.headersTimeout = 15000;
  server.requestTimeout = 30000;
  return server;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const server = createGatewayServer();
  server.listen(Number(process.env.PORT || 10000), '0.0.0.0', () => console.log('Customer gateway is listening'));
  const stop = () => server.close(() => process.exit(0));
  process.on('SIGINT', stop); process.on('SIGTERM', stop);
}
