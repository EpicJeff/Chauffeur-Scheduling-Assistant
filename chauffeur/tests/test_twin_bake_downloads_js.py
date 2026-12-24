"""Run the bake download tests with Node and a loopback HTTP/1.1 server."""
import subprocess

DRIVER = r'''
import assert from 'node:assert/strict';
import http from 'node:http';
import {registerHooks} from 'node:module';
import {Readable} from 'node:stream';
import {setImmediate as tick} from 'node:timers/promises';
registerHooks({load(u,c,n){return u.endsWith('.js')?{...n(u,{...c,format:'module'}),format:'module'}:n(u,c);}});
const {limitHouseDownloads, installImageAuth, houseJSON} = await import('./static/twin/bake_runner.js');
const app = 'http://house/prefix/';
const model = id => app + 'api/house/twin/imports/object/' + id;

const calls = [], streams = new Map(), cancelled = new Set();
const request = async (input, init) => {
  const url = new URL(input.url || input), id = url.pathname.split('/').pop();
  calls.push(id);
  if (id === 'offline') throw new TypeError('offline');
  if (id === '304' || id === '204') return new Response(null, {status: Number(id)});
  if (id === '404') return new Response('missing', {status: 404});
  if ((init?.method || input.method || 'GET') !== 'GET' || !url.href.startsWith(app)) return new Response();
  const body = new ReadableStream({
    start(controller) { streams.set(id, controller); },
    cancel() { cancelled.add(id); },
  });
  const response = new Response(body, {headers: {'Content-Type': 'application/json'}, statusText: 'Fine'});
  Object.defineProperty(response, 'url', {value: url.href});
  return response;
};
const fetch = limitHouseDownloads(request, app);
const active = new AbortController(), queued = new AbortController();
const [first, second, third, fourth] = await Promise.all([
  fetch(model('first')), fetch(model('second')), fetch(model('third')), fetch(model('fourth'), {signal: active.signal}),
]);
const next = fetch(app + 'api/house/atlases/next');
const rejected = fetch(new Request(model('queued'), {signal: queued.signal}));
const last = fetch(app + 'api/house/bakes/key/last');
assert.deepEqual(calls, ['first', 'second', 'third', 'fourth']);
queued.abort();
await assert.rejects(rejected, {name: 'AbortError'});
for (const path of ['bake-queue/jobs/1/progress', 'bake-queue/jobs/1/begin-commit', 'bakes/key/lease']) {
  await fetch(app + 'api/house/' + path, {method: 'POST'});
}
await fetch(model('head'), {method: 'HEAD'});
await fetch(new Request(model('put'), {method: 'PUT'}));
await fetch('http://another-host/prefix/api/house/twin/imports/external');
assert.deepEqual(calls.slice(4), ['progress', 'begin-commit', 'lease', 'head', 'put', 'external']);

class ImageLoader {}
ImageLoader.prototype.load = () => assert.fail('house image bypassed fetch');
const previousDocument = globalThis.document;
globalThis.document = {createElementNS() { return {set src(url) { assert.match(url, /^blob:/); this.onload(); }}; }};
const restore = installImageAuth({ImageLoader}, fetch, app);
const loader = new ImageLoader();
loader.manager = {resolveURL: url => url, itemStart() {}, itemEnd() {}, itemError() {}};
const image = new Promise((resolve, reject) => loader.load(model('image'), resolve, undefined, reject));
assert.equal(calls.includes('image'), false);

assert.equal(first.url, model('first'));
assert.equal(first.status, 200);
assert.equal(first.statusText, 'Fine');
assert.equal(first.ok, true);
assert.equal(first.headers.get('content-type'), 'application/json');
const clone = first.clone();
assert.equal(clone.url, first.url);
const encode = text => new TextEncoder().encode(text);
const original = first.json();
streams.get('first').enqueue(encode('{"x":2}'));
await tick();
assert.equal(calls.includes('next'), false, 'headers and partial body still occupy the slot');
streams.get('first').close();
assert.deepEqual(await original, {x: 2});
assert.equal(new TextDecoder().decode(await clone.arrayBuffer()), '{"x":2}');
const fifth = await next;
await second.body.cancel();
assert.ok(cancelled.has('second'));
const sixth = await last;
const errored = third.text();
streams.get('third').error(new TypeError('stream broke'));
await assert.rejects(errored, /stream broke/);
await tick();
assert.deepEqual(calls.slice(-3), ['next', 'last', 'image']);
streams.get('image').enqueue(encode('pixels'));
streams.get('image').close();
await image;
restore();
globalThis.document = previousDocument;
const reading = fourth.body.getReader().read();
active.abort();
await assert.rejects(reading, {name: 'AbortError'});
assert.ok(cancelled.has('fourth'));
await fifth.body.cancel();
await sixth.body.cancel();
assert.equal(calls.includes('queued'), false);

// With three occupied slots, each immediate exit must hand the fourth to its successor.
const exits = limitHouseDownloads(request, app, {idleMs: 150});
const held = await Promise.all([0,1,2].map(i => exits(model('held' + i))));
const failed = exits(model('offline'));
const empty = exits(model('304'));
const noContent = exits(model('204'));
const httpError = exits(model('404'));
const unread = exits(model('unread'));
const follower = exits(model('follower'));
await assert.rejects(failed, /offline/);
assert.equal((await empty).status, 304);
assert.equal((await noContent).status, 204);
assert.equal(await (await httpError).text(), 'missing');
const ignored = await unread;
assert.equal(calls.includes('follower'), false);
// Actively read the three held bodies so only the ignored one can expire.
const drains = held.map(r => r.text());
const afterIdle = await follower;
assert.ok(cancelled.has('unread'));
await assert.rejects(ignored.blob(), {name: 'TimeoutError'});
await afterIdle.body.cancel();
for (let i = 0; i < held.length; i++) streams.get('held' + i).close();
await Promise.all(drains);
const byobResponse = await fetch(model('byob'));
const byob = byobResponse.body.getReader({mode: 'byob'});
const chunk = byob.read(new Uint8Array(8));
streams.get('byob').enqueue(encode('bytes'));
assert.equal(new TextDecoder().decode((await chunk).value), 'bytes');
const end = byob.read(new Uint8Array(8));
streams.get('byob').close();
assert.equal((await end).done, true);
console.log('PASS FIFO, bypasses, image bridge, response methods and release paths');

// Four active body reads hold every slot longer than the (accelerated) JSON deadline.
const slow=await Promise.all([0,1,2,3].map(i=>fetch(model('slow'+i))));
const slowBodies=slow.map(r=>r.text());
const nativeTimeout=AbortSignal.timeout;
try {
  const deadlines=[];
  AbortSignal.timeout=ms=>{ deadlines.push(ms);return nativeTimeout(30); };
  const pending=houseJSON(fetch,app+'api/house/bakes/result');
  pending.catch(()=>{});
  await new Promise(resolve=>setTimeout(resolve,75));
  assert.deepEqual(deadlines,[],'the deadline has not started in the queue');
  assert.equal(calls.includes('result'),false);
  streams.get('slow0').close();
  await tick();
  assert.deepEqual(deadlines,[15000]);
  streams.get('result').enqueue(encode('{"complete":true}'));
  streams.get('result').close();
  assert.deepEqual(await pending,{complete:true});
  const timedOut=houseJSON(fetch,app+'api/house/bakes/stalled');
  const keepAlive=setTimeout(()=>{},100);
  try { await assert.rejects(timedOut,{message:'The app did not answer in time.',retryable:true}); }
  finally { clearTimeout(keepAlive); }
} finally {
  AbortSignal.timeout=nativeTimeout;
  for(let i=1;i<4;i++) streams.get('slow'+i).close();
  await Promise.all(slowBodies.slice(1));
}
console.log('PASS JSON deadline starts when a download slot opens');

async function measure(limited) {
  let received = 0, finished = 0, running = 0, peak = 0;
  const reports = [];
  let started;
  const busy = new Promise(resolve => { started = resolve; });
  const server = http.createServer((req, res) => {
    if (req.method === 'POST') {
      reports.push({finished, running});
      res.end('accepted');
      return;
    }
    running++;
    peak = Math.max(peak, running);
    res.write('start');
    if (++received === (limited ? 4 : 6)) started();
    setTimeout(() => { finished++; running--; res.end('end'); }, 180);
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const origin = 'http://127.0.0.1:' + server.address().port + '/';
  const agent = new http.Agent({maxSockets: 6, keepAlive: true});
  const transport = (url, init) => new Promise((resolve, reject) => {
    const req = http.request(url, {...init, agent}, res => {
      resolve(new Response(Readable.toWeb(res), {status: res.statusCode, headers: res.headers}));
    });
    req.on('error', reject);
    req.end();
  });
  try {
    const get = limited ? limitHouseDownloads(transport, origin) : transport;
    const bodies = Promise.all(Array.from({length: 12}, (_, i) =>
      get(origin + 'api/house/twin/library/object/' + i).then(r => r.text())));
    await busy;
    const report = () => get(origin + 'api/house/bake-queue/jobs/1/progress', {method: 'POST'}).then(r => r.text());
    assert.deepEqual(await Promise.all([report(), report()]), ['accepted', 'accepted']);
    assert.deepEqual(await bodies, Array(12).fill('startend'));
    return {peak, reports};
  } finally {
    agent.destroy();
    await new Promise(resolve => server.close(resolve));
  }
}
const limited = await measure(true);
const unlimited = await measure(false);
assert.equal(limited.peak, 4);
assert.deepEqual(limited.reports, Array(2).fill({finished: 0, running: 4}));
assert.equal(unlimited.peak, 6);
assert.deepEqual(unlimited.reports, Array(2).fill({finished: 12, running: 0}));
console.log('PASS HTTP/1.1: both reports arrived during the first four downloads with the limiter and after all twelve without it');
'''

if __name__ == '__main__':
    result = subprocess.run(['node', '--input-type=module', '-'], input=DRIVER,
                            text=True, timeout=15)
    raise SystemExit(result.returncode)
