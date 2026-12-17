"""12-17: 'dry_run' 확인 실행에 실전 --live 가 붙던 식을 막는다 — GitHub 식에서 '' 는 거짓이라 A && '' || B 는 늘 B."""
from pathlib import Path

WF = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "auto-trade.yml").read_text(encoding="utf-8")


def gh_expr(event: str, dry_run: bool) -> str:
    """REAL_FLAG 식을 GitHub 규칙(문자열 '' 는 거짓)대로 계산한다."""
    cond = not (event == "workflow_dispatch" and dry_run)
    return "--live" if cond and "--live" else ""


def test_expression_is_the_safe_one():
    line = next(l for l in WF.splitlines() if l.strip().startswith("REAL_FLAG:"))
    assert "!(github.event_name == 'workflow_dispatch' && inputs.dry_run) && '--live' || ''" in line
    assert "&& '' ||" not in WF


def test_values():
    assert gh_expr("workflow_dispatch", True) == ""
    assert gh_expr("workflow_dispatch", False) == "--live"
    assert gh_expr("schedule", False) == "--live"
    assert gh_expr("repository_dispatch", False) == "--live"
