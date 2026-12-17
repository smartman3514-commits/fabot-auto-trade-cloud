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


def test_usd_notice_uses_real_fee(monkeypatch):
    buy = {"io_tp_nm": "매수", "crnc_cd": "USD", "fc_trde_amt": "200.00", "fc_cmsn": "0.14"}
    assert abs(P.us_fee_rate([buy, {"io_tp_nm": "입금", "crnc_cd": "USD", "fc_trde_amt": "9", "fc_cmsn": "1"}]) - .0007) < 1e-9
    assert P.us_fee_rate([{"io_tp_nm": "매수", "crnc_cd": "KRW", "trde_amt": "270000"}]) is None
    assert P.usd_notice(50, .0007, 100.6, .04) is None                           # 1주도 안 되면 조용히
    assert "16일 넘게" in P.usd_notice(1000, .0007, 100.6, .04)
    assert "0.25%면 54일" in P.usd_notice(1000, None, 100.6, .04)


def test_usd_notice_only_after_a_live_sale(monkeypatch):
    import fa_real
    sent = []
    monkeypatch.setattr(fa_real, "telegram", sent.append)
    monkeypatch.setattr(P, "history", lambda *a: [])
    monkeypatch.setattr(P, "sgov_yield", lambda: (100.6, .04))
    b, sale = {"won": {"usd": 900.0}}, "매매기록 저장 완료: 실전 sell TQQQ 10주"
    fa_real.tell_usd(b, "real", "2026-12-15", sale, False)
    fa_real.tell_usd(b, "real", "2026-12-15", "매매기록 저장 완료: 실전 buy TQQQ 10주", True)
    fa_real.tell_usd(b, "real", "2026-12-15", "매매기록 저장 완료: 실전 sell ACE KRX금현물(411060) 1주", True)
    fa_real.tell_usd({"won": {"usd": 0}}, "real", "2026-12-15", sale, True)
    assert not sent
    fa_real.tell_usd(b, "real", "2026-12-15", sale, True)
    assert len(sent) == 1 and "$900.00" in sent[0]
