"""1주가 안 되는 몫 처리(2026-12-21 인선 "정리한 것처럼 변경해줘요 — 실전매매도, 모의도 같이, 모든 것에요").

FA 엔진 그대로 매달 100만 원·1998~2026 시작 시점별 비교(fa-journey 엔진, 정수 주):
- 아주 순한 맛(p1)·순한 맛(p2): '1주의 0.1 이상이 모이면 1주 산다'가 10년 64번 중 64번·53번 더 많음 → 이 규칙
- 중간 맛·매운 맛·아주 매운 맛(p3~p5): 앞당겨 사는 돈이 크게 떨어질 때 쓸 현금(실탄)을 먹어 10년 중간값이 오히려 줄어듦
  (아주 매운 맛 −537만 원, 64번 중 22번만 나음) → 지금처럼 1주 값이 모이면 산다
더 산 만큼은 그 칸 돈에서 빠지니 다음 매수가 그만큼 줄어든다. 그 칸 돈(장부)을 넘게는 안 산다.
구성이 없는 모의 계좌(v2·국내포트 비중)는 공격형 비중이라 지금 규칙 그대로."""
from __future__ import annotations

import math

LOT_UP = {"p1": 0.1, "p2": 0.1}   # 구성 → 1주의 몇 이상이면 1주 더 사는지(없으면 지금처럼 1주 값이 모여야 산다)


def frac_for(profile: str | None) -> float | None:
    return LOT_UP.get(str(profile or ""))


def round_up(orders: list, pos: dict, prices: dict, frac: float | None, margin_of=lambda key: 0.0, say=print) -> list:
    """매수 주문 금액을 '1주 더'에 맞게 올린다. 주문 함수는 금액÷호가를 내림하므로 금액만 바꾸면 된다.
    margin_of(칸): 그 칸 주문 함수가 금액에서 미리 빼는 몫(미국 수수료·환전 여유 1.1%)."""
    if not frac:
        return orders
    out = []
    for o in orders:
        p, px = pos.get(o.sleeve), prices.get(o.sleeve)
        if o.side != "buy" or o.qty or not px or px <= 0 or p is None:
            out.append(o); continue
        m = margin_of(o.sleeve)
        k = o.amount * (1 - m) / px
        q = math.floor(k)
        need = (q + 1) * px / (1 - m) * 1.003   # 호가가 마지막 값보다 조금 높아도 1주 더 사지도록 0.3% 여유
        if k - q >= frac - 1e-9 and need <= p.cash + 1e-9:
            say(f"-> {o.sleeve} 1주의 {k - q:.1f}만큼 모여 1주 더 삼(그 칸 돈 안에서) — {o.amount:,.2f} → {need:,.2f}")
            o = type(o)(o.sleeve, o.side, need, o.qty, o.note + f" · 1주의 {frac:.0%} 넘게 모이면 1주")
        out.append(o)
    return out
