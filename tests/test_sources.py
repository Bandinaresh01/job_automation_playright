import base64
import json

import httpx
import pytest
from test_jobs import sample, setup_job

from careerconnect import sources
from careerconnect.resume import generate


@pytest.mark.parametrize("ats", ["Greenhouse", "Lever", "Ashby"])
def test_feed(ats, monkeypatch):
    item = dict(
        id="1",
        title="Software Development Intern",
        content="Role",
        descriptionPlain="Role",
        absolute_url=sample()["url"],
        applyUrl=sample()["url"],
    )
    monkeypatch.setattr(
        httpx,
        "get",
        lambda *a, **kw: httpx.Response(
            200,
            json=[item] if ats == "Lever" else {"jobs": [item]},
            request=httpx.Request("GET", a[0]),
        ),
    )
    assert sources.discover(ats, "example")[0]["description"].strip() == "Role"


def test_draft(tmp_path, monkeypatch):
    args = setup_job(tmp_path)
    generate(*args)
    q = args[1]
    (tmp_path / "permissions.json").write_text(
        json.dumps({sample()["url"]: {"recruiter_domain": "example.org"}})
    )
    monkeypatch.setattr(
        httpx,
        "get",
        lambda *a, **kw: httpx.Response(
            200, text="hr@example.org", request=httpx.Request("GET", a[0])
        ),
    )
    calls = []

    def fake(method, path, json):
        calls.append(path)
        if path == "drafts":
            assert b"application/pdf" in base64.urlsafe_b64decode(
                json["message"]["raw"]
            )
        return {"id": "abc"}

    monkeypatch.setattr(sources, "gmail", fake)
    data = dict(id=1, email="hr@example.org", source="https://example.org", draft="abc")
    sources.outreach(q, data)
    with pytest.raises(Exception):
        sources.outreach(q, data)
    sources.outreach(q, data, True)
    assert calls == ["drafts", "drafts/send"]
