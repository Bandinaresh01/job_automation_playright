"""Read public job pages without candidate data, browser sessions or form actions."""

import datetime as dt
import html
import ipaddress
import json
import os
import re
import socket
import time
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup
from pydantic import HttpUrl, TypeAdapter

BOARDS = {
    "hirastra.com",
    "careersat.tech",
    "indeed.com",
    "linkedin.com",
    "naukri.com",
    "glassdoor.com",
}


class Blocked(Exception):
    pass


def clean(url):
    if not isinstance(url, str) or "\\" in url or any(ord(c) < 32 for c in url):
        raise ValueError
    u = urlsplit(str(TypeAdapter(HttpUrl).validate_python(url.strip())))
    if (
        u.scheme != "https"
        or u.username is not None
        or u.password is not None
        or u.port
        or not u.hostname
        or "." not in u.hostname
        or u.hostname.endswith(".")
    ):
        raise ValueError
    if any(
        k.lower()
        in {
            "password",
            "access_token",
            "token",
            "auth",
            "session",
            "signature",
            "api_key",
        }
        for k in parse_qs(u.query)
    ):
        raise ValueError
    return u._replace(fragment="").geturl()


def public(host):
    addresses = [
        ipaddress.ip_address(r[4][0])
        for r in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    ]
    if not addresses or any(
        not a.is_global
        or a.is_multicast
        or a.is_reserved
        or a.is_link_local
        or a.is_loopback
        or a.is_private
        for a in addresses
    ):
        raise Blocked("Non-public destination blocked")
    return str(addresses[0])


def fetch(url):
    deadline = time.monotonic() + 20
    for _ in range(5):
        url = clean(url)
        host = urlsplit(url).hostname
        ip = public(host)
        # Direct connections pin DNS while preserving the certificate name.
        proxy = os.getenv("HTTPS_PROXY") or os.getenv("https_proxy")
        target = url if proxy else str(httpx.URL(url).copy_with(host=ip))
        if time.monotonic() > deadline:
            raise Blocked("Timed out")
        with httpx.Client(proxy=proxy, timeout=9, follow_redirects=False) as client:
            with client.stream(
                "GET",
                target,
                headers={
                    "Host": host,
                    "Accept": "text/html, application/json",
                    "User-Agent": "CareerConnect/1.0 (public job lookup)",
                },
                extensions={"sni_hostname": host},
            ) as r:
                if r.is_redirect and r.headers.get("location"):
                    url = urljoin(url, r.headers["location"])
                    continue
                if r.status_code in (404, 410):
                    raise Blocked("Posting unavailable")
                if r.status_code != 200:
                    raise Blocked(f"Access unavailable (HTTP {r.status_code})")
                if not any(
                    t in r.headers.get("content-type", "").lower()
                    for t in ("html", "json", "text/plain")
                ):
                    raise Blocked("Unsupported content")
                body = bytearray()
                for chunk in r.iter_bytes(32768):
                    body.extend(chunk)
                    if len(body) > 4000000 or time.monotonic() > deadline:
                        raise Blocked("Page too large or slow")
                return url, body.decode("utf-8", "replace")
    raise Blocked("Too many redirects")


def text(x):
    if isinstance(x, list):
        return " · ".join(filter(None, map(text, x)))
    if isinstance(x, dict):
        return text(x.get("name") or x.get("value") or x.get("description"))
    return str(x or "").strip()


def plain(x):
    soup = BeautifulSoup(text(x), "html.parser")
    for tag in soup.select("br,p,li,h2,h3"):
        tag.insert_after("\n")
    return re.sub(r"\n\s*\n+", "\n", soup.get_text(" ").strip())


def many(x):
    return x if isinstance(x, list) else [x]


def obj(x):
    return x if isinstance(x, dict) else {}


def domain(host, base):
    return host == base or host.endswith("." + base)


def board(host):
    return any(domain(host, b) for b in BOARDS)


def postings(x):
    for item in many(x):
        if isinstance(item, dict):
            if "JobPosting" in many(item.get("@type")):
                yield item
            for key in ("@graph", "mainEntity", "itemListElement", "item"):
                if key in item:
                    yield from postings(item[key])


def html_details(url, raw):
    soup = BeautifulSoup(raw, "html.parser")
    body = soup.get_text(" ", strip=True)
    host = urlsplit(url).hostname
    if re.search(
        r"this (?:opening|role) has closed|this (?:job|position) (?:is no longer available|has expired|has been filled)|no longer accepting applications",
        body[:3000],
        re.I,
    ):
        raise Blocked("Closed listing")
    if re.search(
        r"verify you are human|sign in to view this job|access denied|just a moment\.\.\.",
        body[:450],
        re.I,
    ):
        raise Blocked("Restricted page")
    records = []
    for tag in soup.select('script[type="application/ld+json"]'):
        try:
            records.extend(postings(json.loads(tag.string or "")))
        except ValueError:
            continue
    if len(records) > 1:
        raise Blocked("Multiple postings on this page")
    node = records[0] if records else {}
    org = obj(node.get("hiringOrganization"))

    def field(selector):
        tag = soup.select_one(selector)
        return (tag.get("content") or tag.get_text(" ", strip=True)) if tag else ""

    title = text(node.get("title")) or field("[itemprop=title]") or field("h1")
    company = text(org) or field(
        '[itemprop="hiringOrganization"],.company-name,.job__company,[data-testid="company-name"]'
    )
    if not company and domain(host, "hirastra.com"):
        m = re.search(r"^(.+?) at (.+?)(?: 20\d\d| \|| – |$)", field("title"))
        if m:
            company = m[2]
    company = company.split(" Listed on the company's careers page")[0]
    location = []
    for place in many(node.get("jobLocation")):
        addr = obj(obj(place).get("address"))
        location.append(
            ", ".join(
                filter(
                    None,
                    [
                        text(addr.get(k))
                        for k in ("addressLocality", "addressRegion", "addressCountry")
                    ],
                )
            )
            or text(place)
        )
    description = plain(node.get("description")) or field(
        '[itemprop="description"],#job-description,.job-description,[data-automation-id="jobPostingDescription"],.posting-page .content'
    )
    if not node.get("description"):
        chunks = [
            tag.get_text(" ", strip=True)
            for tag in soup.select('[itemprop="description"]')
        ]
        if chunks:
            description = "\n".join(dict.fromkeys(chunks))
    if domain(host, "hirastra.com"):
        description = description or field(".job__about")
        if not location or not text(location):
            location = [field(".job__main dl dd")]
    if host == "careers.kula.ai":
        company = company or field('meta[name="application-name"]')
        description = (
            description
            or body.partition("Job details")[-1].removesuffix("Made with").strip()
        )
        location = [field("p.chakra-text + p.chakra-text")]
    ident = node.get("identifier")
    req = text(obj(ident).get("value")) if isinstance(ident, dict) else text(ident)
    if host == "careers.kula.ai" and not req:
        m = re.search(r"^/[^/]+/(\d+)(?:-|$)", urlsplit(url).path)
        if m:
            req = m[1]
    path = urlsplit(url).path
    if domain(host, "zohorecruit.com") or domain(host, "zohorecruit.in"):
        company = company or field("title").partition(" - ")[0]
        description = description or field(".cw-crawlable-job")
        if not text(location):
            location = [
                x.get_text(strip=True)[5:].strip()
                for x in soup.select(".cw-crawlable-job li")
                if x.text.startswith("City:")
            ]
    if domain(host, "keka.com"):
        description = description or field(".job-description-container")
        if not company and title and title in body:
            company = body.split(title, 1)[0].strip()[:150]
    if " Job Details | " in field("title"):
        company = company or field("title").split(" Job Details | ")[-1]
    if not req:
        for site, pattern in [
            ("keka.com", r"/careers/jobdetails/(\d+)"),
            ("turbohire.co", r"/job/publicjobs/([a-fA-F0-9-]{36})"),
            ("careers.qualcomm.com", r"/careers/job/(\d+)"),
            ("careers.hcltech.com", r"/job/.+/(\d+)-[a-z]{2}_[A-Z]{2}"),
        ]:
            match = re.fullmatch(pattern, path.rstrip("/"))
            if domain(host, site) and match:
                req = match[1]
    if not req:
        match = re.search(
            r"\b(?:job opening id|job id|requisition id|job number|req id)\s*[:#]\s*([\w-]+)",
            body,
            re.I,
        )
        if match:
            req = match[1]
    pay = obj(node.get("baseSalary"))
    amount = obj(pay.get("value"))
    value = (
        text(amount.get("value"))
        or " – ".join(
            filter(None, [text(amount.get(k)) for k in ("minValue", "maxValue")])
        )
        or text(pay.get("value"))
    )
    salary = (
        " ".join(
            filter(
                None, [text(pay.get("currency")), value, text(amount.get("unitText"))]
            )
        )
        if value
        else ""
    )
    author = node.get("author") or node.get("recruiter") or node.get("jobContact")
    contact = text(author) or field(
        '[itemprop="author"],[data-testid="recruiter-name"]'
    )
    if not contact:
        contact_match = re.search(
            r"(?:profiles can be shared at|send (?:your )?(?:resume|cv) to|recruiter email:)\s*([\w.+-]+@[\w.-]+\.\w+)",
            description,
            re.I,
        )
        if contact_match:
            contact = contact_match[1]
    links = set()
    for a in soup.select("a[href]"):
        if re.fullmatch(
            r"apply(?: now| here| for this (?:job|position)| on (?:the )?(?:official|company) (?:site|website))?[ ↗→!]*",
            a.get_text(" ", strip=True),
            re.I,
        ):
            target = urljoin(url, a["href"])
            if a["href"].startswith("#"):
                continue
            if target.startswith("mailto:"):
                contact = contact or target[7:].split("?")[0]
                continue
            try:
                links.add(clean(target))
            except ValueError:
                continue
    if len(links) > 1:
        raise Blocked("Multiple application links")
    apply = next(iter(links), "")
    return dict(
        company=company,
        title=title,
        location=text(location) or field('[itemprop="jobLocation"],.location'),
        description=description,
        job_id="" if board(host) else req,
        url=apply or url,
        posted=text(node.get("datePosted")),
        deadline=text(node.get("validThrough")),
        salary=salary,
        employment=text(node.get("employmentType")),
        workplace=text(node.get("jobLocationType")),
        skills=text(node.get("skills")),
        qualifications=text(node.get("qualifications")),
        experience=text(node.get("experienceRequirements")),
        responsibilities=text(node.get("responsibilities")),
        company_site=text(org.get("sameAs") or org.get("url")),
        industry=text(node.get("industry")),
        listed_by=contact,
        company_info=plain(org.get("description")),
        publisher=text(node.get("publisher")) or host,
        ats="Generic",
    )


def get_post(url, read):
    url = clean(url)
    u = urlsplit(url)
    host = u.hostname
    parts = u.path.strip("/").split("/")
    if (
        host in ("boards.greenhouse.io", "job-boards.greenhouse.io")
        and len(parts) >= 3
        and parts[1] == "jobs"
        and parts[2].isdigit()
    ):
        _, body = read(
            f"https://boards-api.greenhouse.io/v1/boards/{parts[0]}/jobs/{parts[2]}"
        )
        j = json.loads(body)
        return dict(
            company=j.get("company_name", ""),
            title=j["title"],
            job_id=str(j["id"]),
            description=plain(html.unescape(j["content"])),
            url=clean(j["absolute_url"]),
            location=obj(j.get("location")).get("name", ""),
            posted=j.get("first_published", ""),
            ats="Greenhouse",
            publisher=host,
        ), url
    if host in ("jobs.lever.co", "jobs.eu.lever.co") and len(parts) >= 2:
        api = host.replace("jobs.", "api.", 1)
        _, body = read(f"https://{api}/v0/postings/{parts[0]}/{parts[1]}?mode=json")
        j = json.loads(body)
        company = j.get("company") or j.get("companyName")
        if not company:
            _, page = read(j["hostedUrl"])
            company = html_details(url, page).get("company")
            if not company:
                title = BeautifulSoup(page, "html.parser").title
                if title and title.text.endswith(" - " + j["text"]):
                    company = title.text[: -len(j["text"]) - 3]
        desc = "\n".join(
            [
                j.get("descriptionPlain", ""),
                *[
                    plain(k.get("text", "") + " " + k.get("content", ""))
                    for k in j.get("lists", [])
                ],
                j.get("additionalPlain", ""),
            ]
        )
        return dict(
            company=company or "",
            title=j["text"],
            description=desc,
            job_id=j["id"],
            location=j.get("categories", {}).get("location", ""),
            url=clean(j["applyUrl"]),
            ats="Lever",
            publisher=host,
            workplace=j.get("workplaceType", ""),
            salary=j.get("salaryRangePlain", ""),
        ), url
    if host == "jobs.ashbyhq.com" and len(parts) >= 2:
        _, body = read(f"https://api.ashbyhq.com/posting-api/job-board/{parts[0]}")
        j = next(
            (
                r
                for r in json.loads(body)["jobs"]
                if r["id"] == parts[1] and r.get("isListed", True)
            ),
            None,
        )
        if not j:
            raise Blocked("Posting unavailable")
        company = j.get("companyName")
        if not company:
            _, page = read(j["jobUrl"])
            company = html_details(url, page)["company"]
            if not company:
                title = BeautifulSoup(page, "html.parser").title
                if title and " @ " in title.text:
                    company = title.text.split(" @ ")[-1]
        return dict(
            company=company or "",
            title=j["title"],
            description=j["descriptionPlain"],
            job_id=j["id"],
            location=j.get("location", ""),
            url=clean(j["applyUrl"]),
            posted=j.get("publishedAt", ""),
            ats="Ashby",
            publisher=host,
            employment=j.get("employmentType", ""),
        ), url
    actual, raw = read(url)
    result = html_details(actual, raw)
    u = urlsplit(actual)
    if domain(u.hostname, "myworkdayjobs.com"):
        result["ats"] = "Workday"
        if not result["description"] and "/job/" in u.path:
            site, job = u.path.split("/job/", 1)
            api = f"https://{u.hostname}/wday/cxs/{u.hostname.split('.')[0]}/{site.split('/')[-1]}/job/{job.removesuffix('/apply')}"
            _, body = read(api)
            data = json.loads(body)
            info = data["jobPostingInfo"]
            result.update(
                company=info.get("company")
                or obj(data.get("hiringOrganization")).get("name", ""),
                title=info["title"],
                description=plain(info["jobDescription"]),
                job_id=info.get("jobReqId", ""),
                location=info.get("location", ""),
                posted=info.get("startDate", ""),
                employment=info.get("timeType", ""),
            )
    if domain(u.hostname, "myworkdayjobs.com"):
        result["ats"] = "Workday"
    return result, actual


def lookup(url, read=fetch):
    result = {}
    try:
        result, actual = get_post(url, read)
        result["source"] = actual
        if board(urlsplit(actual).hostname):
            target = result["url"]
            if board(urlsplit(target).hostname):
                raise Blocked("No employer application link published")
            official, final = get_post(target, read)
            if board(urlsplit(final).hostname):
                raise Blocked("Employer page unavailable")
            result["destination"] = final
            if (
                not official.get("description")
                or not official.get("title")
                or not official.get("job_id")
            ):
                raise Blocked("Employer posting incomplete")
            for key in ("company", "title"):
                x, y = [
                    set(re.findall("[a-z0-9]+", str(r.get(key, "")).lower()))
                    for r in (result, official)
                ]
                if (
                    x
                    and y
                    and not (
                        x
                        & y
                        - {
                            "inc",
                            "llc",
                            "ltd",
                            "pvt",
                            "limited",
                            "private",
                            "solutions",
                            "technologies",
                            "software",
                            "engineer",
                            "developer",
                            "the",
                            "and",
                            "of",
                            "in",
                        }
                        or x == y
                    )
                ):
                    raise Blocked("Employer posting does not match listing")
            for k, v in official.items():
                if v:
                    result[k] = v
            result["employer_page"] = final
            result["board_publisher"] = urlsplit(actual).hostname
        if (
            result.get("deadline")
            and dt.date.fromisoformat(result["deadline"][:10]) < dt.date.today()
        ):
            raise Blocked("Closing date passed")
        missing = [
            k
            for k in ("title", "company", "job_id", "description")
            if not result.get(k)
        ]
        if missing:
            raise Blocked("Source did not publish " + ", ".join(missing))
        if len(result["description"]) < 100:
            raise Blocked("Only a short description was published")
        if board(urlsplit(result["url"]).hostname):
            raise Blocked("Employer application URL unavailable")
        from .jobs import Job

        Job(**result).key()
        result["ready"] = True
        result["note"] = "Review employer and job before queueing"
    except Blocked as exc:
        result["note"] = str(exc)
    except (OSError, httpx.HTTPError):
        result["note"] = "Could not reach the public posting"
    except Exception:
        result["note"] = "Unsupported or incomplete listing"
    result["checked_at"] = dt.datetime.now(dt.UTC).isoformat()
    return result


def enrich(q, data):
    """Persist a reviewable snapshot, never a worker claim or an approval."""
    from .jobs import Listing

    if data.get("number"):
        number = int(data["number"])
        rows = q.rows("select payload from leads where id=? and job is null", (number,))
        if not rows:
            raise ValueError
        url = clean(json.loads(rows[0]["payload"])["url"])
    else:
        url = clean(data["url"])
        _, key = Listing(company="Link", title="Link", url=url).key()
        with q.db() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "select id,job from leads where link=?", (key,)
            ).fetchone()
            if (existing and existing["job"]) or db.execute(
                "select id from jobs where link=?", (key,)
            ).fetchone():
                return {"message": "Already in the queue."}
            if existing:
                number = existing["id"]
                url = clean(
                    json.loads(
                        db.execute(
                            "select payload from leads where id=?", (number,)
                        ).fetchone()[0]
                    )["url"]
                )
            else:
                number = db.execute(
                    "insert into leads(link,payload) values(?,?)",
                    (key, json.dumps(dict(url=url))),
                ).lastrowid
    details = lookup(url)
    with q.db() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "select payload from leads where id=? and job is null", (number,)
        ).fetchone()
        if not row:
            raise ValueError
        lead = json.loads(row[0])
        lead["details"] = details
        db.execute("update leads set payload=? where id=?", (json.dumps(lead), number))
    return {
        "message": details["note"],
        "number": number,
        "ready": bool(details.get("ready")),
    }
