"""쉬는 돈 자동 운용 — TIGER 머니마켓액티브(0043B0) (2026-12-17 인선: "RP가 자동화되면 좋은데" → "tiger로 해줘요, 머지하고요").

RP 는 키움 API 로 주문할 수 없어서, 주식처럼 주문되는 머니마켓 ETF 로 대신한다. 실전(미국 ETF 구성)에서만 쓴다.
- 쉬는 돈 = CAPE 가 막는 동안 사지 않는 QLD·QQQM 몫 + TQQQ 몫 중 공포 매수용 25%를 뺀 나머지 + 금 칸 중 아직 차례가 안 온 몫(12-18, fa_real.rp_room)
  + 칸 돈이 1주 값에 못 미쳐 아직 못 사는 칸(작은 계좌의 SCHD·버크셔B·QQQM·커버드콜, 12-18 "1번 방법으로 해요").
- 사기: 기준선보다 6% 넘게 위일 때만. 5~6% 에서는 보통 5일 안에 되팔게 돼 수수료(왕복 약 0.03% = 이자 3일치)를 못 건진다.
- 팔기: 기준선 5% 안(1990~2026 실측: 쓰게 되기 2거래일 이상 전) · 또는 곧 쓸 돈이 모자랄 때 그만큼.
- 낮(09:05~14:50)에 따로 돈다 — 마감 실행(15:19)은 금 주문만으로 시간이 빠듯하다. 여러 번 돌아도 할 일이 없으면 아무것도 안 한다.
- 장부: 칸(Sleeve)이 아니라 '칸 현금이 잠깐 가 있는 곳'. 매매기록에는 남기고 칸 장부(build_ledger)는 모르는 종목이라 건너뛴다.
"""
from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

CODE, NAME = "0043B0", "TIGER 머니마켓액티브(0043B0)"
KST = timezone(timedelta(hours=9))
BUY_OVER, SELL_OVER = .06, .05
BUFFER_MIN, BUFFER_RATE = 10_000, .02      # 곧 쓸 돈에 더해 남겨 둘 여유(환율 흔들림)
WINDOW = ((9, 5), (14, 50))
# 달러(미국 ETF 를 판 돈)는 SGOV 로. 원화를 일부러 바꾸지는 않는다 — 수수료가 이자보다 크다(12-17 계산)
USD_CODE, USD_NAME, USD_EXCG = "SGOV", "SGOV", "NY"      # NYSE Arca 는 키움에서 NY
NY = ZoneInfo("America/New_York")
FEE_GUESS, US_MARGIN = .0025, .011                         # 실제 수수료를 못 읽었을 때(비싼 쪽) · 주문 여유


def over_line(cape: dict | None) -> float | None:
    c = cape or {}
    return c["cape"] / c["line"] - 1 if c.get("cape") and c.get("line") else None


def in_window(now: datetime) -> bool:
    return now.weekday() < 5 and WINDOW[0] <= (now.hour, now.minute) <= WINDOW[1]


def in_us_window(now: datetime) -> bool:
    """뉴욕 10:00 ~ 마감 1시간 전(조기 폐장일은 12시까지)."""
    from us_market_calendar import nyse_close_hour
    n = now.astimezone(NY)
    return n.weekday() < 5 and 10 <= n.hour < nyse_close_hour(n.date()) - 1


def decide(cash: float, need_now: float, need_all: float, over: float | None, price: float, held: int, today: date,
           always: float = 0.0) -> tuple[str, int, str]:
    """(buy·sell·hold, 수량, 이유). need_now = 쉬는 칸을 뺀 '곧 쓸 돈', need_all = CAPE 가 풀리면 쓸 돈까지.
    always = CAPE 와 상관없이 당분간 안 쓰는 돈(금 칸 다음 차례 몫 · 1주 값이 모자란 칸, 12-18) — need_all 에 들어 있지 않다."""
    if over is None:
        return "hold", 0, "기준선을 못 읽어 그대로 둠"
    if price <= 0:
        return "hold", 0, "호가 없음(장이 안 열림)"
    buf = max(BUFFER_MIN, BUFFER_RATE * need_now)
    if today.month == 12 and today.day >= 28:      # 연말 비중 맞추기 전에는 현금으로(금 칸 몫까지)
        n = min(held, max(0, math.ceil((need_all + always + buf - cash) / price)))
        return ("sell", n, "연말 비중 맞추기 전에 현금으로") if n else ("hold", 0, "쉬는 돈 없음")
    rest = lambda: math.floor((cash - need_all - buf) / price) if always > 0 else 0   # 늘 쉬는 돈(금 칸·1주 못 사는 칸)만큼 더 사기
    if over <= SELL_OVER:
        n = min(held, max(0, math.ceil((need_all + buf - cash) / price)))
        if n:
            return "sell", n, "곧 쓸 수 있어 미리 팖"
        return ("buy", rest(), "금 칸·1주 못 사는 칸 쉬는 돈") if rest() >= 1 else ("hold", 0, "쉬는 돈 없음")
    if cash < need_now and held:
        return "sell", min(held, math.ceil((need_now + buf - cash) / price)), "곧 쓸 돈을 채움"
    if over <= BUY_OVER:
        return ("buy", rest(), "금 칸·1주 못 사는 칸 쉬는 돈") if rest() >= 1 else ("hold", 0, "쓸 때가 멀지 않아 새로 사지 않음")
    n = math.floor((cash - need_now - buf) / price)
    return ("buy", n, "쉬는 돈") if n >= 1 else ("hold", 0, "1주 살 만큼 남는 돈이 없음")


def ledger(trades: list[dict], name: str = NAME) -> dict:
    """매매기록 → 지금 수량·원가·판 이익(TIGER 는 원, SGOV 는 달러)."""
    qty = cost = realized = 0.0
    for t in trades:
        if t["ticker"] != name or t["action"] not in ("buy", "sell"):
            continue
        q, px = float(t["quantity"]), float(t["price"])
        if t["action"] == "buy":
            qty += q; cost += q * px
        else:
            c = cost * min(1.0, q / qty) if qty > 0 else 0.0
            realized += q * px - c; cost -= c; qty -= q
    return {"name": name, "tk": f"{CODE}.KS" if name == NAME else USD_CODE, "qty": round(qty, 6), "cost": round(cost, 2), "realized": round(realized, 2)}


def _num(v) -> float:
    try:
        return float(str(v or "0").replace(",", "") or 0)
    except ValueError:
        return 0.0


INCOME = re.compile("이자|이용료|배당|분배")


def income(rows: list[dict], rp_have: float | None) -> list[dict]:
    """키움 거래내역(kt00015)에서 실제로 들어온 이자·배당. [{date, name, krw, usd}]
    RP 이자는 이름에 기대지 않고 '지금 RP + 판 돈 − 산 돈'으로 센다(못 읽었으면 이번엔 안 셈)."""
    out, rp_in, rp_out, rp_day = [], 0.0, 0.0, ""
    for r in rows:
        stk, io = str(r.get("stk_nm") or ""), str(r.get("io_tp_nm") or "")
        amt, d = abs(_num(r.get("exct_amt"))), str(r.get("trde_dt") or "")
        day = f"{d[:4]}-{d[4:6]}-{d[6:8]}"
        if "RP" in stk.upper():
            if "매수" in io:
                rp_in += amt
            else:
                rp_out += amt; rp_day = day
            continue
        text = " ".join(str(r.get(k) or "") for k in ("rmrk_nm", "trde_kind_nm"))
        if not INCOME.search(text) or "출" in io:
            continue
        usd = abs(_num(r.get("fc_exct_amt"))) if str(r.get("crnc_cd") or "KRW") == "USD" else 0.0
        if usd or amt:
            out.append({"date": day, "name": " ".join(x for x in (stk, str(r.get("rmrk_nm") or "").strip()) if x), "krw": 0.0 if usd else amt, "usd": usd})
    if rp_have is not None and rp_in and rp_have + rp_out - rp_in >= 1:
        out.append({"date": rp_day or datetime.now(KST).date().isoformat(), "name": "RP 이자", "krw": round(rp_have + rp_out - rp_in), "usd": 0.0})
    return out


def history(mode: str, start: str, today: date) -> list[dict]:
    """시작일부터 오늘까지 거래내역. 한 번에 주는 줄 수가 정해져 있어 달마다 끊어 읽는다."""
    import kiwoom_client as K
    rows, a = [], date.fromisoformat(start)
    while a <= today:
        b = min(today, (a.replace(day=1) + timedelta(days=32)).replace(day=1) - timedelta(days=1))
        rows += K.get_account_history(f"{a:%Y%m%d}", f"{b:%Y%m%d}", mode=mode)
        a = b + timedelta(days=1)
    return rows


def us_fee_rate(rows: list[dict]) -> float | None:
    """키움이 실제로 뗀 미국 주식 수수료율(거래내역의 달러 매매 줄). 아직 매매가 없거나 칸이 비면 None."""
    amt = fee = 0.0
    for r in rows:
        a, c = abs(_num(r.get("fc_trde_amt"))), abs(_num(r.get("fc_cmsn")))
        if str(r.get("crnc_cd") or "") == "USD" and "매" in str(r.get("io_tp_nm") or "") and a > 0 and c > 0:
            amt += a; fee += c
    return fee / amt if amt else None


def sgov_yield() -> float:
    """SGOV 최근 3개월 총수익(분배금 포함) 연환산."""
    import requests
    r = requests.get("https://query1.finance.yahoo.com/v8/finance/chart/SGOV", params={"range": "6mo", "interval": "1d"},
                     headers={"User-Agent": "Mozilla/5.0"}, timeout=20).json()["chart"]["result"][0]
    a = [(t, p) for t, p in zip(r["timestamp"], r["indicators"]["adjclose"][0]["adjclose"]) if p]
    b = [x for x in a if x[0] <= a[-1][0] - 91 * 86400][-1]
    return (a[-1][1] / b[1] - 1) * 365 * 86400 / (a[-1][0] - b[0])


# 1990~2026 실측: CAPE 가 기준선보다 이만큼 위일 때, 그 돈을 쓸 때(5% 안)까지 걸린 날수의 중간값
WAIT_DAYS = ((.25, 400), (.15, 256), (.10, 82), (.07, 48))


def wait_days(over: float) -> int:
    return next((d for lo, d in WAIT_DAYS if over > lo), 0)


def breakeven_days(fee: float, y: float) -> int:
    """사고팔 때 내는 수수료를 이자(분배금 15% 원천징수 뒤)로 메우는 날수."""
    return max(1, math.ceil(2 * fee / (y * .85) * 365)) if y > 0 else 10**6


def decide_usd(usd: float, short: float, over: float | None, price: float, held: int, be: int, today: date) -> tuple[str, int, str]:
    """달러 → SGOV. usd = 미국 ETF 를 판 진짜 달러, short = 원화만으로 모자라 곧 달러로 채워야 할 돈, be = 손익분기 날수.
    보통 손익분기의 두 배 넘게 쉴 만큼 쓸 때가 멀어야 산다(수수료를 확실히 넘기게)."""
    if over is None:
        return "hold", 0, "기준선을 못 읽어 그대로 둠"
    if price <= 0:
        return "hold", 0, "호가 없음(장이 안 열림)"
    if over <= SELL_OVER or (today.month == 12 and today.day >= 28):
        return ("sell", held, "곧 쓸 수 있어 미리 팖") if held else ("hold", 0, "쉬는 달러 없음")
    if short > usd and held:
        return "sell", min(held, math.ceil((short - usd) * 1.02 / price)), "곧 쓸 돈을 채움"
    if wait_days(over) < 2 * be:
        return "hold", 0, f"쉴 날({wait_days(over)}일쯤)이 짧아 수수료가 더 큼(본전 {be}일)"
    n = math.floor((usd - max(0.0, short)) * (1 - US_MARGIN) / price)
    return ("buy", n, "쉬는 달러") if n >= 1 else ("hold", 0, "1주 살 만큼 남는 달러가 없음")


def holding_qty(mode: str) -> int:
    import kiwoom_client as K
    for h in K.get_domestic_holdings(mode=mode).get("acnt_evlt_remn_indv_tot", []):
        if str(h["stk_cd"]).lstrip("A") == CODE:
            return int(h["rmnd_qty"])
    return 0


def run(M, mode: str, label: str, live: bool, cash: float | None, now: datetime | None = None) -> int:
    """낮 실행 한 번. 실제로 사거나 판 주 수를 돌려준다. 못 읽은 값이 하나라도 있으면 주문하지 않는다."""
    import fa_real
    import kiwoom_client as K
    import live_book
    from auto_trade_loop_kiwoom import abs_price
    now = now or datetime.now(KST)
    say = lambda s: print(f"-> {label} {s}")
    if live and not (in_window(now) and live_book._is_open(now.date())):
        print(f"(쉬는 돈: 낮 실행 시간이 아님 {now:%m-%d %H:%M} — 주문 안 함)")
        return 0
    if cash is None:
        print("(쉬는 돈: 계좌 원화를 못 읽어 쉼)")
        return 0
    cfg = M.resolve_capital(M.load_config()); trades = M.fetch_v2_trades()
    pos = M.build_ledger(cfg, trades)
    cape = M.cape_block()
    room = fa_real.rp_room(pos, float(cfg["fx"]), cash, cfg, now.date(), fa_real.rp_waiting(cape), prices=fa_real.lot_prices(M))
    held, booked = holding_qty(mode), ledger(trades)["qty"]
    if held != booked:
        say(f"{NAME} 계좌 {held}주와 장부 {booked:.0f}주가 달라 주문을 멈춤 — 확인이 필요해요")
        return 0
    ob = K.get_domestic_orderbook(CODE, mode=mode)
    ask, bid = (int(abs_price(ob.get(k) or "0")) for k in ("sel_fpr_bid", "buy_fpr_bid"))
    side, n, note = decide(cash, room["need"], room["need"] + room["wait"], over_line(cape), float(ask or bid), held, now.date(),
                           always=room.get("gold_wait", 0) + room.get("lot_wait", 0))
    print(f"(쉬는 돈: 계좌 원화 {cash:,.0f} · 곧 쓸 돈 {room['need']:,} · 쉬는 몫 {room['wait']:,} · 금 칸 쉬는 몫 {room.get('gold_wait', 0):,}"
          f" · 1주 값이 모자라 쉬는 몫 {room.get('lot_wait', 0):,}"
          f" · {NAME} {held}주 · 1주 {ask or bid:,}원 → {side} {n}주, {note})")
    if side == "hold" or n < 1:
        return 0
    if not live:
        print(f"(미리보기라 주문하지 않음: {side} {n}주)")
        return 0
    return execute(side, n, cfg["account"], mode, say, note)


def run_us(M, mode: str, label: str, live: bool, acct: dict, buying_power: float | None, now: datetime | None = None) -> int:
    """미국 정규장 낮 실행 한 번(12-17 인선 "이 모든 것은 자동으로 해줘요. 또다시 물어보지 말고요"). 실제로 사거나 판 주 수."""
    import fa_real
    import kiwoom_client as K
    from auto_trade_loop_kiwoom import _overseas_holding
    now = now or datetime.now(KST)
    say = lambda s: print(f"-> {label} {s}")
    if live and not in_us_window(now):
        print("(쉬는 달러: 미국 장 낮 시간이 아님 — 주문 안 함)")
        return 0
    if not live:   # 미리보기: 달러가 없을 때도 종목 코드·조회가 통하는지 본다
        try:
            q = K.get_overseas_orderbook(USD_CODE, exchange=USD_EXCG, mode=mode)
            print(f"(SGOV 조회: {q.get('return_msg')} · 매도 {q.get('sel_1bid')} · 매수 {q.get('buy_1bid')} · 보유 {_overseas_holding(USD_CODE, USD_EXCG)})")
        except Exception as exc:  # noqa: BLE001
            print(f"(SGOV 조회 안 됨: {fa_real.why(exc)})")
    krw = fa_real.real_krw(acct, buying_power)
    if acct.get("usd") is None or krw is None:
        print("(쉬는 달러: 계좌 잔고를 못 읽어 쉼)")
        return 0
    cfg = M.resolve_capital(M.load_config()); trades = M.fetch_v2_trades()
    fx, today = float(cfg["fx"]), now.astimezone(NY).date()
    rows = history(mode, cfg["start_date"], now.date())
    book = ledger(trades, USD_NAME)
    # 쓸 수 있는 달러 = 계좌 달러와 장부 달러(판 돈 + 배당 − SGOV 산 돈) 중 작은 쪽. 따로 넣은 달러는 건드리지 않는다
    own = fa_real.real_usd(M, cfg, trades) + sum(x["usd"] for x in income(rows, None)) + book["realized"] - book["cost"]
    usd = max(0.0, min(float(acct["usd"]), own))
    h = _overseas_holding(USD_CODE, USD_EXCG)
    held = h["qty"] if h else 0
    if held != book["qty"]:
        say(f"{USD_NAME} 계좌 {held}주와 장부 {book['qty']:.0f}주가 달라 주문을 멈춤 — 확인이 필요해요")
        return 0
    if usd < 50 and not held:
        print(f"(쉬는 달러: ${usd:,.2f} — 살 만큼 없음)")
        return 0
    cape = M.cape_block()
    room = fa_real.rp_room(M.build_ledger(cfg, trades), fx, krw, cfg, now.date(), fa_real.rp_waiting(cape), prices=fa_real.lot_prices(M))
    short = max(0.0, (room["need"] - krw) / fx)
    fee = us_fee_rate(rows)
    be = breakeven_days(fee if fee is not None else FEE_GUESS, sgov_yield())
    ob = K.get_overseas_orderbook(USD_CODE, exchange=USD_EXCG, mode=mode)
    ask, bid = (abs(_num(ob.get(k))) for k in ("sel_1bid", "buy_1bid"))
    side, n, note = decide_usd(usd, short, over_line(cape), ask or bid, held, be, today)
    print(f"(쉬는 달러: ${usd:,.2f} · 곧 채울 돈 ${short:,.2f} · {USD_NAME} {held}주 · 1주 ${ask or bid:,.2f} · "
          f"수수료 {'%.3f%%' % (fee * 100) if fee is not None else '아직 모름(0.25%로 계산)'} → {side} {n}주, {note})")
    if side == "hold" or n < 1:
        return 0
    if not live:
        print(f"(미리보기라 주문하지 않음: {side} {n}주)")
        return 0
    return execute_us(side, n, cfg["account"], mode, say, note)


def _settle(ch, qty: int, side: str, before: int, held) -> tuple[int, Exception | None]:
    """주문을 돌리고 '계좌 수량이 실제로 바뀐 만큼'을 센다. 오류여도 체결됐을 수 있어 계좌로 센다."""
    import time
    err = None
    try:
        ch.run()
    except Exception as exc:  # noqa: BLE001
        err = exc
    n = 0
    for _ in range(6):
        time.sleep(3)
        n = min(qty, max(0, (held() - before) * (1 if side == "buy" else -1)))
        if n >= max(ch.filled_qty, 1) and err is None:
            break
    return n, err


def _failed(name: str, err: Exception | None, say) -> int:
    say(f"{name} 주문이 체결되지 않음" + (f" — {type(err).__name__}" if err else ""))
    if err:
        print(f"  이유: {str(err)[:200]}")
    return 0


def execute_us(side: str, qty: int, account: str, mode: str, say, note: str) -> int:
    import fill_price
    import kiwoom_client as K
    from auto_trade_loop_kiwoom import KiwoomOverseasChaseOrder, _overseas_holding
    from cooldown import log_trade
    if K.get_overseas_unfilled_orders(stk_cd=USD_CODE, stex_tp=USD_EXCG, mode=mode).get("result_list"):
        print("  걸려 있는 주문이 있어 이번엔 쉼")
        return 0
    hold = lambda: _overseas_holding(USD_CODE, USD_EXCG)
    count = lambda: (hold() or {}).get("qty", 0)
    h0 = hold(); before = h0["qty"] if h0 else 0
    ch = KiwoomOverseasChaseOrder(side, qty, max_reprices=10, max_seconds=120.0, poll_interval=3.0,
                                  qty_before=before, ticker=USD_CODE, exchange=USD_EXCG)
    n, err = _settle(ch, qty, side, before, count)
    if n <= 0:
        return _failed(USD_NAME, err, say)
    px = (fill_price.safe(fill_price.from_holding_delta, h0, hold(), n) if side == "buy" else None) or float((ch.order or {}).get("price") or 0)
    log_trade(ticker=USD_NAME, action=side, quantity=n, price=round(px, 4), memo=f"쉬는 달러 자동 운용 — {note}", account=account)
    print(f"매매기록 저장 완료: {account} {side} {USD_NAME} {n}주")
    say(f"{USD_NAME} {n}주를 {'샀어요' if side == 'buy' else '팔았어요'} (1주 ${px:,.2f}, 약 ${n * px:,.2f}) — 이자 받으며 기다리는 달러")
    return n


# 12-28: 모의는 수천 주라 90초로는 200~350주씩만 팔렸다(연말 비중 맞추기 전에 못 끝냄) → 모의만 더 오래 따라간다. 실전은 그대로 90초
MOCK_CHASE = {"max_reprices": 40, "max_seconds": 480.0}


def execute(side: str, qty: int, account: str, mode: str, say, note: str) -> int:
    """지정가로 주문하고 '계좌 수량이 실제로 바뀐 만큼'만 기록한다. 다 안 되면 남은 주문은 취소하고 다음 실행에 다시."""
    import fill_price
    import kiwoom_client as K
    from auto_trade_loop_kiwoom import KiwoomChaseOrder
    from cooldown import log_trade
    if K.get_domestic_unfilled_orders(stk_cd=CODE, mode=mode).get("oso"):
        print("  걸려 있는 주문이 있어 이번엔 쉼")
        return 0
    before = holding_qty(mode)
    ch = KiwoomChaseOrder(CODE, side, qty, **(MOCK_CHASE if mode == MOCK_KIWOOM_MODE else {"max_reprices": 10, "max_seconds": 90.0}), poll_interval=3.0)
    n, err = _settle(ch, qty, side, before, lambda: holding_qty(mode))
    if n <= 0:
        return _failed(NAME, err, say)
    ref = float((ch.order or {}).get("price") or 0)
    px = fill_price.safe(fill_price.kiwoom_domestic, CODE, getattr(ch, "order_nos", [])) or ref
    log_trade(ticker=NAME, action=side, quantity=n, price=round(px, 4), memo=f"쉬는 돈 자동 운용 — {note}", account=account)
    print(f"매매기록 저장 완료: {account} {side} {NAME} {n}주")
    say(f"{NAME} {n}주를 {'샀어요' if side == 'buy' else '팔았어요'} (1주 {px:,.0f}원, 약 {n * px:,.0f}원) — 이자 받으며 기다리는 돈")
    return n


# ── FA System 모의 두 계좌(한투 v2 · 키움 국내포트) ─────────────────────────────
# 2026-12-18 인선("FA system도 같은 방식 적용해주고, 일관되게 하나로 통일해 줘요" → "모의도 실전처럼 실제 매매"):
# 무엇이 쉬는 돈인지(fa_real.rp_room — CAPE 로 기다리는 칸 · TQQQ 공포 매수 25% 남김 · 금 칸 다음 차례 · 1주 값이 모자란 칸)와
# 언제 사고파는지(decide · decide_usd)는 실전과 같은 함수를 그대로 쓰고, 주문만 그 계좌의 증권사로 낸다.
# 다른 점 두 가지(계좌 구조가 달라서):
#  - 실전은 달러 칸도 원화로 산다(통합증거금). 모의는 원화 칸·달러 칸 돈이 따로 있어 통화별로 센다(원화 → 머니마켓, 달러 → SGOV).
#  - 한투 모의 계좌엔 전략 밖 원화(약 4.85억)도 있어 '쓸 수 있는 돈'은 계좌 잔고가 아니라 장부 칸 현금 − 이미 맡긴 돈(산 값).
# 맡긴 돈은 실제 시세로 벌고, 추정 이자(estimate_interest)는 맡기지 않은 나머지 현금에만 붙는다(이중 계산 없음).
KIS_USD_EXCG = "NYSE"          # SGOV — 한투에서는 NYSE 로 잡힌다(12-18 실측: AMEX·NASD 는 값 없음, QLD·SCHD 의 AMEX 와 다름)
MOCK_KIWOOM_MODE = "demo"


def _mock_engine(broker: str):
    if broker == "kis":
        import fabot_v2 as M
        cfg, trades = M.resolve_capital(M.load_config()), M.fetch_v2_trades()
        return M, M.V2_ACCOUNT, cfg, trades
    import fabot_kr as M
    return M, M.ACCOUNT, M.load_config(), M.fetch_trades()


def mock_pool(pos: dict, cfg: dict, trades: list[dict], currency: str, today: date, waiting: bool, prices: dict) -> tuple[float, dict, dict]:
    """한 통화의 (쓸 수 있는 돈, 쉬는 돈 계산, 맡긴 것 장부). 실전과 같은 fa_real.rp_room 을 그 통화 칸에만 돌린다."""
    import fa_real
    name = USD_NAME if currency == "USD" else NAME
    book = ledger(trades, name)
    sub = {k: p for k, p in pos.items() if p.sleeve.currency == currency}
    cash = sum(p.cash for p in sub.values()) - book["cost"] + book["realized"]   # 장부 칸 현금 − 맡긴 돈 + 맡겨서 번 돈
    room = fa_real.rp_room(sub, 1.0, cash, cfg, today, waiting, prices=prices,
                           usd_mult=1 + US_MARGIN if currency == "USD" else 1.0)
    return cash, room, book


def _kis_mm_held() -> int:
    import live_order_executor as L
    return int((L.get_holding(CODE) or {}).get("qty", 0))


def _kis_sgov_held() -> int:
    import overseas_order_executor as O
    return int((O.get_overseas_holding(USD_CODE, KIS_USD_EXCG) or {}).get("qty", 0))


def run_mock(broker: str, live: bool, now: datetime | None = None, market: str | None = None) -> int:
    """FA System 모의 계좌 한 번. broker = kis(한투 v2) | kiwoom(키움 국내포트). 실제로 사거나 판 주 수."""
    import fa_real
    import fabot_v2 as V
    import live_book
    now = now or datetime.now(KST)
    M, acct, cfg, trades = _mock_engine(broker)
    say = lambda s: print(f"-> {acct} {s}")
    kr = market == "kr" if market else in_window(now) and live_book._is_open(now.date())
    us = broker == "kis" and (market == "us" if market else in_us_window(now))
    if not (kr or us):
        print(f"(쉬는 돈 {acct}: 낮 실행 시간이 아님 {now:%m-%d %H:%M} — 주문 안 함)")
        return 0
    pos = M.build_ledger(cfg, trades)
    cape = V.cape_block()
    over, waiting, prices = over_line(cape), fa_real.rp_waiting(cape), fa_real.lot_prices(M)
    today = now.date()
    done = 0
    if kr:
        cash, room, book = mock_pool(pos, cfg, trades, "KRW", today, waiting, prices)
        held = _kis_mm_held() if broker == "kis" else holding_qty(MOCK_KIWOOM_MODE)
        if held != book["qty"]:
            say(f"{NAME} 계좌 {held}주와 장부 {book['qty']:.0f}주가 달라 주문을 멈춤 — 확인이 필요해요")
            return done
        if broker == "kis":
            import live_order_executor as L
            ask = int(float(L._get_asking_price(CODE).get("askp1") or 0))
        else:
            import kiwoom_client as K
            from auto_trade_loop_kiwoom import abs_price
            ask = int(abs_price(K.get_domestic_orderbook(CODE, mode=MOCK_KIWOOM_MODE).get("sel_fpr_bid") or "0"))
        always = room.get("gold_wait", 0) + room.get("lot_wait", 0)
        side, n, note = decide(cash, room["need"], room["need"] + room["wait"], over, float(ask), held, today, always=always)
        print(f"(쉬는 돈 {acct}: 장부 원화 {cash:,.0f} · 곧 쓸 돈 {room['need']:,} · 쉬는 몫 {room['wait']:,} · 금 칸 쉬는 몫 {room.get('gold_wait', 0):,}"
              f" · 1주 값이 모자라 쉬는 몫 {room.get('lot_wait', 0):,} · {NAME} {held}주 · 1주 {ask:,}원 → {side} {n}주, {note})")
        if side != "hold" and n >= 1:
            if not live:
                print(f"(미리보기라 주문하지 않음: {side} {n}주)")
            elif broker == "kis":
                done += execute_kis(side, n, acct, say, note)
            else:
                done += execute(side, n, acct, MOCK_KIWOOM_MODE, say, note)
    if us:
        import overseas_order_executor as O
        usd, room, book = mock_pool(pos, cfg, trades, "USD", today, waiting, prices)
        held = _kis_sgov_held()
        if held != book["qty"]:
            say(f"{USD_NAME} 계좌 {held}주와 장부 {book['qty']:.0f}주가 달라 주문을 멈춤 — 확인이 필요해요")
            return done
        ob = O._get_asking_price(USD_CODE, KIS_USD_EXCG)
        ask, bid = float(ob.get("pask1") or 0), float(ob.get("pbid1") or 0)
        if not live:   # 미리보기: 장이 닫혀 호가가 0이어도 종목 코드·거래소가 맞는지 마지막 값으로 본다
            V.KIS_EXCG.setdefault(USD_CODE, KIS_USD_EXCG)
            try:
                print(f"(SGOV 한투 조회: 마지막 값 ${M.kis_us_price(USD_CODE):,.2f} · 보유 {held}주)")
            except Exception as exc:  # noqa: BLE001
                print(f"(SGOV 한투 조회 안 됨: {fa_real.why(exc)})")
        be = breakeven_days(FEE_GUESS, sgov_yield())
        side, n, note = decide_usd(usd, room["need"], over, ask or bid, held, be, today)
        print(f"(쉬는 달러 {acct}: 장부 달러 ${usd:,.2f} · 곧 쓸 돈 ${room['need']:,} · 쉬는 몫 ${room['wait']:,} · 1주 값이 모자라 쉬는 몫 ${room.get('lot_wait', 0):,}"
              f" · {USD_NAME} {held}주 · 1주 ${ask or bid:,.2f} → {side} {n}주, {note})")
        if side != "hold" and n >= 1:
            if not live:
                print(f"(미리보기라 주문하지 않음: {side} {n}주)")
            else:
                done += execute_kis_us(side, n, acct, say, note)
    return done


def _count_fill(ch, qty: int, side: str, before: int, held, err) -> int:
    import time
    n = 0
    for _ in range(6):
        time.sleep(3)
        n = min(qty, max(0, (held() - before) * (1 if side == "buy" else -1)))
        if n >= max(ch.filled_qty, 1) and err is None:
            break
    return n


def execute_kis(side: str, qty: int, account: str, say, note: str) -> int:
    """한투(모의) 국내 — 호가 추격(남으면 취소) 뒤 '계좌 수량이 실제로 바뀐 만큼'만 기록."""
    import asyncio
    import fill_price
    import live_order_executor as L
    from cooldown import log_trade
    before = _kis_mm_held()
    ch = L.ChaseOrder(CODE, side, qty, **MOCK_CHASE)
    err = None
    try:
        asyncio.run(ch.run())
    except Exception as exc:  # noqa: BLE001
        err = exc
    n = _count_fill(ch, qty, side, before, _kis_mm_held, err)
    if n <= 0:
        return _failed(NAME, err, say)
    nos = getattr(ch, "order_nos", None) or ([ch.order["odno"]] if ch.order else [])
    px = fill_price.safe(fill_price.kis_domestic, CODE, nos) or float((ch.order or {}).get("price") or 0)
    log_trade(ticker=NAME, action=side, quantity=n, price=round(px, 4), memo=f"쉬는 돈 자동 운용 — {note}", account=account)
    print(f"매매기록 저장 완료: {account} {side} {NAME} {n}주")
    say(f"{NAME} {n}주를 {'샀어요' if side == 'buy' else '팔았어요'} (1주 {px:,.0f}원, 약 {n * px:,.0f}원) — 이자 받으며 기다리는 돈")
    return n


def execute_kis_us(side: str, qty: int, account: str, say, note: str) -> int:
    """한투(모의) 해외 SGOV."""
    import fill_price
    import overseas_order_executor as O
    from cooldown import log_trade
    hold = lambda: O.get_overseas_holding(USD_CODE, KIS_USD_EXCG)
    h0 = hold()
    before = int((h0 or {}).get("qty", 0))
    ch = O.OverseasChaseOrder(USD_CODE, KIS_USD_EXCG, side, qty, max_reprices=10, max_seconds=120.0, poll_interval=3.0)
    err = None
    try:
        ch.run()
    except Exception as exc:  # noqa: BLE001
        err = exc
    n = _count_fill(ch, qty, side, before, _kis_sgov_held, err)
    if n <= 0:
        return _failed(USD_NAME, err, say)
    nos = getattr(ch, "order_nos", None) or ([ch.order["odno"]] if ch.order else [])
    px = (fill_price.safe(fill_price.kis_overseas, USD_CODE, KIS_USD_EXCG, nos)
          or (fill_price.safe(fill_price.from_holding_delta, h0, hold(), n) if side == "buy" else None)
          or float((ch.order or {}).get("price") or 0))
    log_trade(ticker=USD_NAME, action=side, quantity=n, price=round(px, 4), memo=f"쉬는 달러 자동 운용 — {note}", account=account)
    print(f"매매기록 저장 완료: {account} {side} {USD_NAME} {n}주")
    say(f"{USD_NAME} {n}주를 {'샀어요' if side == 'buy' else '팔았어요'} (1주 ${px:,.2f}, 약 ${n * px:,.2f}) — 이자 받으며 기다리는 달러")
    return n


def main(argv: list[str] | None = None) -> int:
    """FA System 모의 계좌 낮 실행: python parking.py --mock kis|kiwoom [--live] [--market kr|us]"""
    import argparse
    import sys
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", choices=["kis", "kiwoom"], required=True)
    ap.add_argument("--live", action="store_true", help="주문을 낸다(없으면 미리보기)")
    ap.add_argument("--market", choices=["kr", "us"], help="실행 시간과 상관없이 이 시장으로 계산(미리보기용)")
    a = ap.parse_args(argv)
    try:
        run_mock(a.mock, a.live and not a.market, market=a.market)
    except Exception as exc:  # noqa: BLE001
        print(f"-> {a.mock} 쉬는 돈 오류로 중단 — {type(exc).__name__}: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
