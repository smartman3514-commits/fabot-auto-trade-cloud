"""실전 장부 도우미 (2026-12-15 인선: "FA투자여정에서 설문하고 결정해서, 실전투자로 넘어가는 거죠").

FA 투자 여정에서 고른 구성(profile 비중 + 배당 칸 방식 defense)과 금액(처음·매달)을 키움 실계좌 장부로 옮긴다.
모의 자동매매(v2_config.json · kr_config.json)는 이 파일을 쓰지 않는다 — 설정에 "weights" 나 "monthly" 가 있을 때만 쓴다.

- 칸 비중: FA 투자 여정 profile["w"] (TQQQ · QLD · QQQM · SCHD · CC · CASH · GOLD, 합 1)
  · 배당(SCHD) 칸은 defense 로 나눈다: half = SCHD 반 + 버크셔B 반(기본), schd = SCHD 만, brk = 버크셔B 만
  · 커버드콜(CC)은 472150 · 486290 반반(FA 투자 여정 cc_kos · cc_nas 와 같음)
  · 국내 상장 ETF만(universe kr)이면 배당은 TIGER 미국배당다우존스(458730) 한 칸
  · CASH 는 현금 칸 — 사지 않고 그대로 둔다
- 넣는 돈: FA 투자 여정과 같게 시작일에 '처음 금액 + 매달 금액', 그 뒤 매달 첫 거래일에 매달 금액.
  달러 칸 몫은 넣는 날 원/달러 종가로 달러로 적는다(실제 환전은 키움 통합증거금이 결제일에 한다).
"""
from __future__ import annotations

from datetime import date, timedelta

KR_HOLIDAYS_FIXED = {(1, 1), (3, 1), (5, 5), (6, 6), (8, 15), (10, 3), (10, 9), (12, 25)}   # 음력 명절은 빠짐 — 장부 날짜만 하루 밀릴 뿐


def _is_open(d: date) -> bool:
    return d.weekday() < 5 and (d.month, d.day) not in KR_HOLIDAYS_FIXED


def first_open_day(year: int, month: int) -> date:
    d = date(year, month, 1)
    while not _is_open(d):
        d += timedelta(days=1)
    return d


def deposit_days(start: date, today: date) -> list[date]:
    """시작일 + 그 뒤 매달 첫 거래일(오늘까지)."""
    out = [start]
    y, m = start.year, start.month
    while True:
        m += 1
        if m > 12:
            y, m = y + 1, 1
        d = first_open_day(y, m)
        if d > today:
            return out if start <= today else []
        out.append(d)


def deposits(cfg: dict, today: date) -> list[tuple[date, float]]:
    """[(날짜, 원화 금액)] — 시작일은 처음 금액 + 매달 금액."""
    start = date.fromisoformat(cfg["start_date"])
    lump, monthly = float(cfg.get("lump") or 0), float(cfg.get("monthly") or 0)
    out = []
    for i, d in enumerate(deposit_days(start, today)):
        amt = (lump if i == 0 else 0.0) + monthly
        if amt > 0:
            out.append((d, amt))
    return out


def split_weights(w: dict, defense: str, universe: str) -> dict[str, float]:
    """FA 투자 여정 비중 → 칸 이름별 비중(합 1). 칸 이름은 fabot_v2(us) · fabot_kr(kr) 의 Sleeve.key."""
    g = lambda k: float(w.get(k) or 0)
    div, cc = g("SCHD"), g("CC")
    if universe == "kr":
        out = {"TQ": g("TQQQ"), "QL": g("QLD"), "QQ": g("QQQM"), "DIV": div, "CCD": cc / 2, "CCN": cc / 2, "GOLD": g("GOLD")}
    else:
        schd, brk = {"schd": (div, 0.0), "brk": (0.0, div)}.get(defense, (div / 2, div / 2))
        out = {"TQQQ": g("TQQQ"), "QLD": g("QLD"), "QQQ": g("QQQM"), "SCHD": schd, "BRK": brk,
               "CC_DIV": cc / 2, "CC_NAS": cc / 2, "GOLD": g("GOLD")}
    out["CASH"] = g("CASH")
    tot = sum(out.values())
    if not 0.99 <= tot <= 1.01:
        raise ValueError(f"구성 비중 합이 1이 아니에요: {tot:.4f}")
    return {k: v / tot for k, v in out.items()}


def fund(pos: dict, cfg: dict, today: date, fx_on) -> float:
    """장부의 칸마다 넣은 돈을 더한다(칸 현금·capital). fx_on(날짜) → 그날 원/달러. 돌려주는 것: 넣은 원화 합계."""
    total = 0.0
    for d, krw in deposits(cfg, today):
        fx = None
        for p in pos.values():
            a = krw * p.sleeve.weight
            if p.sleeve.currency == "USD":
                fx = fx or fx_on(d)
                a /= fx
            p.cash += a
            p.capital += a
        total += krw
    return total
