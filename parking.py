"""쉬는 돈 자동 운용 — TIGER 머니마켓액티브(0043B0) (2026-12-17 인선: "RP가 자동화되면 좋은데" → "tiger로 해줘요, 머지하고요").

RP 는 키움 API 로 주문할 수 없어서, 주식처럼 주문되는 머니마켓 ETF 로 대신한다. 실전(미국 ETF 구성)에서만 쓴다.
- 쉬는 돈 = CAPE 가 막는 동안 사지 않는 QLD·QQQM 몫(fa_real.rp_room). TQQQ·금·배당 몫은 곧 쓸 수 있어 건드리지 않는다.
- 사기: 기준선보다 6% 넘게 위일 때만. 5~6% 에서는 보통 5일 안에 되팔게 돼 수수료(왕복 약 0.03% = 이자 3일치)를 못 건진다.
- 팔기: 기준선 5% 안(1990~2026 실측: 쓰게 되기 2거래일 이상 전) · 또는 곧 쓸 돈이 모자랄 때 그만큼.
- 낮(09:05~14:50)에 따로 돈다 — 마감 실행(15:19)은 금 주문만으로 시간이 빠듯하다. 여러 번 돌아도 할 일이 없으면 아무것도 안 한다.
- 장부: 칸(Sleeve)이 아니라 '칸 현금이 잠깐 가 있는 곳'. 매매기록에는 남기고 칸 장부(build_ledger)는 모르는 종목이라 건너뛴다.
"""
from __future__ import annotations

import math
import re
from datetime import date, datetime, timedelta, timezone

CODE, NAME = "0043B0", "TIGER 머니마켓액티브(0043B0)"
KST = timezone(timedelta(hours=9))
BUY_OVER, SELL_OVER = .06, .05
BUFFER_MIN, BUFFER_RATE = 10_000, .02      # 곧 쓸 돈에 더해 남겨 둘 여유(환율 흔들림)
WINDOW = ((9, 5), (14, 50))


def over_line(cape: dict | None) -> float | None:
    c = cape or {}
    return c["cape"] / c["line"] - 1 if c.get("cape") and c.get("line") else None


def in_window(now: datetime) -> bool:
    return now.weekday() < 5 and WINDOW[0] <= (now.hour, now.minute) <= WINDOW[1]


def decide(cash: float, need_now: float, need_all: float, over: float | None, price: float, held: int, today: date) -> tuple[str, int, str]:
    """(buy·sell·hold, 수량, 이유). need_now = 쉬는 칸을 뺀 '곧 쓸 돈', need_all = 전부."""
    if over is None:
        return "hold", 0, "기준선을 못 읽어 그대로 둠"
    if price <= 0:
        return "hold", 0, "호가 없음(장이 안 열림)"
    buf = max(BUFFER_MIN, BUFFER_RATE * need_now)
    year_end = today.month == 12 and today.day >= 28      # 연말 비중 맞추기 전에는 현금으로
    if over <= SELL_OVER or year_end:
        n = min(held, max(0, math.ceil((need_all + buf - cash) / price)))
        return ("sell", n, "곧 쓸 수 있어 미리 팖") if n else ("hold", 0, "쉬는 돈 없음")
    if cash < need_now and held:
        return "sell", min(held, math.ceil((need_now + buf - cash) / price)), "곧 쓸 돈을 채움"
    if over <= BUY_OVER:
        return "hold", 0, "쓸 때가 멀지 않아 새로 사지 않음"
    n = math.floor((cash - need_now - buf) / price)
    return ("buy", n, "쉬는 돈") if n >= 1 else ("hold", 0, "1주 살 만큼 남는 돈이 없음")


def ledger(trades: list[dict]) -> dict:
    """매매기록 → 지금 수량·원가·판 이익(원)."""
    qty = cost = realized = 0.0
    for t in trades:
        if t["ticker"] != NAME or t["action"] not in ("buy", "sell"):
            continue
        q, px = float(t["quantity"]), float(t["price"])
        if t["action"] == "buy":
            qty += q; cost += q * px
        else:
            c = cost * min(1.0, q / qty) if qty > 0 else 0.0
            realized += q * px - c; cost -= c; qty -= q
    return {"name": NAME, "tk": f"{CODE}.KS", "qty": round(qty, 6), "cost": round(cost, 2), "realized": round(realized, 2)}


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


def sgov_yield() -> tuple[float, float]:
    """(1주 값, 최근 3개월 총수익 연환산) — 분배금 포함."""
    import requests
    r = requests.get("https://query1.finance.yahoo.com/v8/finance/chart/SGOV", params={"range": "6mo", "interval": "1d"},
                     headers={"User-Agent": "Mozilla/5.0"}, timeout=20).json()["chart"]["result"][0]
    a = [(t, p) for t, p in zip(r["timestamp"], r["indicators"]["adjclose"][0]["adjclose"]) if p]
    b = [x for x in a if x[0] <= a[-1][0] - 91 * 86400][-1]
    return float(r["meta"]["regularMarketPrice"]), (a[-1][1] / b[1] - 1) * 365 * 86400 / (a[-1][0] - b[0])


def usd_notice(usd: float, fee: float | None, price: float, y: float) -> str | None:
    """12-17 인선("달러 생기면 그렇게 해줘요"): 미국 ETF 를 판 달러가 1주 넘게 생기면 SGOV 가 이득인지 계산해 알린다(주문은 안 함)."""
    if usd < price or y <= 0:
        return None
    net = y * .85                                             # 분배금 15% 원천징수 뒤
    days = lambda f: max(1, math.ceil(2 * f / net * 365))     # 사고팔 때 수수료를 이자로 메우는 날수
    head = f"💵 달러 ${usd:,.2f}가 생겼어요\nSGOV(미국 초단기 국채)는 지금 연 {y * 100:.2f}%, 세금 떼고 {net * 100:.2f}%예요. "
    if fee is None:
        return head + f"실제 수수료는 아직 못 읽었어요. 수수료가 0.07%면 {days(.0007)}일, 0.25%면 {days(.0025)}일 넘게 쉴 때 이득이에요."
    gain = usd * (net * 30 / 365 - 2 * fee)
    return head + f"키움이 실제로 뗀 수수료 {fee * 100:.3f}%로 계산하면 {days(fee)}일 넘게 쉴 때 이득이에요. 한 달 쉬면 약 ${abs(gain):,.2f} {'이득' if gain >= 0 else '손해'}예요."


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
    room = fa_real.rp_room(pos, float(cfg["fx"]), cash, cfg, now.date(), fa_real.rp_waiting(cape))
    held, booked = holding_qty(mode), ledger(trades)["qty"]
    if held != booked:
        say(f"{NAME} 계좌 {held}주와 장부 {booked:.0f}주가 달라 주문을 멈춤 — 확인이 필요해요")
        return 0
    ob = K.get_domestic_orderbook(CODE, mode=mode)
    ask, bid = (int(abs_price(ob.get(k) or "0")) for k in ("sel_fpr_bid", "buy_fpr_bid"))
    side, n, note = decide(cash, room["need"], room["need"] + room["wait"], over_line(cape), float(ask or bid), held, now.date())
    print(f"(쉬는 돈: 계좌 원화 {cash:,.0f} · 곧 쓸 돈 {room['need']:,} · 쉬는 몫 {room['wait']:,} · {NAME} {held}주 · 1주 {ask or bid:,}원 → {side} {n}주, {note})")
    if side == "hold" or n < 1:
        return 0
    if not live:
        print(f"(미리보기라 주문하지 않음: {side} {n}주)")
        return 0
    return execute(side, n, cfg["account"], mode, say, note)


def execute(side: str, qty: int, account: str, mode: str, say, note: str) -> int:
    """지정가로 주문하고 '계좌 수량이 실제로 바뀐 만큼'만 기록한다. 다 안 되면 남은 주문은 취소하고 다음 실행에 다시."""
    import time

    import fill_price
    import kiwoom_client as K
    from auto_trade_loop_kiwoom import KiwoomChaseOrder
    from cooldown import log_trade
    word = "샀어요" if side == "buy" else "팔았어요"
    if K.get_domestic_unfilled_orders(stk_cd=CODE, mode=mode).get("oso"):
        print("  걸려 있는 주문이 있어 이번엔 쉼")
        return 0
    before = holding_qty(mode)
    ch = KiwoomChaseOrder(CODE, side, qty, max_reprices=10, max_seconds=90.0, poll_interval=3.0)
    err = None
    try:
        ch.run()
    except Exception as exc:  # noqa: BLE001 — 오류여도 실제로 체결됐을 수 있어 아래에서 계좌로 센다
        err = exc
    n = 0
    for _ in range(6):
        time.sleep(3)
        n = min(qty, max(0, (holding_qty(mode) - before) * (1 if side == "buy" else -1)))
        if n >= max(ch.filled_qty, 1) and err is None:
            break
    if n <= 0:
        say(f"{NAME} 주문이 체결되지 않음" + (f" — {type(err).__name__}" if err else ""))
        if err:
            print(f"  이유: {str(err)[:200]}")
        return 0
    ref = float((ch.order or {}).get("price") or 0)
    px = fill_price.safe(fill_price.kiwoom_domestic, CODE, getattr(ch, "order_nos", [])) or ref
    log_trade(ticker=NAME, action=side, quantity=n, price=round(px, 4), memo=f"쉬는 돈 자동 운용 — {note}", account=account)
    print(f"매매기록 저장 완료: {account} {side} {NAME} {n}주")
    say(f"{NAME} {n}주를 {word} (1주 {px:,.0f}원, 약 {n * px:,.0f}원) — 이자 받으며 기다리는 돈")
    return n
