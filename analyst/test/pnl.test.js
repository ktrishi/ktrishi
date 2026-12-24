'use strict';
const test = require('node:test'), assert = require('node:assert');
const path = require('path');
const { loadEngine } = require('../engine');
const eng = loadEngine(path.join(__dirname, '..', '..', 'artifact', 'fo_expiry_desk.html'));

test('parseFno reads weekly, monthly and futures symbols', () => {
  assert.deepEqual(eng.parseFno('NIFTY26D1525800CE'), { name: 'NIFTY', type: 'CE', strike: 25800, weekly: true, expiry: '2026-12-15' });
  assert.deepEqual(eng.parseFno('NIFTY2710525800PE'), { name: 'NIFTY', type: 'PE', strike: 25800, weekly: true, expiry: '2027-01-05' });
  assert.deepEqual(eng.parseFno('BANKNIFTY26DEC60000CE'), { name: 'BANKNIFTY', type: 'CE', strike: 60000, weekly: false, month: '2026-12' });
  assert.equal(eng.parseFno('NIFTY26DECFUT').type, 'FUT');
  assert.equal(eng.parseFno('INFY'), null);
});
test('monthly expiry is the last Tuesday unless a live chain says otherwise', () => {
  assert.equal(eng.monthlyExpiry('2026-12', []), '2026-12-29');
  assert.equal(eng.monthlyExpiry('2027-01', []), '2027-01-26');
  assert.equal(eng.monthlyExpiry('2027-01', ['2027-01-25']), '2027-01-25');
});
test('Console P&L csv: header found under preamble, only F&O contract rows kept', () => {
  const csv = 'Client ID,AB1234\n\nSymbol,ISIN,Quantity,Buy Value,Sell Value,Realized P&L,Realized P&L Pct.\nNIFTY26D0125800CE,,650,100,300,"1,200.50",5\nINFY,INE009A01021,10,1,2,99,1\nNIFTY26DEC25800PE,,65,10,5,-300,1\n';
  const r = eng.readConsolePnl(eng.parseCsv(csv));
  assert.deepEqual(r.symbols, { NIFTY26D0125800CE: 1201, NIFTY26DEC25800PE: -300 });
  const r2 = eng.readConsolePnl(eng.parseCsv('P&L Statement for F&O from 2026-04-01 to 2026-12-14\nSymbol,Realized P&L,Unrealized P&L\nNIFTY26D1526000CE,100,50\n'));
  assert.deepEqual([r2.symbols.NIFTY26D1526000CE, r2.asOf], [150, '2026-12-14']);
});
test('ledger sums daily m2m per contract, lets Console override, groups by expiry and flags thin captures', () => {
  const now = eng.ist(Date.UTC(2026, 11, 16, 5, 0)); // 16 Dec 10:30 IST
  const ms = (d, h, m) => Date.UTC(+d.slice(0, 4), +d.slice(5, 7) - 1, +d.slice(8, 10), h, m);
  const days = {
    '2026-12-14': { capturedMs: ms('2026-12-14', 10, 0), rows: [{ s: 'NIFTY26D1525800CE', m: -1000, q: -65 }, { s: 'NIFTY26D2225800CE', m: 400, q: -65 }] },
    '2026-12-15': { capturedMs: ms('2026-12-15', 9, 30), rows: [{ s: 'NIFTY26D1525800CE', m: 3000, q: 0 }] },
  };
  let l = eng.pnlLedger(days, {}, [], now);
  assert.deepEqual(l.map(e => [e.expiry, e.pnl, e.done, e.open, e.thin]), [['2026-12-15', 2000, true, 0, 1], ['2026-12-22', 400, false, 1, 0]]);
  l = eng.pnlLedger(days, { NIFTY26D1525800CE: 2500 }, [], now, '2026-12-15'); // report covers the whole expiry
  assert.deepEqual([l[0].pnl, l[0].console, l[0].thin], [2500, 1, 0]);
  l = eng.pnlLedger(days, { NIFTY26D1525800CE: 2500 }, [], now, '2026-12-14'); // report ended the day before expiry: expiry-day m2m is added
  assert.deepEqual([l[0].pnl, l[0].console], [5500, 0]);
  const m = eng.pnlLedger({ '2026-12-29': { capturedMs: ms('2026-12-29', 9, 55), rows: [{ s: 'BANKNIFTY26DEC60000CE', m: 700, q: 0 }, { s: 'NIFTY26DECFUT', m: -200, q: 0 }] } }, {}, [], eng.ist(Date.UTC(2026, 11, 30)));
  assert.deepEqual(m.map(e => [e.name, e.weekly, e.expiry, e.pnl]), [['BANKNIFTY', false, '2026-12-29', 700], ['NIFTY', false, '2026-12-29', -200]]);
});

test('band50 is the 68% band scaled by 0.6745 around its centre', () => {
  const b = eng.band50([24900, 25100]);
  assert.ok(Math.abs(b[0] - (25000 - 100 * 0.6745)) < 1e-9 && Math.abs(b[1] - (25000 + 100 * 0.6745)) < 1e-9);
  assert.equal(eng.band50(null), null);
});

test('monthly2 (next month) appears in the last 7 days before the current monthly', () => {
  const all = ['2026-12-29', '2027-01-27', '2027-02-24'], at = d => eng.pickContracts(all, eng.ist(Date.parse(d + 'T05:00:00Z'))).monthly2;
  assert.equal(at('2026-12-21'), null);
  assert.equal(at('2026-12-22'), '2027-01-27');
  assert.equal(at('2026-12-29'), '2027-01-27'); // expiry day itself
  assert.equal(at('2026-12-30'), null); // Jan is now the monthly; Feb is 28 days out
  assert.equal(at('2027-01-20'), '2027-02-24');
});
