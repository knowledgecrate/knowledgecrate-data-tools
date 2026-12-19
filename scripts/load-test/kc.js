// KnowledgeCrate load test (k6). Run it only via scripts/load-test/run.sh, which caps k6's memory and stops the
// test if the server runs short of memory. It targets the origin (nginx on 127.0.0.1:8080), never Cloudflare.
// Each simulated visitor uses its own address from 198.18.0.0/15 (RFC 2544 benchmark range) in CF-Connecting-IP,
// which nginx trusts only from the local Docker gateway, so per-IP rate limits and quotas behave as for real users.
// SCENARIO = smoke | browse | jobs | mixed
import http from 'k6/http';
import { check, sleep } from 'k6';
import { Trend, Counter } from 'k6/metrics';
import { open as fsOpen, SeekMode } from 'k6/experimental/fs';

const BASE = __ENV.BASE || 'http://127.0.0.1:8080';
const ASSET = __ENV.ASSET || '/';
const S = __ENV.SCENARIO || 'browse';
const JOB_RATES = (__ENV.JOB_RATES || '4,10,20').split(',').map(Number);

// Files are opened once and shared by all VUs (k6/experimental/fs), so memory does not grow with VU count.
const FILES = S === 'browse' ? {} : {
  a: await fsOpen('/files/a.pdf'), b: await fsOpen('/files/b.pdf'), scan: await fsOpen('/files/scan.pdf'),
  docx: await fsOpen('/files/d.docx'), photo: await fsOpen('/files/photo.jpg'), ocr: await fsOpen('/files/textscan.pdf'),
};
const CHUNK = new Uint8Array(1 << 20);
async function bytes(f) {  // read in 1 MiB chunks into one buffer
  const st = await f.stat();
  const buf = new Uint8Array(st.size);
  await f.seek(0, SeekMode.Start);
  let off = 0;
  while (off < st.size) {
    const n = await f.read(CHUNK);
    if (n === null || n === 0) break;
    buf.set(CHUNK.subarray(0, n), off);
    off += n;
  }
  if (off !== st.size) throw new Error(`short read ${off}/${st.size}`);
  return buf.buffer;
}

// Multipart body built straight from bytes. (jslib's FormData expands every byte into a JS array element, which
// takes hundreds of MB per large upload and exhausted the server's memory during the first load test.)
function ascii(str) { const b = new Uint8Array(str.length); for (let i = 0; i < str.length; i++) b[i] = str.charCodeAt(i) & 0xff; return b; }
function multipart(fields, files) {
  const boundary = '----kcload' + Math.random().toString(16).slice(2);
  const parts = [];
  for (const [k, v] of fields) parts.push(ascii(`--${boundary}\r\nContent-Disposition: form-data; name="${k}"\r\n\r\n${v}\r\n`));
  for (const [name, data, type] of files) {
    parts.push(ascii(`--${boundary}\r\nContent-Disposition: form-data; name="files"; filename="${name}"\r\nContent-Type: ${type}\r\n\r\n`));
    parts.push(new Uint8Array(data), ascii('\r\n'));
  }
  parts.push(ascii(`--${boundary}--\r\n`));
  const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let off = 0;
  for (const p of parts) { out.set(p, off); off += p.length; }
  return { body: out.buffer, boundary };
}

const jobTotal = new Trend('job_total_s');
const accepted = new Counter('jobs_accepted');
const busy = new Counter('jobs_refused_busy');      // 503: queue full (by design)
const limited = new Counter('jobs_refused_limit');  // 429
const failed = new Counter('jobs_failed');
const done = new Counter('jobs_completed');
const timedOut = new Counter('jobs_timed_out');

const browseS = {
  executor: 'ramping-vus', exec: 'browse', startVUs: 0, gracefulRampDown: '10s',
  stages: [{ duration: '1m', target: 25 }, { duration: '2m', target: 50 }, { duration: '2m', target: 100 }, { duration: '30s', target: 0 }],
};
const jobStages = [];
for (const r of JOB_RATES) jobStages.push({ duration: '1m', target: r }, { duration: '3m', target: r });
jobStages.push({ duration: '10s', target: 0 });
const jobsS = { executor: 'ramping-arrival-rate', exec: 'job', timeUnit: '1m', startRate: 2, preAllocatedVUs: 20, maxVUs: 60, stages: jobStages };
const mixed = {
  b: { ...browseS, stages: [{ duration: '1m', target: 50 }, { duration: '5m', target: 50 }, { duration: '20s', target: 0 }] },
  j: { ...jobsS, startRate: JOB_RATES[0], stages: [{ duration: '6m', target: JOB_RATES[0] }, { duration: '10s', target: 0 }] },
};
const kinds = ['page', 'api', 'asset', 'csrf', 'submit', 'poll', 'download'];
const thresholds = {};
for (const k of kinds) thresholds[`http_req_duration{kind:${k}}`] = ['p(95)<60000'];  // reporting only
if (S === 'browse' || S === 'mixed') thresholds['http_req_failed{kind:page}'] = [{ threshold: 'rate<0.10', abortOnFail: true, delayAbortEval: '30s' }];
export const options = {
  scenarios: S === 'smoke' ? { smoke: { executor: 'per-vu-iterations', exec: 'job', vus: 1, iterations: 4 } }
    : S === 'browse' ? { browse: browseS } : S === 'jobs' ? { jobs: jobsS } : mixed,
  thresholds, summaryTrendStats: ['avg', 'med', 'p(90)', 'p(95)', 'max'],
};

function fakeIp() { return `198.${18 + Math.floor(Math.random() * 2)}.${Math.floor(Math.random() * 256)}.${1 + Math.floor(Math.random() * 254)}`; }

let vuIp = null;
export function browse() {
  vuIp = vuIp || fakeIp();
  const h = { headers: { 'CF-Connecting-IP': vuIp } };
  const pages = ['/', '/pdf/compress-pdf', '/image/resize-image', '/json/json-formatter', '/tools'];
  const r1 = http.get(BASE + pages[Math.floor(Math.random() * pages.length)], { ...h, tags: { kind: 'page' } });
  const r2 = http.get(BASE + ASSET, { ...h, tags: { kind: 'asset' } });
  const r3 = http.get(BASE + '/api/v1/catalogue', { ...h, tags: { kind: 'api' } });
  const r4 = http.get(BASE + '/api/v1/site', { ...h, tags: { kind: 'api' } });
  check(r1, { 'page 200': (r) => r.status === 200 });
  check(r2, { 'asset 200': (r) => r.status === 200 });
  check(r3, { 'api 200': (r) => r.status === 200 && r4.status === 200 });
  sleep(1 + Math.random() * 2);
}

function cookies(res, jar) {  // production cookies are Secure; over local http k6 would not resend them itself
  for (const [k, v] of Object.entries(res.cookies)) if (v.length) jar[k] = v[0].value;
  return Object.entries(jar).map(([k, v]) => `${k}=${v}`).join('; ');
}

// Job mix (percent): merge 30, compress 25, Word to PDF 20, resize 15, OCR 10 (5 pages each).
async function pickTool() {
  const x = Math.random() * 100;
  if (x < 30) return ['merge-pdf', {}, [['a.pdf', await bytes(FILES.a), 'application/pdf'], ['b.pdf', await bytes(FILES.b), 'application/pdf']]];
  if (x < 55) return ['compress-pdf', { level: 'ebook' }, [['scan.pdf', await bytes(FILES.scan), 'application/pdf']]];
  if (x < 75) return ['word-to-pdf', {}, [['d.docx', await bytes(FILES.docx), 'application/vnd.openxmlformats-officedocument.wordprocessingml.document']]];
  if (x < 90) return ['resize-image', { percent: 50 }, [['photo.jpg', await bytes(FILES.photo), 'image/jpeg']]];
  return ['ocr-pdf', {}, [['textscan.pdf', await bytes(FILES.ocr), 'application/pdf']]];
}

export async function job() {
  const ip = fakeIp(), jar = {}, base = { 'CF-Connecting-IP': ip };
  const c = http.get(BASE + '/api/v1/auth/csrf', { headers: base, tags: { kind: 'csrf' } });
  let ck = cookies(c, jar);
  let [tool, opts, files] = await pickTool();
  let mp = multipart([['tool', tool], ['options', JSON.stringify(opts)]], files);
  const t0 = Date.now();
  const r = http.post(BASE + '/api/v1/jobs', mp.body, {
    headers: { ...base, Cookie: ck, 'X-CSRF-Token': jar.kc_csrf, 'Content-Type': 'multipart/form-data; boundary=' + mp.boundary },
    tags: { kind: 'submit', tool }, responseCallback: http.expectedStatuses(200, 201, 202, 503),
  });
  files = null; mp = null;  // release upload buffers before the (long) polling phase
  if (r.status === 503) { busy.add(1, { tool }); return; }
  if (r.status === 429) { limited.add(1, { tool }); return; }
  if (!check(r, { 'job accepted': (x) => x.status >= 200 && x.status < 300 })) { console.warn(`submit ${tool} -> ${r.status}`); return; }
  ck = cookies(r, jar);
  const body = r.json(), id = body.job.id, tok = body.retrieval_token;
  accepted.add(1, { tool });
  console.log(`JOB ${id} ${tool}`);
  let s = null;
  for (let i = 0; i < 300; i++) {  // up to ~10 min
    sleep(2);
    const p = http.get(`${BASE}/api/v1/jobs/${id}`, { headers: { ...base, Cookie: ck }, tags: { kind: 'poll' } });
    if (p.status !== 200) continue;
    s = p.json();
    if (s.state === 'COMPLETED' || s.state === 'FAILED') break;
  }
  if (!s || (s.state !== 'COMPLETED' && s.state !== 'FAILED')) { timedOut.add(1, { tool }); return; }
  jobTotal.add((Date.now() - t0) / 1000, { tool });
  if (s.state === 'FAILED') { failed.add(1, { tool }); console.warn(`FAILED ${id} ${tool}`); return; }
  done.add(1, { tool });
  const d = http.get(`${BASE}/api/v1/jobs/${id}/files/${s.outputs[0].id}?t=${tok}`, { headers: base, tags: { kind: 'download' } });
  check(d, { 'download 200': (x) => x.status === 200 && x.body.length > 0 });
}
