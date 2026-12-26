#!/usr/bin/env node
// Browses in an emulator like a person and lists every host that the browser contacted by itself.
//
// Usage: scripts/test_browsing.mjs <apk> <annotations.xml of Chromium> <output folder> [idle minutes]
// Needs an emulator that allows "adb root" and can run the APK, adb, aapt2 and Node.js 22.
//
// Chromium notes for each request which part of it asked. Requests of web pages are only counted.
// It also lists what the lock against requests to Google stopped (patches/0013).
// A second round switches Chromium's autofill service on again. The lock has to stop it there, and
// the browser's own update check has to show up in the list. Otherwise the test proves nothing and fails.
// The last round opens sites of Google, which have to work like in any other browser.
import {execFileSync, spawn} from 'node:child_process';
import {createReadStream, mkdirSync, readFileSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {createInterface} from 'node:readline';
import {setTimeout as sleep} from 'node:timers/promises';

const [apk, annotationsFile, out, idleMinutes = '20'] = process.argv.slice(2);
if (!out) {
  console.error('usage: scripts/test_browsing.mjs <apk> <annotations.xml> <output folder> [idle minutes]');
  process.exit(2);
}
mkdirSync(out, {recursive: true});

const PAGES = [
  ['sign-in page', 'https://the-internet.herokuapp.com/login'],
  ['another sign-in page', 'https://github.com/login'],
  ['shop', 'https://www.decathlon.hu/'],
  ['search', 'https://duckduckgo.com/?q=weather+budapest'],
  ['video', 'https://www.w3.org/2010/05/video/mediaevents.html'],
  ['news', 'https://www.bbc.com/news'],
  ['download', 'https://www.w3.org/WAI/ER/tests/xhtml/testfiles/resources/pdf/dummy.pdf'],
];
const GOOGLE_PAGES = [
  ['Google search', 'https://www.google.com/search?q=weather+budapest'],
  ['YouTube', 'https://m.youtube.com/watch?v=aqz-KE-bpKQ'],
  ['reCAPTCHA', 'https://www.google.com/recaptcha/api2/demo'],
  ['sign in with Google', 'https://stackoverflow.com/users/login'],
];
// Requests that a web page or the person asked for.
const OF_PAGES = new Set([
  'blink_resource_loader', 'navigation_url_loader', 'fetch_later', 'download_manager',
  'resource_download', 'worker_script_load', 'service_worker_script_load', 'parallel_download_job',
]);

const adb = (...args) => execFileSync('adb', args, {encoding: 'utf8', maxBuffer: 1 << 28}).trim();
const shell = command => adb('shell', command);
const id = execFileSync('aapt2', ['dump', 'packagename', apk], {encoding: 'utf8'}).trim();
const log = `/data/data/${id}/requests.json`;

// Chromium's log names the part that asked by a number, which it calculates like this.
const names = new Map();
for (const [, name] of readFileSync(annotationsFile, 'utf8').matchAll(/<item id="([^"]+)"/g)) {
  let hash = 0;
  for (const c of name) hash = (hash * 31 + c.charCodeAt(0)) % 138003713;
  names.set(hash, name);
}

let calls = 0;
async function connect() {
  adb('forward', 'tcp:9222', 'localabstract:chrome_devtools_remote');
  for (let i = 0; i < 60; i++) {
    try {
      const tabs = await (await fetch('http://127.0.0.1:9222/json/list')).json();
      const tab = tabs.find(t => t.type === 'page');
      if (tab) {
        const socket = new WebSocket(tab.webSocketDebuggerUrl);
        await new Promise((ok, no) => { socket.onopen = ok; socket.onerror = no; });
        return (method, params = {}) => new Promise((ok, no) => {
          const call = ++calls;
          const done = ({data}) => {
            const answer = JSON.parse(data);
            if (answer.id !== call) return;
            socket.removeEventListener('message', done);
            answer.error ? no(new Error(`${method}: ${answer.error.message}`)) : ok(answer.result);
          };
          socket.addEventListener('message', done);
          setTimeout(() => no(new Error(`${method}: no answer`)), 60_000).unref();
          socket.send(JSON.stringify({id: call, method, params}));
        });
      }
    } catch { /* The browser is still starting. */ }
    await sleep(2000);
  }
  throw new Error('No connection to the browser');
}

function start(flags) {
  shell(`echo 'chrome --log-net-log=${log} ${flags}' > /data/local/tmp/chrome-command-line`);
  shell('chmod 644 /data/local/tmp/chrome-command-line');
  shell(`am start -W -n ${id}/com.google.android.apps.chrome.Main`);
}

async function show(name, url) {
  const send = await connect();
  await send('Page.enable');
  await send('Page.navigate', {url});
  await sleep(20_000);
  const {result} = await send('Runtime.evaluate',
    {expression: 'document.title + " | " + document.body.innerText.length', returnByValue: true});
  console.log(`  ${name}: ${result.value}`);
  return send;
}

async function browse(flags, idle, pages = PAGES) {
  shell(`pm clear ${id}`);
  adb('logcat', '-c');
  start(flags);
  const loaded = [];
  for (const [name, url] of pages) {
    const send = await show(name, url).catch(error => console.log(`  ${name}: ${error.message}`));
    if (!send) continue;
    loaded.push(name);
    if (name === 'sign-in page') {
      // Typed and sent like a person does, because Chromium reports sent forms separately.
      await send('Runtime.evaluate', {expression: 'document.querySelector("#username").focus()'});
      await send('Input.insertText', {text: 'tomsmith'});
      await send('Runtime.evaluate', {expression: 'document.querySelector("#password").focus()'});
      await send('Input.insertText', {text: 'wrong-password'});
      await send('Runtime.evaluate',
        {expression: 'document.querySelector("button[type=submit]").click()', userGesture: true});
      await sleep(10_000);
    }
    if (name === 'video') {
      await send('Runtime.evaluate', {
        expression: 'document.querySelector("video").muted = true; document.querySelector("video").play()',
        userGesture: true,
      });
      await sleep(15_000);
      const {result} = await send('Runtime.evaluate',
        {expression: 'document.querySelector("video").currentTime', returnByValue: true});
      console.log(`  video: played ${result.value} seconds`);
    }
    if (name === 'sign in with Google') {
      await send('Runtime.evaluate', {
        expression: '[...document.querySelectorAll("button, a")].find(e => /google/i.test(e.innerText))?.click()',
        userGesture: true,
      });
      await sleep(20_000);
      const {result} = await send('Runtime.evaluate',
        {expression: 'location.host + " | " + document.title', returnByValue: true});
      console.log(`  after the button: ${result.value}`);
    }
    writeFileSync(join(out, `${name.replaceAll(' ', '-')}${flags ? '-control' : ''}.png`),
      execFileSync('adb', ['exec-out', 'screencap', '-p'], {maxBuffer: 1 << 28}));
  }
  await sleep(idle * 60_000);
  return loaded;
}

// The parts of the browser that the lock stopped since the last start of a round.
function stopped() {
  return [...adb('logcat', '-d').matchAll(/Stopped a request to Google, annotation (-?\d+)/g)]
    .map(([, number]) => ({host: 'stopped', part: names.get(Number(number)) ?? `unknown ${number}`}));
}

async function collect(name) {
  shell(`am force-stop ${id}`);
  const file = join(out, `${name}.json`);
  adb('pull', log, file);
  const requests = [];
  for await (const line of createInterface({input: createReadStream(file)})) {
    if (!line.includes('"traffic_annotation"') || !line.includes('"url"')) continue;
    try {
      const {params} = JSON.parse(line.replace(/,\s*$/, ''));
      requests.push({host: new URL(params.url).host, part: names.get(params.traffic_annotation) ??
        `unknown ${params.traffic_annotation}`, url: params.url});
    } catch { /* The last line can be cut off. */ }
  }
  return requests;
}

const own = requests => requests.filter(r => !OF_PAGES.has(r.part));
function table(requests) {
  const rows = new Map();
  for (const {host, part} of requests) {
    const key = `${host} | ${part}`;
    rows.set(key, (rows.get(key) ?? 0) + 1);
  }
  return [...rows].sort().map(([key, count]) => `| ${key} | ${count} |`).join('\n');
}

adb('root');
await sleep(3000);
adb('wait-for-device');
adb('install', '-r', '-g', apk);
// Enough room that the notes of the lock from a whole round stay.
adb('logcat', '-G', '16M');
// Names that any app looks up, as a second source next to the browser's own log.
const capture = spawn('adb', ['shell', 'tcpdump -i any -U -w /data/local/tmp/names.pcap udp port 53']);

console.log('Browsing');
const loaded = await browse('', Number(idleMinutes));
const browsing = await collect('browsing');
const refused = stopped();
console.log('Restart');
start('');
await sleep(120_000);
const restart = await collect('restart');
console.log('Control, with the autofill service on');
await browse('--enable-features=AutofillServerCommunication', 0);
const control = await collect('control');
const controlRefused = stopped();
console.log('Sites of Google');
const google = await browse('', 0, GOOGLE_PAGES);
const googleRequests = await collect('google');
const googleRefused = stopped();
capture.kill();
adb('pull', '/data/local/tmp/names.pcap', join(out, 'names.pcap'));

const report = `## What the browser contacted by itself

Pages that opened: ${loaded.join(', ')}. ${browsing.length - own(browsing).length} requests came from pages.

| Host | Part of the browser | Requests |
| --- | --- | --- |
${table(own(browsing))}

After a restart:

| Host | Part of the browser | Requests |
| --- | --- | --- |
${table(own(restart))}

On sites of Google (${google.join(', ')}):

| Host | Part of the browser | Requests |
| --- | --- | --- |
${table(own(googleRequests))}

Stopped by the lock, while browsing, with the autofill service on, and on sites of Google:

| | Part of the browser | Requests |
| --- | --- | --- |
${table([...refused, ...controlRefused, ...googleRefused])}
`;
writeFileSync(join(out, 'report.md'), report);
console.log(report);

const failures = [];
if (loaded.length < PAGES.length - 1) failures.push(`only ${loaded.length} pages opened`);
if (google.length < GOOGLE_PAGES.length) failures.push(`only ${google.length} sites of Google opened`);
const everything = [...browsing, ...restart, ...control, ...googleRequests];
if (!own([...browsing, ...restart]).some(r => r.part === 'update_client')) {
  failures.push('the recording does not show the update check, so it proves nothing');
}
if (!controlRefused.some(r => r.part === 'autofill_query')) {
  failures.push('the lock did not stop the autofill service');
}
const autofill = everything.filter(r => r.part.startsWith('autofill_'));
if (autofill.length) failures.push(`the autofill service was asked ${autofill.length} times`);
if (failures.length) {
  console.error(`FAILED: ${failures.join('; ')}`);
  process.exit(1);
}
console.log('The recording works, and the lock stopped the autofill service.');
process.exit(0);
