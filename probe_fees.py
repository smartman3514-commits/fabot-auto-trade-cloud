"""확인용(2026-12-22 인선 "FA System 장부에 실제 수수료"): 모의 두 계좌가 매매마다 실제로 뗀 수수료를 증권사에서 읽어 본다.
조회만 한다(주문 없음). 열쇠·계좌번호는 출력하지 않는다."""
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
DAYS = ["20261027", "20261028", "20261030", "20261102", "20261104", "20261105", "20261109", "20261110",
        "20261120", "20261123", "20261210", "20261221", "20261222"]


def kiwoom():
    import kiwoom_client as K
    for d in DAYS:
        try:
            j = K._post_readonly(K.MODE, "domestic", "ka10170", "/api/dostk/acnt", {"base_dt": d, "ottks_tp": "1", "ch_crd_tp": "0"})
            rows = j.get("tdy_trde_diary") or []
            tot = {k: v for k, v in j.items() if k.startswith("tot_")}
            print(d, "합계", tot)
            for r in rows:
                print("   ", {k: v for k, v in r.items() if str(v).strip() not in ("", "0", "0.00")})
        except Exception as e:
            print(d, "키움 ka10170 실패", type(e).__name__, str(e)[:200])


def kis_usd():
    import account_check as A
    import fabot_v2 as v2, parking
    import overseas_order_executor as O
    cfg = v2.resolve_capital(v2.load_config())
    trades = v2.fetch_v2_trades()
    pos = v2.build_ledger(cfg, trades)
    sg = parking.ledger(trades, parking.USD_NAME)
    usd_real = O.get_overseas_order_capacity("TQQQ", "NASD", 100.0)["cash"]
    usd_book = sum(p.cash for p in pos.values() if p.sleeve.currency == "USD") - sg["cost"] + sg["realized"]
    print(f"한투 달러: 실제 ${usd_real:,.4f} · 장부 ${usd_book:,.4f} · 차이 ${usd_book - usd_real:,.4f}")


if __name__ == "__main__":
    kiwoom()
    try:
        kis_usd()
    except Exception as e:
        print("한투 달러 실패", type(e).__name__, str(e)[:300])
