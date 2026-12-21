"""2026-12-21 인선: 순한 맛(p1·p2)만 1주의 0.1 이상 모이면 1주 더(그 칸 돈 안에서), 나머지 구성·모의는 그대로."""
from dataclasses import dataclass

import lot


@dataclass
class O:
    sleeve: str
    side: str
    amount: float
    qty: float | None
    note: str


@dataclass
class P:
    cash: float


def test_only_mild_profiles_round_up():
    assert lot.frac_for("p1") == 0.1 and lot.frac_for("p2") == 0.1
    for p in ("p3", "p4", "p5", None, ""):
        assert lot.frac_for(p) is None


def test_round_up_within_own_cash():
    pos = {"BRK": P(800.0), "SCHD": P(30.0), "GOLD": P(100000.0)}
    prices = {"BRK": 576.0, "SCHD": 34.0, "GOLD": 21795.0}
    orders = [O("BRK", "buy", 100.0, None, "a"),       # 0.17주 → 1주(칸 돈 800 안)
              O("SCHD", "buy", 20.0, None, "b"),       # 0.59주지만 칸 돈 30 < 1주 값 → 그대로
              O("GOLD", "buy", 30000.0, None, "c"),    # 1.38주 → 2주
              O("GOLD", "buy", 23000.0, None, "d"),    # 1.06주 → 0.06 < 0.1 → 그대로
              O("BRK", "sell", 0, 1, "e"), O("BRK", "buy", 100.0, 3, "연말")]
    out = lot.round_up(orders, pos, prices, 0.1, lambda k: 0.011 if k in ("BRK", "SCHD") else 0.0, say=lambda *_: None)
    q = lambda o, m: int(o.amount * (1 - m) // prices[o.sleeve])
    assert q(out[0], .011) == 1 and out[0].amount <= 800
    assert out[1].amount == 20.0
    assert q(out[2], 0) == 2
    assert out[3].amount == 23000.0
    assert out[4] is orders[4] and out[5] is orders[5]


def test_no_change_without_frac():
    orders = [O("BRK", "buy", 100.0, None, "a")]
    assert lot.round_up(orders, {"BRK": P(800.0)}, {"BRK": 576.0}, None) == orders


def test_performance_reads_mixed_kr_codes():
    import performance as P
    assert P._symbol("TIGER 머니마켓액티브(0043B0)") == "0043B0.KS"
    assert P._symbol("TIGER 배당커버드콜액티브(472150)") == "472150.KS"
    assert P._symbol("472150") == "472150.KS"
    assert P._symbol("BRK.B") == "BRK-B" and P._symbol("SGOV") == "SGOV"
    assert P._kr_code("SGOV") is None
