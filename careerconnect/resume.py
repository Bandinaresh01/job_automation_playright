import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from uuid import uuid4

import pymupdf
from jinja2 import Environment, StrictUndefined

from phase2.profile import Candidate
from phase2.store import masters, select, versions


def words(s):
    return set(re.findall(r"[a-z][a-z0-9+#.]*", s.casefold().replace(". ", " ")))


def analyze(job, c):
    groups = {
        k: [] for k in ("essential", "preferred", "responsibilities", "eligibility")
    }
    group = "responsibilities"
    for s in re.split(r"[\n•]|(?<=\.)\s+", job.description):
        t = s.lower()
        if re.search("preferred|bonus|nice to have", t):
            group = "preferred"
        elif re.search("required|must|minimum|qualifications", t):
            group = "essential"
        elif "responsibil" in t:
            group = "responsibilities"
        if s.strip():
            groups[
                "eligibility"
                if re.search("visa|authorization|citizen|eligible|sponsor", t)
                else group
            ].append(s.strip())
    terms = words(job.description + " " + job.title)
    skills = [s.strip() for s in re.split("[,;|\n]", c.technical_skills) if s.strip()]
    relevant = lambda x: len(words(x) & terms)
    matched = [s for s in skills if relevant(s)]
    facts = " ".join(
        getattr(c, k)
        for k in [
            "technical_skills",
            "employment_history",
            "projects",
            "internships",
            "education",
            "certifications",
        ]
    )
    keywords = sorted(
        terms
        & words(facts)
        - set("the and in a on to for with of or by from is as at an".split())
    )
    return dict(
        **groups,
        keywords=keywords,
        skills=matched,
        score=round(100 * len(matched) / len(skills)) if skills else None,
        basis=f"{len(matched)} of {len(skills)} profile skill entries overlap the posting; eligibility requires review",
    )


TEX = r"""\documentclass[10pt]{article}
\usepackage[margin=.55in]{geometry}
\usepackage[T1]{fontenc}
\pagestyle{empty}
\setlength{\parindent}{0pt}
\begin{document}
{{ body }}
\end{document}"""


COMPACT_SIGNATURE = "7d2aeecaf8e5282a93149399a89f109cd4d61aaa8fd740abf1d83c9a198f2df6"
COMPACT = r"""\documentclass[10pt,a4paper]{article}
\usepackage[top=0.42in,bottom=0.42in,left=0.55in,right=0.55in]{geometry}
\usepackage[T1]{fontenc}
\usepackage{lmodern,microtype,titlesec,enumitem,tabularx}
\usepackage[hidelinks]{hyperref}
\pagestyle{empty}
\setlength{\parindent}{0pt}
\setlength{\parskip}{0pt}
\setlength{\tabcolsep}{0pt}
\setlength{\emergencystretch}{2em}
\urlstyle{same}
\titleformat{\section}
{\normalsize\bfseries}
{}{0pt}{}
[\titlerule]
\titlespacing*{\section}{0pt}{5pt}{2.5pt}
\setlist[itemize]{
    leftmargin=13pt,
    itemsep=1.2pt,
    topsep=1.5pt,
    parsep=0pt,
    partopsep=0pt
}
\begin{document}
\small"""


def escape(x):
    table = dict(
        zip(
            "\\&%$#_{}~^",
            [
                r"\textbackslash{}",
                r"\&",
                r"\%",
                r"\$",
                r"\#",
                r"\_",
                r"\{",
                r"\}",
                r"\textasciitilde{}",
                r"\textasciicircum{}",
            ],
        )
    )
    return "".join(
        table.get(ch, ch)
        for ch in x.replace("•", "-")
        .replace("–", "-")
        .replace("—", "-")
        .replace("’", "'")
    )


def generate(store, q, row, job):
    with store.engine.connect() as db:
        m = db.execute(
            select(versions, masters.c.pdf, masters.c.template)
            .join(masters)
            .order_by(versions.c.revision.desc())
            .limit(1)
        ).first()
    if not m or not m.verified or not m.pdf:
        raise ValueError("Verify profile")
    c = Candidate(**m.fields)
    c.verify()
    a = analyze(job, c)
    from .ai import enrich

    a["ai"] = enrich(job.description)
    q.update(row["id"], "PROCESSING", analysis=json.dumps(a), revision=m.revision)
    layout = TEX
    if m.template:
        layout = m.template.decode("utf-8-sig").strip()
        # Only locally reviewed layouts are executable. Never execute uploaded code.
        layout = layout.replace("\r\n", "\n")
        prefix, marker, _ = layout.partition("\\begin{document}\n\\small\n")
        signature = hashlib.sha256((prefix + marker.rstrip()).encode()).hexdigest()
        if marker and signature == COMPACT_SIGNATURE:
            layout = COMPACT
        elif layout != TEX:
            from .ats import Review

            raise Review(
                "MANUAL_REVIEW",
                "Unsupported template. Adapt a sanitized layout or import PDF only.",
            )
    sections = {}
    for k in [
        "education",
        "technical_skills",
        "internships",
        "employment_history",
        "projects",
        "achievements",
        "certifications",
    ]:
        values = [
            v.strip()
            for v in (
                re.split("[,;|\n]", getattr(c, k))
                if k == "technical_skills"
                else getattr(c, k).splitlines()
            )
            if v.strip()
        ]
        if k in ("projects", "internships"):
            values = [
                v.strip() for v in re.split(r"\n\s*\n", getattr(c, k)) if v.strip()
            ]
        if k in ("technical_skills", "projects", "internships"):
            values.sort(
                key=lambda v: -len(words(v) & words(job.description + " " + job.title))
            )
        if values:
            sections[k] = values
    summary = "Target role: " + job.title + " at " + job.company
    if a["skills"]:
        summary += " | Relevant skills: " + ", ".join(a["skills"][:4])
    header = [
        c.full_name,
        " | ".join(filter(None, [c.email, c.phone, c.location])),
        *c.professional_urls.splitlines(),
        summary,
    ]
    body = (
        r"{\Large\bfseries "
        + escape(header[0])
        + r"}\par "
        + r"\par ".join(map(escape, header[1:]))
    )
    for k, items in sections.items():
        body += (
            r"\par\medskip\textbf{"
            + k.replace("_", " ").title()
            + r"}\par "
            + escape(", ".join(items))
            if k == "technical_skills"
            else r"\par\medskip\textbf{"
            + k.replace("_", " ").title()
            + r"}\par "
            + r"\par ".join([escape(v).replace("\n", r"\par ") for v in items])
        )
    if layout == COMPACT:
        body = compact_body(c, summary, sections, job)
        # Keep LaTeX braces out of the Jinja parser.
        tex = (
            COMPACT
            + "\n"
            + Environment(undefined=StrictUndefined)
            .from_string(r"{{ body }}\end{document}")
            .render(body=body)
        )
    else:
        tex = (
            Environment(undefined=StrictUndefined).from_string(layout).render(body=body)
        )
    folder = q.path.parent / "resumes" / uuid4().hex
    folder.mkdir(parents=True)
    clean = lambda x: re.sub("[^a-zA-Z0-9-]+", "", x)[:36] or "Job"
    path = folder / (
        "Naresh_" + "_".join(map(clean, [job.company, job.title, job.job_id])) + ".pdf"
    )
    facts = dict(header=header, sections=sections, revision=m.revision)
    data = compile_pdf(tex, c)
    path.write_bytes(data)
    path.with_suffix(".json").write_text(json.dumps(facts), encoding="utf8")
    with q.db() as db:
        db.execute(
            "insert into resumes values(?,?,?,?)",
            (row["id"], m.revision, str(path), json.dumps(facts)),
        )
    q.update(row["id"], "RESUME_GENERATED", resume=str(path))
    return path, c, m.revision


def compile_pdf(tex, c):
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp)
        (p / "cv.tex").write_text(tex, encoding="utf8")
        result = subprocess.run(
            [
                "pdflatex",
                "-no-shell-escape",
                "-halt-on-error",
                "-interaction=batchmode",
                "cv.tex",
            ],
            cwd=p,
            env={**os.environ, "openin_any": "p", "openout_any": "p"},
            timeout=30,
            capture_output=True,
        )
        if result.returncode or "Overfull" in (p / "cv.log").read_text(errors="ignore"):
            raise ValueError("LaTeX layout failed")
        data = (p / "cv.pdf").read_bytes()
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            text = pdf[0].get_text()
            if (
                len(pdf) != 1
                or not text.strip()
                or any(
                    x.lower() not in text.lower()
                    for x in [c.email, *c.full_name.split()]
                )
            ):
                raise ValueError("Review PDF fit or extraction")
        return data


def compact_body(c, summary, sections, job):
    """Render only reviewed candidate fields, never the uploaded document body."""
    from urllib.parse import urlsplit

    contact = r" \;|\; ".join(escape(v) for v in [c.location, c.phone, c.email] if v)
    out = [
        r"\begin{center}{\LARGE\textbf{" + escape(c.full_name) + r"}}\\[3pt]",
        contact,
    ]
    links = []
    for url in c.professional_urls.splitlines():
        if not url.strip():
            continue
        host = urlsplit(url.strip()).hostname or ""
        label = {
            "linkedin.com": "LinkedIn",
            "github.com": "GitHub",
            "leetcode.com": "LeetCode",
        }.get(host.removeprefix("www."), host)
        links.append(r"\href{" + escape(url.strip()) + "}{" + escape(label) + "}")
    if links:
        out.append(r"\\[2pt]" + r" \;|\; ".join(links))
    out.extend(
        [
            r"\end{center}\vspace{-6pt}",
            r"\section{Professional Summary}",
            escape(summary),
        ]
    )
    for key, items in sections.items():
        out.append(
            r"\section{"
            + (
                "Professional Experience"
                if key == "employment_history"
                else key.replace("_", " ").title()
            )
            + "}"
        )
        if key == "technical_skills":
            groups = c.technical_skills.splitlines()
            groups.sort(
                key=lambda x: -len(words(x) & words(job.title + " " + job.description))
            )
            for line in groups:
                name, sep, detail = line.partition(":")
                out.append(
                    (
                        r"\textbf{" + escape(name) + ":} " + escape(detail)
                        if sep
                        else escape(name)
                    )
                    + r"\par"
                )
            continue
        in_list = False
        for line in "\n".join(items).splitlines():
            if not line.strip():
                continue
            bullet = line.startswith(("•", "- "))
            if bullet and not in_list:
                out.append(r"\begin{itemize}")
                in_list = True
            if (
                in_list
                and not bullet
                and not re.search(r"\s{3,}|\b20\d\d\s*[–-]", line)
                and not line.endswith(":")
            ):
                out[-1] += " " + escape(line)
                continue
            if in_list and not bullet:
                out.append(r"\end{itemize}")
                in_list = False
            if bullet:
                out.append(r"\item " + escape(line[1:].strip()))
            else:
                cols = re.split(r"\s{3,}", line, maxsplit=1)
                out.append(
                    (
                        r"\textbf{" + escape(cols[0]) + r"}\hfill " + escape(cols[1])
                        if len(cols) == 2
                        else escape(line)
                    )
                    + r"\par"
                )
        if in_list:
            out.append(r"\end{itemize}")
    return "\n".join(out)
