"""Kite-style live terminal view of the screener: prices refresh from kite-cli, levels come from the daily scan.

Run:  python screener/screener.py --source kite-cli --symbols portfolios --no-fundamentals --terminal
Keys: s sort, f filter, r rescan (re-reads daily candles, rewrites the CSV), q quit.
Read-only: one `kite market ohlc` call per refresh, never an order.
"""
import datetime as dt, json, math, os, sys, time
from screener import kite_cli

SETUPS = ("BREAKOUT", "PRE-BREAKOUT", "PULLBACK")
SORTS = ("score", "rr", "chg", "to_entry")
FILTERS = ("all", "setups")
INDEX = "NSE:NIFTY 50"
GREEN, RED, YELLOW, CYAN, DIM, BOLD, OFF = "\x1b[32m", "\x1b[31m", "\x1b[33m", "\x1b[36m", "\x1b[2m", "\x1b[1m", "\x1b[0m"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def quotes(symbols, kite="kite"):
    """{symbol: (ltp, previous close)} for NSE symbols plus the Nifty 50 index, in one request."""
    q = kite_cli("market", "ohlc", INDEX, *[f"NSE:{s}" for s in symbols], kite=kite)
    return {k.split(":", 1)[1]: (v["last_price"], v["ohlc"]["close"]) for k, v in q.items()}


def status(setup, ltp, entry, stop, target):
    """What the live price means for the scan's plan."""
    if setup not in SETUPS or any(map(math.isnan, (entry, stop))):
        return ""
    if ltp <= stop:
        return "STOP HIT"
    if not math.isnan(target) and ltp >= target:
        return "TARGET HIT"
    if setup == "PRE-BREAKOUT":
        return "TRIGGERED" if ltp >= entry else ""
    return "AT ENTRY" if abs(ltp / entry - 1) <= 0.01 else ""


def rows(res, q, sort="score", filt="all"):
    out = []
    for sym, r in res.iterrows():
        if filt == "setups" and not (r["setup"] in SETUPS and r["rr"] >= 2):
            continue
        ltp, prev = q.get(sym, (r["close"], r["close"]))  # no quote: show the scan close, flat
        out.append(dict(sym=sym, ltp=ltp, chg=(ltp / prev - 1) * 100 if prev else 0.0, setup=r["setup"],
                        entry=r["entry"], stop=r["stop"], target=r["target"], rr=r["rr"], score=r["score"],
                        to_entry=(r["entry"] / ltp - 1) * 100 if not math.isnan(r["entry"]) else math.nan,
                        status=status(r["setup"], ltp, r["entry"], r["stop"], r["target"])))
    key = {"to_entry": lambda x: abs(x["to_entry"]) if not math.isnan(x["to_entry"]) else 1e9}.get(
        sort, lambda x: -x[sort] if not math.isnan(x[sort]) else 1e9)
    return sorted(out, key=key)


def save_dashboard(res, path, q=None):
    """Write the scan for the dashboard's Entry timing tab. With live quotes (terminal mode) the status uses them;
    otherwise it uses the scan close. Written to a temp file first, so a half-written file is never picked up."""
    now = dt.datetime.now(IST).isoformat(timespec="seconds")
    clean = lambda v: None if v is None or (isinstance(v, float) and math.isnan(v)) else round(float(v), 2)
    out = {"kind": "screener-scan", "scanned_at": res.attrs.get("scanned_at", now), "prices_at": now if q else res.attrs.get("scanned_at", now),
           "prices": "live" if q else "scan close",
           "rows": [dict(symbol=r["sym"], setup=r["setup"], status=r["status"], price=clean(r["ltp"]), entry=clean(r["entry"]),
                         stop=clean(r["stop"]), target=clean(r["target"]), rr=clean(r["rr"]), to_entry=clean(r["to_entry"]),
                         score=clean(r["score"])) for r in rows(res, q or {})]}
    with open(path + ".tmp", "w") as f:
        json.dump(out, f, indent=1)
    os.replace(path + ".tmp", path)


def frame(res, q, sort="score", filt="all", note="", color=True):
    """One screen as text (pure: tested without a terminal)."""
    c = (lambda code, s: f"{code}{s}{OFF}") if color else (lambda code, s: s)
    num = lambda v, w=9: f"{v:>{w},.2f}" if not math.isnan(v) else " " * (w - 1) + "-"
    now = dt.datetime.now(IST)
    live = now.weekday() < 5 and dt.time(9, 15) <= now.time() <= dt.time(15, 30)
    nl, np_ = q.get(INDEX.split(":", 1)[1], (math.nan, math.nan))
    nchg = (nl / np_ - 1) * 100 if np_ == np_ and np_ else math.nan
    head = f"NIFTY 50 {num(nl, 10).strip()}  " + (c(GREEN if nchg >= 0 else RED, f"{nchg:+.2f}%") if nchg == nchg else "")
    lines = [c(BOLD, "SCREENER TERMINAL") + f"   {head}   {now:%d %b %H:%M:%S} IST"
             + ("" if live else c(DIM, "   market closed: last traded prices")),
             c(DIM, f"{'SYMBOL':<12}{'LTP':>10}{'CHG%':>8}  {'SETUP':<13}{'ENTRY':>9}{'STOP':>9}{'TARGET':>9}"
                    f"{'R:R':>6}{'TO ENTRY':>10}  STATUS")]
    for r in rows(res, q, sort, filt):
        chg = c(GREEN if r["chg"] >= 0 else RED, f"{r['chg']:>+7.2f}%")
        setup = f"{r['setup']:<13}"
        if r["setup"] in SETUPS:
            setup = c(CYAN if r["rr"] >= 2 else DIM, setup)
        st = {"STOP HIT": RED, "TARGET HIT": GREEN}.get(r["status"], YELLOW)
        lines.append(f"{r['sym']:<12}{num(r['ltp'], 10)}{chg}  {setup}{num(r['entry'])}{num(r['stop'])}{num(r['target'])}"
                     f"{num(r['rr'], 6)}{'' if math.isnan(r['to_entry']) else format(r['to_entry'], '+9.1f') + '%':>10}"
                     f"  {c(BOLD + st, r['status']) if r['status'] else ''}")
    lines += ["", c(DIM, f"[s]ort: {sort}   [f]ilter: {filt}   [r]escan   [q]uit   {note}")]
    return "\n".join(lines)


def keys(timeout):
    """A key pressed within timeout seconds, else ''. Windows: msvcrt; elsewhere stdin in cbreak mode."""
    end = time.time() + timeout
    if os.name == "nt":
        import msvcrt
        while time.time() < end:
            if msvcrt.kbhit():
                return msvcrt.getwch().lower()
            time.sleep(0.05)
        return ""
    import select
    r, _, _ = select.select([sys.stdin], [], [], timeout)
    return sys.stdin.read(1).lower() if r else ""


def watch(res, rescan, every=15, kite="kite", dashboard=None):
    if os.name == "nt":
        os.system("")  # turns on ANSI colours in the Windows console
    cbreak = None
    if os.name != "nt" and sys.stdin.isatty():
        import termios, tty
        cbreak = termios.tcgetattr(sys.stdin)
        tty.setcbreak(sys.stdin)
    sort, filt, q, note, due = "score", "all", {}, "", 0
    try:
        while True:
            if time.time() >= due:  # sort/filter keys only redraw; prices refresh on the timer
                due = time.time() + every
                try:
                    q, note = quotes(list(res.index), kite), f"refresh every {every}s"
                    if dashboard:
                        save_dashboard(res, dashboard, q)
                except SystemExit as e:  # expired session mid-day: keep the last prices on screen
                    note = f"{str(e).splitlines()[0]} - showing last prices"
            sys.stdout.write("\x1b[H\x1b[2J" + frame(res, q, sort, filt, note) + "\n")
            sys.stdout.flush()
            k = keys(max(due - time.time(), 0.1))
            if k == "q":
                return
            if k == "s":
                sort = SORTS[(SORTS.index(sort) + 1) % len(SORTS)]
            elif k == "f":
                filt = FILTERS[(FILTERS.index(filt) + 1) % len(FILTERS)]
            elif k == "r":
                sys.stdout.write("\nRescanning daily candles...\n")
                sys.stdout.flush()
                new = rescan()
                res, due = (new if not new.empty else res), 0
    except KeyboardInterrupt:
        pass
    finally:
        if cbreak:
            termios.tcsetattr(sys.stdin, termios.TCSADRAIN, cbreak)
