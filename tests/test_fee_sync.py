import fee_sync as F


def test_split_and_tag():
    rows = [{"id": 1, "quantity": 100, "price": 10, "ticker": "TIGER 머니마켓액티브(0043B0)"},
            {"id": 2, "quantity": 300, "price": 10, "ticker": "TIGER 머니마켓액티브(0043B0)"}]
    assert F._split(rows, 400) == {1: 100.0, 2: 300.0}
    assert F._kr_code("TIGER 머니마켓액티브(0043B0)") == "0043B0" and F._kr_code("ACE KRX금현물(411060)") == "411060"
    assert F._kr_code("SCHD") is None and F._kr_code("TQQQ") is None
    m = "쉬는 돈 자동 운용 — 쉬는 돈 · 실제 수수료 8,720원"
    assert F.TAG.sub("", m) == "쉬는 돈 자동 운용 — 쉬는 돈"
    assert F.TAG.sub("", "x · 실제 수수료 $3.1234") == "x"


def test_greed_memo_still_detected():
    import fabot_v2 as v2
    t = {"action": "sell", "memo": f"F&G 80 ≥ {v2.SELL_ALL} — 탐욕 매도 · 실제 수수료 $3.1234"}
    assert v2.is_greed_sell(t)


def test_performance_fee_of():
    import performance as P
    assert P.fee_of({"memo": "x · 실제 수수료 8,720원"}) == 8720
    assert P.fee_of({"memo": "x · 실제 수수료 $6.4952"}) == 6.4952
    assert P.fee_of({"memo": "없음"}) == 0
