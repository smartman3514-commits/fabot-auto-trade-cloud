"""쉬는 돈 자동 운용(parking.py) — 안 써도 되는 돈만 사고, 쓸 때가 오면 먼저 판다."""
import os
import sys
from datetime import date, datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import parking as P  # noqa: E402

D = date(2027, 1, 12)
PX = 100_000.0


def test_buys_only_what_is_left_after_fa_needs():
    assert P.decide(1_000_000, 700_000, 970_000, .10, PX, 0, D) == ("buy", 2, "쉬는 돈")       # 여유 14,000 남김
    assert P.decide(790_000, 700_000, 970_000, .10, PX, 0, D)[0] == "hold"                      # 1주도 안 됨


def test_sells_before_the_money_is_needed():
    side, n, _ = P.decide(700_000, 700_000, 970_000, .049, PX, 5, D)
    assert (side, n) == ("sell", 3)                                                             # 필요한 만큼만
    assert P.decide(700_000, 700_000, 970_000, -.02, PX, 2, D)[:2] == ("sell", 2)               # 가진 것보다 많이 팔지 않음
    assert P.decide(500_000, 700_000, 970_000, .20, PX, 5, D)[:2] == ("sell", 3)                # 멀어도 곧 쓸 돈이 모자라면


def test_gap_between_buy_and_sell_lines_and_unknowns_do_nothing():
    assert P.decide(5_000_000, 0, 0, .055, PX, 3, D)[0] == "hold"
    assert P.decide(5_000_000, 0, 0, None, PX, 3, D)[0] == "hold"
    assert P.decide(5_000_000, 0, 0, .20, 0, 3, D)[0] == "hold"


def test_year_end_goes_back_to_cash():
    assert P.decide(5_000_000, 0, 0, .20, PX, 0, date(2027, 12, 29))[0] == "hold"
    assert P.decide(100_000, 100_000, 400_000, .20, PX, 5, date(2027, 12, 29))[:2] == ("sell", 4)


def test_never_churns_the_same_day():
    """산 뒤 같은 조건으로 다시 불러도 더 사거나 팔지 않는다."""
    cash, held = 3_000_000.0, 0
    for _ in range(5):
        side, n, _x = P.decide(cash, 1_000_000, 2_500_000, .12, PX, held, D)
        if held:
            assert side == "hold"
        if side == "buy":
            cash -= n * PX; held += n
    assert held == 19


def test_window():
    k = lambda h, m, d=12: datetime(2027, 1, d, h, m, tzinfo=P.KST)
    assert P.in_window(k(9, 20)) and P.in_window(k(14, 50))
    assert not P.in_window(k(9, 0)) and not P.in_window(k(15, 10)) and not P.in_window(k(10, 0, 16))


def test_ledger_profit():
    t = lambda a, q, p, n=P.NAME: {"ticker": n, "action": a, "quantity": q, "price": p}
    got = P.ledger([t("buy", 4, 100_000), t("buy", 1, 999, "금"), t("sell", 1, 100_300)])
    assert (got["qty"], got["cost"], got["realized"]) == (3, 300_000, 300)


def test_income_counts_interest_once_and_not_deposits():
    rp = lambda io, a: {"trde_dt": "20261217", "rmrk_nm": io, "trde_kind_nm": "매매", "io_tp_nm": io, "stk_nm": "일반RP(30일)", "crnc_cd": "KRW", "exct_amt": str(a)}
    dep = {"trde_dt": "20261215", "rmrk_nm": "대체입금", "trde_kind_nm": "입출금", "io_tp_nm": "입금", "crnc_cd": "KRW", "exct_amt": "1000000"}
    use = {"trde_dt": "20270104", "rmrk_nm": "예탁금이용료", "trde_kind_nm": "입출금", "io_tp_nm": "입금", "crnc_cd": "KRW", "exct_amt": "120"}
    div = {"trde_dt": "20270105", "rmrk_nm": "배당금입금", "io_tp_nm": "입금", "stk_nm": "SCHD", "crnc_cd": "USD", "exct_amt": "0", "fc_exct_amt": "1.25"}
    assert P.income([dep, rp("매수", 270_000)], 270_000) == []
    got = P.income([dep, rp("매수", 270_000), rp("매도", 270_560), use, div], 0)
    assert [(x["name"], x["krw"], x["usd"]) for x in got] == [("예탁금이용료", 120, 0), ("SCHD 배당금입금", 0, 1.25), ("RP 이자", 560, 0)]
    assert P.income([rp("매수", 270_000)], None) == []          # RP 잔고를 못 읽으면 세지 않음


class _M:
    trades: list = []
    @staticmethod
    def load_config(): return {}
    @staticmethod
    def resolve_capital(_): return {"fx": 1400.0, "start_date": "2026-12-15", "account": "실전"}
    @classmethod
    def fetch_v2_trades(cls): return cls.trades
    @staticmethod
    def build_ledger(*_): return {}
    @staticmethod
    def cape_block(): return {"hot": True, "cape": 40.0, "line": 34.0}


def _wire(monkeypatch, held):
    import kiwoom_client as K
    monkeypatch.setattr(P, "holding_qty", lambda mode: held)
    monkeypatch.setattr(K, "get_domestic_orderbook", lambda *a, **k: {"sel_fpr_bid": "+100000", "buy_fpr_bid": "-99995"})
    calls = []
    monkeypatch.setattr(P, "execute", lambda side, n, *a: calls.append((side, n)) or n)
    return calls


def test_run_orders_only_when_live_in_window_and_books_match(monkeypatch, capsys):
    noon, night = datetime(2027, 1, 12, 11, 0, tzinfo=P.KST), datetime(2027, 1, 12, 4, 45, tzinfo=P.KST)
    calls = _wire(monkeypatch, 0)
    assert P.run(_M, "real", "실전", False, 500_000, noon) == 0 and not calls        # 미리보기
    assert P.run(_M, "real", "실전", True, 500_000, night) == 0 and not calls        # 시간 밖
    assert P.run(_M, "real", "실전", True, None, noon) == 0 and not calls            # 잔고 못 읽음
    assert P.run(_M, "real", "실전", True, 500_000, noon) == 4 and calls == [("buy", 4)]
    calls = _wire(monkeypatch, 3)                                                    # 계좌 3주 · 장부 0주
    assert P.run(_M, "real", "실전", True, 500_000, noon) == 0 and not calls
    assert "주문을 멈춤" in capsys.readouterr().out


def test_real_fee_and_breakeven():
    buy = {"io_tp_nm": "매수", "crnc_cd": "USD", "fc_trde_amt": "200.00", "fc_cmsn": "0.14"}
    assert abs(P.us_fee_rate([buy, {"io_tp_nm": "입금", "crnc_cd": "USD", "fc_trde_amt": "9", "fc_cmsn": "1"}]) - .0007) < 1e-9
    assert P.us_fee_rate([{"io_tp_nm": "매수", "crnc_cd": "KRW", "trde_amt": "270000"}]) is None
    assert (P.breakeven_days(.0007, .04), P.breakeven_days(.0025, .04)) == (16, 54)


def test_usd_waits_long_enough_to_beat_the_fee():
    f = lambda over, be, usd=1000.0, short=0.0, held=0, d=D: P.decide_usd(usd, short, over, 100.0, held, be, d)[:2]
    assert f(.08, 16) == ("buy", 9) and f(.06, 16)[0] == "hold"      # 수수료 0.07%: 7% 넘게 위면
    assert f(.12, 54)[0] == "hold" and f(.16, 54) == ("buy", 9)      # 수수료 0.25%: 15% 넘게 위라야
    assert f(.20, 16, short=600) == ("buy", 3)                        # 곧 쓸 달러는 남김
    assert f(.20, 16, usd=100, short=400, held=9) == ("sell", 4)      # 모자라면 그만큼 팖
    assert f(.05, 16, held=9) == ("sell", 9) and f(.30, 16, held=9, d=date(2027, 12, 29)) == ("sell", 9)
    assert f(None, 16, held=9)[0] == "hold"


def test_us_window_follows_new_york():
    k = lambda *a: datetime(*a, tzinfo=P.timezone.utc)
    assert P.in_us_window(k(2027, 1, 12, 15, 20)) and not P.in_us_window(k(2027, 1, 12, 14, 20))
    assert P.in_us_window(k(2027, 7, 13, 14, 20)) and not P.in_us_window(k(2027, 7, 13, 19, 20))
    assert not P.in_us_window(k(2026, 12, 24, 17, 20))                 # 성탄절 전날은 13시에 닫음


def test_run_us_uses_only_dollars_fa_made(monkeypatch, capsys):
    import fa_real
    import auto_trade_loop_kiwoom as A
    import kiwoom_client as K
    nyt = datetime(2027, 1, 12, 16, 0, tzinfo=P.timezone.utc)
    held, own, calls = {"n": 0}, {"v": 1000.0}, []
    monkeypatch.setattr(P, "history", lambda *a: [])
    monkeypatch.setattr(P, "sgov_yield", lambda: .04)
    monkeypatch.setattr(fa_real, "real_usd", lambda *a: own["v"])
    monkeypatch.setattr(A, "_overseas_holding", lambda *a: {"qty": held["n"], "avg_price": 100.0} if held["n"] else None)
    monkeypatch.setattr(K, "get_overseas_orderbook", lambda *a, **k: {"sel_1bid": "+100.00", "buy_1bid": "-99.99"})
    monkeypatch.setattr(P, "execute_us", lambda side, n, *a: calls.append((side, n)) or n)
    go = lambda live=True, usd=5000.0, krw=1e6, now=nyt: P.run_us(_M, "real", "실전", live, {"usd": usd, "krw": krw}, 1e6, now)
    assert go() == 9 and calls == [("buy", 9)]                         # 계좌에 $5,000 있어도 FA가 번 $1,000 만큼만
    assert go(usd=300.0) == 2                                           # 아직 안 들어온 달러는 안 씀
    calls.clear(); own["v"] = 0.0
    assert go() == 0 and go(usd=None) == 0 and go(krw=None) == 0
    own["v"] = 1000.0
    assert go(live=False) == 0 and go(now=datetime(2027, 1, 12, 3, 0, tzinfo=P.timezone.utc)) == 0
    held["n"] = 3                                                       # 장부에 없는 3주
    assert go() == 0 and not calls and "주문을 멈춤" in capsys.readouterr().out


def test_real_krw_never_counts_dollars():
    import fa_real
    assert fa_real.real_krw({"krw": 700_000}, 900_000) == 700_000
    assert fa_real.real_krw({"krw": None}, 900_000) is None


def test_gold_idle_money_is_parked_even_near_the_line():
    """12-18 인선("금 칸도"): 금 칸 다음 차례 몫(always)은 CAPE 와 상관없이 맡긴다. 그 몫이 없으면 예전과 같다."""
    assert P.decide(1_000_000, 300_000, 500_000, .055, PX, 0, D, always=300_000)[:2] == ("buy", 4)   # 기준선 5~6%: 금 몫만
    assert P.decide(1_000_000, 300_000, 500_000, .055, PX, 0, D)[0] == "hold"
    assert P.decide(1_000_000, 300_000, 500_000, .02, PX, 0, D, always=300_000)[:2] == ("buy", 4)    # CAPE 풀려도 금 몫은 맡김
    assert P.decide(400_000, 300_000, 500_000, .02, PX, 3, D, always=300_000)[:2] == ("sell", 2)     # 풀리면 쓸 돈은 먼저 채움
    assert P.decide(100_000, 100_000, 100_000, .20, PX, 5, date(2027, 12, 29), always=300_000)[:2] == ("sell", 4)   # 연말엔 금 몫까지 현금으로


def test_mock_accounts_use_the_same_idle_rules_per_currency():
    """12-18 인선("FA system도 같은 방식 … 하나로 통일" → 모의도 실전처럼): 모의 계좌는 통화별로 같은 rp_room 을 돌린다.
    쓸 수 있는 돈 = 장부 칸 현금 − 이미 맡긴 돈 + 맡겨서 번 돈(한투 계좌의 전략 밖 원화는 쓰지 않는다)."""
    from types import SimpleNamespace as N
    import parking as P
    sl = lambda cur, rule="curve", w=.26: N(currency=cur, rule=rule, weight=w)
    cfg = {"start_date": "2026-11-10", "monthly": 0}
    d = date(2026, 12, 18)
    # 국내 ETF 구성(키움 국내포트): TQ·QL·QQ 가 CAPE 로 기다리면 TQ 는 공포 매수 몫 25%만 남기고 쉼
    pos = {"TQ": N(cash=100_000_000.0, cost=0.0, sleeve=sl("KRW")), "QL": N(cash=50_000_000.0, sleeve=sl("KRW")),
           "QQ": N(cash=10_000_000.0, sleeve=sl("KRW")), "CCD": N(cash=1_000_000.0, sleeve=sl("KRW", "peace", .01))}
    trades = [{"ticker": P.NAME, "action": "buy", "quantity": 100, "price": 100_000, "trade_date": "2026-12-17"}]
    cash, room, book = P.mock_pool(pos, cfg, trades, "KRW", d, True, {"CCD": 9_000.0})
    assert cash == 161_000_000 - 10_000_000
    assert room["wait"] == 75_000_000 + 50_000_000 + 10_000_000
    # 곧 쓸 돈 = TQ 공포 매수 몫 2,500만 + 커버드콜 100만(10% = 10만 ≥ 1주라 1주 못 사는 칸 아님)
    assert room["need"] == 26_000_000 and room["lot_wait"] == 0
    side, n, _ = P.decide(cash, room["need"], room["need"] + room["wait"], .10, 102_000.0, int(book["qty"]), d)
    assert side == "buy" and n == (151_000_000 - 26_000_000 - 520_000) // 102_000
    # 한투 v2 달러 칸: 원화 칸은 빼고 달러만, 통합증거금(÷0.95)은 없다
    pos = {"QLD": N(cash=20_000.0, sleeve=sl("USD")), "SCHD": N(cash=1_000.0, sleeve=sl("USD", "dca", .03)),
           "CC_NAS": N(cash=5_000_000.0, sleeve=sl("KRW", "peace", .01))}
    usd, room, _ = P.mock_pool(pos, cfg, [], "USD", d, True, {"SCHD": 33.0})
    assert usd == 21_000 and room["wait"] == round(20_000 * 1.011) and room["need"] == round(1_000 * 1.011)
    # CAPE 를 못 읽으면(기다리지 않음) 다 곧 쓸 돈
    assert P.mock_pool(pos, cfg, [], "USD", d, False, {})[1]["wait"] == 0
