const $ = (id) => document.getElementById(id),
  app = $("app"),
  modal = $("modal");
const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
const btn = (txt, act, cls = "") =>
  `<button type="button" class="${cls}" data-act="${act}">${txt}</button>`;
const field = (txt, name, type = "text", attrs = "") =>
  `<label>${txt}<input required type="${type}" name="${name}" ${attrs}></label>`;
const submit = (txt) => `<button class="primary">${txt}</button>`;
const form = (id, body, txt) =>
  `<form id="${id}" class="stack">${body}${submit(txt)}</form>`;
const brand = `<div class="brand"><span class="mark"><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="white" stroke-width="3.4" stroke-linejoin="round"><path d="M3 5H20L5 19H21M3 12H21"/></svg></span><span>Rubikon <b>Z</b></span></div>`;
const art = `<svg class="art" aria-hidden="true" viewBox="0 0 440 330">
<circle cx="221" cy="158" r="144" fill="#c5bdff"/>
<ellipse cx="226" cy="279" rx="143" ry="24" fill="#332490" opacity=".14"/>
<g stroke="#26214c" stroke-width="3" stroke-linejoin="round">
<path fill="#7462fc" d="M64 179l203-56 115 64v43l-207 65-111-66z"/>
<path fill="#fff" d="M175 253l207-66v32l-207 66z"/>
<path fill="#4531cf" d="M64 179l111 74v42L64 229z"/>
<path fill="#ffb28d" d="M83 151l198-61 88 48v42l-197 62-89-53z"/>
<path fill="#fff8de" d="M83 151l89 50v32l-89-51z"/>
<path fill="#fff" d="M85 126l146-79 131 63-157 79z"/>
<path fill="#faf9ff" d="M205 189l-43-80L310 27l52 83z"/>
<path d="M190 113l105-57m-95 73 87-47m-76 64 96-54" stroke="#7863ff" stroke-width="6"/>
<path fill="#ffda55" d="M82 198l53-115 21 10-51 116-24 22z"/>
<path fill="#ff9273" d="M135 83l7-15 22 10-8 15z"/>
<path fill="#fff" d="M362 38q2 27 26 29-25 3-26 29-2-26-26-29 24-2 26-29zM60 70q1 20 21 22-20 1-21 21-2-20-21-21 19-2 21-22z"/>
</g></svg>`;
let me,
  admin,
  tab = "Desk",
  invite = location.hash.slice(1),
  current,
  toastTimer;
history.replaceState(null, "", "/");
function tell(text) {
  if (modal.open) {
    $("feedback").textContent = text;
    return;
  }
  $("toast").textContent = text;
  $("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("toast").hidden = true), 5000);
}
async function api(path, data) {
  const file = data instanceof FormData;
  const r = await fetch(
    "/" + path,
    data
      ? {
          method: "POST",
          headers: {
            "x-rz": "1",
            ...(file ? {} : { "Content-Type": "application/json" }),
          },
          body: file ? data : JSON.stringify(data),
        }
      : {},
  );
  if (r.status === 401) {
    login(false);
    return;
  }
  const obj = await r
    .json()
    .catch(() => ({ error: "The server did not respond. Try again." }));
  if (!r.ok) throw Error(obj.error || "Check the form and try again.");
  return obj;
}
function popup(title, body) {
  modal.innerHTML = `<div class="bar"><h2>${title}</h2>${btn("Close", "close", "ghost")}</div><div class="stack">${body}<p class="error" id="feedback" role="alert"></p></div>`;
  modal.showModal();
}
function login(setup) {
  me = null;
  modal.close();
  if (setup) invite = "";
  const joining = setup || invite;
  const title = setup
    ? "Create admin account"
    : invite
      ? "Set your password"
      : "Sign in";
  const fields =
    (setup ? '<input type="hidden" name="mode" value="setup">' : "") +
    (invite
      ? ""
      : field(
          "Sign-in name",
          "name",
          "text",
          'maxlength="48" autocomplete="username"',
        )) +
    field(
      joining ? "Choose a password" : "Password",
      "password",
      "password",
      'minlength="12" maxlength="256" autocomplete="' +
        (joining ? "new" : "current") +
        '-password"' +
        (joining ? ' placeholder="At least 12 characters"' : ""),
    );
  app.innerHTML = `<div class="login"><section class="sign stack card">
    ${brand}<h1>${title}</h1>
    ${form("auth", fields, setup ? "Create admin account" : invite ? "Save and sign in" : "Sign in")}
    ${invite ? '<a href="/">Return to sign in</a>' : ""}
    </section></div>`;
}
function walkthrough(step) {
  const slides = [
    [
      "Welcome, " + esc(me.name),
      "Add a PDF or paste an assignment. You can also find upcoming work in Google Classroom.",
    ],
    [
      "Run your agent",
      "Choose a model and press Run. Hermes works in a private container and sends assignment content to the selected AI provider. Check the draft, request changes, then download your PDF.",
    ],
    [
      "Connect Classroom?",
      "This checks for new assignments hourly and lets you attach reviewed drafts. You decide what to upload. Rubikon Z never turns in work. You can also connect later from Account.",
    ],
  ];
  popup(
    slides[step][0],
    `<span class="eyebrow">Getting started · ${step + 1} / 3</span><p>${slides[step][1]}</p>${step < 2 ? btn("Continue →", "step:" + (step + 1), "primary") : (me.google ? btn("Connect Google Classroom", "connect", "primary") : "<small>Google connection setup is pending. You can still add assignments manually.</small>") + btn("Use manual uploads", "welcome")}`,
  );
}
const money = (n) =>
  "$" +
  (n / 1e6).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 6,
  });
const date = (n) =>
  new Date(n * 1000).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
  });
const usage = (
  b,
) => `<div class="stack"><div class="bar"><strong>${esc(b.name)}</strong><small>${b.used}${b.mode === "credits" ? "" : " / " + b.calls} requests</small></div>
${b.mode === "credits" ? "<small>DeepSeek project limit</small>" : b.mode === "requests" ? "<small>Request limit only</small>" : b.mode ? `<small>${b.mode === "balance" ? "Estimated from balance" : "Provider cost"} · ${money(b.spent)} / ${money(b.cap)}</small><progress value="${b.spent}" max="${b.cap || 1}"></progress>` : "<small>Choose billing in Admin</small>"}
${b.pending ? '<p class="error">Paused until an administrator confirms the charge.</p>' : ""}</div>`;
function modelSelect() {
  return me.models.length
    ? `<label>Model<select name="mid" id="mid">${me.models.map((m) => `<option value="${m.id}">${esc(m.name)} · ${esc(m.model)}</option>`).join("")}</select></label>`
    : "<p>No model access yet. " +
        (me.admin
          ? "Add a provider, model and allowance in Admin."
          : "Ask your administrator for access.") +
        "</p>";
}
function desk() {
  const next = me.jobs.filter((j) => j.status === "Queued").at(-1);
  const review = me.jobs.filter((j) => j.status === "Review").length;
  return `<div class="bar"><div class="stack"><div class="eyebrow">${new Date().toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" })}</div><h1>My desk</h1></div>${btn("＋ Add assignment", "upload", "primary")}</div>
  <div class="grid"><div class="stack">
    <div class="card hero stack">${art}<div class="eyebrow">Hermes · ${me.busy ? "Running" : me.models.length ? "Ready" : "Access pending"}</div>
    <h2>${me.busy ? "Working on your draft" : next ? "Next up" : "What are we working on?"}</h2>
    <p>${!me.models.length ? "An administrator needs to enable model access before you can run Hermes." : me.busy ? "You can leave this page and return when the draft is ready." : next ? esc(next.title) : "Add an assignment or choose one to review below."}</p>
    <div class="flex">${me.busy || !me.models.length ? "" : btn("▶ &nbsp; Run", "start:" + (next?.id || 0), "primary")}${me.connected ? btn("Find assignments", "discover") : ""}</div></div>
    <section class="card stack"><div class="bar"><h3>Assignments</h3><small>${review} to review</small></div>
    <div>${me.jobs.map((j) => `<button class="row" data-act="job:${j.id}"><span><strong>${esc(j.title)}</strong><small>${j.linked ? "Classroom" : "Manual"} · ${date(j.created)}</small></span><span class="tag ${j.status}">${j.status}</span> ›</button>`).join("") || `<div class="empty stack"><span class="mark">＋</span><h3>Your desk is clear</h3><p>Upload a file or paste instructions to get started.</p>${btn("Add your first assignment", "upload")}</div>`}</div></section>
    </div><aside class="stack"><section class="card stack"><h3>Usage</h3>${me.budgets.map(usage).join("") || "<p>Your provider allowances will appear here.</p>"}${me.admin ? btn("Manage access", "Admin") : ""}</section>
    <section class="card stack"><h3>Google Classroom</h3><p>${me.connected ? "Connected. Find upcoming work and attach drafts." : "Connect to find upcoming assignments and attach drafts."}</p>${me.connected ? btn("Find assignments", "discover") : btn("Connect Classroom", "connect")}</section></aside></div>`;
}
function upload(j = {}, d = {}) {
  popup(
    j.id ? "Review assignment" : "Add assignment",
    form(
      "upload",
      `<input type="hidden" name="id" value="${j.id || ""}">${field("Title", "title", "text", 'maxlength="160" value="' + esc(j.title) + '"')}<label>Instructions<textarea rows="6" name="prompt" maxlength="20000" placeholder="Paste the question or describe what you need…">${esc(d.prompt)}</textarea></label><label>Assignment file · optional<input type="file" name="file" accept=".pdf,.txt,.md,.csv"></label><small>PDF, TXT, MD or CSV · 8 MB maximum. Text-based PDFs work best.</small>`,
      "Add to queue",
    ),
  );
}
async function job(id) {
  const j = me.jobs.find((x) => x.id === id),
    d = await api("job/" + id);
  current = { j, d };
  popup(
    esc(j.title),
    `<p>${esc(d.prompt)} ${d.ext ? " · " + esc(d.ext).toUpperCase() : ""}</p>
    ${d.answer ? `<pre>${esc(d.answer)}</pre>${draftOutput(j, d)}` : ""}
    ${j.status === "Failed" ? '<p class="error">' + esc(j.latest) + "</p>" : ""}
    ${["Queued", "Discovered", "Failed"].includes(j.status) ? btn(j.status === "Discovered" ? "Review and queue" : "Edit instructions", "edit") : ""}
    ${me.models.length && ["Queued", "Failed", "Review"].includes(j.status) ? btn(d.answer ? "Request changes" : "Run Hermes", "start:" + id, "primary") : ""}
    ${me.connected && j.linked && j.status === "Review" ? btn("Attach draft to Classroom", "attach:" + id) : ""}
    ${["Review", "Attached"].includes(j.status) ? btn("Mark finished here", "finish:" + id) : ""}
    <details><summary>Activity</summary>${d.events.map((e) => "<p>" + date(e.created) + " · " + esc(e.message) + "</p>").join("")}</details>`,
  );
}
function draftOutput(j, d) {
  const ready = !d.paper || d.rendered;
  const switches =
    j.status !== "Review"
      ? ""
      : (me.fonts.length
          ? btn(
              d.rendered ? "Render handwriting again" : "Use handwriting",
              "handwrite:" + j.id,
            )
          : "") + (d.paper ? btn("Use typed PDF", "typed:" + j.id) : "");
  return `${d.paper ? `<div class="flex"><span class="tag">Handwritten</span></div>` : ""}
    ${ready ? `<a class="btn" href="/pdf/${j.id}">Download PDF ↓</a>` : `<p class="error">This draft needs handwriting. ${me.fonts.length ? "Choose Use handwriting to render it." : "Add a font in Account first."}</p>`}
    ${switches}${ready || me.fonts.length ? "" : btn("Open Account", "Account")}`;
}
function handwriting() {
  return `<section class="card stack"><div class="bar"><h2>Handwriting</h2><small>${me.fonts.length} of 8 fonts</small></div>
    <p>Add TTF or OTF fonts made from your own handwriting. Only your drafts use them. Several samples look more natural, because each letter is picked at random from the fonts that include it.</p>
    <p>Hermes uses handwriting when an assignment has to be done on paper. You can also switch any draft while reviewing it.</p>
    <div>${me.fonts.map((f) => `<div class="bar rule font"><strong>${esc(f.name)}</strong><button type="button" data-act="unfont:${esc(f.id)}" aria-label="Remove ${esc(f.name)}">Remove</button></div>`).join("") || "<small>No fonts yet.</small>"}</div>
    ${form("fonts", '<label>Font files<input required multiple type="file" name="file" accept=".ttf,.otf,font/ttf,font/otf"></label><small>8 MB maximum each. Exact duplicates are ignored.</small>', "Add fonts")}</section>`;
}
// One request per file keeps uploads within the reverse proxy's body limit.
async function addFonts(files) {
  const failed = [];
  for (const [i, file] of files.entries()) {
    tell(`Checking font ${i + 1} of ${files.length}…`);
    try {
      if (file.size > 8e6) throw Error("The font is larger than 8 MB.");
      const fd = new FormData();
      fd.append("file", file);
      if (!(await api("fonts", fd))) return;
    } catch (err) {
      failed.push(file.name + ": " + err.message);
    }
  }
  await refresh();
  tell(failed.join(" ") || "Fonts saved");
}
function administration() {
  return `<h1>Administration</h1><div class="grid admin"><div class="stack">
    <section class="card stack"><h2>People</h2>
    ${admin.users.map(personRow).join("")}
    ${form("invite", field("New sign-in name", "name", "text", 'maxlength="48"'), "Create invitation")}</section></div>
    <div class="stack"><section class="card stack"><h2>AI connections</h2>
    ${admin.providers
      .map(
        (p) =>
          `<div class="rule stack"><div class="bar"><b>${esc(p.name)}</b>${btn("Test connection", "probe:" + p.id)}</div><small>${esc(p.kind)} · ${esc(p.url)}</small><div id="check-${p.id}" aria-live="polite"></div><div id="catalog-${p.id}">${catalog(p.id)}</div></div>`,
      )
      .join("")}
    <details><summary>Add connection or replace key</summary>${form("provider", field("Provider name", "name") + '<label>Format<select name="kind"><option value="openai">OpenAI chat completions</option><option value="anthropic">Anthropic messages</option></select></label>' + field("Base URL including version", "url", "url", 'placeholder="https://api.example.com/v1"') + field("API key", "secret", "password", 'autocomplete="off"'), "Save connection")}</details>
    <small>Models import when you save or test a connection and refresh hourly. Grant access in People.</small></section>
    <section class="card stack"><h2>Google Classroom</h2><p>Use a Google web OAuth client with Classroom and Drive APIs enabled. Changing it disconnects current accounts.</p><small>Redirect URI</small><code>${esc(admin.callback)}</code>
    ${form("google", field("Client ID", "client") + field("Client secret", "secret", "password"), "Save Google connection")}</section></div></div>`;
}
function personRow(u) {
  const count = admin.access.filter((a) => a.uid === u.id).length;
  return `<div class="bar rule person"><div><strong>${esc(u.name)}</strong>
    <small>${u.admin ? "Admin" : u.active ? "Active" : "Invitation pending"} · ${count ? count + " model" + (count === 1 ? "" : "s") : "No model access"}</small></div>
    <button type="button" class="gear" data-act="settings:${u.id}" aria-label="Settings for ${esc(u.name)}" title="Settings for ${esc(u.name)}">
    <svg width="21" height="21" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round">
    <path d="M10 2h4l.6 2.6 2 .9 2.4-1.3 2.8 2.8-1.3 2.4.9 2 2.1.6v3.5l-2.5.6-.9 1.7 1 2-2.8 2.4-2.1-1.3-1.9.6L14 23h-4l-.6-2.4-2-.9L5 21l-2.7-2.8 1.2-2.4-.9-2L.5 13V9.7L3 9l1-1.6-1-2L5.8 3l2 1.3 1.7-.5Z" transform="translate(1.2 .7) scale(.9)"/>
    <circle cx="12" cy="12" r="3.4"/></svg></button></div>`;
}
function personSettings(uid, link = "", pid = null, saved = false) {
  const u = admin.users.find((x) => x.id === uid);
  const options = admin.providers
    .map((p) => `<option value="${p.id}">${esc(p.name)}</option>`)
    .join("");
  popup(
    esc(u.name),
    `
    ${saved ? '<strong role="status">Access saved</strong>' : ""}
    ${
      link
        ? `<div class="stack invite-box"><h3>Private sign-in link</h3>
      <p>${u.active ? "Redeeming this link resets the password and ends existing sessions." : "You can set access below before sending this link."} Expires in 24 hours. Copy it before closing.</p>
      <input aria-label="Private sign-in link" readonly value="${esc(link)}" id="link">
      ${btn("Copy link", "copy")}</div>`
        : ""
    }
    <h3>Allowance</h3>
    <p>${admin.access.some((a) => a.uid === uid) ? "Settings apply to the selected provider. Saving keeps past usage." : "No model access yet. Choose a provider, billing mode and allowed models to enable runs."}</p>
    ${options ? form("limit", `<input type="hidden" name="uid" value="${uid}"><label>Provider<select name="pid" required>${options}</select></label><div id="choices" class="stack"></div>`, "Save access") : "<p>Add an AI connection first.</p>"}
    ${u.admin || link ? "" : btn(u.active ? "Create password reset link" : "Replace invitation link", "invite:" + uid)}`,
  );
  if (options) {
    const selected = pid || admin.limits.find((l) => l.uid === uid)?.pid;
    if (selected) $("limit").elements.pid.value = selected;
    choices();
  }
  modal.scrollTop = 0;
}

function catalog(pid) {
  const models = admin.models.filter((m) => m.pid === pid);
  return models.length
    ? `<details><summary>Models (${models.length})</summary><div class="model-list">${models.map((m) => `<p>${esc(m.model)}</p>`).join("")}</div></details>`
    : "<small>No models imported. Test the connection to retry.</small>";
}
function renderModels(pid, selected) {
  $("model-list").innerHTML = admin.models
    .filter((m) => m.pid === pid)
    .map(
      (m) =>
        `<label><input name="models" type="checkbox" value="${m.id}" ${selected.has(m.id) ? "checked" : ""}> ${esc(m.model)}</label>`,
    )
    .join("");
  filterModels();
}
function filterModels() {
  const search = $("model-search");
  const query = search.value.trim().toLowerCase();
  const list = $("model-list");
  let matches = 0,
    checked = 0;
  for (const row of list.children) {
    row.hidden = !row.textContent.toLowerCase().includes(query);
    if (!row.hidden) matches++;
    if (row.firstElementChild.checked) checked++;
  }
  $("selected-count").textContent =
    checked + " of " + list.children.length + " selected";
  $("model-empty").textContent = matches
    ? ""
    : list.children.length
      ? "No matching models."
      : "No models imported yet. Test this connection to retry.";
}
document.addEventListener("input", (e) => {
  if (e.target.id === "model-search" || e.target.matches("#model-list input"))
    filterModels();
});
document.addEventListener("keydown", (e) => {
  if (e.target.id === "model-search" && e.key === "Enter") e.preventDefault();
});
function choices() {
  const f = $("limit");
  if (!f) return;
  const uid = +f.elements.uid.value,
    pid = +f.elements.pid.value;
  const l = admin.limits.find((x) => x.uid === uid && x.pid === pid);
  const provider = admin.providers.find((p) => p.id === pid);
  $("choices").innerHTML = `${l ? usage({ ...l, name: "Used" }) : ""}
    <label>API key for this person<input type="password" name="userkey" autocomplete="off" placeholder="${l?.dedicated ? "Leave blank to keep this key" : "Leave blank to use provider key"}"></label>
    ${l?.dedicated ? '<label><input type="checkbox" name="shared"> Switch back to provider key</label>' : ""}
    ${l ? btn("Test saved " + (l.dedicated ? "personal" : "provider") + " key", "personal:" + uid) + `<div id="check-user" aria-live="polite"></div>` : ""}
    <label>Billing<select name="mode" id="billing-mode" required>
      <option value="">Choose how to limit usage</option>
      ${provider.deepseek ? '<option value="credits">Until DeepSeek credits run out</option><option value="balance">DeepSeek account balance change</option>' : '<option value="reported">Provider-reported USD cost</option>'}
      <option value="requests">Request limit only</option>
    </select></label>
    <p id="billing-info"></p>
    <div id="budget">${field("Budget in USD", "cap", "number", 'min="0" step="0.000001" value="' + (l?.cap || 0) / 1e6 + '"')}</div>
    <div id="request-cap">${field("Maximum requests", "calls", "number", 'min="0" value="' + (l?.calls ?? 100) + '"')}</div>
    <div class="model-picker">
      <div class="bar"><label for="model-search">Allowed models</label><small id="selected-count"></small></div>
      <input type="search" id="model-search" autocomplete="off" placeholder="Search models">
      <div class="model-list" id="model-list"></div>
      <small id="model-empty" role="status"></small>
    </div>`;
  const selected = new Set(
    admin.access.filter((a) => a.uid === uid).map((a) => a.mid),
  );
  renderModels(pid, selected);
  $("billing-mode").value = l?.mode || "";
  billingInfo();
  if (l && (l.pending || ["balance", "reported"].includes(l.mode)))
    $("choices").insertAdjacentHTML(
      "beforeend",
      btn("Reconcile spending", "reconcile:" + uid),
    );
}
function billingInfo() {
  const mode = $("billing-mode").value;
  $("budget").hidden = !["balance", "reported"].includes(mode);
  $("request-cap").hidden = mode === "credits" || !mode;
  for (const id of ["budget", "request-cap"]) {
    const group = $(id);
    group.querySelector("input").disabled = group.hidden;
  }
  $("billing-info").textContent =
    {
      credits:
        "DeepSeek enforces the limit. Rubikon Z has no local cap in this mode. Use a key from this person's capped project. Anyone using the same project shares its budget.",
      balance:
        "Use a USD account dedicated to Rubikon Z. One request runs at a time. Other activity or delayed billing can skew estimates. The last request can exceed the budget. Unconfirmed charges pause access.",
      reported:
        "Requires a provider returning usage.cost in USD. Missing charges pause access. The last request can exceed the budget.",
      requests: "No dollar cap. Only the request count limits usage.",
    }[mode] || "";
}
async function testSaved(pid, uid) {
  const el = $(uid ? "check-user" : "check-" + pid);
  el.textContent = "Checking saved credentials…";
  try {
    const r = await api("admin/test", { pid, uid });
    const updated = await api("admin");
    if (!updated || !el.isConnected) return;
    admin.models = updated.models;
    if ($("catalog-" + pid)) $("catalog-" + pid).innerHTML = catalog(pid);
    if ($("limit") && modal.open && +$("limit").elements.pid.value === pid) {
      const current = new Set(
        new FormData($("limit")).getAll("models").map(Number),
      );
      renderModels(pid, current);
    }
    el.innerHTML = `<div class="stack"><strong>Connected · ${r.models.length} found · ${r.added || 0} added</strong>
    ${
      r.balances
        ? `<p>Account balance · ${Object.entries(r.balances)
            .map(([k, v]) => esc(k) + " " + esc(v))
            .join(
              ", ",
            )}</p>${r.available ? "" : '<p class="error">Insufficient credits</p>'}`
        : ""
    }
    ${r.warning ? `<p class="error">${esc(r.warning)}</p>` : ""}

    ${uid ? `<details><summary>Models returned by this key</summary><div class="model-list">${r.models.map((m) => `<p>${esc(m)}</p>`).join("")}</div></details>` : ""}
    <small>No generation requested. Checked ${new Date().toLocaleTimeString()}</small></div>`;
  } catch (err) {
    el.textContent = "Check failed. " + err.message;
  }
}
async function refresh() {
  me = await api("state");
  if (!me) return;
  if (me.setup || invite) return login(me.setup);
  if (tab === "Admin" && me.admin) admin = await api("admin");
  const tabs = me.admin ? ["Desk", "Admin", "Account"] : ["Desk", "Account"];
  app.innerHTML = `<header><div class="bar">${brand}<nav>${tabs.map((t) => btn(t, t, "ghost " + (t === tab ? "active" : ""))).join("")}</nav>${btn(esc(me.name), "Account")}</div></header>
    <div class="wrap">${
      tab === "Desk"
        ? desk()
        : tab === "Admin" && me.admin
          ? administration()
          : `<div class="stack"><div class="card stack"><h2>${esc(me.name)}</h2><p>Sign in with this name and your password.</p>${btn(me.connected ? "Disconnect Classroom" : "Connect Classroom", me.connected ? "disconnect" : "connect")}${btn("Show walkthrough", "step:0")}${btn("Sign out", "logout")}</div>${handwriting()}</div>`
    }</div>`;
  if (me.welcome) walkthrough(0);
}
// The export remains in the administrator's browser. Only the confirmed total is posted.
function parseReport(text) {
  const rows = [];
  let row = [],
    value = "",
    quoted = false;
  text = text.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n") + "\n";
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (ch === '"') {
      if (quoted && text[i + 1] === '"') {
        value += '"';
        i++;
      } else quoted = !quoted;
    } else if (!quoted && (ch === "," || ch === "\n")) {
      row.push(value.trim());
      value = "";
      if (ch === "\n") {
        if (row.some(Boolean)) rows.push(row);
        row = [];
      }
    } else value += ch;
  }
  if (
    quoted ||
    rows.length < 2 ||
    rows[0].length < 2 ||
    rows.some((r) => r.length !== rows[0].length)
  )
    throw Error(
      "Use a comma-separated CSV with headers and consistent columns.",
    );
  return rows;
}
function chargeTotal(values) {
  let sum = 0n;
  for (let v of values) {
    v = v.trim().replace(/^\$/, "");
    if (!/^\d{1,10}(\.\d{1,12})?$/.test(v))
      throw Error("Choose a column with non-negative USD charges.");
    const [units, fraction = ""] = v.split(".");
    sum += BigInt(units + fraction.padEnd(12, "0"));
  }
  return Number((sum + 999999n) / 1000000n) / 1e6;
}
async function loadReport(input) {
  const form = $("reconcile"),
    out = $("report");
  out.replaceChildren();
  form.elements.total.value = "";
  const file = input.files[0];
  if (!file) return;
  if (file.size > 8e6) throw Error("Choose a CSV under 8 MB.");
  const [header, ...rows] = parseReport(await file.text());
  if (!input.isConnected || input.files[0] !== file) return;
  const options = header
    .map((h, i) => `<option value="${i}">${esc(h)}</option>`)
    .join("");
  out.innerHTML = `<label>Key name or ID column<select id="key-col"><option value="">Choose column</option>${options}</select></label>
    <label>USD charge column<select id="cost-col"><option value="">Choose column</option>${options}</select></label>
    <label>Key in report<select id="key-value"></select></label><small id="report-result"></small>`;
  const key = $("key-col"),
    cost = $("cost-col"),
    which = $("key-value");
  const update = () => {
    form.elements.total.value = "";
    const result = $("report-result");
    result.textContent = "";
    if (!key.value || !cost.value || !which.value) return;
    if (key.value === cost.value) {
      result.textContent = "Choose two different columns.";
      return;
    }
    const lines = rows.filter((r) => r[key.value] === which.value);
    const currency = header.findIndex((h) => /^(currency|币种|货币)$/i.test(h));
    if (
      currency >= 0 &&
      lines.some((r) => r[currency].toUpperCase() !== "USD")
    ) {
      result.textContent = "Only USD rows are supported.";
      return;
    }
    try {
      const sum = chargeTotal(lines.map((r) => r[cost.value]));
      form.elements.total.value = sum;
      result.textContent = `${lines.length} matching rows · ${money(Math.round(sum * 1e6))}. Verify the key and date range before saving.`;
    } catch (e) {
      result.textContent = e.message;
    }
  };
  key.onchange = () => {
    const values = [...new Set(rows.map((r) => r[key.value]).filter(Boolean))];
    which.replaceChildren(new Option("Choose a key", ""));
    for (const v of values)
      which.add(
        new Option(
          v.startsWith("sk-") ? v.slice(0, 5) + "…" + v.slice(-4) : v,
          v,
        ),
      );
    update();
  };
  cost.onchange = which.onchange = update;
}

async function click(action) {
  const [act, arg] = action.split(":"),
    id = +arg;
  if (act === "settings") return personSettings(id);
  if (act === "probe") return testSaved(id);
  if (act === "personal") return testSaved(+$("limit").elements.pid.value, id);
  if (act === "reconcile") {
    const pid = +$("limit").elements.pid.value;
    const l = admin.limits.find((x) => x.uid === id && x.pid === pid);
    return popup(
      "Reconcile spending",
      form(
        "reconcile",
        `<p>${esc(admin.users.find((u) => u.id === id).name)} · ${esc(admin.providers.find((p) => p.id === pid).name)}</p><p>Check the provider console for this person's cumulative USD charges. Saving replaces ${money(l.spent)} and clears any pending charge.</p>
    <input type="hidden" name="uid" value="${id}"><input type="hidden" name="pid" value="${pid}"><input type="hidden" name="used" value="${l.used}"><input type="hidden" name="previous" value="${l.spent}">
    <details><summary>Calculate from a CSV export</summary>
    <p>Choose a full-period USD charge report with a separate column for the key name or ID. Unzip the report first. The CSV stays in this browser.</p>
    <input id="report-file" type="file" accept=".csv"><div id="report" class="stack"></div></details>
    ${field("Verified cumulative total in USD", "total", "number", 'min="0" step="0.000001"')}`,
        "Confirm total",
      ),
    );
  }
  if (act === "close") {
    modal.close();
    if (me?.welcome) await click("welcome");
    return;
  }
  if (act === "step") return walkthrough(id);
  if (act === "copy") {
    await navigator.clipboard.writeText($("link").value);
    $("link").nextElementSibling.textContent = "Copied";
    return;
  }
  if (act === "invite") {
    if (confirm("Replace this person’s sign-in link?")) {
      const r = await api("admin/invite", {
        name: admin.users.find((u) => u.id === id).name,
        renew: true,
      });
      personSettings(r.uid, r.link);
    }
    return;
  }
  if (act === "upload" || (act === "start" && !id)) return upload();
  if (act === "edit") return upload(current.j, current.d);
  if (act === "job") return job(id);
  if (act === "unfont") {
    if (!confirm("Remove this font? Finished PDFs keep their handwriting."))
      return;
    await api("do/unfont", { font: arg });
    return refresh();
  }
  if (act === "handwrite" || act === "typed") {
    if (act === "handwrite") tell("Writing it out…");
    if (!(await api("do/" + act, { id }))) return;
    await refresh();
    return job(id);
  }
  if (act === "start") {
    const j = me.jobs.find((x) => x.id === id);
    return popup(
      "Run Hermes",
      `<strong>${esc(j.title)}</strong><p>Hermes can use public websites. Assignment content will be sent to the selected AI provider. Review the result before sharing.</p>` +
        (me.models.length
          ? form(
              "run",
              modelSelect() +
                `<input type="hidden" name="id" value="${id}">` +
                (j.status === "Review"
                  ? '<label>Changes<textarea name="note" required></textarea></label>'
                  : ""),
              "Run",
            )
          : modelSelect()),
    );
  }
  if (["Desk", "Admin", "Account"].includes(act)) tab = act;
  else {
    if (
      act === "attach" &&
      !confirm(
        "Upload a PDF to Drive and attach it to this assignment as a draft?",
      )
    )
      return;
    if (act === "connect" && !me.google)
      return tell(
        "Google setup is pending in Admin. You can use manual uploads.",
      );
    const r = await api("do/" + act, { id });
    if (r.url) {
      location.assign(r.url);
      return;
    }
    if (act === "logout") tab = "Desk";
    if (act === "discover") tell("Found " + r.count + " new assignments.");
  }
  modal.close();
  await refresh();
}
document.addEventListener("change", (e) => {
  if (e.target.id === "report-file")
    loadReport(e.target).catch((err) => tell(err.message));
  if (e.target.id === "billing-mode") billingInfo();
  else if (e.target.matches("#limit select")) choices();
});
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-act]");
  if (!b) return;
  b.disabled = true;
  try {
    await click(b.dataset.act);
  } catch (err) {
    tell(err.message);
  } finally {
    b.disabled = false;
  }
});
document.addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target,
    fd = new FormData(f),
    body = Object.fromEntries(fd),
    b = f.querySelector("button:not([type])");
  b.disabled = true;
  try {
    if (f.id === "fonts") return await addFonts(fd.getAll("file"));
    if (f.id === "auth") {
      body.key = invite;
      body.setup = fd.get("mode") === "setup";
    }
    if (f.id === "limit") body.models = fd.getAll("models");
    const path =
      f.id === "run"
        ? "do/run"
        : ["auth", "upload"].includes(f.id)
          ? f.id
          : "admin/" + f.id;
    const link = $("link")?.value;
    const r = await api(path, f.id === "upload" ? fd : body);
    if (!r) return;
    invite = "";
    modal.close();
    await refresh();
    if (["limit", "reconcile"].includes(f.id))
      personSettings(+body.uid, link, +body.pid, true);
    else if (r.link) personSettings(r.uid, r.link);
    else if (tab === "Admin" && !r.warning)
      tell(
        f.id === "provider"
          ? `Saved · ${r.found} models found · ${r.added} added`
          : "Saved",
      );
    if (r.warning) tell("Saved. Model discovery failed. " + r.warning);
  } catch (err) {
    tell(err.message);
  } finally {
    b.disabled = false;
  }
});
setInterval(() => {
  if (me?.busy && !modal.open && tab === "Desk") refresh().catch(() => {});
}, 4000);
refresh().catch((err) => tell(err.message));
