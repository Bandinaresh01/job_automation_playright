import os

import pytest

import application as app
from demo_pdf import create


@pytest.mark.parametrize("approve,confirmation,expected", [
    (False, None, "READY_TO_SUBMIT"),
    (True, None, "TEST_CONFIRMED"),
    (True, "<code>wrong</code>", "SUBMISSION_UNKNOWN"),
    (True, "OK", "SUBMISSION_UNKNOWN"),
])
def test_browser(tmp_path, monkeypatch, approve, confirmation, expected):
    path = tmp_path / "test resume.pdf"
    create(path)
    calls = []
    original = app.matches

    def record(request, pdf):
        calls.append(original(request, pdf))
        return calls[-1]

    monkeypatch.setattr(app, "matches", record)
    if confirmation:
        monkeypatch.setattr(app.TestPortal, "confirmation", lambda self: confirmation)
    result = app.run(path, lambda: approve, headless=os.getenv("CC_HEADED") != "1")
    assert result.split()[0] == expected
    assert calls == ([True] if approve else [])


@pytest.mark.parametrize("data", [b"bad", b"%PDF-invalid", b"%PDF-" + bytes(10000000)], ids=["text","broken","large"])
def test_bad_pdf(tmp_path, data):
    path = tmp_path / "invalid.pdf"
    path.write_bytes(data)
    with pytest.raises(ValueError):
        app.read_pdf(path)
