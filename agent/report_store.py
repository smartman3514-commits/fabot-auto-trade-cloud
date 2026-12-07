"""FA 에이전트 보고서를 화면(FA System 'AI 운영 점검' 카드)에 남긴다 — 2026-12-07 인선 "네 그렇게 해요".

- 점검 7개의 ✓/⚠ 는 언어 모델이 아니라 이 코드가 도구 결과로 정한다(같은 결과면 늘 같은 판정).
- 화면에 나가는 글(summary·todo)에는 매매 규칙(지표 이름·기준 숫자)이 들어가면 안 된다(11-30 블랙박스).
  모델이 쓴 [화면용] 두 줄을 쓰되, 금지 낱말이 보이면 버리고 점검 결과로 만든 문장으로 바꾼다.
- 전체 보고서(report)는 표에만 저장하고, 대시보드 API 는 내보내지 않는다.
- 저장은 Supabase agent_reports(서버 열쇠, RLS 켜짐·공개 정책 없음). 실패해도 에이전트 실행은 실패로 만들지 않는다.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone

KST = timezone(timedelta(hours=9))

# 화면에 나가면 안 되는 낱말(규칙 블랙박스). 대소문자 무시.
BLACKBOX_WORDS = ("F&G", "FG", "공포", "탐욕", "CAPE", "RSI", "이평", "이동평균", "기준선", "막기", "곡선", "목표 비중",
                  "매수 구간", "매도 구간", "임계", "실러", "multpl", "쿨다운", "쉬는 날")
_BLACKBOX_RE = re.compile("|".join(re.escape(w) for w in BLACKBOX_WORDS), re.IGNORECASE)

SCREEN_MARK = "[화면용]"

LABELS = {"plan": "오늘 계획 계산", "account": "계좌 대조", "ledger": "장부 기록", "schedule": "정시 실행",
          "approval": "주문 승인", "engine": "엔진 이중 확인", "data": "시장 자료"}
ORDER = ("plan", "account", "ledger", "schedule", "approval", "engine", "data")

US_WINDOWS = ((time(2, 40), time(3, 20)), (time(4, 40), time(6, 10)))   # 조기 폐장일 창 + 평소 창(서머타임 둘 다)
KR_WINDOW = (time(15, 5), time(15, 35))


def leaks(text: str | None) -> bool:
    return bool(text and _BLACKBOX_RE.search(text))


def _chk(key: str, status: str, note: str) -> dict:
    return {"key": key, "label": LABELS[key], "status": status, "note": note[:120]}


def _last(results: dict, name: str):
    """그 도구의 마지막 호출 결과(dict) 또는 실패 문구(str). 안 불렀으면 None."""
    calls = results.get(name) or []
    if not calls:
        return None
    c = calls[-1]
    return c["error"] if c.get("error") else c.get("result")


# ── 점검 하나씩 ──────────────────────────────────────────────────────────────

def check_plan(results: dict) -> dict:
    calls = results.get("fa_rule_plan") or []
    if not calls:
        return _chk("plan", "fail", "오늘 계획을 계산하지 않았어요")
    seen, bad = set(), []
    for c in calls:
        acc = ((c.get("args") or [None])[0]) or "한투 v2"
        if c.get("error"):
            bad.append(acc)
        else:
            seen.add(acc)
            bad = [b for b in bad if b != acc]
    missing = [a for a in ("한투 v2", "키움 국내포트") if a not in seen]
    if bad or missing:
        return _chk("plan", "fail", f"{', '.join(dict.fromkeys(bad + missing))} 계산 실패(조회 시간 초과 등)")
    return _chk("plan", "ok", "두 계좌 모두 오늘 할 일을 계산했어요")


def check_account(results: dict) -> dict:
    r = _last(results, "fa_account_check")
    if r is None:
        return _chk("account", "fail", "계좌 대조를 하지 않았어요")
    if isinstance(r, str):
        return _chk("account", "fail", "계좌 대조 조회 실패")
    probs = r.get("problems") or []
    if probs:
        first = re.sub(r"\s+", " ", str(probs[0]))
        if leaks(first):
            first = "자세한 내용은 텔레그램 보고서"
        return _chk("account", "warn", f"맞지 않는 곳 {len(probs)}개 · {first}")
    if r.get("skipped") and not r.get("info"):
        return _chk("account", "skip", "증권사 키 없이 돈 실행이라 건너뜀")
    return _chk("account", "ok", "증권사 계좌와 장부의 수량·현금이 맞아요")


def check_ledger(results: dict) -> dict:
    r = _last(results, "fa_ledger")
    if r is None:
        return _chk("ledger", "skip", "오늘은 장부를 보지 않았어요")
    if isinstance(r, str):
        return _chk("ledger", "fail", "장부 조회 실패")
    return _chk("ledger", "ok", f"최근 기록 {r.get('count', 0)}건을 읽었어요")


def check_approval(results: dict) -> dict:
    r = _last(results, "fa_order_gate")
    if r is None or isinstance(r, str):
        return _chk("approval", "fail", "주문 상태 조회 실패")
    stuck = [k for k, a in (r.get("approval") or {}).items() if a.get("required") and not a.get("approved")]
    if stuck:
        return _chk("approval", "warn", f"{', '.join(stuck)} 승인 전 — 승인 전까지 주문이 나가지 않아요")
    return _chk("approval", "ok", "두 계좌 승인 상태 정상 · 에이전트는 주문하지 않아요")


def check_engine(results: dict) -> dict:
    r = _last(results, "fa_market_signal")
    if r is None or isinstance(r, str):
        return _chk("engine", "skip", "오늘은 비교 못 함(자료 조회 실패)")
    e = r.get("engine_compare") or {}
    if not e.get("compared"):
        return _chk("engine", "skip", "오늘은 비교 못 함(날짜가 다르거나 조회 실패)")
    if e.get("same"):
        return _chk("engine", "ok", "FA여정 엔진과 자동매매의 판단이 같아요")
    return _chk("engine", "warn", f"두 판단이 다른 곳 {len(e.get('diffs') or [])}개 — 확인 필요")


def check_data(results: dict) -> dict:
    r = _last(results, "fa_market_signal")
    if r is None:
        return _chk("data", "fail", "시장 자료를 읽지 않았어요")
    if isinstance(r, str):
        return _chk("data", "fail", "시장 자료 조회 실패")
    src = r.get("cape_sources") or {}
    auto = str(src.get("자동매매") or "")
    j = src.get("FA여정") or {}
    notes = []
    if auto != "multpl":
        notes.append("자동매매는 보험 출처로 계산" if auto and auto != "조회 실패" else "자동매매 자료 조회 실패")
    js = str(j.get("source") or "")
    if js == "조회 실패":
        notes.append("FA여정 자료 조회 실패")
    elif "seed" in js or j.get("stale"):
        notes.append("FA여정 자료가 오래됨")
    elif js and js != "multpl":
        notes.append("FA여정은 보험 출처로 계산")
    if any("실패" in n or "오래" in n for n in notes):
        return _chk("data", "warn", " · ".join(notes))
    if notes:
        return _chk("data", "ok", "기본 출처가 안 돼 보험 출처로 계산했어요(정상 동작)")
    return _chk("data", "ok", "시장 자료를 기본 출처에서 받았어요")


def _ref_days(now: datetime) -> tuple[date | None, date]:
    """확인할 미국 마감 날(KST 날짜, 없으면 None)과 국내 마감 날."""
    us = now.date() if now.time() >= US_WINDOWS[1][1] else now.date() - timedelta(days=1)
    us_ref = us if us.weekday() in (1, 2, 3, 4, 5) else None          # 미국 월~금 장 = 한국 화~토 새벽
    kr = now.date() if now.time() >= KR_WINDOW[1] else now.date() - timedelta(days=1)
    while kr.weekday() >= 5:
        kr -= timedelta(days=1)
    return us_ref, kr


def check_schedule(beats: list[datetime] | None, now: datetime) -> dict:
    """auto_trade_workflow 의 실행 기록(KST)이 마감 창 안에 있는지. 휴장일 목록은 없어서 휴장일엔 '확인 필요'가 뜰 수 있다."""
    if beats is None:
        return _chk("schedule", "fail", "실행 기록을 못 읽었어요")
    us_ref, kr_ref = _ref_days(now)

    def hit(day: date, wins) -> bool:
        return any(b.date() == day and any(a <= b.time() <= z for a, z in wins) for b in beats)

    miss = []
    if us_ref and not hit(us_ref, US_WINDOWS):
        miss.append(f"미국 마감 창({us_ref:%m-%d})")
    if not hit(kr_ref, (KR_WINDOW,)):
        miss.append(f"국내 마감 창({kr_ref:%m-%d})")
    if miss:
        return _chk("schedule", "warn", f"{' · '.join(miss)} 실행 기록 없음 — 휴장일이면 정상")
    return _chk("schedule", "ok", ("미국·국내" if us_ref else "국내") + " 마감 창에 정시 실행됐어요")


def fetch_beats(env: dict, now: datetime) -> list[datetime] | None:
    import requests
    since = (now - timedelta(days=4)).astimezone(timezone.utc).isoformat()
    try:
        r = requests.get(f"{env['SUPABASE_URL']}/rest/v1/schedule_heartbeats",
                         params={"select": "ran_at", "job": "eq.auto_trade_workflow", "ran_at": f"gte.{since}",
                                 "order": "ran_at.desc", "limit": "200"},
                         headers=_headers(env), timeout=15)
        r.raise_for_status()
        return [datetime.fromisoformat(b["ran_at"].replace("Z", "+00:00")).astimezone(KST) for b in r.json()]
    except Exception:  # noqa: BLE001 — 실패는 점검 결과(fail)로 보인다
        return None


def build_checks(results: dict, beats: list[datetime] | None, now: datetime) -> list[dict]:
    by = {"plan": check_plan(results), "account": check_account(results), "ledger": check_ledger(results),
          "schedule": check_schedule(beats, now), "approval": check_approval(results),
          "engine": check_engine(results), "data": check_data(results)}
    return [by[k] for k in ORDER]


def overall(checks: list[dict]) -> str:
    st = {c["status"] for c in checks}
    return "fail" if "fail" in st else "warn" if "warn" in st else "ok"


# ── 화면 글 ─────────────────────────────────────────────────────────────────

def split_screen(text: str | None) -> tuple[str | None, str | None, str | None]:
    """모델 마지막 답 → (텔레그램용 보고서, 화면 요약, 화면 '사람이 할 일')."""
    if not text:
        return text, None, None
    body, mark, tail = text.partition(SCREEN_MARK)
    if not mark:
        return text.strip(), None, None
    summary = todo = None
    for line in tail.strip().splitlines():
        k, sep, v = line.strip().lstrip("-• ").partition(":")
        if not sep:
            continue
        if k.strip() == "요약":
            summary = v.strip()
        elif k.strip() == "사람이 할 일":
            todo = v.strip()
    return body.strip(), summary, todo


def fallback_summary(checks: list[dict]) -> str:
    bad = [c for c in checks if c["status"] in ("warn", "fail")]
    n_ok = sum(c["status"] == "ok" for c in checks)
    if not bad:
        return f"점검 {len(checks)}개 중 {n_ok}개 정상. 오늘은 사람이 볼 일이 없어요."
    return f"점검 {len(checks)}개 중 {n_ok}개 정상, {len(bad)}개 확인 필요: " + ", ".join(c["label"] for c in bad) + "."


def screen_text(summary: str | None, todo: str | None, checks: list[dict]) -> tuple[str, str]:
    s = summary if summary and not leaks(summary) else fallback_summary(checks)
    has_bad = any(c["status"] in ("warn", "fail") for c in checks)
    t = todo if todo and not leaks(todo) else ("⚠ 표시된 항목을 확인해 주세요." if has_bad else "없음 — 기다리기")
    return s[:300], t[:200]


# ── 저장 ────────────────────────────────────────────────────────────────────

def _headers(env: dict) -> dict:
    k = env["SUPABASE_SERVICE_KEY"]
    return {"apikey": k, "Authorization": f"Bearer {k}", "Content-Type": "application/json"}


def done_today(env: dict, today: date) -> bool:
    """오늘(KST) 보고서가 이미 있으면 True — GitHub 예약 실행(보험)이 정시 실행 뒤 또 돌 때 건너뛰려고."""
    import requests
    try:
        r = requests.get(f"{env['SUPABASE_URL']}/rest/v1/agent_reports",
                         params={"select": "id", "run_date": f"eq.{today.isoformat()}", "limit": "1"},
                         headers=_headers(env), timeout=15)
        r.raise_for_status()
        return bool(r.json())
    except Exception:  # noqa: BLE001 — 모르면 돌린다(빠뜨리는 것보다 두 번이 낫다)
        return False


def save(env: dict, row: dict) -> tuple[bool, str]:
    import requests
    try:
        r = requests.post(f"{env['SUPABASE_URL']}/rest/v1/agent_reports", json=row,
                          headers={**_headers(env), "Prefer": "return=minimal"}, timeout=15)
        if r.ok:
            return True, "저장함"
        return False, f"HTTP {r.status_code} {r.text[:120]}"
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}"
