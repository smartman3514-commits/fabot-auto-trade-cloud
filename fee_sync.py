"""매매 기록마다 증권사가 실제로 뗀 수수료를 붙인다(2026-12-22 인선: 절대 원칙 "시뮬레이션·모의투자 = 실제",
FA System 장부 자산·그래프가 실제 계좌와 같게). 주문은 내지 않는다(조회 + 매매 기록 메모 고치기만).

어디서 읽나(12-22 확인, probe_fees):
- 키움 국내포트: 당일매매일지(ka10170) — 날짜·종목마다 '수수료+제세금(cmsn_alm_tax)'. 키움 모의는 0.35%(실계좌 0.015%와 다름).
  키움 모의는 일지를 두 달쯤만 둔다(12-23: 10-27 일지가 빈 줄로 옴 — 12-22 확인 때 받은 8,720원으로 채움). 매일 돌아서 새 매매는 놓치지 않는다.
  같은 날 같은 종목 기록이 여러 줄이면 금액 비율로 나눈다.
- 한투 v2 원화: 주식일별주문체결조회(VTTC0081R) 날짜별 '추정제비용합계(prsm_tlex_smtl)'를 그날 원화 기록에 금액 비율로.
- 한투 v2 달러: 한투 모의 해외는 수수료를 따로 주지 않아, 장부 달러 − 실제 주문가능 달러(= 실제로 빠진 비용)를
  달러 기록에 금액 비율로 나눈다(계좌 체크와 같은 계산). 차이가 0 이하이거나 매수 금액의 2%를 넘으면(기록 문제일 수 있음) 건드리지 않는다.
메모 끝에 ' · 실제 수수료 8,720원' / ' · 실제 수수료 $3.1234' 로 붙이고, 이미 있으면 새 값으로 바꾼다. FA System(v2_equity.js)이 이 값을 뺀다."""
from __future__ import annotations

import re
import sys
import time
from collections import defaultdict

import requests

import cooldown

KIS_ACCOUNT, KIWOOM_ACCOUNT = "한투 v2", "키움 국내포트"
TAG = re.compile(r" · 실제 수수료 (?:\$[\d,.]+|[\d,.]+원)")
KR_CODE = re.compile(r"\(([0-9][0-9A-Z]{5})\)|\b(\d{6})\b")


def _hdr(env: dict) -> dict:
    k = env["SUPABASE_SERVICE_KEY"]
    return {"apikey": k, "Authorization": f"Bearer {k}", "Content-Type": "application/json", "Prefer": "return=minimal"}


def _kr_code(ticker: str) -> str | None:
    m = KR_CODE.search(str(ticker))
    return (m.group(1) or m.group(2)) if m else None


def fetch(env: dict, account: str) -> list[dict]:
    r = requests.get(f"{env['SUPABASE_URL']}/rest/v1/trades", headers=_hdr(env), timeout=15, params={
        "select": "id,trade_date,ticker,action,quantity,price,memo", "account": f"eq.{account}",
        "action": "in.(buy,sell)", "order": "id.asc"})
    r.raise_for_status()
    return r.json()


def _split(rows: list[dict], total: float) -> dict[int, float]:
    amt = {t["id"]: float(t["quantity"]) * float(t["price"]) for t in rows}
    s = sum(amt.values())
    return {i: total * a / s for i, a in amt.items()} if s > 0 else {}


def kiwoom_fees(rows: list[dict]) -> dict[int, float]:
    import kiwoom_client as K
    out: dict[int, float] = {}
    by_day = defaultdict(list)
    for t in rows:
        if _kr_code(t["ticker"]):
            by_day[t["trade_date"][:10]].append(t)
    for day, ts in sorted(by_day.items()):
        for k in range(3):   # 12-23: 첫 조회가 빈 값으로 오는 날이 있었다(10-27) — 기록이 있는데 비면 다시 묻는다
            j = K._post_readonly(K.MODE, "domestic", "ka10170", "/api/dostk/acnt",
                                 {"base_dt": day.replace("-", ""), "ottks_tp": "1", "ch_crd_tp": "0"})
            if any(str(x.get("stk_cd") or "").strip() for x in j.get("tdy_trde_diary") or []):
                break
            time.sleep(1.5)
        else:
            print(f"  키움 {day}: 당일매매일지가 비어 있음(기록 {len(ts)}줄) — 다음 실행에서 다시")
        fee = {str(x.get("stk_cd", "")).lstrip("A"): float(x.get("cmsn_alm_tax") or 0) for x in j.get("tdy_trde_diary") or []}
        by_code = defaultdict(list)
        for t in ts:
            by_code[_kr_code(t["ticker"])].append(t)
        for code, g in by_code.items():
            if code in fee:
                out.update(_split(g, fee[code]))
            else:
                print(f"  키움 {day}: {code} 수수료를 못 찾음(일지 종목 {sorted(fee)} · 합계 {({k: v for k, v in j.items() if k.startswith('tot_')})})")
    return out


def kis_krw_fees(rows: list[dict]) -> dict[int, float]:
    import live_order_executor as L
    out: dict[int, float] = {}
    by_day = defaultdict(list)
    for t in rows:
        if _kr_code(t["ticker"]):
            by_day[t["trade_date"][:10]].append(t)
    for day, ts in sorted(by_day.items()):
        d = day.replace("-", "")
        params = {"CANO": L._cano(), "ACNT_PRDT_CD": L.ACNT_PRDT_CD, "INQR_STRT_DT": d, "INQR_END_DT": d,
                  "SLL_BUY_DVSN_CD": "00", "PDNO": "", "CCLD_DVSN": "01", "INQR_DVSN": "00", "INQR_DVSN_3": "00",
                  "ORD_GNO_BRNO": "", "ODNO": "", "INQR_DVSN_1": "", "CTX_AREA_FK100": "", "CTX_AREA_NK100": "", "EXCG_ID_DVSN_CD": "KRX"}
        L._throttle()
        j = L._get_with_retry(f"{L.BASE_URL}/uapi/domestic-stock/v1/trading/inquire-daily-ccld",
                              headers={**L._headers("VTTC0081R"), "tr_cont": ""}, params=params).json()
        tot = float((j.get("output2") or {}).get("prsm_tlex_smtl") or 0)
        if tot > 0:
            out.update(_split(ts, tot))
    return out


def kis_usd_fees(rows: list[dict]) -> dict[int, float]:
    import fabot_v2 as v2
    import overseas_order_executor as O
    import parking
    us = [t for t in rows if not _kr_code(t["ticker"])]
    if not us:
        return {}
    cfg = v2.resolve_capital(v2.load_config())
    trades = v2.fetch_v2_trades()
    pos = v2.build_ledger(cfg, trades)
    sg = parking.ledger(trades, parking.USD_NAME)
    usd_book = sum(p.cash for p in pos.values() if p.sleeve.currency == "USD") - sg["cost"] + sg["realized"]
    usd_real = O.get_overseas_order_capacity("TQQQ", "NASD", 100.0)["cash"]
    gap = usd_book - usd_real
    traded = sum(float(t["quantity"]) * float(t["price"]) for t in us)
    print(f"한투 달러: 장부 ${usd_book:,.4f} · 실제 ${usd_real:,.4f} · 빠진 비용 ${gap:,.4f} (매매 ${traded:,.2f}의 {gap / traded:.4%})")
    if gap <= 0 or gap > .02 * traded:
        print("  차이가 수수료로 보기 어려워 달러 기록은 그대로 둠")
        return {}
    return _split(us, gap)


def apply(env: dict, rows: list[dict], fees: dict[int, float], live: bool) -> int:
    n = 0
    for t in rows:
        if t["id"] not in fees:
            continue
        f = fees[t["id"]]
        tag = f" · 실제 수수료 ${f:,.4f}" if not _kr_code(t["ticker"]) else f" · 실제 수수료 {round(f):,}원"
        old = t.get("memo") or ""
        new = TAG.sub("", old) + tag
        if new == old:
            continue
        n += 1
        print(f"  {t['trade_date'][:10]} {t['ticker'][:24]} {t['quantity']}주 →{tag}")
        if live:
            r = requests.patch(f"{env['SUPABASE_URL']}/rest/v1/trades", headers=_hdr(env), timeout=15,
                               params={"id": f"eq.{t['id']}"}, json={"memo": new})
            r.raise_for_status()
    return n


def main(live: bool = True) -> None:
    env = cooldown._load_journal_env()
    for account, fns in ((KIWOOM_ACCOUNT, (kiwoom_fees,)), (KIS_ACCOUNT, (kis_krw_fees, kis_usd_fees))):
        rows = fetch(env, account)
        fees: dict[int, float] = {}
        for fn in fns:
            try:
                fees.update(fn(rows))
            except Exception as e:   # 수수료 읽기가 실패해도 다른 계좌·다른 일은 계속
                print(f"{account} {fn.__name__} 실패: {type(e).__name__} {str(e)[:200]}")
        n = apply(env, rows, fees, live)
        tot_kr = sum(v for k, v in fees.items() if _kr_code(next(t["ticker"] for t in rows if t["id"] == k)))
        print(f"{account}: 기록 {len(rows)}줄 중 수수료 {len(fees)}줄(원화 합계 {tot_kr:,.0f}원) · 바뀐 줄 {n}")


if __name__ == "__main__":
    main(live="--dry-run" not in sys.argv)
