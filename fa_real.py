"""FA 실전 — 키움 실계좌 자동매매 (2026-12-15 인선: "FA투자여정에서 설문하고 결정해서, 실전투자로 넘어가는 거죠").

흐름
1. FA 투자 여정 '내 운용'에서 인선이 '실전으로 넘기기'를 누르면 구성(맛·배당 칸 방식)·금액(처음·매달)·상품 방식이 저장된다.
2. 이 스크립트가 매 실행마다 /api/internal/live-plan(내부 열쇠)으로 그것을 읽어, 실전 설정을 임시 파일로 만들고
   - universe "us"(기본): FA 투자 여정과 똑같이 미국 ETF + 원화 칸 → fabot_v2 규칙
   - universe "kr": 국내 상장 ETF만 → fabot_kr 규칙
   을 이 프로세스에서만 KIWOOM_MODE=real 로 돌린다. 모의 자동매매(auto_trade_loop_kiwoom.py·auto_trade_loop.py)는 그대로다.
3. 한 번 승인(real_config.json approval.approved) 전에는 주문 없이 '오늘 이렇게 주문했을 것'만 계산한다.
   승인하면 그다음 실행부터 매매마다 묻지 않고 주문한다(user_entrust_principle — 매매마다 승인 카드 없음).
4. 매달 넣는 돈은 FA 투자 여정처럼 '매달 첫 거래일'에 들어온 것으로 장부에 적는다. 계좌에 실제로 없으면 그만큼 사지 않고 알린다.

열쇠: KIWOOM_APP_KEY / KIWOOM_APP_SECRET(실전 전용 계좌 — 인선이 GitHub Secrets 에 직접 넣는다), FA_INTERNAL_KEY.

    python fa_real.py                  # 지금 시각 기준 미리보기(주문 없음)
    python fa_real.py --market us      # 실행 창과 상관없이 미국장 기준으로 계산(미리보기)
    python fa_real.py --live           # 실행(승인 전이면 그래도 미리보기만)
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import re

import requests

HERE = Path(__file__).resolve().parent
REAL_CONFIG = HERE / "real_config.json"
LIVE_PLAN_URL = os.environ.get("FA_LIVE_PLAN_URL") or "https://fa-journey-391404582003.us-central1.run.app/api/internal/live-plan"
KST = timezone(timedelta(hours=9))
UNI_NAME = {"us": "미국 ETF + 원화 칸", "kr": "국내 상장 ETF만"}


_SECRET_ENVS = ("KIWOOM_APP_KEY", "KIWOOM_APP_SECRET", "FA_INTERNAL_KEY", "TELEGRAM_BOT_TOKEN", "SUPABASE_SERVICE_KEY")


def why(exc: BaseException, limit: int = 200) -> str:
    """오류 종류 + 증권사가 돌려준 문구(return_code·return_msg 등). 열쇠·토큰 값은 지운다(12-15 실전 첫 연결 원인 확인용)."""
    msg = str(exc)
    for name in _SECRET_ENVS:
        v = (os.environ.get(name) or "").strip()
        if len(v) >= 6:
            msg = msg.replace(v, "***")
    msg = re.sub(r"(?i)(['\"]?(?:token|appkey|secretkey|authorization)['\"]?\s*[:=]\s*)['\"]?[^'\",}\s]+", r"\1***", msg)
    msg = re.sub(r"[A-Za-z0-9_\-]{32,}", "***", msg)   # 혹시 남은 긴 열쇠 모양 문자열
    msg = " ".join(msg.split())[:limit]
    return f"{type(exc).__name__}: {msg}" if msg else type(exc).__name__


def fetch_link() -> dict:
    key = os.environ.get("FA_INTERNAL_KEY", "").strip()
    if not key:
        raise RuntimeError("FA_INTERNAL_KEY 가 없어요")
    for attempt in (1, 2):   # 12-15: 서버가 잠에서 깨느라 25초를 넘긴 적이 있어 한 번 더 기다린다
        try:
            r = requests.get(LIVE_PLAN_URL, headers={"x-fa-key": key}, timeout=40)
            r.raise_for_status()
            return r.json()
        except (requests.Timeout, requests.ConnectionError) as exc:
            if attempt == 2:
                raise
            print(f"(FA 투자 여정 응답 늦음 — 한 번 더 시도: {type(exc).__name__})")
    raise RuntimeError("unreachable")


def report_status(state: str, **kw) -> None:
    """FA 투자 여정 실전 칸에 연결 상태를 남긴다(12-15 인선 "어떤 계좌로? API 연결은?"). 계좌는 끝 4자리만. 실패해도 매매는 계속."""
    key = os.environ.get("FA_INTERNAL_KEY", "").strip()
    if not key:
        return
    body = {"state": state, **{k: v for k, v in kw.items() if v is not None}}
    try:
        requests.post(LIVE_PLAN_URL.replace("/live-plan", "/live-status"), json=body, headers={"x-fa-key": key}, timeout=20)
    except requests.RequestException as exc:
        print(f"(연결 상태 알리기 실패: {type(exc).__name__})")


YAHOO_US = {"BRKb": "BRK-B", "BRK/B": "BRK-B"}
DEPOSIT_BUFFER = 10_000   # RP 계산 때 남겨 둘 여유(수수료·환율 흔들림)


def _yahoo_tk(sl) -> str:
    if sl.rule == "cash" or not sl.code:
        return ""
    return YAHOO_US.get(sl.code, sl.code) if sl.currency == "USD" else f"{sl.code}.KS"


WAIT_KEYS = ("QLD", "QQQ", "QL", "QQ")   # CAPE 가 막는 동안 절대 안 사는 칸(국내 ETF 구성 fabot_kr 의 같은 칸: QL·QQ)
DIP_KEYS = ("TQQQ", "TQ")                # CAPE 막기 중에도 공포 매수를 하는 칸(국내 ETF 구성: TQ)
# 12-18 인선("달러 ETF 살려고 원화로 기다리는 돈이 있잖아요"): TQQQ 는 CAPE 가 막아도 공포 매수(fabot_v2.dip_plan)를 한다.
# 그런데 공포 매수는 한 번의 하락에 칸의 20%(DIP_BUDGET)까지만 쓴다 — 그만큼(넉넉히 25%)만 원화로 남기고 나머지는 쉬는 돈.
# 공포 매수는 밤(미국 마감)에 정해져 그날 낮에 머니마켓 ETF 를 팔 수 없으니, 남겨 둔 몫으로 바로 산다.
DIP_KEEP = .25
GOLD_LOOKAHEAD_DAYS = 3      # 금 칸 차례가 사흘 안에 풀리면 그 몫은 미리 원화로
# 12-17 인선("돈을 쓰게 될 때 미리 알려 주면 팔면 되니까, 미리 알려 주는 시스템으로"): 1990~2026 실측(실러 CAPE × S&P500 일봉).
# 막힘이 풀린 때마다 며칠 전에 이 선 안으로 들어왔나 — 3%: 25번 중 5번은 하루도 여유 없음 · 5%: 12번 모두 2거래일 이상(중간값 6.5일)
WAIT_MARGIN = .05            # 기준선 5% 안: 미리 알림(soon) + 그때부터 '곧 쓸 돈'
NOW_MARGIN = .03             # 3% 안이거나 이미 풀림: 오늘 팔아 달라고(now)


LOT_MARGIN = .90             # 쓸 수 있는 돈이 1주 값의 90%도 안 되는 칸만 쉬는 돈으로(값이 10% 넘게 떨어져야 1주를 살 수 있음)


def can_spend(p) -> float:
    """이 칸이 한 번에 쓸 수 있는 가장 큰 돈. 평시 커버드콜은 남은 돈의 10%(PEACE_FRAC)씩만 산다."""
    import fabot_v2 as V
    return p.cash * V.PEACE_FRAC if p.sleeve.rule == "peace" else p.cash


def lot_prices(M) -> dict:
    """칸마다 지금 1주 값(달러 칸은 달러, 원화 칸은 원). 못 읽은 칸은 빠진다 — 그 칸은 쉬는 돈으로 세지 않는다(돈을 묶지 않는 쪽)."""
    import kiwoom_client as K
    out = {}
    kis = getattr(M, "BROKER", "kiwoom") == "kis"           # FA System 한투 v2(모의)는 한투 시세로
    for s in getattr(M, "SLEEVES", ()):     # 칸 목록이 없는 엔진(시험용 가짜 등)이면 빈 값
        if s.rule in ("cash", "gold") or not s.code:
            continue
        try:
            if kis:
                px = M.kis_us_price(s.code) if s.currency == "USD" else M.kis_kr_price(s.code)
            else:
                q = (K.get_overseas_quote(s.code, exchange=s.exchange, mode=M.KIWOOM_MODE) if s.currency == "USD"
                     else K.get_domestic_quote(s.code, mode=M.KIWOOM_MODE))
                px = K.abs_price(q.get("cur_prc") or 0)
            if px > 0:
                out[s.key] = px
        except Exception as exc:  # noqa: BLE001
            print(f"(1주 값 못 읽음 {s.key}: {why(exc)})")
    return out


def rp_waiting(cape: dict | None) -> bool:
    """QLD·QQQM 몫이 당분간 쉬는 중인가. CAPE 를 못 읽었으면(cape=None) 아니라고 본다 — 돈을 묶지 않는 쪽이 안전."""
    c = cape or {}
    return bool(c.get("hot") and c.get("cape") and c.get("line") and rp_stage(c) is None)


def rp_stage(cape: dict | None) -> str | None:
    """RP 를 팔 때가 얼마나 가까운가. None = 아직 멀거나, 값을 못 읽음(못 읽었다고 팔라고 하지는 않는다)."""
    c = cape or {}
    if not c.get("cape") or not c.get("line"):
        return None
    over = c["cape"] / c["line"] - 1
    return "now" if over <= NOW_MARGIN else "soon" if over <= WAIT_MARGIN else None


def rp_room(pos: dict, fx: float, buying_power: float | None, cfg: dict, today, waiting: bool = False,
            have: float | None = None, stage: str | None = None, parked: float = 0.0, prices: dict | None = None,
            usd_mult: float = (1 + 0.011) / 0.95) -> dict:
    """12-15 인선("RP 잡는 양도 알려줘요") — '당분간 안 쓸 돈'만.
    FA가 곧 쓸 수 있는 돈 = 칸마다 아직 안 산 현금(현금 칸 제외). 달러 칸 몫은 원화로 사니 ÷ 통합증거금 95%, 수수료 여유.
    RP 가능 = 계좌 원화 주문가능 − 그 돈 − 여유. 계좌가 RP 를 잡으면 주문가능이 그만큼 줄어 '더 넣어도 되는 양'이 된다.
    내일이 매달 넣는 날(첫 거래일)이면 이번 달 입금분도 FA가 쓰기 시작하니 미리 알려 준다."""
    import live_book
    usd_need = sum(p.cash for p in pos.values() if p.sleeve.currency == "USD" and p.cash > 0)
    krw_need = sum(p.cash for p in pos.values() if p.sleeve.currency == "KRW" and p.sleeve.rule != "cash" and p.cash > 0)
    # usd_mult: 실전은 달러 칸을 원화로 산다(통합증거금 95% · 수수료 여유). 모의(FA System)는 달러가 따로 있어 수수료 여유만
    need = krw_need + usd_need * fx * usd_mult
    won = lambda p: fx * usd_mult if p.sleeve.currency == "USD" else 1.0
    # 12-17 인선("RP 얼마나 잡아야 되는지 그 양도 화면에"): 쉬는 중인 칸의 돈은 '곧 쓸 돈'에서 뺀다
    idle = {k: p for k, p in pos.items() if waiting and k in WAIT_KEYS + DIP_KEYS}
    keep = lambda k, p: DIP_KEEP * (p.cash + (getattr(p, "cost", 0.0) or 0.0)) if k in DIP_KEYS else 0.0   # 공포 매수 몫
    need_all, wait = need, sum(max(0.0, p.cash - keep(k, p)) * won(p) for k, p in idle.items() if p.cash > 0)
    need -= wait
    # 12-18 인선("금 칸도 만들어줘요"): 금 칸은 차례(매달 1/6)로 풀린 몫만 살 수 있다 — 사흘 뒤까지 풀릴 몫만 남기고 나머지는
    # CAPE 와 상관없이 늘 쉬는 돈(gold_wait). 돈이 풀리는 날 낮 실행이 '곧 쓸 돈'이 늘어난 만큼 판다.
    gold_wait = 0.0
    g = pos.get("GOLD")
    if g is not None and getattr(g, "capital", None) is not None and g.cash > 0:
        import fabot_v2 as V
        gstart = date.fromisoformat(cfg.get("gold_start") or cfg["start_date"])
        gold_wait = max(0.0, g.cash - V.gold_unlocked(g, gstart, today + timedelta(days=GOLD_LOOKAHEAD_DAYS)))
        need -= gold_wait
        need_all -= gold_wait
    # 12-18 인선("1번 방법으로 해요"): 칸 돈이 1주 값에 못 미쳐 어떤 규칙으로도 못 사는 칸(작은 계좌의 SCHD·버크셔B·QQQM·커버드콜)은
    # 1주 값이 찰 때까지 그 돈도 늘 쉬는 돈(lot_wait). 값이 10% 넘게 떨어져야 살 수 있을 때만 — 그 전에 원화로 돌아온다.
    lot_wait = 0.0
    for k, p in pos.items():
        px = (prices or {}).get(k) or 0.0
        if k in idle or p.sleeve.rule in ("cash", "gold") or p.cash <= 0 or px <= 0:
            continue
        if can_spend(p) < LOT_MARGIN * px:
            lot_wait += p.cash * won(p)
    need -= lot_wait
    need_all -= lot_wait
    out = {"need": round(need), "buying_power": round(buying_power) if buying_power is not None else None,
           "room": max(0, round(buying_power - need - DEPOSIT_BUFFER)) if buying_power is not None else None,
           "wait": round(wait), "gold_wait": round(gold_wait), "lot_wait": round(lot_wait),
           "have": round(have) if have is not None else None}
    # 쉬던 돈을 쓸 때가 다가오는데 그 돈이 RP 에 있으면 팔 금액을 보낸다 — 알림은 FA 투자 여정의 아침 8시 30분 텔레그램 한 곳에서만
    # parked = FA가 스스로 파는 머니마켓 ETF 금액 — 그만큼은 사람이 RP 를 안 팔아도 된다
    short = need_all - buying_power - parked if buying_power is not None else 0
    if stage and (have or 0) >= 1 and short >= 1:
        out.update(stage=stage, release=round(min(short, have)))
    nxt = today + timedelta(days=1)
    while not live_book._is_open(nxt):
        nxt += timedelta(days=1)
    start = date.fromisoformat(cfg["start_date"])
    monthly = float(cfg.get("monthly") or 0)
    if monthly > 0 and nxt > start and nxt == live_book.first_open_day(nxt.year, nxt.month):
        w_cash = sum(p.sleeve.weight for p in pos.values() if p.sleeve.rule == "cash")
        w_usd = sum(p.sleeve.weight for p in pos.values() if p.sleeve.currency == "USD")
        w_idle = lambda cur: sum(p.sleeve.weight * (1 - DIP_KEEP if k in DIP_KEYS else 1) for k, p in idle.items() if p.sleeve.currency == cur)
        add = monthly * (1 - w_cash - w_usd - w_idle("KRW")) + monthly * (w_usd - w_idle("USD")) * usd_mult
        out["next_deposit"] = {"date": nxt.isoformat(), "add": round(add)}
        if buying_power is not None:
            out["room_next"] = max(0, round(buying_power - need - add - DEPOSIT_BUFFER))
    return out


def won_view(deposits: list, usd_weight: float, trades: list[dict], fx_on) -> dict:
    """12-16 인선("이게 실제에요?"): 달러 칸 몫이 실제로는 무엇으로 있는지 다시 센다.
    장부는 달러 칸 몫을 넣은 날 환율로 달러로 적지만, 실제 계좌에선 살 때까지 원화다 — 환율이 올라도 번 돈이 아니다.
    - 넣은 돈: 원화 그대로 쌓임. 살 때: 판 돈으로 생긴 진짜 달러를 먼저 쓰고(통합증거금 순서), 모자라면 그날 환율로 원화에서
    - 팔 때: 진짜 달러로 남음
    trades: [{date, name, action, qty, price}] 달러 칸만. 돌려주는 것: krw(아직 환전 안 한 원화) · usd(진짜 달러) · cost(상품별 산 값, 원)
    환율은 그날 종가라 키움 정산환율과 조금 다를 수 있다(계좌 대조로 확인)."""
    krw = usd = 0.0
    qty: dict[str, float] = {}
    cost: dict[str, float] = {}
    ev = [(d, 0, i, a) for i, (d, a) in enumerate(deposits)]
    ev += [(date.fromisoformat(t["date"]), 1, i, t) for i, t in enumerate(trades) if t["action"] in ("buy", "sell")]
    for d, kind, _, x in sorted(ev, key=lambda e: e[:3]):
        if kind == 0:
            krw += x * usd_weight
            continue
        n, q, amt = x["name"], x["qty"], x["qty"] * x["price"]
        if x["action"] == "buy":
            r = fx_on(d)
            own = min(max(usd, 0.0), amt)
            usd -= own
            krw -= (amt - own) * r
            qty[n] = qty.get(n, 0.0) + q
            cost[n] = cost.get(n, 0.0) + amt * r
        else:
            had = qty.get(n, 0.0)
            cost[n] = cost.get(n, 0.0) * (1 - min(1.0, q / had)) if had > 0 else 0.0
            qty[n] = had - q
            usd += amt
    return {"krw": krw, "usd": usd, "cost": cost}


def book_snapshot(M, universe: str, buying_power: float | None, acct_cash: dict | None = None, income: list | None = None) -> dict:
    """실전 장부를 FA 투자 여정 '실전투자' 탭으로 보낼 모양으로(12-15 인선 "이 화면을 실전투자 화면으로도").
    값 매기기(지금 시세)는 FA 투자 여정이 화면을 열 때 한다. 여기엔 수량·원가·현금·넣은 돈·사고판 것만."""
    import live_book
    import parking
    if universe == "kr":
        cfg = M.load_config(); trades = M.fetch_trades(); fx = 1.0
    else:
        cfg = M.resolve_capital(M.load_config()); trades = M.fetch_v2_trades(); fx = float(cfg.get("fx") or 0)
    pos = M.build_ledger(cfg, trades)
    today = datetime.now(KST).date()
    by_ledger = {p.sleeve.ledger: p.sleeve for p in pos.values()}
    sleeves = [{"key": k, "name": p.sleeve.ledger, "tk": _yahoo_tk(p.sleeve), "usd": p.sleeve.currency == "USD",
                "qty": round(p.qty, 6), "cost": round(p.cost, 4), "cash": round(p.cash, 4)} for k, p in pos.items()]
    tr = []
    for t in trades:
        sl = by_ledger.get(t["ticker"])
        if t["action"] not in ("buy", "sell", "dividend"):
            continue
        tr.append({"date": t["trade_date"], "name": t["ticker"], "tk": _yahoo_tk(sl) if sl else {parking.NAME: f"{parking.CODE}.KS", parking.USD_NAME: parking.USD_CODE}.get(t["ticker"], ""), "usd": bool(sl and sl.currency == "USD") or t["ticker"] == parking.USD_NAME,
                   "action": t["action"], "qty": float(t["quantity"] or 0), "price": float(t["price"] or 0)})
    deps = live_book.deposits(cfg, today)
    park = parking.ledger(trades)
    waiting, stage, lots = False, None, {}
    if universe != "kr":
        try:
            cape = M.cape_block()
            waiting, stage = rp_waiting(cape), rp_stage(cape)
        except Exception as exc:  # noqa: BLE001 — 못 읽으면 RP 양만 작게(안전 쪽)
            print(f"(RP 계산: 쉬는 돈 확인 실패 {why(exc)})")
        lots = lot_prices(M)
    out = {"asof": today.isoformat(), "universe": universe, "start_date": cfg["start_date"], "fx": fx,
           "deposits": [{"date": d.isoformat(), "krw": round(a)} for d, a in deps],
           "sleeves": sleeves, "trades": tr, "rp": rp_room(pos, fx or 1.0, buying_power, cfg, today, waiting, (acct_cash or {}).get("rp"), stage, park["cost"], lots)}
    if universe != "kr":
        out["rp"]["auto"] = True      # 12-17 인선("tiger로 해줘요"): 쉬는 돈은 FA가 TIGER 머니마켓액티브로 스스로 굴린다
        out["park"] = park
        out["park_usd"] = parking.ledger(trades, parking.USD_NAME)
    if income:
        out["income"] = income        # 실제로 들어온 이자·배당(키움 거래내역) — 칸이 쓰지는 않고 총액·수익에만 더한다
    w_usd = sum(p.sleeve.weight for p in pos.values() if p.sleeve.currency == "USD")
    if w_usd > 0:
        rate: dict = {}
        fx_day = lambda d: rate.setdefault(d, M.fx_on(d))
        usd_tr = [t for t in tr if t["usd"]]
        wv = won_view(deps, w_usd, [t for t in usd_tr if t["name"] != parking.USD_NAME], fx_day)
        out["won"] = {"krw": round(wv["krw"], 2), "usd": round(wv["usd"], 4)}
        for sl in sleeves:
            if sl["usd"]:
                sl["cost_krw"] = round(wv["cost"].get(sl["name"], 0.0))
        for t in usd_tr:
            if t["action"] in ("buy", "sell"):
                t["fx"] = round(fx_day(date.fromisoformat(t["date"])), 2)
    if acct_cash:
        out["acct"] = acct_cash
    return out


def _amt(v) -> float | None:
    try:
        return float(str(v).replace(",", "")) if v not in (None, "") else None
    except ValueError:
        return None


def account_cash(mode: str) -> dict:
    """키움 계좌의 실제 원화·달러 잔고(결제 뒤 기준) — 실전투자 탭에서 FA 장부와 견준다. 못 읽은 쪽은 None.
    달러는 결제가 며칠 걸려 d4 → d0 순서로 처음 값이 있는 칸(FA System broker_live.js 와 같게)."""
    import kiwoom_client as K
    out = {"krw": None, "usd": None}
    try:
        c = K.get_domestic_cash_balance(mode=mode)
        # 12-16 실측: 실계좌는 결제 대기 매매가 없으면 d2_entra(이틀 뒤 예수금)를 0 으로 준다 — 그때는 예수금(entr)과
        # 주문가능 중 작은 쪽(통합증거금이면 주문가능에 달러 몫이 섞일 수 있고, 산 직후엔 예수금이 아직 안 줄어 있다)
        now = [v for v in (_amt(c.get("entr")), _amt(c.get("ord_alow_amt"))) if v is not None]
        out["krw"] = _amt(c.get("d2_entra")) or (min(now) if now else None)
    except Exception as exc:  # noqa: BLE001
        print(f"(계좌 원화 잔고 조회 실패: {why(exc)})")
    try:
        u = K.get_overseas_cash_balance(mode=mode)
        vals = [_amt(u.get(f"d{i}_usd_fx_entr")) for i in (4, 3, 2, 1, 0)]
        got = [v for v in vals if v is not None]
        out["usd"] = next((v for v in got if v), 0.0) if got else None
    except Exception as exc:  # noqa: BLE001
        print(f"(계좌 달러 잔고 조회 실패: {why(exc)})")
    return out


def account_rp(mode: str) -> float | None:
    """12-17 인선("RP를 사게 되면 샀는지 확인하고 넣어줘요"): 키움 계좌의 RP 평가금액. 못 읽으면 None(0 과 다름)."""
    import kiwoom_client as K
    try:
        return _amt(K.get_today_account_status(mode=mode).get("rp_evlt_amt"))
    except Exception as exc:  # noqa: BLE001
        print(f"(RP 잔고 조회 실패: {why(exc)})")
        return None


def account_income(mode: str, start: str, rp_have: float | None) -> list[dict]:
    """12-17 인선("현금은 이자로 계산해야 된다"): 시작일부터 실제로 들어온 이자·배당. 못 읽으면 빈 목록(추정하지 않는다)."""
    import parking
    try:
        rows = parking.history(mode, start, datetime.now(KST).date())
        got = parking.income(rows, rp_have)
        kinds = sorted({" ".join(str(r.get(k) or "").strip() for k in ("trde_kind_nm", "rmrk_nm")) for r in rows})
        print(f"(거래내역 {len(rows)}줄 — {' · '.join(kinds)[:300]} / 이자·배당 {len(got)}건)")   # 이름이 바뀌면 바로 보이게
        return got
    except Exception as exc:  # noqa: BLE001
        print(f"(거래내역 조회 실패: {why(exc)})")
        return []


def real_krw(acct: dict, buying_power: float | None) -> float | None:
    """쉬는 돈 계산에 쓸 원화 — 통합증거금이면 주문가능금액에 달러 몫이 섞일 수 있어 실제 원화 잔고와 견줘 작은 쪽."""
    if buying_power is None or acct.get("krw") is None:
        return None
    return min(float(buying_power), float(acct["krw"]))


def real_usd(M, cfg: dict, trades: list[dict]) -> float:
    """장부로 센 진짜 달러(미국 ETF 를 팔아 생긴 것). 쉬는 달러 SGOV 매매는 빼기 전."""
    import live_book
    pos = M.build_ledger(cfg, trades)
    led = {p.sleeve.ledger for p in pos.values() if p.sleeve.currency == "USD"}
    tr = [{"date": t["trade_date"], "name": t["ticker"], "action": t["action"], "qty": float(t["quantity"] or 0), "price": float(t["price"] or 0)}
          for t in trades if t["ticker"] in led]
    w = sum(p.sleeve.weight for p in pos.values() if p.sleeve.currency == "USD")
    return won_view(live_book.deposits(cfg, datetime.now(KST).date()), w, tr, M.fx_on)["usd"]


def send_book(book: dict) -> bool:
    key = os.environ.get("FA_INTERNAL_KEY", "").strip()
    if not key:
        return False
    # 2026-12-18 11:20: ReadTimeout 으로 한 번 못 보냄 — 서버는 장부를 통째로 바꿔 끼우므로(같은 걸 두 번 보내도 같음) 한 번 더 보낸다
    last = None
    for k in range(2):
        try:
            r = requests.post(LIVE_PLAN_URL.replace("/live-plan", "/live-book"), json={"book": book},
                              headers={"x-fa-key": key}, timeout=60)
            if r.ok:
                return True
            last = f"HTTP {r.status_code}"
            if r.status_code < 500:
                break
        except requests.RequestException as exc:
            last = type(exc).__name__
        if k == 0:
            time.sleep(5)
    print(f"(실전 장부 보내기 실패: {last})")
    return False


def account_check(mode: str) -> dict:
    """열쇠가 실제로 통하는지: 계좌번호 끝 4자리와 원화 주문가능금액."""
    import kiwoom_client as K
    out = {}
    try:   # 계좌번호조회(ka00001)는 아직 실계좌로 확인 전 — 안 돼도 매매는 막지 않는다(화면엔 '확인 못 함')
        no = K.get_account_no(mode=mode)
    except Exception as exc:  # noqa: BLE001
        print(f"(계좌번호 조회 실패: {why(exc)})")
        no = None
    if no:
        out["acct_tail"] = "".join(ch for ch in no if ch.isdigit())[-4:] or None
    c = K.get_domestic_cash_balance(mode=mode)
    v = c.get("ord_alow_amt") if isinstance(c, dict) else None
    if v not in (None, ""):
        out["buying_power"] = max(0.0, float(str(v).replace(",", "")))
    return out


def build_config(base: dict, link: dict) -> dict:
    uni = link.get("universe") or "us"
    return {**base, "broker": "kiwoom", "universe": uni, "profile": link["profile"], "defense": link.get("defense") or "half",
            "weights": link["weights"], "lump": float(link.get("lump") or 0), "monthly": float(link.get("monthly") or 0),
            "start_date": link["start_date"], "gold_start": link["start_date"],
            # 상품 방식마다 장부를 따로 둔다(바꿔도 서로 섞이지 않게)
            "account": base["account"] + (" 국내" if uni == "kr" else ""),
            "book": "kr_real" if uni == "kr" else "v2_real", "label": base.get("label") or "실전"}


def telegram(text: str) -> None:
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not (tok and chat):
        print("(텔레그램 설정 없음 — 보내지 않음)")
        return
    try:
        requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", json={"chat_id": chat, "text": text[:4000]}, timeout=20)
    except requests.RequestException as exc:
        print(f"(텔레그램 보내기 실패: {type(exc).__name__})")


def summary(out: str, label: str, names: dict[str, str], preview: bool) -> str | None:
    """'-> 실전 …' 줄만 모아 짧게. 칸 이름 대신 상품 이름을 먼저 쓴다(feedback_product_names)."""
    lines = []
    for ln in out.splitlines():
        if not ln.startswith(f"-> {label} "):
            continue
        body = ln[len(f"-> {label} "):]
        key = body.split(" ", 1)[0]
        if key in names:
            body = names[key] + body[len(key):]
        lines.append("• " + body)
    if not lines:
        return None
    head = f"🏦 FA 실전(키움) {datetime.now(KST):%m-%d %H:%M}" + (" — 미리보기(주문 안 냄)" if preview else "")
    return head + "\n" + "\n".join(lines)


class _Tee(io.TextIOBase):
    def __init__(self, *streams):
        self.streams = streams

    def write(self, s):
        for st in self.streams:
            st.write(s)
        return len(s)

    def flush(self):
        for st in self.streams:
            st.flush()

    def reconfigure(self, **kw):
        """auto_trade_loop_kiwoom.py 가 읽힐 때 sys.stdout.reconfigure(encoding=...) 를 부른다(12-15 실전 첫 실행에서 멈춤)."""
        for st in self.streams:
            if hasattr(st, "reconfigure"):
                st.reconfigure(**kw)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FA 실전 — 키움 실계좌(FA 투자 여정에서 넘긴 구성)")
    ap.add_argument("--market", choices=["us", "kr"], help="실행 창과 상관없이 이 시장 기준으로 계산")
    ap.add_argument("--park", action="store_true", help="쉬는 돈(머니마켓 ETF)만 사고판다 — 낮 실행용")
    ap.add_argument("--live", action="store_true", help="주문을 낸다(승인 전이면 그래도 미리보기만)")
    args = ap.parse_args(argv)

    base = json.loads(REAL_CONFIG.read_text(encoding="utf-8"))
    mode = base.get("kiwoom_mode") or "real"
    label = base.get("label") or "실전"
    has_key = mode != "real" or bool(os.environ.get("KIWOOM_APP_KEY") and os.environ.get("KIWOOM_APP_SECRET"))
    if not has_key and not os.environ.get("FA_INTERNAL_KEY"):
        print(f"-> {label} 키움 실계좌 열쇠(KIWOOM_APP_KEY·SECRET)가 아직 없어요 — 건너뜀")
        return 0
    try:
        link = fetch_link()
    except Exception as exc:  # noqa: BLE001
        msg = f"-> {label} FA 투자 여정 실전 연결을 못 읽어 오늘은 쉼 — {why(exc, 120)}"
        print(msg)
        telegram(f"🏦 FA 실전(키움)\n• {msg[3 + len(label) + 1:]}")
        return 0
    if not link.get("linked"):
        print("실전 연결 없음(FA 투자 여정 '실전으로 넘기기' 전) — 건너뜀")
        return 0
    if not has_key:
        print(f"-> {label} 키움 실계좌 열쇠(KIWOOM_APP_KEY·SECRET)가 아직 없어요 — 건너뜀")
        report_status("no_key", run="check")
        return 0
    if link.get("plan_status") not in ("running", "stop_requested"):   # 해지 신청 7일 동안은 그대로 굴러감(FA 투자 여정과 같게)
        print(f"-> {label} FA 투자 여정 가상 운용이 '{link.get('plan_status')}' — 주문 안 함")
        return 0

    cfg = build_config(base, link)
    tmp = Path(tempfile.gettempdir()) / f"fa_real_{cfg['book']}.json"
    tmp.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    os.environ["KIWOOM_MODE"] = mode                       # 이 프로세스에서만 — kiwoom_client 를 처음 부르기 전에
    os.environ["FA_KR_CONFIG" if cfg["universe"] == "kr" else "FA_V2_CONFIG"] = str(tmp)
    print(f"=== FA 실전 · {cfg['account']} · {UNI_NAME.get(cfg['universe'], cfg['universe'])} · {link.get('level', cfg['profile'])} "
          f"· 처음 {cfg['lump']:,.0f}원 + 매달 {cfg['monthly']:,.0f}원 · {cfg['start_date']}부터 · 계좌 {'실전' if mode == 'real' else '모의'} ===")

    import rebalance as RB
    preview = (not args.live) or RB.blocked(cfg)
    run_kind = "preview" if preview else "live"
    try:
        acct = account_check(mode)
    except Exception as exc:  # noqa: BLE001 — 열쇠·계좌가 안 통하면 주문하지 않고 알린다
        print(f"-> {label} 키움 실계좌 연결 오류 — {why(exc)}. 오늘은 쉼")
        report_status("error", run=run_kind, note=f"계좌 조회 실패({why(exc, 60)})"[:80])
        telegram(f"🏦 FA 실전(키움)\n• 실계좌 연결 오류 — {why(exc, 120)}. 오늘은 쉬어요")
        return 1
    if cfg["universe"] == "kr":
        import fabot_kr as M
        run = lambda: M.run_live(dry_run=not args.live, force_market=args.market)
    else:
        import fabot_v2 as M
        run = lambda: M.run_live(dry_run=not args.live, force_market=args.market)
    names = {s.key: s.ledger for s in M.SLEEVES}
    if args.park:
        if cfg["universe"] == "kr":
            print("(국내 ETF 구성은 쉬는 돈 자동 운용을 쓰지 않음)")
            return 0
        import parking
        # 낮(한국)엔 원화 → TIGER 머니마켓액티브, 밤(미국 장)엔 달러 → SGOV. 12-17 인선: 묻지 않고 전부 자동으로
        us = args.market == "us" or (args.market is None and parking.in_us_window(datetime.now(KST)))

        def run():
            a = account_cash(mode)
            if us:
                return parking.run_us(M, mode, label, not preview, a, acct.get("buying_power"))
            return parking.run(M, mode, label, not preview, real_krw(a, acct.get("buying_power")))

    buf = io.StringIO()
    rc = 0
    with contextlib.redirect_stdout(_Tee(sys.stdout, buf)):
        try:
            done = run()
            if args.park and done:
                acct = account_check(mode)        # 사고판 뒤의 주문가능금액으로
        except Exception as exc:  # noqa: BLE001 — 오류여도 알림은 보낸다
            print(f"-> {label} 오류로 중단 — {type(exc).__name__}: {exc}")
            rc = 1
    report_status("ok" if rc == 0 else "error", run=run_kind, note=None if rc == 0 else "실행 중 오류(로그 확인)", **acct)
    text = summary(buf.getvalue(), label, names, preview)
    try:   # 12-15 인선: 실전투자 탭(장부)과 RP 잡는 양 — 실패해도 매매에는 영향 없음
        cash_now = {**account_cash(mode), "rp": account_rp(mode)}
        book = book_snapshot(M, cfg["universe"], acct.get("buying_power"), cash_now, account_income(mode, cfg["start_date"], cash_now["rp"]))
        rp = book["rp"]
        if rp.get("room") is not None:
            # 12-16 인선: 실행 기록의 금액은 가리지 않는다(실제로 굴리는 것을 공개해 증명). 열쇠·계좌번호는 계속 찍지 않는다
            print(f"-> {label} 쉬게 둘 수 있는 돈 {rp['room']:,}원 (계좌 원화 {rp['buying_power']:,} − FA가 곧 쓸 돈 {rp['need']:,})")
        ac = book.get("acct") or {}
        print(f"(계좌 잔고 읽기: 원화 {'됨' if ac.get('krw') is not None else '안 됨'} · 달러 {'됨' if ac.get('usd') is not None else '안 됨'})")
        print("(RP 잔고 읽기: 안 됨)" if ac.get("rp") is None else f"-> {label} 키움 계좌의 RP {ac['rp']:,.0f}원")
        print(f"(실전 장부 보내기: {'됨' if send_book(book) else '안 됨'})")
    except Exception as exc:  # noqa: BLE001
        print(f"(실전 장부 만들기 실패: {why(exc)})")
    if text:
        telegram(text)
    return rc


if __name__ == "__main__":
    sys.exit(main())
