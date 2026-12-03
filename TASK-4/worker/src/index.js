const SCHEMA = `
CREATE TABLE IF NOT EXISTS applications (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ref TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL,
  name TEXT NOT NULL,
  email TEXT NOT NULL,
  email_norm TEXT NOT NULL UNIQUE,
  phone TEXT NOT NULL,
  link TEXT NOT NULL,
  current_role TEXT NOT NULL,
  why_fit TEXT NOT NULL,
  resume_name TEXT,
  resume_size INTEGER,
  resume_type TEXT,
  status TEXT NOT NULL DEFAULT 'new',
  ip_hash TEXT,
  user_agent TEXT
);
CREATE INDEX IF NOT EXISTS idx_app_created ON applications(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_app_status ON applications(status, created_at DESC);
CREATE TABLE IF NOT EXISTS attempts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ip_hash TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_attempts_ip ON attempts(ip_hash, created_at DESC);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,
  ip_hash TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_kind ON events(kind, created_at DESC);
`;

const STATUSES = ["new", "shortlisted", "interview", "passed"];
const MAX_UPLOAD = 4 * 1024 * 1024;
const ASSET_VERSION = "20261203-1";
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$/;
const PHONE_RE = /^\+?[0-9\s().-]+$/;
const REF_RE = /^APP-[A-Z0-9]{6}$/;

let schemaReady;

async function ensureSchema(env) {
  if (!schemaReady) {
    schemaReady = env.DB.exec(SCHEMA).catch((error) => {
      schemaReady = null;
      throw error;
    });
  }
  return schemaReady;
}

function nowIso() {
  return new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
}

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => {
    return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char];
  });
}

function label(value) {
  return String(value || "").replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

function csvCell(value) {
  let text = value == null ? "" : String(value);
  if (/^[=+\-@\t\r]/.test(text)) text = "'" + text;
  return '"' + text.replace(/"/g, '""') + '"';
}

function redirect(location) {
  return new Response(null, { status: 303, headers: { Location: location } });
}

function safeEqual(a, b) {
  a = String(a);
  b = String(b);
  let out = a.length ^ b.length;
  for (let i = 0; i < Math.max(a.length, b.length); i++) {
    out |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0);
  }
  return out === 0;
}

async function hmac(env, text) {
  const key = await crypto.subtle.importKey(
    "raw",
    new TextEncoder().encode(env.SECRET_KEY || "dev-secret-change-me"),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"]
  );
  const signature = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(text));
  return btoa(String.fromCharCode(...new Uint8Array(signature)))
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
}

async function formToken(env) {
  const stamp = Math.floor(Date.now() / 1000).toString(36);
  const random = crypto.randomUUID().replace(/-/g, "").slice(0, 12);
  return `${stamp}.${random}.${await hmac(env, `${stamp}.${random}`)}`;
}

async function tokenValid(env, token) {
  const parts = String(token || "").split(".");
  if (parts.length !== 3) return false;
  const [stamp, random, signature] = parts;
  const expected = await hmac(env, `${stamp}.${random}`);
  if (!safeEqual(signature, expected)) return false;
  const age = Date.now() / 1000 - parseInt(stamp, 36);
  return age >= 2 && age <= 6 * 3600;
}

async function hashIp(env, request) {
  const ip = request.headers.get("CF-Connecting-IP") || "unknown";
  const digest = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(`${env.SECRET_KEY || "dev"}:${ip}`)
  );
  return Array.from(new Uint8Array(digest))
    .map((byte) => byte.toString(16).padStart(2, "0"))
    .join("")
    .slice(0, 32);
}

function newRef() {
  const alphabet = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ";
  const bytes = new Uint8Array(6);
  crypto.getRandomValues(bytes);
  return "APP-" + Array.from(bytes).map((byte) => alphabet[byte % alphabet.length]).join("");
}

function clean(value) {
  return String(value ?? "").trim();
}

function normalizeLink(value) {
  let link = clean(value);
  if (!link) return { value: link, error: "Please add your LinkedIn or a portfolio link." };
  if (link.length > 500 || /\s/.test(link)) {
    return { value: link, error: "Please add a single link without spaces." };
  }
  if (!link.includes("://")) {
    if (/^[A-Za-z][A-Za-z0-9+.-]*:/.test(link)) {
      return { value: link, error: "Please use a full http or https link." };
    }
    link = "https://" + link;
  }
  try {
    const url = new URL(link);
    if (!["http:", "https:"].includes(url.protocol) || !url.hostname.includes(".")) {
      return { value: link, error: "That link is missing a domain. Try linkedin.com/in/your-name." };
    }
  } catch (error) {
    return { value: link, error: "That link does not look right. Try linkedin.com/in/your-name." };
  }
  return { value: link, error: null };
}

function validate(values) {
  const errors = {};
  const name = clean(values.name);
  const email = clean(values.email);
  const phone = clean(values.phone);
  const role = clean(values.current_role);
  const why = clean(values.why_fit);
  const link = normalizeLink(values.link);

  if (!name) errors.name = "Please tell us your name.";
  else if (name.length < 2) errors.name = "That name looks a little short.";
  else if (name.length > 80) errors.name = "Please keep your name under 80 characters.";

  if (!email) errors.email = "Please add an email we can reach you on.";
  else if (!EMAIL_RE.test(email) || email.length > 254) {
    errors.email = "That email does not look right. Check for a typo.";
  }

  if (!phone) errors.phone = "Please add a phone number we can reach you on.";
  else if (phone.length > 30 || !PHONE_RE.test(phone)) {
    errors.phone = "Use digits, spaces, brackets, dots or dashes for your phone number.";
  } else {
    const digits = phone.replace(/\D/g, "");
    if (digits.length < 7 || digits.length > 15) {
      errors.phone = "That phone number looks incomplete. Include the country and area code.";
    }
  }

  if (link.error) errors.link = link.error;

  if (!role) errors.current_role = "Tell us what you do now. A short title is fine.";
  else if (role.length < 2) errors.current_role = "That role title looks a little short.";
  else if (role.length > 120) errors.current_role = "Please keep this under 120 characters.";

  if (!why) errors.why_fit = "Tell us a little more, at least a sentence or two.";
  else if (why.length < 30) errors.why_fit = "A little more detail, please. At least 30 characters.";
  else if (why.length > 2000) errors.why_fit = "Please keep this under 2,000 characters.";

  return {
    values: {
      name,
      email,
      email_norm: email.toLowerCase(),
      phone,
      link: link.value,
      current_role: role,
      why_fit: why,
    },
    errors,
  };
}

function safeResumeName(name) {
  return String(name || "resume")
    .replace(/^.*[\\/]/, "")
    .replace(/[^A-Za-z0-9._ -]/g, "_")
    .replace(/^[ .]+|[ .]+$/g, "")
    .slice(0, 180) || "resume";
}

function resumeError(name, size, bytes) {
  const extension = (name.match(/\.(pdf|docx?|PDF|DOCX?)$/) || [""])[0].toLowerCase();
  if (![".pdf", ".doc", ".docx"].includes(extension)) {
    return "Please upload a PDF, DOC or DOCX file.";
  }
  if (!size) return "That file looks empty. Please try another one.";
  if (size > MAX_UPLOAD) return "That file is over 4 MB. Please upload a smaller version.";
  const head = bytes.slice(0, 4);
  const starts = (prefix) => prefix.every((byte, index) => head[index] === byte);
  const valid =
    (extension === ".pdf" && starts([0x25, 0x50, 0x44, 0x46])) ||
    (extension === ".docx" && starts([0x50, 0x4b, 0x03, 0x04])) ||
    (extension === ".doc" && starts([0xd0, 0xcf, 0x11, 0xe0]));
  return valid ? null : "That file does not look like a real PDF or Word document.";
}

function page(title, description, body) {
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(title)}</title>
<meta name="description" content="${esc(description)}">
<meta name="robots" content="noindex, nofollow">
<link rel="icon" href="/static/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="/static/page.css?v=${ASSET_VERSION}">
</head>
<body>
${body}
</body>
</html>`;
}

function errorPage(title, message, status = 400) {
  return new Response(
    page(
      title,
      message,
      `<main class="thanks-main"><div class="wrap"><div class="thanks-card">
        <p class="eyebrow eyebrow-center"><span class="eyebrow-dot"></span>Application</p>
        <h1>${esc(title)}</h1>
        <p class="thanks-lede">${esc(message)}</p>
        <div class="thanks-actions"><a class="btn btn-primary" href="/#apply">Back to the application</a></div>
      </div></div></main>`
    ),
    { status, headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" } }
  );
}

async function renderLanding(request, env) {
  const asset = await env.ASSETS.fetch(new URL("/index.html", request.url));
  const html = (await asset.text()).replace("__FORM_TOKEN__", await formToken(env));
  return new Response(html, {
    headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" },
  });
}

async function renderThanks(request, env) {
  const url = new URL(request.url);
  const ref = url.searchParams.get("ref") || "";
  const duplicate = url.searchParams.get("duplicate");
  if (duplicate) {
    const html = await (await env.ASSETS.fetch(new URL("/thanks-duplicate.html", request.url))).text();
    return new Response(html, {
      headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" },
    });
  }
  if (!REF_RE.test(ref)) return redirect("/");
  const html = (await (await env.ASSETS.fetch(new URL("/thanks.html", request.url))).text()).replaceAll(
    "__REF__",
    esc(ref)
  );
  return new Response(html, {
    headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" },
  });
}

async function recordEvent(request, env) {
  let payload;
  try {
    payload = await request.json();
  } catch (error) {
    return new Response(null, { status: 204 });
  }
  const kind = payload && payload.kind;
  if (!["view", "start"].includes(kind)) return new Response(null, { status: 204 });
  await ensureSchema(env);
  await env.DB.prepare("INSERT INTO events (kind, ip_hash, created_at) VALUES (?, ?, ?)")
    .bind(kind, await hashIp(env, request), nowIso())
    .run();
  return new Response(null, { status: 204 });
}

async function notify(env, values, ref) {
  const text = `New application for AI Native Innovator: ${values.name} (${values.current_role}) - ${values.email} - ${ref}`;
  if (env.SLACK_WEBHOOK_URL) {
    try {
      await fetch(env.SLACK_WEBHOOK_URL, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ text }),
      });
    } catch (error) {
      console.error("Slack alert failed", error);
    }
  }
  if (env.RESEND_API_KEY) {
    try {
      await fetch("https://api.resend.com/emails", {
        method: "POST",
        headers: {
          authorization: `Bearer ${env.RESEND_API_KEY}`,
          "content-type": "application/json",
        },
        body: JSON.stringify({
          from: env.SMTP_FROM || "Alder Hiring <hiring@alder.example>",
          to: values.email,
          subject: `We got your application, ${values.name.split(" ")[0]}`,
          text: `Hi ${values.name.split(" ")[0]},\n\nThanks for applying to be our AI Native Innovator at Alder. We read every application within five working days.\n\nYour reference: ${ref}\n\nMaya\nAlder`,
        }),
      });
      await fetch("https://api.resend.com/emails", {
        method: "POST",
        headers: {
          authorization: `Bearer ${env.RESEND_API_KEY}`,
          "content-type": "application/json",
        },
        body: JSON.stringify({
          from: env.SMTP_FROM || "Alder Hiring <hiring@alder.example>",
          to: env.HIRING_EMAIL || "hiring@alder.example",
          subject: `New application: ${values.name} - ${values.current_role}`,
          text: `${text}\n\n${values.why_fit}`,
        }),
      });
    } catch (error) {
      console.error("Email alert failed", error);
    }
  }
}

async function apply(request, env, ctx) {
  await ensureSchema(env);
  const form = await request.formData();
  if (!(await tokenValid(env, form.get("token")))) {
    return errorPage("That form expired", "Please go back to the role and refresh the page before applying.", 400);
  }
  if (clean(form.get("gotcha"))) return redirect("/");

  const ipHash = await hashIp(env, request);
  const hourAgo = new Date(Date.now() - 3600 * 1000).toISOString();
  const attempts = await env.DB.prepare(
    "SELECT count(*) AS c FROM attempts WHERE ip_hash = ? AND created_at >= ?"
  )
    .bind(ipHash, hourAgo)
    .first();
  if ((attempts?.c || 0) >= 8) {
    return errorPage(
      "Too many applications",
      "This network has sent several applications in the last hour. Please try again later.",
      429
    );
  }
  await env.DB.prepare("INSERT INTO attempts (ip_hash, created_at) VALUES (?, ?)")
    .bind(ipHash, nowIso())
    .run();

  const raw = {
    name: form.get("name"),
    email: form.get("email"),
    phone: form.get("phone"),
    link: form.get("link"),
    current_role: form.get("current_role"),
    why_fit: form.get("why_fit"),
  };
  const { values, errors } = validate(raw);
  const resume = form.get("resume");
  let fileBytes = new Uint8Array();
  let fileName = "";
  let fileType = "";
  if (resume && typeof resume === "object" && "size" in resume && resume.size > 0) {
    fileName = safeResumeName(resume.name);
    fileType = resume.type || "application/octet-stream";
    const buffer = await resume.arrayBuffer();
    fileBytes = new Uint8Array(buffer);
    const problem = resumeError(fileName, resume.size, fileBytes);
    if (problem) errors.resume = problem;
  }

  if (Object.keys(errors).length) {
    return errorPage(
      "Please check your application",
      Object.values(errors).join(" "),
      422
    );
  }

  const duplicate = await env.DB.prepare("SELECT ref FROM applications WHERE email_norm = ?")
    .bind(values.email_norm)
    .first();
  if (duplicate) return redirect("/thanks?duplicate=1");

  let ref = newRef();
  let resumeSaved = false;
  if (fileName) {
    await env.RESUMES.put(`resume:${ref}`, fileBytes, {
      metadata: { name: fileName, type: fileType },
    });
    resumeSaved = true;
  }

  try {
    await env.DB.prepare(
      `INSERT INTO applications
        (ref, created_at, name, email, email_norm, phone, link, current_role, why_fit,
         resume_name, resume_size, resume_type, ip_hash, user_agent)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
    )
      .bind(
        ref,
        nowIso(),
        values.name,
        values.email,
        values.email_norm,
        values.phone,
        values.link,
        values.current_role,
        values.why_fit,
        fileName || null,
        fileName ? fileBytes.length : null,
        fileName ? fileType : null,
        ipHash,
        (request.headers.get("user-agent") || "").slice(0, 300)
      )
      .run();
  } catch (error) {
    if (resumeSaved) await env.RESUMES.delete(`resume:${ref}`);
    if (String(error).includes("email_norm")) return redirect("/thanks?duplicate=1");
    console.error("Could not save application", error);
    return errorPage(
      "Something went wrong",
      "Your application was not saved. Please try again in a moment.",
      500
    );
  }

  await env.DB.prepare("INSERT INTO events (kind, ip_hash, created_at) VALUES ('submitted', ?, ?)")
    .bind(ipHash, nowIso())
    .run();
  ctx.waitUntil(notify(env, values, ref));
  return redirect(`/thanks?ref=${ref}`);
}

function adminAuth(request, env) {
  const header = request.headers.get("Authorization") || "";
  if (!header.startsWith("Basic ")) return false;
  try {
    const [user, pass] = atob(header.slice(6)).split(":");
    return safeEqual(user, env.ADMIN_USER || "admin") && safeEqual(pass, env.ADMIN_PASSWORD || "admin");
  } catch (error) {
    return false;
  }
}

function unauthorized() {
  return new Response("Authentication required", {
    status: 401,
    headers: { "WWW-Authenticate": 'Basic realm="Alder hiring"' },
  });
}

function adminShell(env, title, body) {
  return page(
    `${title} - Alder`,
    "Alder hiring admin",
    `<header class="admin-topbar"><div class="admin-wrap admin-topbar-inner">
      <a class="brand brand-light admin-brand" href="/admin">
        <svg class="brand-mark" viewBox="0 0 32 32" aria-hidden="true"><path d="M27 5C27 17.5 20 25 8 26.5C8 14 15 6.5 27 5Z" fill="currentColor"/><path d="M9.5 25C13 17 18 11.5 25.5 7.5" fill="none" stroke="#0b1f16" stroke-width="1.7" stroke-linecap="round"/></svg>
        <span class="brand-name">Alder</span><span class="brand-tag">Hiring</span>
      </a>
      <nav class="admin-nav"><a href="/admin">Applications</a><a href="/admin/export.csv">Export CSV</a><a href="/" target="_blank" rel="noopener">View site ↗</a></nav>
    </div></header>
    <main class="admin-main"><div class="admin-wrap">${body}</div></main>`
  );
}

async function adminStats(env) {
  const weekAgo = new Date(Date.now() - 7 * 864e5).toISOString();
  const monthAgo = new Date(Date.now() - 30 * 864e5).toISOString();
  const statusRows = await env.DB.prepare("SELECT status, count(*) AS c FROM applications GROUP BY status").all();
  const byStatus = {};
  for (const row of statusRows.results || []) byStatus[row.status] = row.c;
  const one = async (sql, ...bind) => (await env.DB.prepare(sql).bind(...bind).first())?.c || 0;
  const total = Object.values(byStatus).reduce((sum, count) => sum + count, 0);
  const views = await one("SELECT count(*) AS c FROM events WHERE kind = 'view' AND created_at >= ?", monthAgo);
  const visitors = await one(
    "SELECT count(DISTINCT ip_hash) AS c FROM events WHERE kind = 'view' AND ip_hash IS NOT NULL AND created_at >= ?",
    monthAgo
  );
  const starts = await one("SELECT count(*) AS c FROM events WHERE kind = 'start' AND created_at >= ?", monthAgo);
  const recent = await one("SELECT count(*) AS c FROM applications WHERE created_at >= ?", monthAgo);
  return {
    total,
    byStatus,
    new: byStatus.new || 0,
    shortlisted: byStatus.shortlisted || 0,
    interview: byStatus.interview || 0,
    passed: byStatus.passed || 0,
    thisWeek: await one("SELECT count(*) AS c FROM applications WHERE created_at >= ?", weekAgo),
    withResume: await one("SELECT count(*) AS c FROM applications WHERE resume_name IS NOT NULL"),
    views,
    visitors,
    starts,
    recent,
    conversion: visitors ? Math.round((recent / visitors) * 1000) / 10 : 0,
  };
}

function statusPill(status) {
  return `<span class="status-pill status-${esc(status)}">${esc(label(status))}</span>`;
}

async function adminList(request, env) {
  const url = new URL(request.url);
  const q = (url.searchParams.get("q") || "").trim();
  const status = STATUSES.includes(url.searchParams.get("status")) ? url.searchParams.get("status") : "";
  const stats = await adminStats(env);
  let sql = "SELECT * FROM applications WHERE 1 = 1";
  const bind = [];
  if (status) {
    sql += " AND status = ?";
    bind.push(status);
  }
  if (q) {
    sql += " AND (name LIKE ? OR email LIKE ? OR current_role LIKE ? OR ref LIKE ? OR why_fit LIKE ?)";
    const like = `%${q}%`;
    bind.push(like, like, like, like, like);
  }
  sql += " ORDER BY created_at DESC, id DESC LIMIT 300";
  const rows = (await env.DB.prepare(sql).bind(...bind).all()).results || [];

  const tabs = [
    ["", "All"],
    ...STATUSES.map((item) => [item, label(item)]),
  ]
    .map(([value, text]) => {
      const href = `/admin?${new URLSearchParams({ ...(q ? { q } : {}), ...(value ? { status: value } : {}) })}`;
      const count = value ? stats.byStatus[value] || 0 : stats.total;
      return `<a href="${href}" class="${status === value ? "active" : ""}">${esc(text)} <span>${count}</span></a>`;
    })
    .join("");

  const body = `
    <div class="admin-page-head">
      <div><p class="admin-kicker">Alder / Hiring</p><h1>Applications</h1>
      <p class="admin-sub">${stats.total} total. ${stats.new} waiting for a first read. Stored in Cloudflare D1.</p></div>
      <a class="btn btn-small btn-dark" href="/admin/export.csv">Export CSV <span aria-hidden="true">↓</span></a>
    </div>
    <section class="stat-grid" aria-label="Application counts">
      <div class="stat-card"><span class="stat-label">Total</span><span class="stat-value">${stats.total}</span></div>
      <div class="stat-card stat-card-accent"><span class="stat-label">New</span><span class="stat-value">${stats.new}</span></div>
      <div class="stat-card"><span class="stat-label">Shortlisted</span><span class="stat-value">${stats.shortlisted}</span></div>
      <div class="stat-card"><span class="stat-label">Interviews</span><span class="stat-value">${stats.interview}</span></div>
      <div class="stat-card"><span class="stat-label">This week</span><span class="stat-value">${stats.thisWeek}</span></div>
    </section>
    <div class="admin-panels">
      <section class="admin-panel"><div class="panel-head"><h2>Last 30 days</h2><span class="panel-meta">First-party, no third-party trackers</span></div>
        <div class="funnel">
          <div><span class="funnel-num">${stats.views}</span><span class="funnel-label">Page views</span></div><span class="funnel-arrow">→</span>
          <div><span class="funnel-num">${stats.starts}</span><span class="funnel-label">Form starts</span></div><span class="funnel-arrow">→</span>
          <div><span class="funnel-num">${stats.recent}</span><span class="funnel-label">Applications</span></div>
          <div class="funnel-rate"><span class="funnel-num">${stats.conversion}%</span><span class="funnel-label">Visitor to applicant</span></div>
        </div>
        <p class="panel-foot">${stats.visitors} unique visitors, ${stats.withResume} applications with a resume attached.</p>
      </section>
      <section class="admin-panel"><div class="panel-head"><h2>Notifications</h2></div>
        <ul class="health-list">
          <li><span class="health-dot warn"></span><span><strong>Email and Slack</strong><br>Best-effort only in this live preview. The self-hosted version has a retrying outbox.</span></li>
          <li><span class="health-dot ok"></span><span><strong>Application storage</strong><br>D1 writes commit before the thank-you page is shown.</span></li>
        </ul>
        <p class="panel-foot">Resumes are stored in Cloudflare KV and served only through the authenticated admin.</p>
      </section>
    </div>
    <section class="admin-table-panel">
      <form class="admin-toolbar" method="get" action="/admin" role="search">
        <div class="search-field"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6.5" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="m16 16 4 4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>
        <input type="search" name="q" value="${esc(q)}" placeholder="Search name, email, role or reference" aria-label="Search applications"></div>
        ${status ? `<input type="hidden" name="status" value="${esc(status)}">` : ""}
        <button class="btn btn-small btn-dark" type="submit">Search</button>
        ${q || status ? '<a class="toolbar-clear" href="/admin">Clear</a>' : ""}
      </form>
      <nav class="status-tabs" aria-label="Filter by status">${tabs}</nav>
      ${
        rows.length
          ? `<div class="table-scroll"><table class="admin-table"><thead><tr><th>Applicant</th><th>Current role</th><th>Received</th><th>Resume</th><th>Status</th><th><span class="sr-only">Open</span></th></tr></thead><tbody>
            ${rows
              .map(
                (app) => `<tr>
                  <td><a class="applicant-link" href="/admin/${esc(app.ref)}">${esc(app.name)}</a><span class="applicant-meta">${esc(app.email)} · ${esc(app.ref)}</span></td>
                  <td>${esc(app.current_role)}</td>
                  <td class="nowrap">${esc(app.created_at.replace("T", " ").slice(0, 16))} UTC</td>
                  <td>${app.resume_name ? '<span class="tiny-pill">Attached</span>' : '<span class="muted">None</span>'}</td>
                  <td>${statusPill(app.status)}</td>
                  <td><a class="row-arrow" href="/admin/${esc(app.ref)}" aria-label="Open ${esc(app.name)}">↗</a></td>
                </tr>`
              )
              .join("")}
          </tbody></table></div>`
          : `<div class="empty-state"><p class="empty-title">No applications here yet.</p><p>${q || status ? "Try a different search or filter." : "When someone applies, they will show up here immediately."}</p>${q || status ? '<a class="btn btn-small btn-ghost" href="/admin">Show all applications</a>' : ""}</div>`
      }
    </section>`;
  return new Response(adminShell(env, "Applications", body), {
    headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" },
  });
}

async function adminDetail(request, env, ref) {
  const app = await env.DB.prepare("SELECT * FROM applications WHERE ref = ?").bind(ref).first();
  if (!app) return new Response("Application not found", { status: 404 });
  const body = `
    <a class="back-link" href="/admin">← All applications</a>
    <div class="detail-head"><div><p class="admin-kicker">${esc(app.ref)} · Received ${esc(app.created_at.replace("T", " ").slice(0, 16))} UTC</p><h1>${esc(app.name)}</h1><p class="admin-sub">${esc(app.current_role)} · ${esc(app.email)}</p></div>${statusPill(app.status)}</div>
    <div class="detail-grid"><div class="detail-main">
      <section class="detail-card"><h2>Why they are a fit</h2><div class="why-fit">${esc(app.why_fit)}</div></section>
      <section class="detail-card"><h2>Details</h2><dl class="detail-facts">
        <div><dt>Email</dt><dd><a href="mailto:${esc(app.email)}">${esc(app.email)}</a></dd></div>
        <div><dt>Phone</dt><dd><a href="tel:${esc(app.phone)}">${esc(app.phone)}</a></dd></div>
        <div><dt>Current role</dt><dd>${esc(app.current_role)}</dd></div>
        <div><dt>LinkedIn or portfolio</dt><dd><a href="${esc(app.link)}" target="_blank" rel="noopener noreferrer">${esc(app.link)}</a></dd></div>
        <div><dt>Reference</dt><dd class="mono-value">${esc(app.ref)}</dd></div>
      </dl></section>
      <section class="detail-card"><h2>Resume</h2>${
        app.resume_name
          ? `<div class="resume-row"><div><p class="resume-name">${esc(app.resume_name)}</p><p class="muted small">${Math.max(1, Math.round((app.resume_size || 0) / 1024))} KB</p></div><a class="btn btn-small btn-dark" href="/admin/${esc(app.ref)}/resume" target="_blank" rel="noopener">Open resume ↗</a></div>`
          : `<p class="muted">No resume uploaded. That is optional, so do not read anything into it.</p>`
      }</section>
      <section class="detail-card detail-card-quiet"><h2>Submission metadata</h2><dl class="detail-facts detail-facts-inline"><div><dt>Received</dt><dd>${esc(app.created_at)}</dd></div><div><dt>User agent</dt><dd class="small">${esc(app.user_agent || "Unknown")}</dd></div></dl></section>
    </div><aside class="detail-side">
      <section class="side-card"><h2>Move to</h2><form method="post" action="/admin/${esc(app.ref)}/status" class="status-form"><label class="sr-only" for="status">Application status</label><select id="status" name="status">${STATUSES.map((s) => `<option value="${s}" ${app.status === s ? "selected" : ""}>${label(s)}</option>`).join("")}</select><button class="btn btn-small btn-dark" type="submit">Update status</button></form><p class="side-help">Status changes are saved immediately.</p></section>
      <section class="side-card"><h2>Notifications</h2><p class="muted small">This preview sends best-effort Slack and Resend alerts when those secrets are configured. The self-hosted version queues and retries notifications.</p></section>
      <section class="side-card side-card-quiet"><h2>Quick actions</h2><a class="btn btn-small btn-ghost btn-block" href="mailto:${esc(app.email)}?subject=Your application (${esc(app.ref)})">Email candidate</a><a class="btn btn-small btn-ghost btn-block" href="tel:${esc(app.phone)}">Call candidate</a></section>
    </aside></div>`;
  return new Response(adminShell(env, app.name, body), {
    headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" },
  });
}

async function adminCsv(env) {
  const rows = (await env.DB.prepare("SELECT * FROM applications ORDER BY created_at DESC").all()).results || [];
  const header = ["Reference", "Received (UTC)", "Status", "Name", "Email", "Phone", "Current role", "Link", "Why they are a fit", "Resume file"];
  const lines = [header.map(csvCell).join(",")];
  for (const row of rows) {
    lines.push(
      [row.ref, row.created_at, row.status, row.name, row.email, row.phone, row.current_role, row.link, row.why_fit, row.resume_name || ""]
        .map(csvCell)
        .join(",")
    );
  }
  return new Response(lines.join("\r\n"), {
    headers: {
      "content-type": "text/csv; charset=utf-8",
      "content-disposition": `attachment; filename="alder-applications-${new Date().toISOString().slice(0, 10)}.csv"`,
      "cache-control": "no-store",
    },
  });
}

async function adminResume(env, ref, request) {
  const app = await env.DB.prepare("SELECT resume_name, resume_type FROM applications WHERE ref = ?")
    .bind(ref)
    .first();
  if (!app || !app.resume_name) return new Response("Resume not found", { status: 404 });
  const bytes = await env.RESUMES.get(`resume:${ref}`, "arrayBuffer");
  if (!bytes) return new Response("Resume not found", { status: 404 });
  return new Response(bytes, {
    headers: {
      "content-type": app.resume_type || "application/octet-stream",
      "content-disposition": `inline; filename="${app.resume_name.replace(/"/g, "")}"`,
      "cache-control": "no-store",
    },
  });
}

async function adminStatus(request, env, ref) {
  const origin = request.headers.get("Origin");
  if (origin) {
    try {
      if (new URL(origin).host !== new URL(request.url).host) {
        return new Response("Cross-origin request blocked", { status: 403 });
      }
    } catch (error) {
      return new Response("Cross-origin request blocked", { status: 403 });
    }
  }
  const form = await request.formData();
  const status = String(form.get("status") || "");
  if (!STATUSES.includes(status)) return new Response("Unknown status", { status: 400 });
  await env.DB.prepare("UPDATE applications SET status = ? WHERE ref = ?").bind(status, ref).run();
  return redirect(`/admin/${ref}`);
}

function withHeaders(response) {
  const out = new Response(response.body, response);
  out.headers.set("X-Content-Type-Options", "nosniff");
  out.headers.set("X-Frame-Options", "DENY");
  out.headers.set("Referrer-Policy", "strict-origin-when-cross-origin");
  out.headers.set("Permissions-Policy", "camera=(), microphone=(), geolocation=()");
  out.headers.set("Strict-Transport-Security", "max-age=31536000; includeSubDomains");
  out.headers.set(
    "Content-Security-Policy",
    "default-src 'self'; script-src 'self' https://challenges.cloudflare.com; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self' https://challenges.cloudflare.com; frame-src https://challenges.cloudflare.com; base-uri 'none'; form-action 'self'"
  );
  return out;
}

export default {
  async fetch(request, env, ctx) {
    try {
      await ensureSchema(env);
      const url = new URL(request.url);
      const path = url.pathname;

      if (path === "/healthz") {
        const row = await env.DB.prepare("SELECT count(*) AS c FROM applications").first();
        return withHeaders(Response.json({ status: "ok", applications: row?.c || 0 }));
      }
      if (path === "/" || path === "/index.html") {
        return withHeaders(await renderLanding(request, env));
      }
      if (path === "/thanks") {
        return withHeaders(await renderThanks(request, env));
      }
      if (path === "/api/event" && request.method === "POST") {
        return withHeaders(await recordEvent(request, env));
      }
      if (path === "/apply" && request.method === "POST") {
        return withHeaders(await apply(request, env, ctx));
      }
      if (path.startsWith("/static/")) {
        return withHeaders(await env.ASSETS.fetch(request));
      }

      if (path === "/admin" || path.startsWith("/admin/")) {
        if (!adminAuth(request, env)) return withHeaders(unauthorized());
        if (path === "/admin") return withHeaders(await adminList(request, env));
        if (path === "/admin/export.csv") return withHeaders(await adminCsv(env));
        const match = path.match(/^\/admin\/(APP-[A-Z0-9]{6})(\/resume|\/status)?$/);
        if (!match) return new Response("Not found", { status: 404 });
        const ref = match[1];
        if (match[2] === "/resume") return withHeaders(await adminResume(env, ref, request));
        if (match[2] === "/status" && request.method === "POST") {
          return withHeaders(await adminStatus(request, env, ref));
        }
        if (match[2]) return new Response("Not found", { status: 404 });
        return withHeaders(await adminDetail(request, env, ref));
      }

      return withHeaders(await env.ASSETS.fetch(request));
    } catch (error) {
      console.error(error);
      return withHeaders(
        new Response("Something went wrong. Please try again.", {
          status: 500,
          headers: { "content-type": "text/plain; charset=utf-8" },
        })
      );
    }
  },
};
