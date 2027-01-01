import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Layers,
  LayoutGrid,
  UserRound,
  Compass,
  ListOrdered,
  Files,
  History,
  ClipboardCheck,
  Mail,
  Settings,
  Activity,
  Play,
  Pause,
  Square,
  Download,
  Upload,
  Plus,
  ArrowUpRight,
  ChevronRight,
  Search,
  BriefcaseBusiness,
  CheckCheck,
  Clock3,
  ScanLine,
  Send,
  TriangleAlert,
  FileText,
  CircleX,
} from "lucide-react";
const names = [
  "Overview",
  "Candidate profile",
  "Job discovery",
  "Job queue",
  "Customized resumes",
  "Application history",
  "Manual review",
  "Recruiter outreach",
  "Settings",
  "Execution logs",
];
const icons = [
  LayoutGrid,
  UserRound,
  Compass,
  ListOrdered,
  Files,
  History,
  ClipboardCheck,
  Mail,
  Settings,
  Activity,
];
const review = [
  "MANUAL_REVIEW",
  "AUTH_REQUIRED",
  "MISSING_INFORMATION",
  "SUBMISSION_UNKNOWN",
  "READY_TO_SUBMIT",
];
const title = (s) => s.replaceAll("_", " ").toLowerCase();
const colors = [
  "#116553",
  "#729a76",
  "#dda854",
  "#6e92ae",
  "#987bb6",
  "#bf6255",
];
function Details({ info }) {
  if (!info) return null;
  return (
    <div className="mt-4 space-y-3 break-words">
      <p className="font-semibold">{info.note}</p>
      <dl className="grid gap-2 sm:grid-cols-2">
        {Object.entries({
          Company: info.company,
          Role: info.title,
          Location: info.location,
          "Posting ID": info.job_id,
          Publisher: info.publisher,
          "Listed by / contact": info.listed_by || "Not disclosed",
          Posted: info.posted,
          Deadline: info.deadline,
          Pay: info.salary,
          Type: info.employment,
          Workplace: info.workplace,
          Industry: info.industry,
          Website: info.company_site,
          Platform: info.ats,
          Skills: info.skills,
          Qualifications: info.qualifications,
          Experience: info.experience,
          Responsibilities: info.responsibilities,
          "Company information": info.company_info,
        })
          .filter(([k, v]) => v)
          .map(([k, v]) => (
            <div key={k}>
              <dt className="text-xs text-gray-500">{k}</dt>
              <dd>{String(v)}</dd>
            </div>
          ))}
      </dl>
      {info.url && (
        <a
          className="block underline break-all"
          href={info.url}
          target="_blank"
          rel="noreferrer"
        >
          Listing destination · {info.url}
        </a>
      )}
      {info.description && (
        <details>
          <summary className="cursor-pointer font-semibold">
            Posting text
          </summary>
          <p className="whitespace-pre-wrap max-h-80 overflow-auto">
            {info.description}
          </p>
        </details>
      )}
    </div>
  );
}
function App() {
  const [d, set] = useState(),
    [nav, go] = useState(0),
    [msg, tell] = useState(""),
    [query, search] = useState(""),
    [filter, choose] = useState(""),
    [id, open] = useState(null),
    [busy, wait] = useState(false);
  const [progress, track] = useState(""),
    [selected, selectLead] = useState(null);
  const cancel = React.useRef(false);
  async function checkLinks(leads) {
    cancel.current = false;
    wait(true);
    let count = 0,
      ready = 0;
    try {
      for (const l of leads) {
        if (cancel.current) break;
        track("Checking " + (count + 1) + " of " + leads.length);
        try {
          let response = await fetch("/api/lookup", {
            method: "POST",
            headers: { "X-CareerConnect": "local" },
            body: JSON.stringify({ number: l.number }),
          });
          if (response.ok && (await response.json()).ready) ready++;
        } catch {}
        count++;
        if (count < leads.length) await new Promise((r) => setTimeout(r, 1200));
      }
      tell(
        count +
          " checked · " +
          ready +
          " ready to review · " +
          (count - ready) +
          " on hold",
      );
      await load();
    } finally {
      track("");
      wait(false);
    }
  }
  async function load() {
    try {
      set(await (await fetch("/state")).json());
    } catch {
      tell("Local server unavailable");
    }
  }
  useEffect(() => {
    load();
    let i = setInterval(load, 3500);
    return () => clearInterval(i);
  }, []);
  async function act(action, data = {}) {
    wait(true);
    try {
      let r = await fetch("/api/" + action, {
        method: "POST",
        headers: { "X-CareerConnect": "local" },
        body: data instanceof File ? data : JSON.stringify(data),
      });
      let v = await r.json();
      if (action === "lookup" && r.ok) selectLead(v.number);
      if (action === "import" && r.ok && v.leads) {
        const state = await (await fetch("/state")).json();
        set(state);
        await checkLinks(state.leads.filter((l) => !l.details && l._excel_row));
        return;
      }
      tell(
        !r.ok
          ? v.detail || "Request failed"
          : v.added != null
            ? (v.leads ? v.leads + " saved in Tracker leads · " : "") +
              v.added +
              " queued or recorded · " +
              v.duplicates +
              " duplicates · " +
              v.invalid_rows.length +
              " invalid. " +
              Object.entries(v.issues || {})
                .map(
                  ([reason, rows]) =>
                    reason +
                    " (rows " +
                    rows.slice(0, 5).join(", ") +
                    (rows.length > 5 ? " … +" + (rows.length - 5) : "") +
                    ")",
                )
                .join(" · ")
            : v.message ||
              (v.changed != null ? v.changed + " updated" : "Saved"),
      );
      await load();
    } catch {
      tell("Request failed. Check local server.");
    } finally {
      wait(false);
    }
  }
  if (!d) return <p className="p-10">{msg || "Opening workspace…"}</p>;
  let jobs = d.jobs,
    j = jobs.find((x) => x.id === id),
    current = d.artifacts.find((a) => a.job === id);
  let count = (...s) => jobs.filter((x) => s.includes(x.status)).length;
  let stats = [
    ["Discovered", jobs.length + d.leads.length, BriefcaseBusiness],
    [
      "Eligible",
      jobs.filter((j) => j.analysis.eligible === true).length,
      ScanLine,
    ],
    ["Pending", count("PENDING"), Clock3],
    [
      "Processing",
      count("PROCESSING", "RESUME_GENERATED", "SUBMITTING"),
      Activity,
    ],
    ["Submitted", count("SUBMITTED"), CheckCheck],
    ["Failed", count("FAILED"), CircleX],
    ["Needs review", count(...review), TriangleAlert],
    ["Resumes", d.artifacts.length, FileText],
  ];
  let visible = jobs.filter(
    (x) =>
      (nav !== 6 || review.includes(x.status)) &&
      (nav !== 5 || !["PENDING", "PROCESSING"].includes(x.status)) &&
      (!filter || filter === x.status) &&
      [x.company, x.title, x.job_id, x.location]
        .join(" ")
        .toLowerCase()
        .includes(query.toLowerCase()),
  );
  let form = (action) => (e) => {
    e.preventDefault();
    act(action, Object.fromEntries(new FormData(e.target)));
  };
  function jump(i) {
    choose("");
    search("");
    go(i);
    open(null);
  }
  let controls = (
    <div className="row">
      <button
        disabled={busy}
        className="btn primary"
        onClick={() =>
          act(
            d.worker === "running"
              ? "pause"
              : d.worker === "paused"
                ? "resume"
                : "start",
          )
        }
      >
        {d.worker === "running" ? <Pause size={15} /> : <Play size={15} />}
        {d.worker === "running"
          ? "Pause"
          : d.worker === "paused"
            ? "Resume"
            : "Start worker"}
      </button>
      <button
        className="btn"
        disabled={d.worker === "stopped"}
        onClick={() => act("stop")}
      >
        <Square size={14} />
        Stop
      </button>
    </div>
  );
  return (
    <div className="lg:flex min-h-screen">
      <aside className="bg-[#112e2a] text-white p-5 lg:w-60 shrink-0">
        <div className="row text-xl font-semibold tracking-tight pt-3 mb-7">
          <Layers className="text-[#aff3cf]" />
          CareerConnect
        </div>
        <nav className="flex lg:block overflow-auto">
          {names.map((n, i) => {
            let Icon = icons[i];
            return (
              <button
                key={n}
                onClick={() => (i === 1 ? location.assign("/") : jump(i))}
                className={
                  "flex shrink-0 lg:w-full items-center gap-3 text-left rounded-lg px-3 py-3 mb-1 " +
                  (nav === i
                    ? "bg-[#c3efd5] text-[#143b31] font-semibold"
                    : "text-[#c0d4cc] hover:bg-white/10")
                }
              >
                <Icon size={17} />
                {n}
              </button>
            );
          })}
        </nav>
        <div className="hidden lg:block border-t border-white/15 mt-8 pt-5 text-sm text-[#bad6c9]">
          Local workspace
          <br />
          {d.profile
            ? "Verified profile · v" + d.profile
            : "Profile review required"}
        </div>
      </aside>
      <main className="flex-1 min-w-0 px-5 md:px-10 py-8 max-w-[1500px] mx-auto">
        <header className="row justify-between mb-7">
          <div>
            <small>Workspace / {names[nav]}</small>
            <h1 className="text-3xl mt-2 font-semibold tracking-tight">
              {names[nav]}
            </h1>
          </div>
          {controls}
        </header>
        {msg && (
          <button
            onClick={() => tell("")}
            className="w-full text-left p-3 mb-4 rounded-lg bg-amber-100"
          >
            {msg} ×
          </button>
        )}
        {nav === 0 && (
          <>
            <section className="card mb-5 row justify-between">
              <div className="row">
                <i
                  className={
                    "w-3 h-3 rounded-full " +
                    (d.worker === "running" ? "bg-green-500" : "bg-amber-400")
                  }
                />
                <div>
                  <h2>Worker {d.worker}</h2>
                  <small>
                    {d.allowed} configured portals · AI {d.ai}
                  </small>
                </div>
              </div>
              <button className="btn" onClick={() => jump(2)}>
                <Plus size={16} />
                Add jobs
              </button>
            </section>
            <section className="grid grid-cols-2 xl:grid-cols-4 gap-4 mb-6">
              {stats.map(([label, n, I], i) => (
                <div key={label} className="card">
                  <div className="row justify-between text-[#556961]">
                    {label}
                    <I size={18} color={colors[i % 6]} />
                  </div>
                  <div className="text-3xl font-semibold mt-4">{n}</div>
                </div>
              ))}
            </section>
            <div className="card mb-6">
              <div className="row justify-between">
                <h2>Application progress</h2>
                <small>Eligibility requires explicit review</small>
              </div>
              <div className="flex h-3 bg-gray-100 rounded-full overflow-hidden my-4">
                {[4, 3, 2, 6, 5].map((k, i) => (
                  <div
                    key={k}
                    style={{
                      background: colors[i],
                      width: (100 * stats[k][1]) / (jobs.length || 1) + "%",
                    }}
                  />
                ))}
              </div>
              <div className="row">
                {[4, 3, 2, 6, 5].map((k, i) => (
                  <small key={k} className="row">
                    <i
                      className="rounded-full h-2 w-2"
                      style={{ background: colors[i] }}
                    />
                    {stats[k][0]} {stats[k][1]}
                  </small>
                ))}
              </div>
            </div>
          </>
        )}
        {nav === 2 && (
          <div className="grid gap-5 mb-5">
            <form className="card space-y-3" onSubmit={form("lookup")}>
              <h2>Find a job by link</h2>
              <p>
                Paste the public posting URL. CareerConnect reads the listing
                and looks for the employer’s application page.
              </p>
              <div className="row">
                <input
                  className="field flex-1"
                  name="url"
                  required
                  type="url"
                  placeholder="https://… "
                  aria-label="Job URL"
                />
                <button className="btn primary" disabled={busy}>
                  {busy && !progress ? "Checking…" : "Get job details"}
                </button>
              </div>
              <small>
                Public links only. No résumé uploads or applications during
                lookup.
              </small>
            </form>
            <div className="card">
              <h2>Import tracker</h2>
              <p className="mt-2">
                A URL column is enough. Uploading a shortlist checks its public
                links automatically. Keep this tab open.
              </p>
              {d.worker === "running" && (
                <p>Pause the worker to import and review your jobs.</p>
              )}
              <div className="row mt-4">
                <input
                  type="file"
                  accept=".xlsx"
                  disabled={busy || d.worker === "running"}
                  onChange={(e) => {
                    const file = e.target.files[0];
                    e.target.value = "";
                    if (file) act("import", file);
                  }}
                />
                <a className="btn" href="/excel/template">
                  Blank template
                </a>
              </div>
            </div>
            {d.leads.length > 0 && (
              <section className="card">
                <div className="row justify-between">
                  <h2>Tracker leads ({d.leads.length})</h2>
                  {progress ? (
                    <button
                      className="btn"
                      onClick={() => (cancel.current = true)}
                    >
                      {progress} · Stop after this link
                    </button>
                  ) : (
                    <button
                      className="btn"
                      disabled={busy}
                      onClick={() =>
                        checkLinks(d.leads.filter((l) => !l.details?.ready))
                      }
                    >
                      Check remaining links
                    </button>
                  )}
                </div>
                <p className="my-3">
                  {d.leads.filter((l) => l.details?.ready).length} ready for
                  review. Confirm the employer and application history before
                  queueing.
                </p>
                {[...d.leads]
                  .sort(
                    (a, b) =>
                      Number(b.number === selected) -
                        Number(a.number === selected) ||
                      Number(!!b.details?.ready) - Number(!!a.details?.ready),
                  )
                  .map((l) => {
                    const info = l.details;
                    return (
                      <details
                        key={l.number + "-" + (selected === l.number)}
                        open={selected === l.number || undefined}
                        className="border-t py-3"
                      >
                        <summary className="cursor-pointer">
                          <b>
                            {info?.company ||
                              l.company ||
                              new URL(l.url).hostname}{" "}
                            · {info?.title || l.title || "Posting"}
                          </b>{" "}
                          {l.priority}{" "}
                          <small>
                            {l._excel_row ? "Row " + l._excel_row + " · " : ""}
                            {info?.ready
                              ? "Ready to review"
                              : info?.note || "Unchecked"}
                          </small>
                        </summary>
                        <p className="mt-2">
                          {[
                            l.category,
                            l.posted,
                            l.status,
                            l.eligibility,
                            l.notes,
                          ]
                            .filter(Boolean)
                            .join(" · ")}
                        </p>
                        <a
                          href={l.url}
                          target="_blank"
                          rel="noreferrer"
                          className="underline break-all"
                        >
                          Source · {l.url}
                        </a>
                        <Details info={info} />
                        <div className="row mt-4">
                          <button
                            disabled={busy}
                            className="btn"
                            onClick={() => act("lookup", { number: l.number })}
                          >
                            {info ? "Refresh listing" : "Get details"}
                          </button>
                          {info?.ready && (
                            <button
                              disabled={busy || d.worker === "running"}
                              className="btn primary"
                              onClick={() =>
                                confirm(
                                  "I verified this opening and have not applied. Add it to the queue?",
                                ) &&
                                act("complete", {
                                  number: l.number,
                                  checked_at: info.checked_at,
                                  checked: "on",
                                })
                              }
                            >
                              Confirm and queue
                            </button>
                          )}
                        </div>
                      </details>
                    );
                  })}
              </section>
            )}
            <form className="card space-y-4" onSubmit={form("discover")}>
              <h2>Search an official job board</h2>
              <div className="row">
                <select name="ats" className="field">
                  <option>Greenhouse</option>
                  <option>Lever</option>
                  <option>Ashby</option>
                </select>
                <input
                  className="field"
                  required
                  placeholder="Board slug"
                  name="slug"
                />
                <button disabled={busy} className="btn primary">
                  Import matching jobs
                </button>
              </div>
              <small>
                Imports full descriptions and prioritizes junior roles. Pause
                the worker before importing for review.
              </small>
            </form>
          </div>
        )}
        {[0, 3, 5, 6].includes(nav) && (
          <section className="card">
            <div className="row justify-between">
              <h2>{nav === 0 ? "Recent jobs" : visible.length + " jobs"}</h2>
              <div className="row">
                {nav === 3 && (
                  <button className="btn" onClick={() => act("retry")}>
                    Retry failed
                  </button>
                )}
                <a className="btn" href="/excel/export">
                  <Download size={15} />
                  Export
                </a>
              </div>
            </div>
            <div className="row my-4">
              <input
                className="field flex-1"
                placeholder="Search company, role or job ID"
                value={query}
                onChange={(e) => search(e.target.value)}
              />
              <select
                className="field"
                value={filter}
                onChange={(e) => choose(e.target.value)}
              >
                <option value="">All statuses</option>
                {[...new Set(jobs.map((x) => x.status))].map((s) => (
                  <option key={s} value={s}>
                    {title(s)}
                  </option>
                ))}
              </select>
            </div>
            {!visible.length && (
              <div className="text-center py-10">
                <BriefcaseBusiness className="mx-auto mb-4 text-emerald-700" />
                <h2>
                  {jobs.length
                    ? "No matching jobs"
                    : d.leads.length
                      ? d.leads.length +
                        " tracker leads await review in Job discovery"
                      : "Your queue is empty"}
                </h2>
                <button className="btn mt-4" onClick={() => jump(2)}>
                  Job discovery <ArrowUpRight size={15} />
                </button>
              </div>
            )}
            {visible.slice(0, nav === 0 ? 6 : undefined).map((x) => (
              <button
                className="w-full row text-left py-4 border-t"
                key={x.id}
                onClick={() => open(x.id)}
              >
                <b className="bg-[#e7f3eb] p-3 rounded-xl">
                  {x.company.slice(0, 2).toUpperCase()}
                </b>
                <div className="flex-1">
                  <b>{x.title}</b>
                  <br />
                  <small>
                    {x.company} · {x.location} · #{x.job_id}
                  </small>
                </div>
                <small>
                  {x.analysis.score != null
                    ? x.analysis.score + "% overlap"
                    : ""}
                </small>
                <span className="rounded-full px-3 py-1 bg-stone-100 capitalize">
                  {x.automatic ? "Auto · " : ""}
                  {title(x.status)}
                </span>
                <ChevronRight size={16} />
              </button>
            ))}
          </section>
        )}
        {nav === 4 && (
          <section className="card">
            {!d.artifacts.length && "No validated PDFs yet."}
            {d.artifacts.map((a) => (
              <a
                className="row py-3 border-b"
                key={a.number}
                href={"/pdf/" + a.number}
                target="_blank"
              >
                <FileText />
                {jobs.find((x) => x.id === a.job)?.company} · Job {a.job} ·
                Profile v{a.revision} · Preview PDF <ArrowUpRight size={15} />
              </a>
            ))}
          </section>
        )}
        {nav === 7 && (
          <form className="card grid gap-4" onSubmit={form("draft")}>
            <h2>Prepare a Gmail draft</h2>
            <select required name="id" className="field">
              {jobs
                .filter((x) => x.resume)
                .map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.company} · {x.title}
                  </option>
                ))}
            </select>
            <input
              className="field"
              name="email"
              type="email"
              placeholder="Public recruiter email"
              required
            />
            <input
              className="field"
              name="source"
              type="url"
              placeholder="Official company page listing this address"
              required
            />
            <label>
              <input type="checkbox" required /> I checked the recruiter’s
              identity and employer.
            </label>
            <button disabled={busy} className="btn primary">
              Create draft with résumé
            </button>
            <small>
              Review and send individually in Gmail. Requires local OAuth
              configuration.
            </small>
          </form>
        )}
        {nav === 8 && (
          <div className="card space-y-4">
            <h2>Local permissions</h2>
            <p>AI provider · {d.ai}</p>
            <p>Portal rules · {d.allowed}</p>
            <p>
              Configure individual URLs in permissions.json under your local
              CareerConnect data directory. See README for the approval rules.
              Missing permissions leave applications in review.
            </p>
            <a href="/" className="btn">
              Edit profile
            </a>
          </div>
        )}
        {nav === 9 && (
          <div className="card">
            {!d.logs.length && "No events yet."}
            {d.logs.map((l) => (
              <p className="py-3 border-b" key={l.id}>
                <small>
                  {l.stamp} UTC · Job {l.job}
                </small>{" "}
                {l.status} {l.note}
              </p>
            ))}
          </div>
        )}
        {j && (
          <div
            className="fixed inset-0 bg-black/30 flex justify-end"
            onClick={() => open(null)}
          >
            <article
              className="bg-white p-7 max-w-xl w-full overflow-auto space-y-4"
              onClick={(e) => e.stopPropagation()}
            >
              <button className="btn float-right" onClick={() => open(null)}>
                Close
              </button>
              <h2>{j.title}</h2>
              <p>
                {j.company} · {j.job_id} · {j.ats}
              </p>
              <a
                className="underline break-all"
                href={j.url}
                target="_blank"
                rel="noreferrer"
              >
                {j.url}
              </a>
              <p>
                {j.automatic
                  ? "Automatic submission permitted"
                  : "Review required"}{" "}
                · {j.status} · {j.note} {j.receipt}
              </p>
              {current && (
                <a
                  className="btn"
                  target="_blank"
                  href={"/pdf/" + current.number}
                >
                  Preview PDF
                </a>
              )}
              {review.includes(j.status) &&
                !["SUBMISSION_UNKNOWN", "READY_TO_SUBMIT"].includes(
                  j.status,
                ) && (
                  <button
                    className="btn"
                    onClick={() => act("requeue", { id })}
                  >
                    Requeue after review
                  </button>
                )}
              {j.status === "READY_TO_SUBMIT" && current && (
                <button
                  className="btn primary"
                  onClick={() =>
                    confirm(
                      "Submit this application to " + j.company + " now?",
                    ) &&
                    act("approve", {
                      id,
                      revision: j.revision,
                      number: current.number,
                    })
                  }
                >
                  Approve submission once
                </button>
              )}
              <p>{j.analysis.basis}</p>
              {j.analysis.ai &&
                Object.entries(j.analysis.ai).map(([k, v]) => (
                  <p key={k}>
                    AI {k}: {v.join(" · ")}
                  </p>
                ))}
              {Object.entries(j.analysis)
                .filter(([k, v]) => Array.isArray(v) && v.length)
                .map(([k, v]) => (
                  <section key={k}>
                    <b className="capitalize">{k}</b>
                    <p>{v.join(" · ")}</p>
                  </section>
                ))}
              <Details info={j.details} />
              <h2>Full description</h2>
              <p className="whitespace-pre-wrap">{j.description}</p>
            </article>
          </div>
        )}
      </main>
    </div>
  );
}
createRoot(document.getElementById("root")).render(<App />);
