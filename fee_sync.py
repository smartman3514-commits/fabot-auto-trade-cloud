"""매매 기록마다 실계좌 수수료를 붙인다(주문 없음, 매매 기록 메모만 고친다).

2026-12-22 인선(절대 원칙): 시뮬레이션·모의투자 = 실제. 12-23 인선 "모의계좌도 실매매 수수료와 같게 해줘요".
키움 모의는 매매마다 약 0.35%를 떼서 실계좌(0.015%)와 다르다(12-22 당일매매일지 ka10170으로 확인).
그래서 모의 증권사가 뗀 금액이 아니라, 실계좌(키움) 요율로 계산한 금액을 장부에 넣는다. FA여정 가상 운용과 같은 요율:
  국내 ETF 0.015%(사고팔 때, ETF라 거래세 없음) · 미국 0.25%(사고팔 때) + 팔 때 SEC 0.00206%.
메모 끝에 ' · 실계좌 수수료 374원' / ' · 실계좌 수수료 $8.1188'. 옛 표시(' · 실제 수수료 …')는 지우고 바꾼다.
FA System(v2_equity.js)과 매일 보고(performance.py)가 이 값을 현금에서 뺀다."""
from __future__ import annotations

import re
import sys

import requests

import cooldown

ACCOUNTS = ("한투 v2", "키움 국내포트")
FEE_KR, FEE_US, FEE_SEC = .00015, .0025, .0000206   # fa-journey main.py FEE_* 와 같은 값
TAG = re.compile(r" · (?:실제|실계좌) 수수료 (?:\$[\d,.]+|[\d,.]+원)")
KR_CODE = re.compile(r"\(([0-9][0-9A-Z]{5})\)|\b(\d{6})\b")


def _hdr(env: dict) -> dict:
    k = env["SUPABASE_SERVICE_KEY"]
    return {"apikey": k, "Authorization": f"Bearer {k}", "Content-Type": "application/json", "Prefer": "return=minimal"}


def _kr_code(ticker: str) -> str | None:
    m = KR_CODE.search(str(ticker))
    return (m.group(1) or m.group(2)) if m else None


def fee(t: dict) -> float:
    amt = float(t["quantity"]) * float(t["price"])
    if _kr_code(t["ticker"]):
        return round(amt * FEE_KR)
    return round(amt * (FEE_US + (FEE_SEC if t["action"] == "sell" else 0)), 4)


def tag(t: dict) -> str:
    f = fee(t)
    return f" · 실계좌 수수료 {f:,.0f}원" if _kr_code(t["ticker"]) else f" · 실계좌 수수료 ${f:,.4f}"


def fetch(env: dict, account: str) -> list[dict]:
    r = requests.get(f"{env['SUPABASE_URL']}/rest/v1/trades", headers=_hdr(env), timeout=15, params={
        "select": "id,trade_date,ticker,action,quantity,price,memo", "account": f"eq.{account}",
        "action": "in.(buy,sell)", "order": "id.asc"})
    r.raise_for_status()
    return r.json()


def main(live: bool = True) -> None:
    env = cooldown._load_journal_env()
    for account in ACCOUNTS:
        rows = fetch(env, account)
        n, krw, usd = 0, 0.0, 0.0
        for t in rows:
            f = fee(t)
            krw, usd = (krw + f, usd) if _kr_code(t["ticker"]) else (krw, usd + f)
            old = t.get("memo") or ""
            new = TAG.sub("", old) + tag(t)
            if new == old:
                continue
            n += 1
            if live:
                requests.patch(f"{env['SUPABASE_URL']}/rest/v1/trades", headers=_hdr(env), timeout=15,
                               params={"id": f"eq.{t['id']}"}, json={"memo": new}).raise_for_status()
        print(f"{account}: 기록 {len(rows)}줄 · 실계좌 수수료 합계 {krw:,.0f}원 + ${usd:,.4f} · 바뀐 줄 {n}")


if __name__ == "__main__":
    main(live="--dry-run" not in sys.argv)
