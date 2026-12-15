"""FA 실전 — 키움 실계좌 자동매매 (2026-12-15 인선: "FA투자여정에서 설문하고 결정해서, 실전투자로 넘어가는 거죠").

흐름
1. FA 투자 여정 '내 운용'에서 인선이 '실전으로 넘기기'를 누르면 구성(맛·배당 칸 방식)·금액(처음·매달)·상품 방식이 저장된다.
2. 이 스크립트가 매 실행마다 /api/internal/live-plan(내부 열쇠)으로 그것을 읽어, 실전 설정을 임시 파일로 만들고
   - universe "us"(기본): FA 투자 여정과 똑같이 미국 ETF + 원화 칸 → fabot_v2 규칙
   - universe "kr": 국내 상장 ETF만 → fabot_kr 규칙
   을 이 프로세스에서만 KIWOOM_MODE=real 로 돌린다. 모의 자동매매(auto_trade_loop_kiwoom.py·auto_trade_loop.py)는 그대로다.
3. 한 번 승인(real_config.json approval.approved) 전에는 주문 없이 '오늘 이렇게 주문했을 것'만 계산한다.
   승인하면 그다음 실행부터 매매마다 묻지 않고 주문한다(user_entrust_principle — 매매마다 승인 카드 없음).
4. 매달 넣는 돈은 FA 투자 여정처럼 '매달 첫 거래일'에 들어온 것으로 장부에 적는다. 계좌에 실제로 없으면 그만큼 사지 않고 알린다.

열쇠: KIWOOM_APP_KEY / KIWOOM_APP_SECRET(실전 전용 계좌 — 인선이 GitHub Secrets 에 직접 넣는다), FA_INTERNAL_KEY.

    python fa_real.py                  # 지금 시각 기준 미리보기(주문 없음)
    python fa_real.py --market us      # 실행 창과 상관없이 미국장 기준으로 계산(미리보기)
    python fa_real.py --live           # 실행(승인 전이면 그래도 미리보기만)
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
REAL_CONFIG = HERE / "real_config.json"
LIVE_PLAN_URL = os.environ.get("FA_LIVE_PLAN_URL") or "https://fa-journey-391404582003.us-central1.run.app/api/internal/live-plan"
KST = timezone(timedelta(hours=9))
UNI_NAME = {"us": "미국 ETF + 원화 칸", "kr": "국내 상장 ETF만"}


def fetch_link() -> dict:
    key = os.environ.get("FA_INTERNAL_KEY", "").strip()
    if not key:
        raise RuntimeError("FA_INTERNAL_KEY 가 없어요")
    r = requests.get(LIVE_PLAN_URL, headers={"x-fa-key": key}, timeout=25)
    r.raise_for_status()
    return r.json()


def build_config(base: dict, link: dict) -> dict:
    uni = link.get("universe") or "us"
    return {**base, "broker": "kiwoom", "universe": uni, "profile": link["profile"], "defense": link.get("defense") or "half",
            "weights": link["weights"], "lump": float(link.get("lump") or 0), "monthly": float(link.get("monthly") or 0),
            "start_date": link["start_date"], "gold_start": link["start_date"],
            # 상품 방식마다 장부를 따로 둔다(바꿔도 서로 섞이지 않게)
            "account": base["account"] + (" 국내" if uni == "kr" else ""),
            "book": "kr_real" if uni == "kr" else "v2_real", "label": base.get("label") or "실전"}


def telegram(text: str) -> None:
    tok, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not (tok and chat):
        print("(텔레그램 설정 없음 — 보내지 않음)")
        return
    try:
        requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", json={"chat_id": chat, "text": text[:4000]}, timeout=20)
    except requests.RequestException as exc:
        print(f"(텔레그램 보내기 실패: {type(exc).__name__})")


def summary(out: str, label: str, names: dict[str, str], preview: bool) -> str | None:
    """'-> 실전 …' 줄만 모아 짧게. 칸 이름 대신 상품 이름을 먼저 쓴다(feedback_product_names)."""
    lines = []
    for ln in out.splitlines():
        if not ln.startswith(f"-> {label} "):
            continue
        body = ln[len(f"-> {label} "):]
        key = body.split(" ", 1)[0]
        if key in names:
            body = names[key] + body[len(key):]
        lines.append("• " + body)
    if not lines:
        return None
    head = f"🏦 FA 실전(키움) {datetime.now(KST):%m-%d %H:%M}" + (" — 미리보기(주문 안 냄)" if preview else "")
    return head + "\n" + "\n".join(lines)


class _Tee(io.TextIOBase):
    def __init__(self, *streams):
        self.streams = streams

    def write(self, s):
        for st in self.streams:
            st.write(s)
        return len(s)

    def flush(self):
        for st in self.streams:
            st.flush()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FA 실전 — 키움 실계좌(FA 투자 여정에서 넘긴 구성)")
    ap.add_argument("--market", choices=["us", "kr"], help="실행 창과 상관없이 이 시장 기준으로 계산")
    ap.add_argument("--live", action="store_true", help="주문을 낸다(승인 전이면 그래도 미리보기만)")
    args = ap.parse_args(argv)

    base = json.loads(REAL_CONFIG.read_text(encoding="utf-8"))
    mode = base.get("kiwoom_mode") or "real"
    label = base.get("label") or "실전"
    if mode == "real" and not (os.environ.get("KIWOOM_APP_KEY") and os.environ.get("KIWOOM_APP_SECRET")):
        print(f"-> {label} 키움 실계좌 열쇠(KIWOOM_APP_KEY·SECRET)가 아직 없어요 — 건너뜀")
        return 0
    try:
        link = fetch_link()
    except Exception as exc:  # noqa: BLE001
        msg = f"-> {label} FA 투자 여정 실전 연결을 못 읽어 오늘은 쉼 — {type(exc).__name__}"
        print(msg)
        telegram(f"🏦 FA 실전(키움)\n• {msg[3 + len(label) + 1:]}")
        return 0
    if not link.get("linked"):
        print("실전 연결 없음(FA 투자 여정 '실전으로 넘기기' 전) — 건너뜀")
        return 0
    if link.get("plan_status") not in ("running", "stop_requested"):   # 해지 신청 7일 동안은 그대로 굴러감(FA 투자 여정과 같게)
        print(f"-> {label} FA 투자 여정 가상 운용이 '{link.get('plan_status')}' — 주문 안 함")
        return 0

    cfg = build_config(base, link)
    tmp = Path(tempfile.gettempdir()) / f"fa_real_{cfg['book']}.json"
    tmp.write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    os.environ["KIWOOM_MODE"] = mode                       # 이 프로세스에서만 — kiwoom_client 를 처음 부르기 전에
    os.environ["FA_KR_CONFIG" if cfg["universe"] == "kr" else "FA_V2_CONFIG"] = str(tmp)
    print(f"=== FA 실전 · {cfg['account']} · {UNI_NAME.get(cfg['universe'], cfg['universe'])} · {link.get('level', cfg['profile'])} "
          f"· 처음 {cfg['lump']:,.0f}원 + 매달 {cfg['monthly']:,.0f}원 · {cfg['start_date']}부터 · 계좌 {'실전' if mode == 'real' else '모의'} ===")

    import rebalance as RB
    preview = (not args.live) or RB.blocked(cfg)
    if cfg["universe"] == "kr":
        import fabot_kr as M
        run = lambda: M.run_live(dry_run=not args.live, force_market=args.market)
    else:
        import fabot_v2 as M
        run = lambda: M.run_live(dry_run=not args.live, force_market=args.market)
    names = {s.key: s.ledger for s in M.SLEEVES}

    buf = io.StringIO()
    rc = 0
    with contextlib.redirect_stdout(_Tee(sys.stdout, buf)):
        try:
            run()
        except Exception as exc:  # noqa: BLE001 — 오류여도 알림은 보낸다
            print(f"-> {label} 오류로 중단 — {type(exc).__name__}: {exc}")
            rc = 1
    text = summary(buf.getvalue(), label, names, preview)
    if text:
        telegram(text)
    return rc


if __name__ == "__main__":
    sys.exit(main())
