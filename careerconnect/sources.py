import base64
import html
import json
import os
import re
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from pydantic import EmailStr, TypeAdapter

from phase2.store import Store

from .jobs import Job
from .worker import rules


def plain(value):
    return re.sub(
        r"<[^>]+>",
        " ",
        html.unescape(value or "").replace("</p>", "\n").replace("</li>", "\n"),
    ).strip()


def discover(ats, slug):
    if not re.fullmatch("[a-zA-Z0-9_-]{1,90}", slug):
        raise ValueError
    urls = {
        "Greenhouse": f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true",
        "Lever": f"https://api.lever.co/v0/postings/{slug}?mode=json",
        "Ashby": f"https://api.ashbyhq.com/posting-api/job-board/{slug}",
    }
    data = httpx.get(urls[ats], timeout=20).raise_for_status().json()
    rows = []
    for r in data if isinstance(data, list) else data["jobs"]:
        title = r.get("title") or r.get("text", "")
        if not re.search(
            r"software|backend|back.end|python|machine learning|\b(ai|ml|llm|genai)\b|generative ai|graduate engineer",
            title,
            re.I,
        ):
            continue
        if r.get("isListed") is False:
            continue
        if ats == "Greenhouse":
            description = plain(r["content"])
            location = (r.get("location") or {}).get("name", "")
            url = r["absolute_url"]
        elif ats == "Lever":
            description = "\n".join(
                [
                    r.get("descriptionPlain", ""),
                    *[
                        plain(x["text"] + "\n" + x["content"])
                        for x in r.get("lists", [])
                    ],
                    r.get("additionalPlain", ""),
                ]
            )
            location = r.get("categories", {}).get("location", "")
            url = r["applyUrl"]
        else:
            description = r["descriptionPlain"]
            location = r.get("location", "")
            url = r["applyUrl"]
        rows.append(
            dict(
                company=r.get("company_name") or slug,
                job_id=str(r["id"]),
                title=title,
                description=description,
                location=location or "",
                url=url,
                ats=ats,
                posted=str(
                    r.get("publishedAt")
                    or r.get("first_published")
                    or r.get("createdAt")
                    or ""
                ),
            )
        )
    return sorted(
        rows,
        key=lambda j: (
            bool(re.search("senior|staff|principal|lead", j["title"], re.I)),
            not bool(
                re.search(
                    "intern|junior|associate|graduate|entry|fresher|0[-–]2",
                    j["title"] + " " + j["description"],
                    re.I,
                )
            ),
        ),
    )


def gmail(method, path, **kwargs):
    return (
        httpx.request(
            method,
            "https://gmail.googleapis.com/gmail/v1/users/me/" + path,
            headers={"Authorization": "Bearer " + os.environ["CC_GMAIL_TOKEN"]},
            timeout=20,
            **kwargs,
        )
        .raise_for_status()
        .json()
    )


def outreach(q, data, send=False):
    id = int(data["id"])
    row = q.rows("select * from jobs where id=?", (id,))[0]
    job = Job.model_validate_json(row["payload"])
    root = q.path.parent
    store = Store(root / "candidate.sqlite3")
    latest = store.latest()
    if (
        not latest
        or not latest.verified
        or latest.revision != row["revision"]
        or not row["resume"]
    ):
        raise ValueError
    from phase2.profile import Candidate

    c = Candidate(**latest.fields)
    email = TypeAdapter(EmailStr).validate_python(data["email"]).lower()
    domain = rules(root).get(job.url, {}).get("recruiter_domain")
    if not domain or email.split("@")[-1] != domain:
        raise ValueError
    with q.db() as db:
        db.execute(
            "create table if not exists outreach(job integer primary key,email text,draft text,state text,source text,revision integer)"
        )
    if send:
        draft = data["draft"]
        if not re.fullmatch("[a-zA-Z0-9_-]+", draft):
            raise ValueError
        with q.db() as db:
            if not db.execute(
                "update outreach set state='sending' where job=? and email=? and state='drafted' and draft=? and revision=?",
                (id, email, draft, latest.revision),
            ).rowcount:
                raise ValueError
        gmail("POST", "drafts/send", json={"id": draft})
        with q.db() as db:
            db.execute("update outreach set state='sent' where job=?", (id,))
        return {"message": "Gmail accepted this message."}
    u = urlsplit(data["source"])
    if (
        u.scheme != "https"
        or u.hostname not in (domain, "www." + domain)
        or u.username
        or u.password
        or u.port
    ):
        raise ValueError
    source = httpx.get(data["source"], timeout=12).raise_for_status().text.lower()
    if not re.search(r"(?<![\w.+-])" + re.escape(email) + r"(?![\w.-])", source):
        raise ValueError
    msg = EmailMessage()
    msg["To"] = email
    msg["Subject"] = f"{job.title} at {job.company} — {job.job_id}"
    skills = json.loads(row["analysis"]).get("skills", [])
    line = "My background includes " + ", ".join(skills[:3]) + ". " if skills else ""
    msg.set_content(
        f"Hello {job.company} recruiting team,\n\nI am interested in the {job.title} opening ({job.job_id}). {line}I have attached my résumé and would welcome a conversation about the role.\n\nThank you,\n{c.full_name}"
    )
    path = Path(row["resume"])
    msg.add_attachment(
        path.read_bytes(), maintype="application", subtype="pdf", filename=path.name
    )
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    with q.db() as db:
        db.execute(
            "insert into outreach values(?,?,NULL,'creating',?,?)",
            (id, email, data["source"], latest.revision),
        )
    result = gmail("POST", "drafts", json={"message": {"raw": raw}})
    with q.db() as db:
        db.execute(
            "update outreach set state='drafted',draft=? where job=?",
            (result["id"], id),
        )
    return {"message": "Draft created. Review in Gmail. ID " + result["id"]}


def handle(q, action, data):
    if action == "discover":
        return q.add(discover(data["ats"], data["slug"]))
    if action == "draft":
        return outreach(q, data)
    raise ValueError


if __name__ == "__main__":
    from phase2.server import default_directory

    from .jobs import Queue

    data = dict(
        id=input("Local job number: "),
        email=input("Recipient: "),
        draft=input("Reviewed Gmail draft ID: "),
    )
    if (
        input(
            "Check the final draft including all recipients in Gmail. Type SEND to send this draft: "
        )
        == "SEND"
    ):
        print(outreach(Queue(default_directory()), data, True)["message"])
