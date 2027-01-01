import io
import json
import re
import sqlite3
import zipfile
from contextlib import contextmanager
from urllib.parse import parse_qsl, urlencode, urlsplit

import pandas as pd
from openpyxl import load_workbook
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, TypeAdapter, ValidationError


class Listing(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, str_max_length=100000)
    company: str = Field(min_length=1, max_length=150)
    title: str = Field(min_length=1, max_length=200)
    url: str
    location: str = ""
    posted: str = ""
    ats: str = "Generic"

    def key(self):
        u = urlsplit(str(TypeAdapter(HttpUrl).validate_python(self.url)))
        if u.scheme != "https" or u.username or u.password or u.port:
            raise ValueError("Require HTTPS")
        query = urlencode(
            sorted(
                (k, v)
                for k, v in parse_qsl(u.query)
                if not k.startswith("utm_") and k not in ("source", "gh_src", "ref")
            )
        )
        return re.sub(r"[\W_]+", "", self.company.casefold()), u.netloc + re.sub(
            "/apply$", "", u.path.rstrip("/")
        ) + "?" + query


class Job(Listing):
    job_id: str = Field(min_length=1, max_length=150)
    description: str = Field(min_length=1)
    details: dict | None = None


def workbook(rows):
    out = io.BytesIO()
    frame = (
        pd.DataFrame(rows)
        if rows
        else pd.DataFrame(columns=[k for k in Job.model_fields if k != "details"])
    )
    frame.map(
        lambda x: (
            "'" + x
            if isinstance(x, str) and x.lstrip().startswith(("=", "+", "-", "@"))
            else x
        )
    ).to_excel(out, index=False, engine="openpyxl")
    return out.getvalue()


def tracker(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if sum(i.file_size for i in z.infolist()) > 25000000:
            raise ValueError("Too large")
    aliases = {
        "job_title": "title",
        "application_status": "status",
        "role": "title",
        "employer": "company",
        "company_name": "company",
        "job_description": "description",
        "jd": "description",
        "application_url": "url",
        "job_url": "url",
        "link": "url",
        "requisition_id": "job_id",
        "jobid": "job_id",
        "posting_date": "posted",
    }
    aliases.update(
        {
            "position": "title",
            "job_role": "title",
            "designation": "title",
            "jobtitle": "title",
            "job_position": "title",
            "organization": "company",
            "organisation": "company",
            "companyname": "company",
            "req_id": "job_id",
            "job_code": "job_id",
            "job_requisition_id": "job_id",
            "requisition_number": "job_id",
            "apply_link": "url",
            "link_token_from_claude_tab": "url",
            "city": "location",
            "date": "posted",
            "notes_matching_skills": "notes",
            "experience_eligibility": "eligibility",
            "application_link": "url",
            "apply_url": "url",
            "job_link": "url",
            "official_application_url": "url",
            "job_posting_url": "url",
            "job_application_link": "url",
            "full_job_description": "description",
            "complete_job_description": "description",
            "job_description_jd": "description",
        }
    )
    book = load_workbook(io.BytesIO(data), data_only=True, keep_links=False)
    sheet = book.worksheets[0]
    if sheet.max_column > 300 or sheet.max_row > 50000:
        raise ValueError

    def columns(row):
        names = [
            re.sub(r"[^a-z0-9]+", "_", str(cell.value or "").lower()).strip("_")
            for cell in row
        ]
        return [aliases.get(n, n) for n in names]

    keys = (set(Job.model_fields) - {"details"}) | {
        "status",
        "priority",
        "notes",
        "fit",
        "category",
        "eligibility",
        "applied_on",
    }
    header = max(
        sheet.iter_rows(max_row=min(15, sheet.max_row)),
        key=lambda r: len(keys.intersection(columns(r))),
    )
    names = columns(header)
    if any(names.count(k) > 1 for k in keys):
        raise ValueError("Duplicate tracker columns")
    rows = []
    for row in sheet.iter_rows(min_row=header[0].row + 1):
        if all(c.value is None and not c.hyperlink for c in row):
            continue
        values = {"_excel_row": row[0].row}
        for name, cell in zip(names, row):
            if name not in keys:
                continue
            value = cell.value
            if name == "url" and cell.hyperlink and cell.hyperlink.target:
                value = cell.hyperlink.target
            if (
                name == "job_id"
                and isinstance(value, int)
                and re.fullmatch("0+", cell.number_format)
            ):
                value = str(value).zfill(len(cell.number_format))
            values[name] = "" if value is None else str(value).strip()
        if (
            "job_id" not in names
            or "description" not in names
            or (
                values.get("url", "").startswith("https://")
                and any(
                    not values.get(k)
                    for k in ("company", "title", "job_id", "description")
                )
            )
        ):
            values["_lead"] = True
        rows.append(values)
    book.close()
    return rows


class Queue:
    def __init__(self, root):
        root.mkdir(exist_ok=True, parents=True)
        self.path = root / "jobs.sqlite3"
        with self.db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS leads(id INTEGER PRIMARY KEY,link TEXT UNIQUE,payload TEXT,job INTEGER);
            CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, employer TEXT, req TEXT, link TEXT UNIQUE, payload TEXT,
            status TEXT DEFAULT 'PENDING', attempts INTEGER DEFAULT 0, note TEXT DEFAULT '', analysis TEXT DEFAULT '{}',
            resume TEXT, revision INTEGER, receipt TEXT, evidence TEXT, submitted TEXT, UNIQUE(employer,req));
            CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,job INTEGER,status TEXT,note TEXT,stamp TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS resumes(job INTEGER, revision INTEGER, path TEXT UNIQUE, facts TEXT);
            CREATE TABLE IF NOT EXISTS control(id INTEGER PRIMARY KEY,state TEXT);
            INSERT OR IGNORE INTO control VALUES(1,'stopped');
            CREATE TRIGGER IF NOT EXISTS journal AFTER UPDATE OF status ON jobs BEGIN
            INSERT INTO events(job,status,note) VALUES(NEW.id,NEW.status,NEW.note); END;
            """)

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def rows(self, sql="select * from jobs order by id desc", args=()):
        with self.db() as db:
            return [dict(r) for r in db.execute(sql, args)]

    def complete(self, number, data):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            lead = db.execute(
                "select payload from leads where id=? and job is null", (number,)
            ).fetchone()
            if (
                not lead
                or db.execute("select state from control").fetchone()[0] == "running"
            ):
                raise ValueError
            original = json.loads(lead[0])
            if original.get("status", "").casefold() not in (
                "",
                "not applied",
                "new",
                "open",
                "pending",
            ) or original.get("applied_on"):
                raise ValueError
            if "details" in original:
                details = original["details"]
                if (
                    not details.get("ready")
                    or data.get("checked_at") != details["checked_at"]
                ):
                    raise ValueError
                job = Job(**details, details=details)
            else:
                job = Job(
                    **{
                        **original,
                        **{
                            k: data[k]
                            for k in (
                                "company",
                                "title",
                                "url",
                                "job_id",
                                "description",
                            )
                        },
                    }
                )
            company, url = job.key()
            if (
                not company
                or data.get("checked") != "on"
                or url.split("/")[0] in {"hirastra.com", "careersat.tech"}
            ):
                raise ValueError
            cursor = db.execute(
                "insert into jobs(employer,req,link,payload) values(?,?,?,?)",
                (company, job.job_id.casefold(), url, job.model_dump_json()),
            )
            db.execute("update leads set job=? where id=?", (cursor.lastrowid, number))
        return {"message": "Posting added to the queue."}

    def add(self, rows):
        result = {
            "leads": 0,
            "added": 0,
            "duplicates": 0,
            "invalid_rows": [],
            "issues": {},
        }
        with self.db() as db:
            for i, row in enumerate(rows, 2):
                i = row.get("_excel_row", i)
                try:
                    if row.get("_lead") and "_excel_row" in row:
                        from .lookup import clean

                        row = (
                            {**row, "url": clean(row["url"])} if row.get("url") else row
                        )
                        company, url = Listing(
                            **{
                                **row,
                                "company": row.get("company") or "Link",
                                "title": row.get("title") or "Link",
                            }
                        ).key()
                        if not company:
                            raise ValueError
                        n = db.execute(
                            "insert or ignore into leads(link,payload) select ?,? where not exists(select 1 from jobs where link=?)",
                            (url, json.dumps(row), url),
                        ).rowcount
                        result["leads" if n else "duplicates"] += 1
                        continue
                    job = Job(**row)
                    company, url = job.key()
                    if not company:
                        raise ValueError("Invalid company")
                except ValueError as exc:
                    if isinstance(exc, ValidationError):
                        problems = [
                            str(err["loc"][0]) if err["loc"] else "url (HTTPS)"
                            for err in exc.errors()
                        ]
                        reason = "Missing or invalid " + ", ".join(problems)
                    else:
                        reason = "Check company and HTTPS application URL"
                    result["issues"].setdefault(reason, []).append(i)
                    result["invalid_rows"].append(i)
                    continue
                history = str(row.get("status", "")).strip().lower().replace("_", " ")
                if history in (
                    "submitted",
                    "applied",
                    "already applied",
                    "interview",
                    "rejected",
                    "offer",
                ):
                    state = "ALREADY_APPLIED"
                elif history in ("closed", "expired"):
                    state = "EXPIRED"
                elif history in ("", "pending", "not applied", "new", "open"):
                    state = "PENDING"
                else:
                    state = "SUBMISSION_UNKNOWN"
                n = db.execute(
                    "insert or ignore into jobs(employer,req,link,payload,status) values(?,?,?,?,?)",
                    (company, job.job_id.casefold(), url, job.model_dump_json(), state),
                ).rowcount
                if not n and state != "PENDING":
                    db.execute(
                        """update jobs set status=?,note='Imported history' where
                    ((employer=? and req=?) or link=?) and status in
                    ('PENDING','FAILED','AUTH_REQUIRED','MISSING_INFORMATION','MANUAL_REVIEW')""",
                        (state, company, job.job_id.casefold(), url),
                    )
                result["added" if n else "duplicates"] += 1
        return result

    def state(self):
        return self.rows("select state from control")[0]["state"]

    def command(self, action):
        with self.db() as db:
            if action == "retry":
                return db.execute(
                    "update jobs set status='PENDING',note='' where status='FAILED' and attempts<3"
                ).rowcount
            state = {
                "start": "running",
                "resume": "running",
                "pause": "paused",
                "stop": "stopped",
            }[action]
            db.execute("update control set state=?", (state,))

    def recover(self):
        with self.db() as db:
            db.execute(
                "update jobs set status='MANUAL_REVIEW', note='Review interrupted' where status='READY_TO_SUBMIT'"
            )
            db.execute("""update jobs set status=case when status='SUBMITTING' then 'SUBMISSION_UNKNOWN'
            when attempts>=3 then 'FAILED' else 'PENDING' end,note='Interrupted'
            where status in ('SUBMITTING','PROCESSING','RESUME_GENERATED')""")
            db.execute("update control set state='paused' where state='running'")

    def claim(self):
        with self.db() as db:
            r = db.execute("""update jobs set status='PROCESSING',attempts=attempts+1,note='' where id=(
            select id from jobs where status='PENDING' and attempts<3 and (select state from control)='running'
            order by id limit 1) returning *""").fetchone()
            return dict(r) if r else None

    def update(self, id, status, note="", **values):
        if not values.keys() <= {
            "analysis",
            "resume",
            "revision",
            "receipt",
            "evidence",
            "submitted",
        }:
            raise ValueError
        fields = ",".join(k + "=?" for k in ["status", "note", *values])
        with self.db() as db:
            db.execute(
                f"update jobs set {fields} where id=?",
                (status, note, *values.values(), id),
            )

    def requeue(self, id):
        with self.db() as db:
            return db.execute(
                """update jobs set status='PENDING',attempts=0,note='' where id=?
            and status in ('MANUAL_REVIEW','AUTH_REQUIRED','MISSING_INFORMATION')""",
                (id,),
            ).rowcount
