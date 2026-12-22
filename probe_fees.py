"""확인용(2026-12-22 인선 "FA System 장부에 실제 수수료"): 모의 두 계좌가 매매마다 실제로 뗀 수수료를 증권사에서 읽어 본다.
조회만 한다(주문 없음). 열쇠·계좌번호는 출력하지 않는다."""
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
START = "20261027"
TODAY = datetime.now(KST).strftime("%Y%m%d")
SKIP = {"acnt_no", "cano", "acct_no", "ctac_tlno"}


def show(title, rows, n=60):
    print(f"\n=== {title}: {len(rows)}줄")
    if rows:
        print("칸:", ", ".join(k for k in rows[0] if k not in SKIP))
    for r in rows[:n]:
        print({k: v for k, v in r.items() if k not in SKIP and str(v).strip() not in ("", "0", "0.00", "000000000000000")})


def kiwoom():
    import kiwoom_client as K
    try:
        show("키움 국내 kt00015 위탁종합거래내역", K.get_account_history(START, TODAY, mode=K.MODE))
    except Exception as e:
        print("키움 kt00015 실패", type(e).__name__, str(e)[:200])
    try:
        d = K._post_readonly(K.MODE, "domestic", "kt00007", "/api/dostk/acnt", {
            "ord_dt": "20261222", "qry_tp": "1", "stk_bond_tp": "1", "sell_tp": "0", "stk_cd": "", "fr_ord_no": "", "dmst_stex_tp": "%"})
        show("키움 국내 kt00007 12-22 체결", d.get("acnt_ord_cntr_prps_dtl", []), 5)
    except Exception as e:
        print("키움 kt00007 실패", type(e).__name__, str(e)[:200])


def kis():
    import live_order_executor as L, overseas_order_executor as O
    try:
        params = {"CANO": L._cano(), "ACNT_PRDT_CD": L.ACNT_PRDT_CD, "INQR_STRT_DT": START, "INQR_END_DT": TODAY,
                  "SLL_BUY_DVSN_CD": "00", "PDNO": "", "CCLD_DVSN": "01", "INQR_DVSN": "00", "INQR_DVSN_3": "00",
                  "ORD_GNO_BRNO": "", "ODNO": "", "INQR_DVSN_1": "", "CTX_AREA_FK100": "", "CTX_AREA_NK100": "", "EXCG_ID_DVSN_CD": "KRX"}
        L._throttle()
        j = L._get_with_retry(f"{L.BASE_URL}/uapi/domestic-stock/v1/trading/inquire-daily-ccld",
                              headers={**L._headers("VTTC0081R"), "tr_cont": ""}, params=params).json()
        print("\nKIS 국내 응답:", j.get("rt_cd"), j.get("msg1"))
        show("KIS 국내 체결(output1)", j.get("output1", []))
        print("KIS 국내 합계(output2):", j.get("output2"))
    except Exception as e:
        print("KIS 국내 실패", type(e).__name__, str(e)[:200])
    for excg in ("NASD", "AMEX", "NYSE"):
        try:
            params = {"CANO": O._cano(), "ACNT_PRDT_CD": O.ACNT_PRDT_CD, "PDNO": "", "ORD_STRT_DT": START, "ORD_END_DT": TODAY,
                      "SLL_BUY_DVSN": "00", "CCLD_NCCS_DVSN": "01", "OVRS_EXCG_CD": excg, "SORT_SQN": "DS",
                      "ORD_DT": "", "ORD_GNO_BRNO": "", "ODNO": "", "CTX_AREA_NK200": "", "CTX_AREA_FK200": ""}
            O._throttle()
            j = O._get_with_retry(f"{O.BASE_URL}/uapi/overseas-stock/v1/trading/inquire-ccnl",
                                  headers={**O._headers("VTTS3035R"), "tr_cont": ""}, params=params).json()
            show(f"KIS 해외 체결 {excg} ({j.get('rt_cd')} {j.get('msg1')})", j.get("output", []))
        except Exception as e:
            print("KIS 해외 실패", excg, type(e).__name__, str(e)[:200])


if __name__ == "__main__":
    kiwoom()
    kis()
