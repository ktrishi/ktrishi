'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const { HTML } = require('./fixtures');
const { loadEngine } = require('../engine');

const eng = loadEngine(HTML);
const PREP = path.join(__dirname, '..', 'prep.js'), RUN = path.join(__dirname, '..', 'run.js');
const tmp = () => fs.mkdtempSync(path.join(os.tmpdir(), 'prep-'));
const NOW = Date.UTC(2026, 10, 26, 4, 12); // Thu 26-Nov-2026 09:42 IST
const EXP = 'NIFTY=2026-11-24,2026-12-01,2026-12-08,2026-12-15,2026-12-22,2026-12-29,2027-01-05,2027-01-26;BANKNIFTY=2026-12-29,2027-01-26';
const run = (args, opts) => execFileSync('node', args, { encoding: 'utf8', stdio: 'pipe', ...opts });

function quoteFile(plan, file, call, dropPrefix) {
  const data = {};
  for (const [name, idx] of Object.entries(plan.indices)) {
    if (call === 2) { data[idx.future] = { last_price: idx.spot * 1.0037 }; data[idx.spotSymbol] = { last_price: idx.spot }; for (const f of idx.nextFutures || []) data[f] = { last_price: idx.spot * 1.0075 }; }
    for (const g of idx.contracts.filter(g => g.call === call && g.prefix !== dropPrefix)) {
      const T = eng.yearFrac(NOW, g.expiry);
      for (let k = g.lo; k <= g.hi; k += idx.step) for (const ty of ['CE', 'PE'])
        data[`${g.prefix}${k}${ty}`] = { last_price: Math.max(0.05, Math.round(eng.b76(idx.spot, k, T, 0.15, ty) / 0.05) * 0.05), oi: 1000 + k % 700 };
    }
  }
  if (call === 2) data['NSE:INDIA VIX'] = { last_price: 17.26 };
  fs.writeFileSync(file, JSON.stringify({ data }));
}

test('plan picks contracts, prefixes, futures and quote calls', () => {
  const d = tmp(), out = path.join(d, 'plan.json');
  const txt = run([PREP, 'plan', '--expiries', EXP, '--spot', 'NIFTY=25772.55,BANKNIFTY=63726.55', '--now', String(NOW), '--out', out]);
  const p = JSON.parse(fs.readFileSync(out, 'utf8')), n = p.indices.NIFTY;
  assert.deepEqual(n.contracts.map(g => [g.kinds.join('+'), g.expiry, g.prefix]), [
    ['weekly', '2026-12-01', 'NFO:NIFTY26D01'], ['weekly2', '2026-12-08', 'NFO:NIFTY26D08'], ['weekly3', '2026-12-15', 'NFO:NIFTY26D15'], ['monthly', '2026-12-29', 'NFO:NIFTY26DEC']]);
  assert.equal(n.future, 'NFO:NIFTY26DECFUT');
  assert.equal(p.indices.BANKNIFTY.contracts[0].prefix, 'NFO:BANKNIFTY26DEC');
  assert.equal(n.contracts[0].lo, 24500); assert.equal(n.contracts[0].hi, 27050);
  assert.equal(n.contracts[3].lo, 24000); // 25772.55 x 0.93 = 23968 -> next strike up
  assert.match(txt, /QUOTE CALL 1: mode "quote", \d+ instruments/);
  assert.match(txt, /plus NFO:NIFTY26DECFUT, NFO:BANKNIFTY26DECFUT, NSE:NIFTY 50, NSE:NIFTY BANK, NSE:INDIA VIX/);
});

test('third weekly skips the monthly expiry (15 Dec: 15, 22, 5 Jan weeklies; 29 Dec monthly) and uses non-monthly January symbols', () => {
  const d = tmp(), out = path.join(d, 'plan.json');
  run([PREP, 'plan', '--expiries', EXP, '--spot', 'NIFTY=26000,BANKNIFTY=60000', '--now', String(Date.UTC(2026, 11, 14, 4, 12)), '--out', out]);
  const g = JSON.parse(fs.readFileSync(out, 'utf8')).indices.NIFTY.contracts;
  assert.deepEqual(g.map(x => x.kinds.join('+') + ':' + x.expiry), ['weekly:2026-12-15', 'weekly2:2026-12-22', 'weekly3:2027-01-05', 'monthly:2026-12-29']);
  assert.equal(g[3].window, 0.07);
  const { prefixFor } = require('../prep');
  assert.equal(prefixFor('NIFTY', '2027-01-05', ['2027-01-05', '2027-01-26']), 'NFO:NIFTY27105');
});

test('plan asks for expiries when the cache is stale', () => {
  const d = tmp();
  fs.writeFileSync(path.join(d, 'latest.json'), JSON.stringify({ cache: { date: '2026-11-25', expiries: { NIFTY: ['2026-12-01'] } } }));
  let out = '';
  try { run([PREP, 'plan', '--latest', path.join(d, 'latest.json'), '--spot', 'NIFTY=1,BANKNIFTY=1', '--now', String(NOW), '--out', path.join(d, 'p.json')]); } catch (e) { out = e.stdout; assert.equal(e.status, 5); }
  assert.match(out, /NEED_EXPIRIES NIFTY BANKNIFTY/);
});

test('build writes the lock input from saved quote files, and the lock runs on it', () => {
  const d = tmp(), pf = path.join(d, 'plan.json');
  run([PREP, 'plan', '--expiries', EXP, '--spot', 'NIFTY=25772.55,BANKNIFTY=63726.55', '--now', String(NOW), '--out', pf]);
  const plan = JSON.parse(fs.readFileSync(pf, 'utf8'));
  quoteFile(plan, path.join(d, 'q1.json'), 1); quoteFile(plan, path.join(d, 'q2.json'), 2);
  fs.writeFileSync(path.join(d, 'candles.json'), JSON.stringify({ NIFTY: [{ date: '2026-11-23', high: 25900, low: 25500, close: 25800.6 }, { date: '2026-11-24', high: 1, low: 1, close: 25700 }, { date: '2026-11-25', high: 25951.65, low: 25619, close: 25819.25 }, { date: '2026-11-26', high: 9, low: 9, close: 9 }],
    BANKNIFTY: [{ date: '2026-11-25', high: 64133.8, low: 63247.9, close: 63703.25 }] }));
  const inp = path.join(d, 'input.json');
  run([PREP, 'build', '--plan', pf, '--quotes', `${d}/q1.json,${d}/q2.json`, '--candles', path.join(d, 'candles.json'), '--slot', '09:40', '--now', String(NOW), '--out', inp]);
  const input = JSON.parse(fs.readFileSync(inp, 'utf8'));
  assert.deepEqual(input.chains.map(c => `${c.idx}-${c.kind}`), ['NIFTY-weekly', 'NIFTY-weekly2', 'NIFTY-weekly3', 'NIFTY-monthly', 'BANKNIFTY-monthly']);
  const w = input.chains[0];
  assert.equal(w.futExpiry, '2026-12-29'); assert.equal(w.vix, 17.26); assert.ok(Math.abs(w.future - 25772.55 * 1.0037) < 1e-6);
  assert.deepEqual(w.prevHLC, [25951.65, 25619, 25819.25]); assert.equal(w.close3, 25800.6);
  assert.equal(input.cache.expiries.NIFTY.length, 8);
  fs.writeFileSync(path.join(d, 'research.json'), JSON.stringify({ events: [{ title: 'RBI policy', when: '2026-12-04', impact: 'high' }], overlays: { 'NIFTY-weekly': { bandMult: 1.05, nudgeSigma: 0, reasons: ['GDP'] } }, notes: 'n', sources: ['s'], eventsVerifiedMs: 123 }));
  fs.writeFileSync(path.join(d, 'state.json'), '{}');
  run([RUN, 'lock', '--input', inp, '--research', path.join(d, 'research.json'), '--state', path.join(d, 'state.json'), '--out', path.join(d, 'lock')]);
  const entries = JSON.parse(fs.readFileSync(path.join(d, 'lock', 'batch-1.json'), 'utf8')), doc = e => JSON.parse(fs.readFileSync(e.file_path, 'utf8'));
  assert.equal(entries.filter(e => e.collection === 'locks').length, 5);
  assert.equal(entries.filter(e => e.collection === 'trades').length, 5, 'one paper trade per index and expiry');
  const latest = doc(entries.find(e => e.collection === 'analyst'));
  assert.equal(latest.cache.eventsVerifiedMs, 123); assert.equal(latest.events[0].title, 'RBI policy'); assert.equal(latest.overlays['NIFTY-weekly'].bandMult, 1.05);
});

test('build refuses when an expiry did not come back (wrong prefix)', () => {
  const d = tmp(), pf = path.join(d, 'plan.json');
  run([PREP, 'plan', '--expiries', EXP, '--spot', 'NIFTY=25772.55,BANKNIFTY=63726.55', '--now', String(NOW), '--out', pf]);
  const plan = JSON.parse(fs.readFileSync(pf, 'utf8'));
  quoteFile(plan, path.join(d, 'q1.json'), 1, 'NFO:NIFTY26D08'); quoteFile(plan, path.join(d, 'q2.json'), 2);
  let err = '';
  try { run([PREP, 'build', '--plan', pf, '--quotes', `${d}/q1.json,${d}/q2.json`, '--slot', '09:40', '--now', String(NOW), '--out', path.join(d, 'i.json')]); } catch (e) { err = e.stderr; assert.equal(e.status, 4); }
  assert.match(err, /MISSING NFO:NIFTY26D08/);
  assert.equal(fs.existsSync(path.join(d, 'i.json')), false);
});

test('afternoon quiet check: skip only when nothing moved and no expiry is due', () => {
  const d = tmp(), lf = path.join(d, 'latest.json');
  const morning = Date.UTC(2026, 10, 27, 4, 12), afternoon = Date.UTC(2026, 10, 27, 9, 15); // Fri 27-Nov
  const base = { runMs: morning, slot: '09:40', spots: { NIFTY: 25875, BANKNIFTY: 64000 }, vix: 17.0,
    overlays: { 'NIFTY-weekly': { expiry: '2026-12-01' }, 'NIFTY-monthly': { expiry: '2026-12-29' } } };
  const q = (latest, spot, vix, now = afternoon) => { fs.writeFileSync(lf, JSON.stringify(latest)); return run([PREP, 'quiet', '--latest', lf, '--spot', spot, '--vix', String(vix), '--now', String(now)]).trim(); };
  assert.match(q(base, 'NIFTY=25900,BANKNIFTY=63900', 17.3), /^QUIET Nifty \+0\.10%, BN -0\.16%, VIX \+1\.8% since 09:40$/);
  assert.match(q(base, 'NIFTY=26010,BANKNIFTY=64000', 17), /^RUN NIFTY moved 0\.52%/);
  assert.match(q(base, 'NIFTY=25875,BANKNIFTY=64000', 19), /^RUN VIX moved/);
  assert.match(q({ ...base, spots: undefined }, 'NIFTY=25875,BANKNIFTY=64000', 17), /^RUN the morning lock did not record spots/);
  assert.match(q({ ...base, events: [{ title: 'RBI policy', when: '2026-11-27', impact: 'high' }] }, 'NIFTY=25875,BANKNIFTY=64000', 17), /^RUN high-impact event today \(RBI policy\)/);
  assert.match(q({ ...base, runMs: morning - 864e5 }, 'NIFTY=25875,BANKNIFTY=64000', 17), /^RUN no 09:40 lock today/);
  // Monday 30-Nov afternoon: the 1-Dec weekly expires on the next session
  const mon = Date.UTC(2026, 10, 30, 9, 15);
  assert.match(q({ ...base, runMs: Date.UTC(2026, 10, 30, 4, 12) }, 'NIFTY=25875,BANKNIFTY=64000', 17, mon), /^RUN expiry due 2026-12-01/);
});

test('lock records spots and VIX in analyst/latest for the quiet check', () => {
  const d = tmp(), { sampleChain } = require('./fixtures'), ch = sampleChain(eng);
  fs.writeFileSync(path.join(d, 'input.json'), JSON.stringify({ nowMs: ch.takenMs, slot: '09:40', chains: [ch], overlays: {}, events: [] }));
  fs.writeFileSync(path.join(d, 'state.json'), '{}');
  run([RUN, 'lock', '--input', path.join(d, 'input.json'), '--state', path.join(d, 'state.json'), '--out', d]);
  const e = JSON.parse(fs.readFileSync(path.join(d, 'batch-1.json'), 'utf8')).find(x => x.collection === 'analyst');
  const latest = JSON.parse(fs.readFileSync(e.file_path, 'utf8'));
  assert.deepEqual(latest.spots, { NIFTY: 25180 }); assert.equal(latest.vix, 16.2);
});

test('in the last week before the monthly both indices plan a next-month contract in a third quote call, under 500 per call', () => {
  const d = tmp(), out = path.join(d, 'plan.json');
  const txt = run([PREP, 'plan', '--expiries', EXP, '--spot', 'NIFTY=26150,BANKNIFTY=59300', '--now', String(Date.UTC(2026, 11, 22, 4, 12)), '--out', out]);
  const p = JSON.parse(fs.readFileSync(out, 'utf8'));
  for (const name of ['NIFTY', 'BANKNIFTY']) {
    const m2 = p.indices[name].contracts.find(g => g.kinds.includes('monthly2'));
    assert.deepEqual([m2.expiry, m2.call, m2.prefix], ['2027-01-26', 3, `NFO:${name}27JAN`]);
  }
  assert.match(txt, /QUOTE CALL 3: mode "quote", \d+ instruments/);
});

test('expiries after the monthly (next-month contract and later weeklies) are priced off the future of their own month, not extrapolated from the nearer month', () => {
  const d = tmp(), pf = path.join(d, 'plan.json'), now = Date.UTC(2026, 11, 28, 4, 12); // 1 day before the monthly: the old ratio was about 28x
  run([PREP, 'plan', '--expiries', EXP, '--spot', 'NIFTY=25200,BANKNIFTY=63000', '--now', String(now), '--out', pf]);
  const plan = JSON.parse(fs.readFileSync(pf, 'utf8'));
  assert.deepEqual(plan.indices.NIFTY.nextFutures, ['NFO:NIFTY27JANFUT']);
  for (const c of [1, 2, 3]) quoteFile(plan, path.join(d, `q${c}.json`), c);
  const inp = path.join(d, 'input.json');
  run([PREP, 'build', '--plan', pf, '--quotes', [1, 2, 3].map(c => `${d}/q${c}.json`).join(','), '--slot', '09:40', '--now', String(now), '--out', inp]);
  const input = JSON.parse(fs.readFileSync(inp, 'utf8')), get = (i, k) => input.chains.find(c => c.idx === i && c.kind === k);
  const fwd = c => eng.computeSignals({ expiry: c.expiry, futExpiry: c.futExpiry, takenMs: c.takenMs, spot: c.spot, future: c.future, options: c.rows.flatMap(r => [{ strike: r.strike, type: 'CE', ltp: r.ce_ltp, oi: r.ce_oi }, { strike: r.strike, type: 'PE', ltp: r.pe_ltp, oi: r.pe_oi }]) }, null, null, null).forward;
  const m2 = get('NIFTY', 'monthly2'), wk = get('NIFTY', 'weekly'), m1 = get('NIFTY', 'monthly');
  assert.equal(m2.futExpiry, m2.expiry); assert.equal(fwd(m2), m2.future);
  assert.equal(wk.expiry, '2027-01-05'); assert.equal(wk.futExpiry, '2027-01-26'); assert.ok(Math.abs(wk.future - 25200 * 1.0075) < 1e-6);
  const f = fwd(wk); assert.ok(f > wk.spot && f < wk.future, `weekly forward ${f} sits between spot and the January future`); // an interpolation, never a x28 extrapolation
  assert.equal(m1.futExpiry, '2026-12-29');
});
