import json

import pytest
from fastapi.testclient import TestClient

from careerconnect import lookup
from careerconnect.dashboard import create
from careerconnect.jobs import Queue, tracker, workbook

URL = "https://jobs.example.org/post/20"
BOARD = "https://hirastra.com/jobs/sample"
DESCRIPTION = "Build Python APIs and maintain distributed systems with a software engineering team. Test and support production services."


def page(**kw):
    data = {
        "@type": "JobPosting",
        "title": "Software Engineer",
        "description": DESCRIPTION,
        "identifier": {"value": "20"},
        "hiringOrganization": {"name": "Example"},
        "author": {"name": "Example Recruiter"},
        "jobLocation": {"address": {"addressLocality": "Hyderabad"}},
        **kw,
    }
    return (
        '<script type="application/ld+json">'
        + json.dumps({"@graph": [data]})
        + "</script>"
    )


def test_board_and_employer():
    pages = {
        BOARD: page(identifier="short-name")
        + f'<a href="{URL}">Apply on the official site</a>',
        URL: page(),
    }
    data = lookup.lookup(BOARD, lambda u: (u, pages[u]))
    assert data["ready"] and data["job_id"] == "20"
    assert data["location"] == "Hyderabad" and data["listed_by"] == "Example Recruiter"
    assert data["url"] == URL
    assert not lookup.lookup(
        BOARD, lambda u: (u, "This opening has closed." + pages[u])
    ).get("ready")
    assert not lookup.lookup(URL, lambda u: (u, page(validThrough="2001-01-01"))).get(
        "ready"
    )
    assert not lookup.lookup(BOARD, lambda u: (u, page())).get("ready")


def test_url_only(tmp_path, monkeypatch):
    real = lookup.lookup
    monkeypatch.setattr(lookup, "lookup", lambda url: real(url, lambda u: (u, page())))
    headers = {"x-careerconnect": "local"}
    with TestClient(create(tmp_path), base_url="http://localhost") as client:
        for _ in range(2):
            result = client.post(
                "/api/lookup", headers=headers, json={"url": URL}
            ).json()
            assert result["ready"]
        state = client.get("/state").json()
        assert len(state["leads"]) == 1 and not state["jobs"]
        lead = state["leads"][0]
        data = dict(number=lead["number"], checked="on", checked_at="outdated")
        assert (
            client.post("/api/complete", headers=headers, json=data).status_code == 422
        )
        data.update(checked_at=lead["details"]["checked_at"])
        assert (
            client.post("/api/complete", headers=headers, json=data).status_code == 200
        )
        job = client.get("/state").json()["jobs"][0]
        assert (
            job["company"] == "Example"
            and job["details"]["listed_by"] == "Example Recruiter"
        )


def test_only_column(tmp_path):
    q = Queue(tmp_path)
    assert q.add(tracker(workbook([dict(url=URL)])))["leads"] == 1
    assert not q.rows()
    blank = workbook(
        [dict(url=URL + "/2", company="", title="", job_id="", description="")]
    )
    assert q.add(tracker(blank))["leads"] == 1


def test_controlled_destinations(monkeypatch):
    for url in (
        "https://127.0.0.1",
        "https://169.254.169.254",
        "https://localhost",
        "http://example.org",
        "https://example.org:8080",
        "https://u:p@example.org",
        "https://[::1]",
    ):
        with pytest.raises((lookup.Blocked, ValueError)):
            lookup.fetch(url)
    monkeypatch.setattr(
        lookup.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, 0, ("10.1.2.3", 443))]
    )
    assert "blocked" in lookup.lookup(URL)["note"]


@pytest.mark.parametrize(
    "url,record",
    [
        (
            "https://boards.greenhouse.io/test/jobs/20",
            {
                "company_name": "Example",
                "title": "Software Engineer",
                "id": 20,
                "content": DESCRIPTION,
                "absolute_url": URL,
            },
        ),
        (
            "https://jobs.lever.co/test/20",
            {
                "company": "Example",
                "text": "Software Engineer",
                "id": "20",
                "descriptionPlain": DESCRIPTION,
                "applyUrl": URL,
            },
        ),
        (
            "https://jobs.ashbyhq.com/test/20",
            {
                "jobs": [
                    {
                        "companyName": "Example",
                        "title": "Software Engineer",
                        "id": "20",
                        "descriptionPlain": DESCRIPTION,
                        "applyUrl": URL,
                    }
                ]
            },
        ),
    ],
)
def test_ats_lookup(url, record):
    assert lookup.lookup(url, lambda u: (u, json.dumps(record)))["ready"]


def test_workday():
    def read(url):
        if "/wday/cxs/" in url:
            return url, json.dumps(
                {
                    "jobPostingInfo": {
                        "title": "Engineer",
                        "company": "Example",
                        "jobReqId": "R20",
                        "jobDescription": DESCRIPTION,
                    }
                }
            )
        return url, "<html></html>"

    assert (
        lookup.lookup(
            "https://example.wd1.myworkdayjobs.com/Jobs/job/City/Engineer_R20", read
        )["job_id"]
        == "R20"
    )
