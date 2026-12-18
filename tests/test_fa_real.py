"""2026-12-15 인선(실전투자): FA 투자 여정 구성 → 키움 실계좌 장부. 넣는 날·칸 비중·계좌 돈 확인·미리보기."""
import json
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fa_real  # noqa: E402
import live_book  # noqa: E402

P5 = {"TQQQ": 0.26, "QLD": 0.26, "QQQM": 0.0557, "SCHD": 0.0557, "CC": 0.0186, "CASH": 0, "GOLD": 0.35}
P1 = {"TQQQ": 0, "QLD": 0, "QQQM": 0.15, "SCHD": 0.1875, "CC": 0.15, "CASH": 0.2625, "GOLD": 0.25}


def test_deposit_days_first_open_day_each_month():
    days = live_book.deposit_days(date(2026, 12, 15), date(2027, 3, 10))
    assert days == [date(2026, 12, 15), date(2027, 1, 4), date(2027, 2, 1), date(2027, 3, 2)]   # 1/1 휴일·주말 건너뜀, 3/1 휴일
    assert live_book.deposit_days(date(2026, 12, 15), date(2026, 12, 14)) == []
    dep = live_book.deposits({"start_date": "2026-12-15", "lump": 0, "monthly": 1e6}, date(2027, 1, 4))
    assert dep == [(date(2026, 12, 15), 1e6), (date(2027, 1, 4), 1e6)]
    assert live_book.deposits({"start_date": "2026-12-15", "lump": 5e6, "monthly": 1e6}, date(2026, 12, 20))[0][1] == 6e6


def test_split_weights_defense_and_universe():
    w = live_book.split_weights(P5, "half", "us")
    assert abs(sum(w.values()) - 1) < 1e-9 and abs(w["SCHD"] - w["BRK"]) < 1e-12 and w["CC_DIV"] == w["CC_NAS"]
    assert live_book.split_weights(P5, "schd", "us")["BRK"] == 0
    k = live_book.split_weights(P1, "brk", "kr")
    assert set(k) == {"TQ", "QL", "QQ", "DIV", "CCD", "CCN", "GOLD", "CASH"} and abs(k["CASH"] - 0.2625) < 1e-9


def test_fund_splits_each_deposit_and_converts_dollar_sleeves():
    class S:
        def __init__(self, key, w, cur):
            self.key, self.weight, self.currency = key, w, cur

    class Pos:
        def __init__(self, s):
            self.sleeve, self.cash, self.capital = s, 0.0, 0.0
    pos = {k: Pos(S(k, w, c)) for k, w, c in (("TQQQ", .5, "USD"), ("GOLD", .3, "KRW"), ("CASH", .2, "KRW"))}
    put = live_book.fund(pos, {"start_date": "2026-12-15", "monthly": 1e6}, date(2027, 1, 4), lambda d: 1400.0 if d.year == 2026 else 1500.0)
    assert put == 2e6
    assert abs(pos["TQQQ"].cash - (5e5 / 1400 + 5e5 / 1500)) < 1e-9 and pos["GOLD"].cash == 6e5 and pos["CASH"].cash == 4e5


def test_build_config_keeps_books_apart():
    base = json.load(open(os.path.join(os.path.dirname(fa_real.__file__), "real_config.json"), encoding="utf-8"))
    import rebalance as RB
    assert base["approval"]["required"] is True   # 실전은 늘 승인이 필요한 계좌다. 12-17 인선이 한 번 승인해 켰다(approved)
    assert RB.blocked({**base, "approval": {**base["approval"], "approved": False}})        # 끄면 언제든 미리보기로 돌아간다
    assert not RB.blocked({**base, "approval": {**base["approval"], "approved": True}})
    link = {"profile": "p5", "defense": "half", "weights": P5, "lump": 0, "monthly": 1e6, "universe": "kr", "start_date": "2026-12-16"}
    c = fa_real.build_config(base, link)
    assert c["account"] == "키움 실전 국내" and c["book"] == "kr_real" and c["broker"] == "kiwoom"
    assert fa_real.build_config(base, {**link, "universe": "us"})["book"] == "v2_real"


def test_summary_uses_product_names_and_marks_preview():
    out = "x\n-> 실전 QQQ 매수 1주 @ 약 $250.00 (dry-run, 주문 안 냄) — 투자 비중 0% → 목표 40%\n-> v2 다른 계좌\n"
    t = fa_real.summary(out, "실전", {"QQQ": "QQQM"}, preview=True)
    assert "미리보기" in t and "• QQQM 매수 1주" in t and "다른 계좌" not in t
    assert fa_real.summary("아무것도 없음", "실전", {}, False) is None


def test_no_key_skips_quietly(monkeypatch, capsys):
    monkeypatch.delenv("KIWOOM_APP_KEY", raising=False)
    monkeypatch.delenv("FA_INTERNAL_KEY", raising=False)
    assert fa_real.main([]) == 0
    assert "열쇠" in capsys.readouterr().out


def test_no_key_but_linked_reports_no_key(monkeypatch):
    """12-15 인선("API 연결은요?"): 연결은 됐는데 실계좌 열쇠가 없으면 FA 투자 여정 칸에 '열쇠 없음'을 남긴다."""
    monkeypatch.delenv("KIWOOM_APP_KEY", raising=False)
    monkeypatch.setenv("FA_INTERNAL_KEY", "k")
    monkeypatch.setattr(fa_real, "fetch_link", lambda: {"linked": True, "plan_status": "running"})
    got = []
    monkeypatch.setattr(fa_real, "report_status", lambda state, **kw: got.append((state, kw)))
    assert fa_real.main([]) == 0 and got == [("no_key", {"run": "check"})]


def test_account_check_sends_only_last4(monkeypatch):
    import kiwoom_client as K
    monkeypatch.setattr(K, "get_account_no", lambda mode="demo": "5512-3456-78")
    monkeypatch.setattr(K, "get_domestic_cash_balance", lambda mode="demo": {"ord_alow_amt": "1000000"})
    assert fa_real.account_check("real") == {"acct_tail": "5678", "buying_power": 1e6}


def test_account_no_failure_does_not_block(monkeypatch):
    import kiwoom_client as K
    def boom(mode="demo"):
        raise RuntimeError("ka00001")
    monkeypatch.setattr(K, "get_account_no", boom)
    monkeypatch.setattr(K, "get_domestic_cash_balance", lambda mode="demo": {"ord_alow_amt": "500000"})
    assert fa_real.account_check("real") == {"buying_power": 5e5}


def test_why_shows_broker_message_but_hides_keys(monkeypatch):
    import fa_real as R
    monkeypatch.setenv("KIWOOM_APP_KEY", "realkeyABC123")
    exc = RuntimeError("Kiwoom 토큰 발급 실패 (mode=real, market=all): {'return_code': 3, 'return_msg': '허용되지 않은 IP 입니다', 'appkey': 'realkeyABC123', 'token': 'zzz'}")
    out = R.why(exc)
    assert out.startswith("RuntimeError: ")
    assert "허용되지 않은 IP" in out and "return_code" in out
    assert "realkeyABC123" not in out and "zzz" not in out
    assert "x" * 40 not in R.why(RuntimeError("x" * 40))


def test_fetch_link_retries_once_on_timeout(monkeypatch):
    import requests
    import fa_real as R
    monkeypatch.setenv("FA_INTERNAL_KEY", "k" * 10)
    calls = []

    class Ok:
        def raise_for_status(self):
            pass

        def json(self):
            return {"linked": True}

    def fake_get(*a, **kw):
        calls.append(1)
        if len(calls) == 1:
            raise requests.ReadTimeout("slow")
        return Ok()

    monkeypatch.setattr(R.requests, "get", fake_get)
    assert R.fetch_link() == {"linked": True}
    assert len(calls) == 2


def test_relay_only_for_real_mode(monkeypatch):
    import kiwoom_client as K
    monkeypatch.setenv("KIWOOM_RELAY_URL", "https://relay.example/")
    monkeypatch.setenv("KIWOOM_RELAY_KEY", "r" * 20)
    assert K._base_url("real") == "https://relay.example"
    assert K._relay_header("real") == {"x-relay-key": "r" * 20}
    assert K._base_url("demo") == K.DEMO_BASE_URL      # 모의는 늘 직접
    assert K._relay_header("demo") == {}
    monkeypatch.delenv("KIWOOM_RELAY_KEY")
    assert K._base_url("real") == K.REAL_BASE_URL       # 둘 다 있어야 켜짐
    assert K._relay_header("real") == {}


def test_kiwoom_http_error_keeps_message(monkeypatch):
    import kiwoom_client as K
    import fa_real as R

    class Resp:
        status_code = 400
        text = '{"error":"BAD_REQUEST","status":400,"message":"Required request body is missing"}'

    try:
        K._raise_http(Resp(), "토큰 (real/domestic)")
    except RuntimeError as exc:
        out = R.why(exc)
    assert "HTTP 400" in out and "Required request body is missing" in out

    class Ok:
        status_code = 200
        text = "{}"
    K._raise_http(Ok(), "x")   # 200 은 그냥 통과


def test_tee_reconfigure_passes_through():
    import io
    import fa_real as R

    class S(io.StringIO):
        got = None

        def reconfigure(self, **kw):
            S.got = kw

    a, b = S(), io.StringIO()
    t = R._Tee(a, b)
    t.reconfigure(encoding="utf-8")   # 멈추면 안 됨
    assert S.got == {"encoding": "utf-8"}
    t.write("x")
    assert a.getvalue() == "x" and b.getvalue() == "x"


def _pos(**cash):
    from types import SimpleNamespace as N
    cur = {"TQQQ": "USD", "GOLD": "KRW", "CASH": "KRW"}
    rule = {"TQQQ": "curve", "GOLD": "gold", "CASH": "cash"}
    w = {"TQQQ": .5, "GOLD": .3, "CASH": .2}
    return {k: N(cash=v, sleeve=N(currency=cur[k], rule=rule[k], weight=w[k])) for k, v in cash.items()}


def test_rp_room_keeps_what_fa_may_spend():
    from datetime import date
    import fa_real as R
    pos = _pos(TQQQ=100.0, GOLD=300_000.0, CASH=200_000.0)   # 달러 칸 $100, 금 칸 30만, 현금 칸 20만
    cfg = {"start_date": "2026-12-15", "monthly": 1_000_000}
    out = R.rp_room(pos, 1400.0, 1_000_000, cfg, date(2026, 12, 16))
    need = 300_000 + 100 * 1400 * 1.011 / 0.95
    assert out["need"] == round(need)
    assert out["room"] == round(1_000_000 - need - R.DEPOSIT_BUFFER)   # 현금 칸 20만은 RP 가능 쪽
    assert "next_deposit" not in out


def test_rp_room_day_before_monthly_deposit():
    from datetime import date
    import fa_real as R
    pos = _pos(TQQQ=0.0, GOLD=0.0, CASH=0.0)
    cfg = {"start_date": "2026-12-15", "monthly": 1_000_000}
    out = R.rp_room(pos, 1400.0, 2_000_000, cfg, date(2026, 12, 31))   # 다음 거래일 2027-01-04(1/1 휴일, 주말)
    assert out["next_deposit"]["date"] == "2027-01-04"
    add = 1_000_000 * .3 + 1_000_000 * .5 * 1.011 / 0.95
    assert out["next_deposit"]["add"] == round(add)
    assert out["room_next"] == round(2_000_000 - add - R.DEPOSIT_BUFFER)
    assert "next_deposit" not in R.rp_room(pos, 1400.0, 2_000_000, cfg, date(2026, 12, 16))


def test_won_view_unexchanged_money_stays_won():
    """12-16 인선("이게 실제에요?"): 안 산 달러 칸 몫은 환율이 올라도 원화 그대로."""
    from datetime import date
    import fa_real as R
    rate = {date(2026, 12, 15): 1300.0, date(2026, 12, 20): 1400.0, date(2027, 1, 10): 1500.0, date(2027, 1, 12): 1450.0}
    dep = [(date(2026, 12, 15), 1_000_000.0)]
    assert R.won_view(dep, .6, [], rate.get) == {"krw": 600_000.0, "usd": 0.0, "cost": {}}
    buy = {"date": "2026-12-20", "name": "TQQQ", "action": "buy", "qty": 2.0, "price": 50.0}
    out = R.won_view(dep, .6, [buy], rate.get)
    assert out == {"krw": 460_000.0, "usd": 0.0, "cost": {"TQQQ": 140_000.0}}          # $100 × 1400원이 실제로 나감
    sell = {"date": "2027-01-10", "name": "TQQQ", "action": "sell", "qty": 1.0, "price": 60.0}
    out = R.won_view(dep, .6, [buy, sell], rate.get)
    assert out == {"krw": 460_000.0, "usd": 60.0, "cost": {"TQQQ": 70_000.0}}           # 판 돈은 진짜 달러
    again = {"date": "2027-01-12", "name": "SCHD", "action": "buy", "qty": 1.0, "price": 80.0}
    out = R.won_view(dep, .6, [buy, sell, again], rate.get)
    assert out["usd"] == 0.0 and out["krw"] == 460_000.0 - 20 * 1450                    # 진짜 달러 $60 먼저, 모자란 $20만 원화에서


def test_account_cash_reads_settled_and_survives_failure(monkeypatch):
    import fa_real as R
    import kiwoom_client as K
    monkeypatch.setattr(K, "get_domestic_cash_balance", lambda mode: {"d2_entra": "000001000000", "ord_alow_amt": "999"})
    monkeypatch.setattr(K, "get_overseas_cash_balance", lambda mode: {"d4_usd_fx_entr": "0.00", "d0_usd_fx_entr": "12.50"})
    assert R.account_cash("real") == {"krw": 1_000_000.0, "usd": 12.5}
    # 12-16 실계좌 실측: 결제 대기가 없으면 d2_entra 가 0 — 예수금을 본다
    monkeypatch.setattr(K, "get_domestic_cash_balance", lambda mode: {"entr": "1000000", "d2_entra": "0", "ord_alow_amt": "1000000"})
    assert R.account_cash("real")["krw"] == 1_000_000.0
    monkeypatch.setattr(K, "get_domestic_cash_balance", lambda mode: {"entr": "1000000", "d2_entra": "0", "ord_alow_amt": "300000"})
    assert R.account_cash("real")["krw"] == 300_000.0

    def boom(mode):
        raise RuntimeError("x")
    monkeypatch.setattr(K, "get_overseas_cash_balance", boom)
    assert R.account_cash("real") == {"krw": 300_000.0, "usd": None}   # 달러를 못 읽어도 원화는 그대로


def test_kiwoom_rest_never_orders_twice(monkeypatch):
    """12-17: 첫 주문이 실패로 보였어도 키움에 들어가 있으면 같은 수량을 또 내지 않는다."""
    import time
    import fabot_kr
    import fabot_v2 as V
    import kiwoom_client as K
    monkeypatch.setattr(time, "sleep", lambda s: None)
    held, oso = {"n": 5}, {"rows": []}
    monkeypatch.setattr(fabot_kr, "_holding_qty", lambda code: held["n"])
    monkeypatch.setattr(K, "get_domestic_unfilled_orders", lambda stk_cd, mode: {"oso": oso["rows"]})
    assert V._kiwoom_rest("411060", 2, 0, 5) == 2                                   # 정말 안 들어갔으면 남은 만큼
    oso["rows"] = [{"oso_qty": "2", "io_tp_nm": "+매수"}]
    assert V._kiwoom_rest("411060", 2, 0, 5) == 0                                   # 걸려 있으면 또 안 냄
    oso["rows"] = []; held["n"] = 7
    assert V._kiwoom_rest("411060", 2, 0, 5) == 0                                   # 이미 샀으면 또 안 냄
    held["n"] = 6
    assert V._kiwoom_rest("411060", 2, 0, 5) == 1

    def boom(stk_cd, mode):
        raise RuntimeError("x")
    monkeypatch.setattr(K, "get_domestic_unfilled_orders", boom)
    assert V._kiwoom_rest("411060", 2, 0, 5) == 0                                   # 못 물어보면 안 냄


def test_domestic_buy_does_not_duplicate_after_relay_error(monkeypatch):
    """중계 502 로 추격이 멈췄는데 실제로는 다 체결된 경우: 주문 0번 더, 기록은 2주."""
    import time
    import auto_trade_loop_kiwoom as A
    import cooldown
    import fabot_kr
    import fabot_v2 as V
    import fill_price
    import kiwoom_client as K
    from types import SimpleNamespace as N
    monkeypatch.setattr(time, "sleep", lambda s: None)
    seq = [0, 2, 2, 2, 2]
    monkeypatch.setattr(fabot_kr, "_holding_qty", lambda code: seq.pop(0) if len(seq) > 1 else seq[0])
    monkeypatch.setattr(K, "get_domestic_orderbook", lambda code, mode: {"sel_fpr_bid": "22000"})
    monkeypatch.setattr(K, "get_domestic_unfilled_orders", lambda stk_cd, mode: {"oso": []})
    sent, logged = [], []
    monkeypatch.setattr(K, "place_domestic_order", lambda *a, **k: sent.append(a) or {"return_code": 0, "ord_no": "1"})
    monkeypatch.setattr(cooldown, "log_trade", lambda **k: logged.append(k))
    monkeypatch.setattr(fill_price, "safe", lambda *a: 22000.0)
    monkeypatch.setattr(V, "kr_chase_seconds", lambda s: 60.0)

    class Chase:
        filled_qty = 0

        def __init__(self, *a, max_seconds=0, **k):
            self.max_seconds = max_seconds

        def run(self):
            raise RuntimeError("Kiwoom HTTP 502")
    monkeypatch.setattr(A, "KiwoomChaseOrder", Chase)
    p = V._domestic_buy(N(code="411060", key="GOLD", ledger="ACE KRX금현물(411060)"), 46_000, 20, False, "시험")
    V.kr_settle([p])
    assert sent == [] and [x["quantity"] for x in logged] == [2]


def test_rp_room_counts_only_truly_idle_money():
    """12-17: CAPE 가 막는 동안 QLD·QQQM 몫은 RP 가능. 12-18: TQQQ 는 공포 매수 몫(25%)만 남기고 나머지도 쉬는 돈."""
    from datetime import date
    from types import SimpleNamespace as N
    import fa_real as R
    mk = lambda cash, cur, w, rule="x": N(cash=cash, sleeve=N(currency=cur, rule=rule, weight=w))
    pos = {"TQQQ": mk(200.0, "USD", .26), "QLD": mk(200.0, "USD", .26), "QQQ": mk(50.0, "USD", .06), "GOLD": mk(350_000.0, "KRW", .42)}
    cfg = {"start_date": "2026-12-15", "monthly": 1_000_000}
    d, m = date(2026, 12, 17), 1.011 / .95
    out = R.rp_room(pos, 1400.0, 1_000_000, cfg, d, waiting=True)
    assert out["wait"] == round((250 + 150) * 1400 * m) and out["need"] == round(350_000 + 50 * 1400 * m)
    assert out["room"] == round(1_000_000 - 350_000 - 50 * 1400 * m - R.DEPOSIT_BUFFER) and "release" not in out
    off = R.rp_room(pos, 1400.0, 1_000_000, cfg, d)
    assert off["room"] == 0 and off["wait"] == 0 and "release" not in off        # 환율 여유만큼 모자란 것은 알림 대상이 아님
    parked = R.rp_room(pos, 1400.0, 700_000, cfg, d, have=300_000.0, stage="soon")   # 30만 원을 RP 에 넣어 둔 채 쓸 때가 다가옴
    assert parked["release"] == 300_000 and parked["stage"] == "soon"
    assert "release" not in R.rp_room(pos, 1400.0, 700_000, cfg, d, waiting=True, have=300_000.0)


def test_rp_waiting_is_conservative():
    import fa_real as R
    assert R.rp_waiting({"hot": True, "cape": 36.1, "line": 34.1})
    assert not R.rp_waiting({"hot": True, "cape": 35.7, "line": 34.1})            # 기준선에 가까우면(5% 안) 미리 푼다
    st = lambda c: R.rp_stage({"cape": c, "line": 100.0})
    assert st(105.1) is None and st(104.9) == "soon" and st(103.1) == "soon" and st(102.9) == "now" and st(90.0) == "now"
    assert R.rp_stage({"hot": True, "cape": None, "line": None}) is None          # 못 읽었다고 팔라고 하지 않는다
    assert not R.rp_waiting({"hot": False, "cape": 33.0, "line": 34.1})
    assert not R.rp_waiting({"hot": True, "cape": None, "line": None}) and not R.rp_waiting(None)


def test_account_rp_and_release_uses_what_is_really_there(monkeypatch):
    """12-17 인선: RP 를 샀는지 키움에서 확인한다."""
    from datetime import date
    from types import SimpleNamespace as N
    import fa_real as R
    import kiwoom_client as K
    monkeypatch.setattr(K, "get_today_account_status", lambda mode: {"rp_evlt_amt": "000000270000"})
    assert R.account_rp("real") == 270_000.0
    monkeypatch.setattr(K, "get_today_account_status", lambda mode: {"rp_evlt_amt": "0"})
    assert R.account_rp("real") == 0.0

    def boom(mode):
        raise RuntimeError("x")
    monkeypatch.setattr(K, "get_today_account_status", boom)
    assert R.account_rp("real") is None
    pos = {"GOLD": N(cash=1_000_000.0, sleeve=N(currency="KRW", rule="gold", weight=1.0))}
    cfg = {"start_date": "2026-12-15", "monthly": 0}
    go = lambda bp, have: R.rp_room(pos, 1.0, bp, cfg, date(2026, 12, 17), have=have, stage="now")
    got = go(730_000, 270_000.0)
    assert got["have"] == 270_000 and got["release"] == 270_000 and got["stage"] == "now"
    assert "release" not in go(730_000, 0.0)                      # RP 가 없으면 풀라고 하지 않는다
    assert "release" not in go(730_000, None)                     # 못 읽었으면 이번엔 쉼(다음 실행에 다시)


def test_tqqq_keeps_fear_buy_money():
    """12-18: TQQQ 칸은 칸 크기(현금+산 원가)의 25%를 원화로 남긴다 — 공포 매수 한도 20%보다 넉넉히."""
    from datetime import date
    from types import SimpleNamespace as N
    import fa_real as R
    import fabot_v2 as V
    assert R.DIP_KEEP >= V.DIP_BUDGET
    mk = lambda cash, cost: N(cash=cash, cost=cost, sleeve=N(currency="USD", rule="x", weight=.26))
    m = 1.011 / .95
    got = lambda p: R.rp_room({"TQQQ": p}, 1.0, 10_000, {"start_date": "2026-12-15", "monthly": 0}, date(2026, 12, 17), waiting=True)
    assert got(mk(200.0, 0.0))["wait"] == round(150 * m)            # 아직 안 샀으면 현금의 75%
    assert got(mk(200.0, 200.0))["wait"] == round(100 * m)          # 반쯤 샀으면 (200+200)×25% = 100 남김
    assert got(mk(50.0, 400.0))["wait"] == 0                        # 남은 현금이 공포 매수 몫보다 적으면 묶지 않음
    off = R.rp_room({"TQQQ": mk(200.0, 0.0)}, 1.0, 10_000, {"start_date": "2026-12-15", "monthly": 0}, date(2026, 12, 17))
    assert off["wait"] == 0                                         # CAPE 가 안 막으면 TQQQ 몫은 늘 '곧 쓸 돈'


def test_gold_sleeve_keeps_only_the_unlocked_turn():
    """12-18: 금 칸은 매달 1/6씩 풀린다 — 사흘 안에 풀릴 몫까지만 원화로, 나머지는 gold_wait."""
    from datetime import date
    from types import SimpleNamespace as N
    import fa_real as R
    import fabot_v2 as V
    g = lambda cash, buys=(): N(cash=cash, capital=600_000.0, buys=list(buys), sleeve=N(currency="KRW", rule="gold", weight=.35))
    start = date(2026, 12, 15)
    assert V.gold_unlocked(g(600_000.0), start, date(2026, 12, 18)) == 100_000            # 1/6 차례
    assert V.gold_unlocked(g(555_410.0, [(date(2026, 12, 17), 2, 22_295)]), start, date(2026, 12, 18)) == 100_000 - 44_590
    assert V.gold_unlocked(g(600_000.0), start, date(2027, 1, 15)) == 200_000             # 다음 달 같은 날 2/6
    assert V.gold_unlocked(g(600_000.0), start, date(2027, 12, 15)) == 600_000            # 1년 지나면 전부
    cfg = {"start_date": "2026-12-15", "monthly": 0}
    out = R.rp_room({"GOLD": g(600_000.0)}, 1.0, 1_000_000, cfg, date(2026, 12, 18))
    assert out["gold_wait"] == 500_000 and out["need"] == 100_000
    near = R.rp_room({"GOLD": g(600_000.0)}, 1.0, 1_000_000, cfg, date(2027, 1, 13))      # 사흘 뒤(1/15) 2/6 차례 → 미리 원화로
    assert near["gold_wait"] == 400_000
    # 예전 시험처럼 capital 이 없는 칸은 건드리지 않는다
    assert R.rp_room({"GOLD": N(cash=1.0, sleeve=N(currency="KRW", rule="gold", weight=.3))}, 1.0, 10, cfg, date(2026, 12, 18))["gold_wait"] == 0


def test_sleeves_that_cannot_buy_one_share_are_parked():
    """12-18 인선("1번 방법으로 해요"): 칸 돈이 1주 값에 못 미치면 그 돈도 늘 쉬는 돈(lot_wait). 1주 값이 차면 다시 '곧 쓸 돈'."""
    from types import SimpleNamespace as N
    import fa_real as R
    sl = lambda cur, rule="dca": N(currency=cur, rule=rule, weight=.03)
    cfg = {"start_date": "2026-12-15", "monthly": 0}
    d = date(2026, 12, 18)
    pos = {"SCHD": N(cash=21.0, sleeve=sl("USD")), "BRK": N(cash=21.0, sleeve=sl("USD")),
           "CC_NAS": N(cash=50_000.0, sleeve=sl("KRW", "peace")), "QLD": N(cash=200.0, sleeve=sl("USD", "curve"))}
    px = {"SCHD": 33.69, "BRK": 566.62, "CC_NAS": 9_015.0, "QLD": 74.78}
    mult = 1.011 / .95
    out = R.rp_room(pos, 1.0, 1_000_000, cfg, d, prices=px)
    # SCHD·버크셔는 1주를 못 삼, 커버드콜은 남은 돈의 10%(5,000원) < 1주 → 쉼. QLD 는 1주를 살 수 있어 곧 쓸 돈
    assert out["lot_wait"] == round(42 * mult + 50_000)
    assert out["need"] == round(200 * mult)
    # 1주 값의 90% 넘게 모이면(값이 10% 떨어지면 살 수 있으니) 다시 원화로 남긴다
    pos["SCHD"].cash = 31.0
    assert R.rp_room(pos, 1.0, 1_000_000, cfg, d, prices=px)["lot_wait"] == round(21 * mult + 50_000)
    # 값을 못 읽으면 쉬게 하지 않는다(돈을 묶지 않는 쪽)
    assert R.rp_room(pos, 1.0, 1_000_000, cfg, d)["lot_wait"] == 0
    assert R.rp_room(pos, 1.0, 1_000_000, cfg, d, prices={"SCHD": 0})["lot_wait"] == 0
