/* BLE Latency Lab -- host-side test harness.
 *
 * Two independent measurements:
 *
 *  1. BLE HID input lag.  The ESP32 stamps the microsecond the key trigger
 *     fired using its own monotonic clock and reports it over serial.  We sync
 *     our performance.now() timeline to that clock (Cristian's algorithm over
 *     the serial link), so serial transport delay drops out of the result.
 *     latency = keydown_time - trigger_time_expressed_in_browser_clock
 *
 *  2. Bluetooth audio latency.  We schedule a tone burst, ask the AudioContext
 *     for the wall-clock moment that sample leaves the audio device, then
 *     detect the sound with a microphone.  The microphone's own input delay is
 *     an unknown constant, so we cancel it by running the same test twice --
 *     once on a wired output, once on the Bluetooth speaker -- and reporting
 *     the difference.
 */

const $ = (s) => document.querySelector(s);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ============================================================ shared state

const S = {
  port: null, reader: null, writer: null, readAbort: false,
  // espMs - browserMs.  browserTime = espUs/1000 - offsetMs
  clock: { offsetMs: null, uncertaintyMs: null },
  waiters: [],
  rx: { bytes: 0, lines: 0, clean: 0 },
  ble: {
    running: false, pending: [], samples: [],
    expected: 0, timer: null, sent: 0, lost: 0, stray: 0,
  },
  aud: {
    ctx: null, node: null, stream: null, srcNode: null,
    noiseFloor: 0, threshold: 0.04, level: 0,
    samples: [], ref: [], buffers: [], mode: 'a2dp',
    onsetResolve: null, a2dpResolve: null, lastAin: null, running: false,
  },
  // Pipeline geometry reported by the bt_speaker probe's INFO line.
  probe: { dma_ms: null, rb_ms_max: null, rate: null, rbMs: null, dmaMs: null,
           underruns: 0, overruns: 0 },
};

// ============================================================ serial layer

function logLine(text, cls = 'rx') {
  const view = $('#logView');
  const t = (performance.now() / 1000).toFixed(3).padStart(9);
  const span = document.createElement('span');
  span.className = cls;
  span.textContent = text + '\n';
  const stamp = document.createElement('span');
  stamp.className = 't';
  stamp.textContent = t + '  ';
  view.appendChild(stamp);
  view.appendChild(span);
  while (view.childNodes.length > 6000) view.removeChild(view.firstChild);
  if ($('#logAuto').checked) view.scrollTop = view.scrollHeight;
}

async function connectSerial() {
  if (!('serial' in navigator)) {
    alert('Web Serial is unavailable. Use Chrome or Edge, served over http://localhost (not file://).');
    return;
  }
  // Must match the firmware's console UART. Both ESP-IDF projects here run at
  // CONFIG_ESP_CONSOLE_UART_BAUDRATE=115200; only the PlatformIO probe is 921600.
  // Get this wrong and the port opens fine but every byte arrives as garbage,
  // which shows up later as a mystifying "sync failed".
  const baud = Number($('#baudRate').value);
  try {
    S.port = await navigator.serial.requestPort();
    await S.port.open({ baudRate: baud, bufferSize: 4096 });
  } catch (e) {
    logLine('open failed: ' + e.message, 'err');
    return;
  }
  logLine(`port opened at ${baud} baud`, 'sys');
  S.writer = S.port.writable.getWriter();
  S.reader = S.port.readable.getReader();
  S.readAbort = false;
  setBadge('#portBadge', 'ok', `serial connected @ ${baud}`);
  ['#btnSync', '#logSendBtn', '#bleManual', '#btnDisconnect'].forEach((s) => ($(s).disabled = false));
  $('#btnConnect').disabled = true;
  readLoop();
  await send('INFO');
}

/* Web Serial holds the port for as long as the page does, so without this the
 * only way to free COM6 for `idf.py flash` is to close the tab -- which reads
 * as "the port is busy" from the flasher with nothing obviously running. */
async function disconnectSerial() {
  $('#btnDisconnect').disabled = true;
  S.readAbort = true;
  try {
    if (S.reader) { await S.reader.cancel(); S.reader.releaseLock(); }
    if (S.writer) { S.writer.releaseLock(); }
    if (S.port) { await S.port.close(); }
  } catch (e) {
    logLine('close: ' + e.message, 'err');
  }
  S.reader = S.writer = S.port = null;

  S.clock.offsetMs = null;
  S.clock.uncertaintyMs = null;
  S.ble.running = false;
  S.ble.pending = [];

  setBadge('#portBadge', 'warn', 'serial disconnected');
  setBadge('#clockBadge', 'warn', 'clock not synced');
  ['#btnSync', '#logSendBtn', '#bleManual', '#bleRun', '#bleStop'].forEach((s) => ($(s).disabled = true));
  $('#btnConnect').disabled = false;
  $('#bleManual').textContent = 'Arm for manual button';
  logLine('port closed — COM port is free for idf.py flash', 'sys');
}

async function send(line) {
  if (!S.writer) return;
  logLine('> ' + line, 'tx');
  await S.writer.write(new TextEncoder().encode(line + '\n'));
}

async function readLoop() {
  const dec = new TextDecoder();
  let buf = '';
  try {
    while (!S.readAbort) {
      const { value, done } = await S.reader.read();
      if (done) break;
      const tArrive = performance.now();
      S.rx.bytes += value.length;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf('\n')) >= 0) {
        const line = buf.slice(0, i).trim();
        buf = buf.slice(i + 1);
        if (line) handleLine(line, tArrive);
      }
    }
  } catch (e) {
    // A deliberate disconnect cancels the reader, which surfaces here as an
    // error; only report it when we were not the ones who stopped it.
    if (!S.readAbort) logLine('read error: ' + e.message, 'err');
  }
  if (!S.readAbort) setBadge('#portBadge', 'bad', 'serial lost');
}

function handleLine(line, tArrive) {
  logLine(line, 'rx');
  S.rx.lines++;
  // A wrong baud rate still yields "lines" whenever a stray 0x0A appears in the
  // noise, so judge readability by character content, not by line count.
  // Test for decode failures and control bytes rather than for ASCII: bt_speaker
  // logs in Thai, and an ASCII-only test would call every one of those lines
  // garbage and misreport a perfectly good link as a baud mismatch.
  if (!/[�\x00-\x08\x0B\x0C\x0E-\x1F]/.test(line)) S.rx.clean++;
  const p = line.split(/\s+/);

  if (p[0] === 'PONG') {
    resolveWaiter('PONG:' + p[1], { espUs: Number(p[2]), tArrive });

  } else if (p[0] === 'EVT' && p[1] === 'PRESS') {
    onProbePress(Number(p[2]), Number(p[3]), Number(p[4]), Number(p[5]));

  } else if (p[0] === 'EVT' && p[1] === 'MIC') {
    onProbeMic(Number(p[3]));

  } else if (p[0] === 'EVT' && p[1] === 'AIN') {
    // EVT AIN <seq> <t_us> <peak> <rb_bytes>
    S.aud.lastAin = { seq: Number(p[2]), tUs: Number(p[3]), rb: Number(p[5]) };

  } else if (p[0] === 'EVT' && p[1] === 'AOUT') {
    onA2dpOut({ seq: Number(p[2]), tUs: Number(p[3]), peak: Number(p[4]), rb: Number(p[5]) });

  } else if (p[0] === 'EVT' && p[1] === 'BUF') {
    // EVT BUF <t_us> <rb_bytes> <rb_ms> <dma_ms> <underruns> <overruns>
    S.probe.rbMs = Number(p[4]);
    S.probe.dmaMs = Number(p[5]);
    if (p[6] !== undefined) {
      const un = Number(p[6]), ov = Number(p[7]);
      // Report only the transitions: a counter that stops climbing is the
      // signal that a change fixed something, and a wall of identical lines
      // would bury it.
      if (un !== S.probe.underruns || ov !== S.probe.overruns) {
        logLine(`dropouts: underrun ${un} (buffer starved), overrun ${ov} (buffer full)`,
                'err');
      }
      S.probe.underruns = un;
      S.probe.overruns = ov;
    }
    drawLevel();

  } else if (p[0] === 'INFO') {
    // INFO key=value key=value ...
    p.slice(1).forEach((kv) => {
      const [k, v] = kv.split('=');
      if (k && v !== undefined) S.probe[k] = isNaN(Number(v)) ? v : Number(v);
    });
    renderAudioCtx();

  } else if (p[0] === 'LOG' && line.includes('autofire done')) {
    setTimeout(finishBleRun, 700);
  }
}

function resolveWaiter(key, val) {
  for (let i = S.waiters.length - 1; i >= 0; i--) {
    if (S.waiters[i].key === key) {
      S.waiters[i].resolve(val);
      S.waiters.splice(i, 1);
    }
  }
}

function waitFor(key, timeoutMs) {
  return new Promise((resolve, reject) => {
    const w = { key, resolve };
    S.waiters.push(w);
    setTimeout(() => {
      const i = S.waiters.indexOf(w);
      if (i >= 0) { S.waiters.splice(i, 1); reject(new Error('timeout ' + key)); }
    }, timeoutMs);
  });
}

// ============================================================ clock sync

/* Cristian's algorithm.  Round-trip a PING/PONG many times; the sample with
 * the smallest RTT has the least asymmetry, so its offset estimate is the
 * most trustworthy.  The residual error is bounded by minRTT/2, which we
 * report as the uncertainty of every number on the page. */
async function syncClock(n = 60) {
  $('#btnSync').disabled = true;
  setBadge('#clockBadge', 'warn', 'syncing...');
  const before = { ...S.rx };
  const samples = [];

  for (let i = 0; i < n; i++) {
    const id = 'S' + i;
    const p = waitFor('PONG:' + id, 800).catch(() => null);
    const t1 = performance.now();
    await send('PING ' + id);
    const r = await p;
    const t2 = performance.now();
    if (!r) continue;
    samples.push({ rtt: t2 - t1, offset: r.espUs / 1000 - (t1 + t2) / 2 });
    await sleep(10);
  }

  if (samples.length < 5) {
    setBadge('#clockBadge', 'bad', 'sync failed');
    diagnoseSyncFailure(before);
    $('#btnSync').disabled = false;
    return;
  }

  samples.sort((a, b) => a.rtt - b.rtt);
  const best = samples.slice(0, Math.max(3, Math.round(samples.length * 0.15)));
  S.clock.offsetMs = median(best.map((s) => s.offset));
  S.clock.uncertaintyMs = best[0].rtt / 2;

  setBadge('#clockBadge', 'ok',
    `clock synced ±${S.clock.uncertaintyMs.toFixed(2)} ms`);
  logLine(`sync: n=${samples.length} minRTT=${best[0].rtt.toFixed(2)}ms ` +
          `offset=${S.clock.offsetMs.toFixed(3)}ms`, 'sys');

  $('#btnSync').disabled = false;
  $('#bleRun').disabled = false;
  $('#audRunRef').disabled = !S.aud.ctx;
  $('#audRunBt').disabled = !S.aud.ctx;
}

/* "sync failed" on its own says nothing about which of three very different
 * problems you have, so separate them by what actually came back over the wire. */
function diagnoseSyncFailure(before) {
  const bytes = S.rx.bytes - before.bytes;
  const lines = S.rx.lines - before.lines;
  const clean = S.rx.clean - before.clean;

  if (bytes === 0) {
    logLine('sync failed: the board sent nothing at all.', 'err');
    logLine('  → wrong COM port, or the board is not powered / not running.', 'err');
  } else if (lines === 0 || clean / Math.max(lines, 1) < 0.6) {
    logLine(`sync failed: ${bytes} bytes arrived but they are not readable text.`, 'err');
    logLine(`  → baud rate mismatch. ESP-IDF projects here use 115200 ` +
            `(CONFIG_ESP_CONSOLE_UART_BAUDRATE); the PlatformIO probe uses 921600.`, 'err');
    logLine('  → disconnect, change the Baud selector, and connect again.', 'err');
  } else {
    logLine(`sync failed: ${lines} readable lines arrived but no PONG.`, 'err');
    logLine('  → the running firmware has no latency probe in it.', 'err');
    logLine('  → reflash: idf.py -C D:\\bt_speaker flash   (or D:\\ble_hid_wasd)', 'err');
  }
}

const espToBrowser = (espUs) => espUs / 1000 - S.clock.offsetMs;

// ============================================================ BLE test

function onProbePress(seq, tTriggerUs, tSentUs, keycode) {
  if (S.clock.offsetMs === null) return;
  // Only count shots while a test is actually running, so presses the firmware
  // reports outside a run (a bouncing pin, a button someone leans on) cannot
  // quietly inflate the lost counter of the next run.
  if (!S.ble.running) return;

  /* Shots are paired by the keycode the firmware says it sent, not by arrival
   * order.  Order-based pairing forces a choice between two broken options: a
   * FIFO lets one lost report shift every later pairing by one, and allowing
   * only a single shot in flight breaks outright once the gap is shorter than
   * the latency -- which is exactly the case at the 50 ms and 10 ms rates.
   * Matching on the key identifies the shot outright, so loss costs one sample
   * and nothing else, at any rate. */
  expirePending();

  S.ble.sent++;
  S.ble.pending.push({
    seq,
    key: hidToKeyName(keycode),
    tTrigger: espToBrowser(tTriggerUs),
    tSent: espToBrowser(tSentUs),
    stackMs: (tSentUs - tTriggerUs) / 1000,
  });
}

/* HID usage codes -> the KeyboardEvent.key the browser will report.
 * 4..29 are 'a'..'z'; 104..115 are F13..F24, which is the range auto-fire
 * cycles through. */
function hidToKeyName(code) {
  if (code >= 104 && code <= 115) return 'F' + (13 + code - 104);
  if (code >= 4 && code <= 29) return String.fromCharCode(97 + code - 4);
  return null;
}

/* A shot with no keydown after this long is gone for good.  Generous enough to
 * survive a slow host stack, short enough that the cycle of 12 keys cannot wrap
 * around and let a later shot match a stale entry. */
function expirePending() {
  const cutoff = performance.now() - 600;
  while (S.ble.pending.length && S.ble.pending[0].tTrigger < cutoff) {
    const stale = S.ble.pending.shift();
    S.ble.lost++;
    logLine(`shot ${stale.seq} (${stale.key}) lost — no keydown within 600 ms`, 'err');
  }
}

window.addEventListener('keydown', (e) => {
  if (!S.ble.running) return;
  if (e.repeat) return;

  // event.timeStamp is on the performance.now() timeline and is set when the
  // event was created, which is earlier and steadier than reading the clock
  // inside this handler.
  const tKey = (e.timeStamp > 0 && e.timeStamp < performance.now() + 1)
    ? e.timeStamp : performance.now();

  expirePending();
  const k = e.key.length === 1 ? e.key.toLowerCase() : e.key;
  const idx = S.ble.pending.findIndex((s) => s.key === k);
  if (idx < 0) {
    // Nothing in flight was sent as this key, so it came from the keyboard.
    S.ble.stray++;
    return;
  }
  e.preventDefault();

  // BLE HID reports are delivered in order, so anything still queued ahead of
  // the match was sent earlier and never arrived.
  if (idx > 0) {
    const dropped = S.ble.pending.splice(0, idx);
    S.ble.lost += dropped.length;
    logLine(`${dropped.length} report(s) lost before ${k}: ` +
            dropped.map((d) => `#${d.seq}/${d.key}`).join(' '), 'err');
  }
  const shot = S.ble.pending.shift();

  const latency = tKey - shot.tTrigger;

  // A keydown cannot precede the trigger that caused it.  Anything meaningfully
  // negative means the clock offset is wrong, not that the link is fast, so
  // discard it rather than let it drag the median down.
  if (latency < -Math.max(5, (S.clock.uncertaintyMs || 0) * 3)) {
    S.ble.lost++;
    logLine(`shot ${shot.seq} discarded: latency ${latency.toFixed(1)} ms is negative — re-sync the clock`, 'err');
    return;
  }

  S.ble.samples.push({
    seq: shot.seq,
    key: shot.key,
    latency,
    stack: shot.stackMs,
    air: tKey - shot.tSent,
    tKey,
  });
  renderBle();
}, true);

async function runBleTest() {
  if (S.clock.offsetMs === null) { alert('Sync the clock first.'); return; }
  resetBleRun();
  S.ble.running = true;
  S.ble.expected = Number($('#bleCount').value);

  $('#bleRun').disabled = true;
  $('#bleStop').disabled = false;
  window.focus();

  const gap = Number($('#bleGap').value);
  const jitter = $('#bleFixed').checked ? 0 : Math.round(gap / 4);
  if (jitter === 0) {
    logLine('fixed interval: use this for loss-vs-rate, not for the latency ' +
            'distribution — a gap that divides the connection interval biases it.', 'sys');
  }
  await send('HOLD ' + Number($('#bleHold').value));
  await sleep(60);
  await send(`FIRE ${S.ble.expected} ${gap} ${jitter}`);
}

function finishBleRun() {
  if (!S.ble.running) return;
  S.ble.running = false;
  $('#bleRun').disabled = false;
  $('#bleStop').disabled = true;
  logLine(`run complete: ${S.ble.samples.length} samples`, 'sys');
  renderBle();
}

async function stopBleTest() {
  await send('STOP');
  finishBleRun();
}

function resetBleRun() {
  S.ble.samples = [];        // never mix runs: each run is its own population
  S.ble.pending = [];
  S.ble.sent = 0;
  S.ble.lost = 0;
  S.ble.stray = 0;
}

/* Share of reports the firmware queued that the host never delivered.  At the
 * faster rates this is the headline number, not the latency: BLE retransmits at
 * the link layer, so what goes missing here is reports the stack coalesced or
 * dropped because they were queued faster than the connection could carry them. */
function lossPct() {
  if (!S.ble.sent) return '--';
  return (100 * S.ble.lost / S.ble.sent).toFixed(1);
}

function renderBle() {
  const v = S.ble.samples.map((s) => s.latency);
  const st = stats(v);
  const unc = S.clock.uncertaintyMs;

  $('#bleStats').innerHTML = [
    statCard('median', fmt(st.p50), 'ms', true),
    statCard('average', fmt(st.mean), 'ms'),
    statCard('samples', S.ble.samples.length, ''),
    statCard('report loss', lossPct(), '%'),
    statCard('lost / stray', S.ble.lost + ' / ' + S.ble.stray, ''),
    statCard('min', fmt(st.min), 'ms'),
    statCard('p95', fmt(st.p95), 'ms'),
    statCard('p99', fmt(st.p99), 'ms'),
    statCard('max', fmt(st.max), 'ms'),
    statCard('jitter (sd)', fmt(st.sd), 'ms'),
    statCard('uncertainty', unc === null ? '--' : '±' + fmt(unc), 'ms'),
  ].join('');

  /* A median far above the minimum with jitter of the same order means the
   * numbers are not measuring one thing.  Say so on the page rather than
   * letting a tidy-looking median get quoted. */
  const suspect = st.p50 !== null && st.min !== null &&
                  st.p50 > st.min * 3 && st.sd > st.p50 * 0.4;
  $('#bleWarn').style.display = suspect ? '' : 'none';

  drawHistogram($('#bleHist'), v, '#4ea3ff');
  drawSeries($('#bleSeries'), v, '#4ea3ff');

  const stack = stats(S.ble.samples.map((s) => s.stack));
  const air = stats(S.ble.samples.map((s) => s.air));
  $('#bleBreakdown').innerHTML =
    '<tr><th>Segment</th><th>Median</th><th>What it is</th></tr>' +
    row('Trigger &rarr; HID report queued', fmt(stack.p50) + ' ms',
        'Firmware work on the ESP32: your key-scan and the BLE stack call.') +
    row('HID report queued &rarr; OS keydown', fmt(air.p50) + ' ms',
        'Radio wait for the next connection interval, plus the host BLE and HID stack.') +
    row('<strong>Total end to end</strong>', '<strong>' + fmt(st.p50) + ' ms</strong>',
        'What a user actually feels, minus display and app rendering.');
}

// ============================================================ audio test

const WORKLET_SRC = `
class OnsetDetector extends AudioWorkletProcessor {
  constructor() {
    super();
    this.armed = false;
    this.threshold = 0.05;
    this.emaLevel = 0;
    this.frame = 0;
    this.port.onmessage = (e) => {
      if (e.data.type === 'arm')    { this.armed = true; this.threshold = e.data.threshold; }
      if (e.data.type === 'disarm') { this.armed = false; }
    };
  }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    let peak = 0;
    for (let i = 0; i < ch.length; i++) {
      const v = Math.abs(ch[i]);
      if (v > peak) peak = v;
      if (this.armed && v > this.threshold) {
        this.armed = false;
        // Sample-accurate: currentTime is the start of this render quantum.
        this.port.postMessage({ type: 'onset', t: currentTime + i / sampleRate, peak: v });
      }
    }
    this.emaLevel = Math.max(peak, this.emaLevel * 0.85);
    if ((this.frame++ & 7) === 0) this.port.postMessage({ type: 'level', v: this.emaLevel });
    return true;
  }
}
registerProcessor('onset-detector', OnsetDetector);
`;

async function initAudio() {
  const A = S.aud;
  A.ctx = new (window.AudioContext || window.webkitAudioContext)({ latencyHint: 'interactive' });
  await A.ctx.resume();

  // A2DP mode detects inside the speaker, so there is no reason to ask for a
  // microphone the test will never read.
  if ($('#audMode').value === 'a2dp') {
    $('#audInit').disabled = true;
    $('#audRunRef').disabled = false;
    $('#audRunBt').disabled = false;
    renderAudioCtx();
    logLine(`audio out ready: rate=${A.ctx.sampleRate} (no microphone needed)`, 'sys');
    return;
  }

  const url = URL.createObjectURL(new Blob([WORKLET_SRC], { type: 'text/javascript' }));
  await A.ctx.audioWorklet.addModule(url);
  URL.revokeObjectURL(url);

  // Every processing stage must be off, or the browser will gate, duck, or
  // time-shift exactly the transient we are trying to timestamp.
  A.stream = await navigator.mediaDevices.getUserMedia({
    audio: {
      echoCancellation: false, noiseSuppression: false,
      autoGainControl: false, channelCount: 1,
    },
  });

  A.srcNode = A.ctx.createMediaStreamSource(A.stream);
  A.node = new AudioWorkletNode(A.ctx, 'onset-detector');
  A.srcNode.connect(A.node);
  // Keep the worklet alive without feeding its silence back to the speaker.
  A.node.connect(A.ctx.createGain()).connect(A.ctx.destination);

  A.node.port.onmessage = (e) => {
    if (e.data.type === 'level') { A.level = e.data.v; drawLevel(); }
    if (e.data.type === 'onset' && A.onsetResolve) {
      const r = A.onsetResolve; A.onsetResolve = null;
      r(e.data);
    }
  };

  $('#audInit').disabled = true;
  $('#audRunRef').disabled = false;
  $('#audRunBt').disabled = false;
  renderAudioCtx();
  logLine(`audio ready: rate=${A.ctx.sampleRate} base=${(A.ctx.baseLatency * 1000).toFixed(1)}ms`, 'sys');
}

function measureNoiseFloor(ms = 600) {
  return new Promise((resolve) => {
    let peak = 0;
    const t = setInterval(() => { peak = Math.max(peak, S.aud.level); }, 20);
    setTimeout(() => { clearInterval(t); resolve(peak); }, ms);
  });
}

/* One shot: schedule a burst, note the wall-clock instant the audio device
 * emits it, wait for the detector, return the difference.
 *
 * Detectors are armed BEFORE the burst is scheduled, so a fast path (the A2DP
 * sink can report in well under the 120 ms lead time) cannot be missed. */
async function audioShot(burstMs) {
  const A = S.aud;
  const ctx = A.ctx;

  // Arm first ------------------------------------------------------------
  let waitDetector;
  if (A.mode === 'pc') {
    waitDetector = new Promise((res, rej) => {
      A.onsetResolve = res;
      setTimeout(() => { if (A.onsetResolve === res) { A.onsetResolve = null; rej(new Error('no onset')); } }, 2000);
    });
    A.node.port.postMessage({ type: 'arm', threshold: A.threshold });
  } else if (A.mode === 'esp') {
    waitDetector = new Promise((res, rej) => {
      A.espResolve = res;
      setTimeout(() => { if (A.espResolve === res) { A.espResolve = null; rej(new Error('no onset')); } }, 2000);
    });
  } else {
    A.lastAin = null;
    waitDetector = new Promise((res, rej) => {
      A.a2dpResolve = res;
      setTimeout(() => { if (A.a2dpResolve === res) { A.a2dpResolve = null; rej(new Error('no AOUT')); } }, 2000);
    });
  }

  // Fire -----------------------------------------------------------------
  const rate = ctx.sampleRate;
  const buf = ctx.createBuffer(2, Math.ceil((burstMs / 1000) * rate), rate);
  for (let ch = 0; ch < 2; ch++) {
    const d = buf.getChannelData(ch);
    for (let i = 0; i < d.length; i++) {
      // Full-scale 1 kHz burst, instantaneous attack, short decay: loud enough
      // to survive SBC encoding, sharp enough that the onset is unambiguous.
      d[i] = Math.sin(2 * Math.PI * 1000 * i / rate) * Math.exp(-4 * i / d.length);
    }
  }

  const src = ctx.createBufferSource();
  src.buffer = buf;
  src.connect(ctx.destination);

  const when = ctx.currentTime + 0.12;
  src.start(when);

  // getOutputTimestamp maps context time to the wall clock at the point the
  // audio hardware actually emits the sample, which is our zero reference.
  const ts = ctx.getOutputTimestamp();
  const tRef = ts.performanceTime + (when - ts.contextTime) * 1000;

  // Collect --------------------------------------------------------------
  const r = await waitDetector;

  if (A.mode === 'pc') {
    const ts2 = ctx.getOutputTimestamp();
    const tOnset = ts2.performanceTime + (r.t - ts2.contextTime) * 1000;
    return { latency: tOnset - tRef, peak: r.peak };
  }

  if (A.mode === 'esp') {
    return { latency: espToBrowser(r) - tRef, peak: NaN };
  }

  // A2DP sink: the speaker stamped the transient itself.  AOUT is the moment
  // the sample was handed to the I2S DMA, so the DMA queue depth still has to
  // be added to reach the DAC.
  const dma = Number(S.probe.dma_ms) || 0;
  const tOut = espToBrowser(r.tUs);
  return {
    latency: tOut + dma - tRef,
    buffer: r.ain ? (r.tUs - r.ain.tUs) / 1000 : NaN,
    rbMs: Number(S.probe.rate) ? (r.rb / 4) * 1000 / Number(S.probe.rate) : NaN,
    peak: r.peak,
  };
}

function onProbeMic(espUs) {
  if (S.aud.espResolve) { const r = S.aud.espResolve; S.aud.espResolve = null; r(espUs); }
}

function onA2dpOut(evt) {
  evt.ain = S.aud.lastAin;
  if (S.aud.a2dpResolve) { const r = S.aud.a2dpResolve; S.aud.a2dpResolve = null; r(evt); }
}

async function runAudioTest(which) {
  const A = S.aud;
  A.mode = $('#audMode').value;

  if (A.mode === 'a2dp') {
    if (S.clock.offsetMs === null) { alert('Sync the clock first — A2DP mode compares the two clocks.'); return; }
    await send('THRESH ' + Number($('#audThresh').value));
    await send('LAT ON');
    await send('BUF ON');      // live ringbuffer occupancy for the side panel
    await send('INFO');
    await sleep(300);
    if (S.probe.dma_ms === null) {
      logLine('probe did not report dma_ms — is bt_speaker running the latency probe?', 'err');
    }
  } else if (A.mode === 'esp') {
    if (S.clock.offsetMs === null) { alert('Sync the clock first for ESP32 mic mode.'); return; }
    await send('AUDIO ON');
    await sleep(400);
  } else {
    A.noiseFloor = await measureNoiseFloor();
    A.threshold = Math.max(0.02, A.noiseFloor * 4);
    logLine(`noise floor=${A.noiseFloor.toFixed(4)} threshold=${A.threshold.toFixed(4)}`, 'sys');
  }

  const n = Number($('#audCount').value);
  const gap = Number($('#audGap').value);
  const burst = Number($('#audBurst').value);
  const out = [];

  A.running = true;
  $('#audRunRef').disabled = $('#audRunBt').disabled = true;

  if (which === 'bt') A.buffers = [];

  for (let i = 0; i < n && A.running; i++) {
    try {
      const r = await audioShot(burst);
      if (r.latency > 0 && r.latency < 1200) {
        out.push(r.latency);
        if (which === 'bt' && Number.isFinite(r.buffer)) A.buffers.push(r.buffer);
      } else {
        logLine(`shot ${i + 1} rejected: ${r.latency.toFixed(1)} ms`, 'err');
      }
    } catch (e) {
      logLine(`shot ${i + 1}: ${e.message}`, 'err');
    }
    // Jitter the gap so we never lock onto a periodic buffer boundary.
    await sleep(gap + Math.random() * 120);
    if (which === 'bt') { S.aud.samples = out.slice(); } else { S.aud.ref = out.slice(); }
    renderAudio();
  }

  A.running = false;
  $('#audRunRef').disabled = $('#audRunBt').disabled = false;
  if (A.mode === 'esp') await send('AUDIO OFF');
  if (A.mode === 'a2dp') { await send('LAT OFF'); await send('BUF OFF'); }
  renderAudio();
}

function renderAudio() {
  const bt = stats(S.aud.samples);
  const ref = stats(S.aud.ref);
  const buf = stats(S.aud.buffers);
  const isA2dp = $('#audMode').value === 'a2dp';

  if (isA2dp) {
    // No microphone in the path, so the raw number is already the answer and
    // there is nothing to difference away.
    const dma = Number(S.probe.dma_ms) || 0;
    const transport = (bt.p50 !== null && buf.p50 !== null)
      ? bt.p50 - buf.p50 - dma : null;

    $('#audStats').innerHTML = [
      statCard('app → DAC', fmt(bt.p50), 'ms', true),
      statCard('average', fmt(bt.mean), 'ms'),
      statCard('samples', S.aud.samples.length, ''),
      statCard('jitter (sd)', fmt(bt.sd), 'ms'),
      statCard('min', fmt(bt.min), 'ms'),
      statCard('p95', fmt(bt.p95), 'ms'),
      statCard('ringbuffer', fmt(buf.p50), 'ms'),
      statCard('i2s dma', dma ? dma.toFixed(2) : '--', 'ms'),
      statCard('bt transport', fmt(transport), 'ms'),
    ].join('');
  } else {
    const delta = (bt.p50 !== null && ref.p50 !== null) ? bt.p50 - ref.p50 : null;
    $('#audStats').innerHTML = [
      statCard('bluetooth extra', fmt(delta), 'ms', true),
      statCard('bt raw median', fmt(bt.p50), 'ms'),
      statCard('bt jitter', fmt(bt.sd), 'ms'),
      statCard('bt n', S.aud.samples.length, ''),
      statCard('ref raw median', fmt(ref.p50), 'ms'),
      statCard('ref jitter', fmt(ref.sd), 'ms'),
      statCard('ref n', S.aud.ref.length, ''),
    ].join('');
  }

  drawHistogram($('#audHist'), S.aud.samples, '#35c98a', isA2dp ? S.aud.buffers : S.aud.ref);
  renderAudioCtx();
}

function renderAudioCtx() {
  const A = S.aud;
  const P = S.probe;
  const rows = [];

  if (A.ctx) {
    rows.push(['browser sampleRate', A.ctx.sampleRate + ' Hz']);
    rows.push(['browser baseLatency', (A.ctx.baseLatency * 1000).toFixed(2) + ' ms  (graph → device buffer)']);
    rows.push(['browser outputLatency', A.ctx.outputLatency !== undefined
      ? (A.ctx.outputLatency * 1000).toFixed(2) + ' ms  (its own estimate of app → speaker)'
      : 'not reported']);
  }

  if (P.dma_ms !== null && P.dma_ms !== undefined) {
    rows.push(['speaker sample rate', P.rate + ' Hz']);
    rows.push(['i2s dma depth', Number(P.dma_ms).toFixed(2) +
      ' ms  (' + P.dma_frames + ' frames — lower dma_desc_num to cut this)']);
    rows.push(['ringbuffer capacity', Number(P.rb_ms_max).toFixed(1) +
      ' ms  (' + P.rb_cap + ' bytes — the ceiling on buffer latency)']);
    rows.push(['onset threshold', P.thresh + ' counts of 32767']);
    if (P.rbMs != null) {
      rows.push(['ringbuffer now', Number(P.rbMs).toFixed(1) + ' ms live occupancy']);
    }
  }

  if (A.ctx && $('#audMode').value === 'pc') {
    rows.push(['mic onset threshold', A.threshold.toFixed(4) +
      '  (noise floor ' + A.noiseFloor.toFixed(4) + ')']);
  }

  $('#audCtx').innerHTML = '<tr><th>Field</th><th>Value</th></tr>' +
    rows.map((r) => `<tr><td>${r[0]}</td><td colspan="2">${r[1]}</td></tr>`).join('');
}

// ============================================================ stats + draw

function median(a) {
  if (!a.length) return null;
  const s = [...a].sort((x, y) => x - y);
  const m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}

function stats(a) {
  if (!a.length) return { min: null, p50: null, p95: null, p99: null, max: null, sd: null, mean: null };
  const s = [...a].sort((x, y) => x - y);
  const q = (p) => s[Math.min(s.length - 1, Math.floor(p * s.length))];
  const mean = s.reduce((x, y) => x + y, 0) / s.length;
  const sd = Math.sqrt(s.reduce((x, y) => x + (y - mean) ** 2, 0) / s.length);
  return { min: s[0], p50: median(s), p95: q(0.95), p99: q(0.99), max: s[s.length - 1], sd, mean };
}

const fmt = (v) => (v === null || v === undefined || Number.isNaN(v)) ? '--' : v.toFixed(2);

const statCard = (k, v, unit, hero) =>
  `<div class="stat${hero ? ' hero' : ''}"><div class="k">${k}</div>` +
  `<div class="v">${v}${unit ? ' <small>' + unit + '</small>' : ''}</div></div>`;

const row = (a, b, c) => `<tr><td>${a}</td><td>${b}</td><td>${c}</td></tr>`;

function clearCanvas(cv) {
  const g = cv.getContext('2d');
  g.clearRect(0, 0, cv.width, cv.height);
  g.fillStyle = '#131922';
  g.fillRect(0, 0, cv.width, cv.height);
  return g;
}

function drawHistogram(cv, data, color, overlay) {
  const g = clearCanvas(cv);
  const all = overlay && overlay.length ? data.concat(overlay) : data;
  if (!all.length) return;

  const lo = Math.min(...all), hi = Math.max(...all);
  const span = Math.max(hi - lo, 1e-3);
  const bins = 34, pad = 30;
  const W = cv.width - pad * 2, H = cv.height - pad - 18;

  const bucket = (arr) => {
    const b = new Array(bins).fill(0);
    arr.forEach((v) => b[Math.min(bins - 1, Math.floor((v - lo) / span * bins))]++);
    return b;
  };
  const a = bucket(data);
  const o = overlay && overlay.length ? bucket(overlay) : null;
  const maxN = Math.max(...a, ...(o || [0]));

  const bw = W / bins;
  const drawSet = (b, col, alpha) => {
    g.fillStyle = col; g.globalAlpha = alpha;
    b.forEach((n, i) => {
      const h = (n / maxN) * H;
      g.fillRect(pad + i * bw, pad + H - h, Math.max(1, bw - 1.5), h);
    });
    g.globalAlpha = 1;
  };
  if (o) drawSet(o, '#8a98ad', 0.55);
  drawSet(a, color, 0.9);

  g.strokeStyle = '#2b3547';
  g.beginPath(); g.moveTo(pad, pad + H); g.lineTo(pad + W, pad + H); g.stroke();

  g.fillStyle = '#8a98ad'; g.font = '11px ui-monospace, monospace';
  g.fillText(lo.toFixed(1), pad, pad + H + 14);
  g.textAlign = 'right'; g.fillText(hi.toFixed(1), pad + W, pad + H + 14);
  g.textAlign = 'center';

  const m = median(data);
  if (m !== null) {
    const x = pad + (m - lo) / span * W;
    g.strokeStyle = '#e0a33a'; g.setLineDash([4, 3]);
    g.beginPath(); g.moveTo(x, pad); g.lineTo(x, pad + H); g.stroke();
    g.setLineDash([]);
    g.fillStyle = '#e0a33a';
    g.fillText('p50 ' + m.toFixed(1), Math.min(cv.width - 34, Math.max(34, x)), pad - 8);
  }
  g.textAlign = 'left';
}

function drawSeries(cv, data, color) {
  const g = clearCanvas(cv);
  if (data.length < 2) return;
  const pad = 30, W = cv.width - pad * 2, H = cv.height - pad - 18;
  const lo = Math.min(...data), hi = Math.max(...data);
  const span = Math.max(hi - lo, 1e-3);

  g.strokeStyle = '#2b3547';
  g.beginPath(); g.moveTo(pad, pad + H); g.lineTo(pad + W, pad + H); g.stroke();

  g.strokeStyle = color; g.lineWidth = 1.5; g.beginPath();
  data.forEach((v, i) => {
    const x = pad + (i / (data.length - 1)) * W;
    const y = pad + H - ((v - lo) / span) * H;
    i ? g.lineTo(x, y) : g.moveTo(x, y);
  });
  g.stroke();

  g.fillStyle = '#8a98ad'; g.font = '11px ui-monospace, monospace';
  g.fillText(hi.toFixed(1) + ' ms', pad, pad - 8);
  g.fillText(lo.toFixed(1) + ' ms', pad, pad + H + 14);
}

function drawLevel() {
  const cv = $('#audLevel');
  if (!cv) return;
  const A = S.aud;
  const H = cv.height - 40, pad = 20;

  if ($('#audMode').value === 'a2dp') {
    $('#audLevelCap').textContent = 'Live ringbuffer occupancy';
    const g = clearCanvas(cv);
    const now = Number(S.probe.rbMs) || 0;
    const max = Number(S.probe.rb_ms_max) || 186;
    const h = Math.min(1, now / max) * H;

    g.fillStyle = '#4ea3ff';
    g.fillRect(pad, pad + H - h, 60, h);
    g.strokeStyle = '#2b3547';
    g.strokeRect(pad, pad, 60, H);

    g.fillStyle = '#8a98ad'; g.font = '12px ui-monospace, monospace';
    g.fillText('ringbuffer ' + now.toFixed(1) + ' ms', 100, pad + 20);
    g.fillText('capacity   ' + max.toFixed(1) + ' ms', 100, pad + 38);
    g.fillText('this is the latency you control', 100, pad + 62);

    const un = S.probe.underruns || 0, ov = S.probe.overruns || 0;
    g.fillStyle = (un || ov) ? '#e8626b' : '#35c98a';
    g.fillText('underrun ' + un + '   overrun ' + ov, 100, pad + 86);
    if (now <= 0.5 && un) {
      g.fillStyle = '#e0a33a';
      g.fillText('buffer is empty -> starved, not full', 100, pad + 104);
    }
    return;
  }

  $('#audLevelCap').textContent = 'Live mic level & threshold';
  const g = clearCanvas(cv);
  const scale = (v) => Math.min(1, v / 0.5) * H;

  g.fillStyle = '#35c98a';
  g.fillRect(pad, pad + H - scale(A.level), 60, scale(A.level));

  const ty = pad + H - scale(A.threshold);
  g.strokeStyle = '#e0a33a'; g.setLineDash([5, 4]);
  g.beginPath(); g.moveTo(pad, ty); g.lineTo(cv.width - pad, ty); g.stroke();
  g.setLineDash([]);

  g.fillStyle = '#8a98ad'; g.font = '12px ui-monospace, monospace';
  g.fillText('level ' + A.level.toFixed(4), 100, pad + 20);
  g.fillText('threshold ' + A.threshold.toFixed(4), 100, pad + 38);
}

// ============================================================ csv + wiring

function downloadCsv(name, header, rows, meta) {
  const lines = [];
  if (meta) meta.forEach((m) => lines.push(m.join(',')));
  lines.push(header.join(','));
  rows.forEach((r) => lines.push(r.join(',')));
  const body = lines.join('\n');
  const url = URL.createObjectURL(new Blob([body], { type: 'text/csv' }));
  const a = document.createElement('a');
  a.href = url; a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function setBadge(sel, cls, text) {
  const el = $(sel);
  el.className = 'badge ' + cls;
  el.textContent = text;
}

document.querySelectorAll('.tab').forEach((t) => {
  t.onclick = () => {
    document.querySelectorAll('.tab').forEach((x) => x.classList.remove('active'));
    document.querySelectorAll('.panel').forEach((x) => x.classList.remove('active'));
    t.classList.add('active');
    $('#tab-' + t.dataset.tab).classList.add('active');
  };
});

$('#btnConnect').onclick = connectSerial;
$('#btnDisconnect').onclick = disconnectSerial;
$('#btnSync').onclick = () => syncClock();

$('#bleRun').onclick = runBleTest;
$('#bleStop').onclick = stopBleTest;
$('#bleManual').onclick = () => {
  if (S.clock.offsetMs === null) { alert('Sync the clock first.'); return; }
  S.ble.running = !S.ble.running;
  $('#bleManual').textContent = S.ble.running ? 'Disarm manual' : 'Arm for manual button';
  logLine('manual mode ' + (S.ble.running ? 'armed' : 'disarmed'), 'sys');
};
document.querySelectorAll('button.rate').forEach((b) => {
  b.onclick = () => {
    $('#bleGap').value = b.dataset.gap;
    $('#bleCount').value = b.dataset.count;
    $('#bleHold').value = b.dataset.hold;
    // The fast rates exist to measure loss at a known rate, which only means
    // anything if the rate is actually fixed.
    $('#bleFixed').checked = Number(b.dataset.gap) <= 50;
  };
});
$('#bleClear').onclick = () => {
  resetBleRun();
  renderBle();
};
$('#bleCsv').onclick = () => {
  const st = stats(S.ble.samples.map((s) => s.latency));
  // The run's conditions travel with the data.  A CSV of bare numbers cannot be
  // checked or repeated later, and by then nobody remembers the settings.
  downloadCsv('ble_input_lag.csv',
    ['seq', 'key', 'total_ms', 'firmware_ms', 'radio_and_host_ms'],
    S.ble.samples.map((s) => [s.seq, s.key, s.latency.toFixed(3),
                              s.stack.toFixed(3), s.air.toFixed(3)]),
    [['# gap_ms', $('#bleGap').value],
     ['# fixed_interval', $('#bleFixed').checked],
     ['# hold_ms', $('#bleHold').value],
     ['# conn_interval_ms', S.probe.itvl_ms === undefined ? '' : S.probe.itvl_ms],
     ['# sent', S.ble.sent], ['# received', S.ble.samples.length],
     ['# lost', S.ble.lost], ['# loss_pct', lossPct()],
     ['# average_ms', fmt(st.mean)], ['# median_ms', fmt(st.p50)],
     ['# p95_ms', fmt(st.p95)], ['# p99_ms', fmt(st.p99)],
     ['# sd_ms', fmt(st.sd)],
     ['# clock_uncertainty_ms', fmt(S.clock.uncertaintyMs)]]);
};

$('#audInit').onclick = () => initAudio().catch((e) => alert('Audio init failed: ' + e.message));
$('#audRunRef').onclick = () => runAudioTest('ref');
$('#audRunBt').onclick = () => runAudioTest('bt');
$('#audClear').onclick = () => { S.aud.samples = []; S.aud.ref = []; S.aud.buffers = []; renderAudio(); };
$('#audMode').onchange = () => {
  const a2dp = $('#audMode').value === 'a2dp';
  $('#hintA2dp').style.display = a2dp ? '' : 'none';
  $('#hintMic').style.display = a2dp ? 'none' : '';
  $('#audRunRef').disabled = a2dp && !S.aud.ctx;
  // A mic-based mode needs getUserMedia even if a context already exists.
  $('#audInit').disabled = !!S.aud.node || (a2dp && !!S.aud.ctx);
  renderAudio();
  drawLevel();
};
$('#audCsv').onclick = () => {
  const n = Math.max(S.aud.samples.length, S.aud.ref.length, S.aud.buffers.length);
  const rows = [];
  for (let i = 0; i < n; i++) {
    rows.push([i + 1,
      S.aud.ref[i] !== undefined ? S.aud.ref[i].toFixed(3) : '',
      S.aud.samples[i] !== undefined ? S.aud.samples[i].toFixed(3) : '',
      S.aud.buffers[i] !== undefined ? S.aud.buffers[i].toFixed(3) : '']);
  }
  downloadCsv('audio_latency.csv',
    ['n', 'reference_ms', 'app_to_dac_ms', 'ringbuffer_ms'], rows);
};

$('#logSendBtn').onclick = () => { send($('#logSend').value); $('#logSend').value = ''; };
$('#logSend').onkeydown = (e) => { if (e.key === 'Enter') $('#logSendBtn').click(); };
$('#logClear').onclick = () => { $('#logView').textContent = ''; };

renderBle();
renderAudio();
