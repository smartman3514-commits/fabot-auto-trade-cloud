"""2026-12-18 실계좌에서 한 번씩 난 일시 오류들 — 조회는 다시 묻고, 주문은 절대 다시 보내지 않는다."""
import requests
import pytest

import fa_real
import kiwoom_client as K


def _http_error(code):
    r = requests.Response()
    r.status_code = code
    return requests.exceptions.HTTPError(response=r)


def _run(monkeypatch, errors):
    calls = []

    def fake_post(*a, **k):
        calls.append(1)
        if errors:
            raise errors.pop(0)
        return {"return_code": 0, "ok": True}

    monkeypatch.setattr(K, "_post", fake_post)
    monkeypatch.setattr(K.time, "sleep", lambda s: None)
    return calls


def test_server_500_is_asked_again(monkeypatch):
    calls = _run(monkeypatch, [_http_error(500)])
    assert K._post_readonly("real", "domestic", "ka00001", "/x", {})["ok"]
    assert len(calls) == 2


def test_settling_message_is_asked_again(monkeypatch):
    busy = RuntimeError("Kiwoom API 실패 ust21160 (real/overseas): {'return_msg': '[2000](572070:수도결제중입니다 .잠시후 다시 조회하세요.)', 'return_code': 20}")
    calls = _run(monkeypatch, [busy, busy])
    assert K._post_readonly("real", "overseas", "ust21160", "/x", {})["ok"]
    assert len(calls) == 3


def test_other_errors_are_not_repeated(monkeypatch):
    calls = _run(monkeypatch, [_http_error(400)])
    with pytest.raises(requests.exceptions.HTTPError):
        K._post_readonly("real", "domestic", "ka00001", "/x", {})
    calls2 = _run(monkeypatch, [RuntimeError("Kiwoom API 실패 kt00001: 잔고 없음")])
    with pytest.raises(RuntimeError):
        K._post_readonly("real", "domestic", "kt00001", "/x", {})
    assert len(calls) == 1 and len(calls2) == 1


def test_orders_never_use_the_retry_helper():
    import inspect
    for fn in (K.place_domestic_order, K.amend_domestic_order, K.cancel_domestic_order):
        assert "_post_readonly" not in inspect.getsource(fn)


def test_book_is_sent_again_after_timeout(monkeypatch):
    monkeypatch.setenv("FA_INTERNAL_KEY", "x")
    monkeypatch.setattr(fa_real.time, "sleep", lambda s: None)
    tries = []

    class Ok:
        ok = True
        status_code = 200

    def fake_post(*a, **k):
        tries.append(1)
        if len(tries) == 1:
            raise requests.exceptions.ReadTimeout()
        return Ok()

    monkeypatch.setattr(fa_real.requests, "post", fake_post)
    assert fa_real.send_book({"asof": "2026-12-18", "sleeves": []}) is True
    assert len(tries) == 2
