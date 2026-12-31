"""12-31 인선(절대 원칙: 모의 = 실제): 팔아서 번 돈의 세금 — FA System v2_equity.js · FA여정과 같은 숫자."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import performance as P  # noqa: E402

T = lambda d, k, a, q, p: {"trade_date": d, "ticker": k, "action": a, "quantity": q, "price": p, "memo": ""}  # noqa: E731


def test_kr():
    x = "TIGER 미국나스닥100타겟데일리커버드콜(486290)"
    assert P.sale_taxes([T("2026-12-01", x, "buy", 10, 10000), T("2026-12-31", x, "sell", 10, 20000)], lambda d: 1) == [("2026-12-31", 15400.0)]
    assert P.sale_taxes([T("2026-10-20", x, "buy", 10, 10000), T("2026-10-26", x, "sell", 10, 20000)], lambda d: 1) == []
    assert P.sale_taxes([T("2026-12-01", x, "buy", 10, 10000), T("2026-12-31", x, "sell", 10, 9000)], lambda d: 1) == []
    y = "TIGER 배당커버드콜액티브(472150)"
    assert P.sale_taxes([T("2026-12-01", y, "buy", 10, 10000), T("2026-12-31", y, "sell", 10, 20000)], lambda d: 1) == []


def test_us_next_may():
    tr = [T("2026-12-01", "TQQQ", "buy", 100, 50.0), T("2026-12-31", "TQQQ", "sell", 100, 85.0)]
    assert P.sale_taxes(tr, lambda d: 1000.0) == [("2027-05-31", 220000.0)]
    assert P.sale_taxes(tr, lambda d: 700.0) == []
