"""금 칸 사기 신호 = ACE KRX금현물 60일 이평선 아래(2026-12-02 인선, FA여정 엔진과 같은 규칙)."""
from datetime import date

import fabot_v2 as v2


def _pos():
    sl = next(s for s in v2.SLEEVES if s.key == "GOLD") if any(s.key == "GOLD" for s in v2.SLEEVES) else None
    return v2.Position(sleeve=sl, capital=60_000_000, cash=60_000_000)


def test_buys_only_below_ma():
    start, today = date(2026, 11, 10), date(2026, 12, 11)   # 두 번째 차례(2/6)
    below = v2.gold_plan(_pos(), start, today, {"below": True, "ma": 22_000.0}, 21_000.0)
    above = v2.gold_plan(_pos(), start, today, {"below": False, "ma": 20_000.0}, 21_000.0)
    none = v2.gold_plan(_pos(), start, today, None, 21_000.0)
    assert below.side == "buy" and abs(below.amount - 60_000_000 * 2 / 6) < 1 and "이평선" in below.note
    assert above.side == "hold" and "60일 이평선" in above.note
    assert none.side == "hold"


def test_after_one_year_buys_rest_regardless():
    o = v2.gold_plan(_pos(), date(2025, 11, 10), date(2026, 12, 3), {"below": False, "ma": 1.0}, 21_000.0)
    assert o.side == "buy" and o.amount == 60_000_000


def test_ma_value(monkeypatch):
    closes = [(date(2026, 9, 1 + i % 28), 100.0 + i) for i in range(70)]
    monkeypatch.setattr(v2, "fetch_daily_closes", lambda t, r="1y": closes)
    sig = v2.gold_ma(150.0, date(2026, 12, 31))
    vals = [c for _, c in closes][-59:] + [150.0]
    assert abs(sig["ma"] - sum(vals) / 60) < 1e-9 and sig["below"] is False
