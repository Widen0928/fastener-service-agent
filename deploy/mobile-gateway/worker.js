// The existing customer application remains the only identity and data store.
const UPSTREAM = 'https://fastener-service-agent.vercel.app';
const COOKIE = 'equipment_pilot';
const ROUTES = new Map([
  ['/', ['GET', 'HEAD']], ['/assets/pilot.js', ['GET', 'HEAD']],
  ['/assets/pilot.css', ['GET', 'HEAD']], ['/healthz', ['GET', 'HEAD']],
  ['/api/me', ['GET']], ['/api/catalog', ['GET']],
  ['/api/history', ['GET']], ['/api/threads', ['GET']],
  ['/api/login', ['POST']], ['/api/logout', ['POST']],
  ['/api/ask', ['POST']], ['/api/feedback', ['POST']],
  ['/api/images/analyze', ['POST']], ['/api/history/restore', ['POST']],
  ['/api/business/confirm', ['POST']],
]);
const SECURITY = {
  'cache-control': 'no-store', 'cdn-cache-control': 'no-store',
  'cloudflare-cdn-cache-control': 'no-store',
  'x-content-type-options': 'nosniff', 'x-frame-options': 'DENY',
  'referrer-policy': 'no-referrer',
  'content-security-policy': "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
};
const RESPONSE_HEADERS = [
  'content-type', 'content-encoding', 'content-language', 'content-disposition',
  'content-security-policy', 'referrer-policy', 'x-content-type-options',
  'x-frame-options', 'retry-after', 'allow', 'etag', 'last-modified', 'vary',
];

function error(status, detail, extra = {}) {
  return new Response(JSON.stringify({ detail }), {
    status, headers: { ...SECURITY, 'content-type': 'application/json; charset=utf-8', ...extra },
  });
}

function visitorCookie(headers) {
  const matches = (headers.get('cookie') || '').split(';').map(v => v.trim())
    .filter(v => v.startsWith(COOKIE + '='));
  if (matches.length !== 1) return '';
  const value = matches[0].slice(COOKIE.length + 1);
  return /^[A-Za-z0-9_-]{1,100}$/.test(value) ? COOKIE + '=' + value : '';
}

function responseCookies(headers) {
  if (typeof headers.getSetCookie === 'function') return headers.getSetCookie();
  if (typeof headers.getAll === 'function') return headers.getAll('set-cookie');
  // Expires contains commas; another cookie starts with name=.
  return (headers.get('set-cookie') || '').split(/,\s*(?=[!#$%&'*+.^_`|~0-9A-Za-z-]+=)/);
}

class TooLarge extends Error {}
async function readLimited(stream, limit) {
  if (!stream) return new Uint8Array(0);
  const reader = stream.getReader(), chunks = [];
  let length = 0;
  try {
    while (true) {
      const part = await reader.read();
      if (part.done) break;
      length += part.value.byteLength;
      if (length > limit) { await reader.cancel(); throw new TooLarge(); }
      chunks.push(part.value);
    }
  } finally { reader.releaseLock(); }
  const result = new Uint8Array(length);
  let offset = 0;
  for (const chunk of chunks) { result.set(chunk, offset); offset += chunk.byteLength; }
  return result;
}

export default {
  async fetch(request) {
    const url = new URL(request.url), methods = ROUTES.get(url.pathname);
    if (!methods) return error(404, '页面不存在');
    if (!methods.includes(request.method)) return error(405, '请求方式不支持', { allow: methods.join(', ') });

    const headers = new Headers({ 'accept-encoding': 'identity', 'cache-control': 'no-cache' });
    for (const name of ['accept', 'content-type', 'user-agent']) {
      const value = request.headers.get(name);
      if (value) headers.set(name, value);
    }
    const cookie = visitorCookie(request.headers);
    if (cookie) headers.set('cookie', cookie);
    let body;
    if (request.method === 'POST') {
      const origin = request.headers.get('origin');
      if (origin) {
        try {
          if (new URL(origin).origin !== url.origin || new URL(origin).pathname !== '/') return error(403, '不允许跨站提交');
        } catch { return error(403, '不允许跨站提交'); }
        headers.set('origin', UPSTREAM);
      }
      const limit = url.pathname === '/api/images/analyze' ? 4 * 1024 * 1024 : 16384;
      const declared = request.headers.get('content-length');
      if (declared !== null && !/^\d+$/.test(declared)) return error(411, '请求长度无效');
      if (declared !== null && Number(declared) > limit) return error(413, '请求过大');
      try { body = await readLimited(request.body, limit); }
      catch (failure) { return error(failure instanceof TooLarge ? 413 : 400, failure instanceof TooLarge ? '请求过大' : '请求无法读取'); }
      // Fixed bytes give the upstream guard a true length, including for streams.
      headers.set('content-length', String(body.byteLength));
    }
    let upstream;
    try {
      upstream = await fetch(UPSTREAM + url.pathname + url.search, {
        method: request.method, headers, body, redirect: 'manual', signal: request.signal,
      });
    } catch { return error(502, '服务暂时无法连接，请稍后重试。'); }
    if (upstream.status >= 300 && upstream.status < 400) {
      await upstream.body?.cancel();
      return error(502, '服务入口暂时不可用，请稍后重试。');
    }
    const responseHeaders = new Headers(SECURITY);
    for (const name of RESPONSE_HEADERS) {
      const value = upstream.headers.get(name);
      if (value) responseHeaders.set(name, value);
    }
    for (const value of responseCookies(upstream.headers)) {
      if (value.trim().startsWith(COOKIE + '=')) responseHeaders.append('set-cookie', value.replace(/;\s*domain=[^;]*/gi, ''));
    }
    return new Response(request.method === 'HEAD' ? null : upstream.body, {
      status: upstream.status, statusText: upstream.statusText, headers: responseHeaders,
    });
  },
};
