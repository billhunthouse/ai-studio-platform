// 后端 API 常驻代理：对外仍监听 8000，内部转发到 uvicorn 的 8001。
//
// 目的：uvicorn 在本环境会被周期性 SIGKILL，守护脚本重启期间约 8 秒不可用。
// Node 代理存活稳定，且在 upstream 不可达时等待重试，浏览器不会看到 502。
const http = require('http');
const net = require('net');

const PROXY_PORT = 8000;
const UPSTREAM_PORT = 8001;
const RETRY_INTERVAL_MS = 300;
const MAX_WAIT_MS = 30000;
const UPSTREAM_TIMEOUT_MS = 300000;

function cleanHeaders(headers, bodyLength) {
  const out = {};
  for (const [key, value] of Object.entries(headers || {})) {
    if (['host', 'connection', 'content-length', 'transfer-encoding', 'upgrade'].includes(key.toLowerCase())) continue;
    out[key] = value;
  }
  out['content-length'] = String(bodyLength);
  out.host = `127.0.0.1:${UPSTREAM_PORT}`;
  return out;
}

function readBody(req) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    req.on('data', (chunk) => chunks.push(chunk));
    req.on('end', () => resolve(Buffer.concat(chunks)));
    req.on('error', reject);
  });
}

function tryUpstream(req, res, headers, body) {
  return new Promise((resolve) => {
    const upstream = http.request(
      { host: '127.0.0.1', port: UPSTREAM_PORT, method: req.method, path: req.url, headers },
      (upstreamRes) => {
        if (res.destroyed || res.writableEnded) {
          upstreamRes.destroy();
          resolve(true);
          return;
        }
        res.writeHead(upstreamRes.statusCode || 502, upstreamRes.headers);
        upstreamRes.pipe(res);
        resolve(true);
      },
    );
    upstream.setTimeout(UPSTREAM_TIMEOUT_MS, () => upstream.destroy(new Error('upstream timeout')));
    upstream.on('error', () => resolve(false));
    if (body.length > 0) upstream.write(body);
    upstream.end();
  });
}

async function forward(req, res) {
  let body;
  try {
    body = await readBody(req);
  } catch (error) {
    res.writeHead(400, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ code: 400, message: String(error && error.message || error) }));
    return;
  }

  const headers = cleanHeaders(req.headers, body.length);
  const started = Date.now();
  for (;;) {
    if (res.destroyed || res.writableEnded) return;
    const delivered = await tryUpstream(req, res, headers, body);
    if (delivered) return;
    if (Date.now() - started >= MAX_WAIT_MS) {
      res.writeHead(503, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ code: 503, message: '后端正在重启，请稍后重试' }));
      return;
    }
    await new Promise((resolve) => setTimeout(resolve, RETRY_INTERVAL_MS));
  }
}

const server = http.createServer((req, res) => {
  void forward(req, res);
});
server.requestTimeout = 0;
server.headersTimeout = 0;
server.keepAliveTimeout = 0;

server.on('upgrade', (req, socket, head) => {
  const upstream = net.connect(UPSTREAM_PORT, '127.0.0.1', () => {
    let header = `${req.method} ${req.url} HTTP/1.1\r\n`;
    for (const [key, value] of Object.entries(req.headers || {})) {
      header += `${key}: ${value}\r\n`;
    }
    upstream.write(`${header}\r\n`);
    if (head && head.length > 0) upstream.write(head);
  });
  upstream.on('error', () => socket.destroy());
  socket.on('error', () => upstream.destroy());
  socket.pipe(upstream);
  upstream.pipe(socket);
});

server.listen(PROXY_PORT, '127.0.0.1', () => {
  console.log(`backend proxy listening on ${PROXY_PORT} -> ${UPSTREAM_PORT}`);
});
