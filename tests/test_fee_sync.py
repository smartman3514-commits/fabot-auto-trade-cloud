import fee_sync as F


def test_real_rates():
    kr = {"ticker": "TIGER 머니마켓액티브(0043B0)", "action": "buy", "quantity": 1000, "price": 102_000}
    assert F.fee(kr) == round(102_000_000 * .00015) == 15300
    assert F.tag(kr) == " · 실계좌 수수료 15,300원"
    us_b = {"ticker": "TQQQ", "action": "buy", "quantity": 78, "price": 41.635}
    us_s = dict(us_b, action="sell")
    assert F.fee(us_b) == round(3247.53 * .0025, 4)
    assert F.fee(us_s) == round(3247.53 * (.0025 + .0000206), 4)
    assert F._kr_code("ACE KRX금현물(411060)") == "411060" and F._kr_code("SCHD") is None


def test_old_and_new_tags_replaced():
    assert F.TAG.sub("", "쉬는 돈 · 실제 수수료 8,720원") == "쉬는 돈"
    assert F.TAG.sub("", "x · 실제 수수료 $3.1234") == "x"
    assert F.TAG.sub("", "x · 실계좌 수수료 374원") == "x"


def test_greed_memo_still_detected():
    import fabot_v2 as v2
    t = {"action": "sell", "memo": f"F&G 80 ≥ {v2.SELL_ALL} — 탐욕 매도 · 실계좌 수수료 $3.1234"}
    assert v2.is_greed_sell(t)


def test_performance_fee_of():
    import performance as P
    assert P.fee_of({"memo": "x · 실계좌 수수료 8,720원"}) == 8720
    assert P.fee_of({"memo": "x · 실계좌 수수료 $6.4952"}) == 6.4952
    assert P.fee_of({"memo": "없음"}) == 0
