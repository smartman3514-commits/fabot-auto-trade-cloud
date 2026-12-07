"""12-07 인선 'AI 운영 점검' 카드: 점검 ✓/⚠ 는 코드가 정하고, 화면 글에는 매매 규칙이 새지 않는다."""
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))
import report_store as RS  # noqa: E402

KST = RS.KST


def ok_results():
    return {
        "fa_market_signal": [{"args": [], "result": {"engine_compare": {"compared": True, "same": True},
                                                     "cape_sources": {"자동매매": "multpl", "FA여정": {"source": "multpl", "stale": False}}}}],
        "fa_rule_plan": [{"args": ["한투 v2"], "result": {}}, {"args": ["키움 국내포트"], "result": {}}],
        "fa_account_check": [{"args": [], "result": {"ok": True, "problems": [], "info": ["맞음"], "skipped": []}}],
        "fa_ledger": [{"args": [3, ""], "result": {"count": 4}}],
        "fa_order_gate": [{"args": [], "result": {"approval": {"한투 v2": {"required": False, "approved": True}}}}],
    }


def beats_for(*stamps):
    return [datetime.fromisoformat(s).replace(tzinfo=KST) for s in stamps]


def test_all_ok_on_a_normal_tuesday_morning():
    now = datetime(2026, 12, 8, 7, 30, tzinfo=KST)   # 화
    beats = beats_for("2026-12-08 04:45", "2026-12-07 15:20")
    checks = RS.build_checks(ok_results(), beats, now)
    assert [c["key"] for c in checks] == list(RS.ORDER)
    assert RS.overall(checks) == "ok", checks


def test_monday_needs_friday_kr_window_and_no_us_window():
    now = datetime(2026, 12, 7, 7, 30, tzinfo=KST)   # 월: 미국 장은 없었고, 국내는 금요일 것을 본다
    c = RS.check_schedule(beats_for("2026-12-04 15:20"), now)
    assert c["status"] == "ok" and c["note"].startswith("국내")
    c = RS.check_schedule(beats_for("2026-12-04 16:00"), now)
    assert c["status"] == "warn" and "12-04" in c["note"]


def test_missing_us_window_is_warn_and_unreadable_is_fail():
    now = datetime(2026, 12, 8, 7, 30, tzinfo=KST)
    assert RS.check_schedule(beats_for("2026-12-07 15:20", "2026-12-08 07:00"), now)["status"] == "warn"
    assert RS.check_schedule(None, now)["status"] == "fail"


def test_kis_timeout_like_12_04_shows_as_fail_and_warn():
    r = ok_results()
    r["fa_rule_plan"] = [{"args": ["한투 v2"], "error": "ReadTimeout"}, {"args": ["키움 국내포트"], "result": {}}]
    r["fa_account_check"] = [{"args": [], "result": {"ok": False, "problems": ["한투 체크 실패: ReadTimeout"], "info": [], "skipped": []}}]
    checks = {c["key"]: c for c in RS.build_checks(r, beats_for("2026-12-08 04:45", "2026-12-07 15:20"), datetime(2026, 12, 8, 7, 30, tzinfo=KST))}
    assert checks["plan"]["status"] == "fail" and "한투 v2" in checks["plan"]["note"]
    assert checks["account"]["status"] == "warn"


def test_backup_data_source_is_fine_but_failed_journey_is_warn():
    r = ok_results()
    r["fa_market_signal"][0]["result"]["cape_sources"] = {"자동매매": "shiller", "FA여정": {"source": "multpl"}}
    assert RS.check_data(r)["status"] == "ok"
    r["fa_market_signal"][0]["result"]["cape_sources"] = {"자동매매": "shiller", "FA여정": {"source": "조회 실패"}}
    assert RS.check_data(r)["status"] == "warn"


def test_check_notes_never_name_the_rules():
    r = ok_results()
    r["fa_market_signal"][0]["result"]["cape_sources"] = {"자동매매": "shiller", "FA여정": {"source": "조회 실패"}}
    r["fa_market_signal"][0]["result"]["engine_compare"] = {"compared": True, "same": False, "diffs": ["F&G 엔진 40 vs 자동매매 47"]}
    r["fa_account_check"][0]["result"]["problems"] = ["CAPE 막기 중 매수"]
    for c in RS.build_checks(r, None, datetime(2026, 12, 8, 7, 30, tzinfo=KST)):
        assert not RS.leaks(c["label"]) and not RS.leaks(c["note"]), c


def test_screen_split_and_leak_fallback():
    text = "FA 오늘 할 일\n이상: 없음\n[화면용]\n요약: 두 계좌 모두 정상이에요.\n사람이 할 일: 없음 — 기다리기"
    body, s, t = RS.split_screen(text)
    assert "[화면용]" not in body and s == "두 계좌 모두 정상이에요." and t == "없음 — 기다리기"
    checks = [{"key": "plan", "label": "오늘 계획 계산", "status": "warn", "note": ""}]
    s2, t2 = RS.screen_text("CAPE가 높아 매수를 쉬어요", "F&G 보기", checks)
    assert not RS.leaks(s2) and not RS.leaks(t2) and "오늘 계획 계산" in s2


def test_no_screen_block_keeps_report():
    body, s, t = RS.split_screen("보고서만")
    assert body == "보고서만" and s is None and t is None
