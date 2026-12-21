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
  const joining = invite || setup;
  app.innerHTML = `<div class="login"><div class="cover">${brand}<h1>Your study desk,<br>in one place.</h1>${art}<b>Assignments &nbsp; / &nbsp; Drafts &nbsp; / &nbsp; Review</b></div>
  <div class="sign stack">${brand}<div class="eyebrow">Study workspace</div>
  <h1>${setup ? "Set up your desk" : invite ? "You’re invited" : "Welcome back"}</h1>
  <p>${setup ? "Open the private setup link to create the administrator account." : invite ? "Set a password for your account. Your administrator has chosen your sign-in name." : "Sign in to pick up where you left off."}</p>
  ${
    setup && !invite
      ? ""
      : form(
          "auth",
          (!invite || setup
            ? field(
                "Sign-in name",
                "name",
                "text",
                'maxlength="48" autocomplete="username"',
              )
            : "") +
            field(
              joining ? "Choose a password" : "Password",
              "password",
              "password",
              'minlength="12" maxlength="256" placeholder="At least 12 characters" autocomplete="' +
                (joining ? "new" : "current") +
                '-password"',
            ),
          joining ? "Create account →" : "Sign in →",
        )
  }
    ${invite ? '<a href="/">Return to sign in</a>' : "<small>New here? Use the private link from your administrator.</small>"}</div></div>`;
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
const usage = (b) =>
  `<div><div class="bar"><strong>${esc(b.name)}</strong><small>${money(b.spent)} / ${money(b.cap)}</small></div><progress value="${b.spent}" max="${b.cap || 1}"></progress><small>${b.used} of ${b.calls} requests</small></div>`;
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
    <div class="card hero stack">${art}<div class="eyebrow">Hermes · ${me.busy ? "Running" : "Ready"}</div>
    <h2>${me.busy ? "Working on your draft" : next ? "Next up" : "What are we working on?"}</h2>
    <p>${me.busy ? "You can leave this page and return when the draft is ready." : next ? esc(next.title) : "Add an assignment or choose one to review below."}</p>
    <div class="flex">${me.busy ? "" : btn("▶ &nbsp; Run", "start:" + (next?.id || 0), "primary")}${me.connected ? btn("Find assignments", "discover") : ""}</div></div>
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
    ${d.answer ? `<pre>${esc(d.answer)}</pre><a class="btn" href="/pdf/${id}">Download PDF ↓</a>` : ""}
    ${j.status === "Failed" ? '<p class="error">' + esc(j.latest) + "</p>" : ""}
    ${["Queued", "Discovered", "Failed"].includes(j.status) ? btn(j.status === "Discovered" ? "Review and queue" : "Edit instructions", "edit") : ""}
    ${["Queued", "Failed", "Review"].includes(j.status) ? btn(d.answer ? "Request changes" : "Run Hermes", "start:" + id, "primary") : ""}
    ${me.connected && j.linked && j.status === "Review" ? btn("Attach draft to Classroom", "attach:" + id) : ""}
    ${["Review", "Attached"].includes(j.status) ? btn("Mark finished here", "finish:" + id) : ""}
    <details><summary>Activity</summary>${d.events.map((e) => "<p>" + date(e.created) + " · " + esc(e.message) + "</p>").join("")}</details>`,
  );
}
function administration() {
  const providers = admin.providers
    .map((p) => `<option value="${p.id}">${esc(p.name)}</option>`)
    .join("");
  const people = admin.users
    .map((u) => `<option value="${u.id}">${esc(u.name)}</option>`)
    .join("");
  const select = `<label>Provider<select name="pid" required>${providers}</select></label>`;
  const num = (txt, name) =>
    field(txt, name, "number", 'min="0.000001" step="0.000001"');
  return `<h1>Administration</h1><div class="grid admin"><div class="stack">
    <section class="card stack"><h2>People</h2>
    ${admin.users.map((u) => `<div class="bar rule"><strong>${esc(u.name)}</strong>${u.admin ? '<span class="tag">Admin</span>' : btn(u.active ? "Reset link" : "New link", "invite:" + u.id)}</div>`).join("")}
    ${form("invite", field("New sign-in name", "name", "text", 'maxlength="48"'), "Create invitation")}</section>
    <section class="card stack"><h2>Allowances</h2><p>Spending and request limits are cumulative per person and provider. Saving keeps past usage.</p>
    ${providers ? form("limit", `<label>Person<select name="uid">${people}</select></label>${select}<div id="choices" class="stack"></div>`, "Save access") : "<p>Add an AI connection first.</p>"}</section></div>
    <div class="stack"><section class="card stack"><h2>AI connections</h2>
    ${admin.providers
      .map(
        (p) =>
          `<div class="rule"><b>${esc(p.name)}</b> · ${esc(p.kind)}<p>${esc(p.url)}</p>${admin.models
            .filter((m) => m.pid === p.id)
            .map(
              (m) =>
                `<p>${esc(m.model)} · ${money(m.input)} in / ${money(m.output)} out</p>`,
            )
            .join("")}</div>`,
      )
      .join("")}
    <details><summary>Add connection or replace key</summary>${form("provider", field("Provider name", "name") + '<label>Format<select name="kind"><option value="openai">OpenAI chat completions</option><option value="anthropic">Anthropic messages</option></select></label>' + field("Base URL including version", "url", "url", 'placeholder="https://api.example.com/v1"') + field("API key", "secret", "password", 'autocomplete="off"'), "Save connection")}</details>
    ${providers ? form("model", select + field("Exact model ID", "name") + "<small>Set upper-bound USD prices per million tokens. Use the highest applicable rates.</small>" + num("Input price", "input") + num("Output price", "output"), "Save model pricing") : ""}</section>
    <section class="card stack"><h2>Google Classroom</h2><p>Use a Google web OAuth client with Classroom and Drive APIs enabled. Changing it disconnects current accounts.</p><small>Redirect URI</small><code>${esc(admin.callback)}</code>
    ${form("google", field("Client ID", "client") + field("Client secret", "secret", "password"), "Save Google connection")}</section></div></div>`;
}
function choices() {
  const f = $("limit");
  if (!f) return;
  const uid = +f.elements.uid.value,
    pid = +f.elements.pid.value;
  const l = admin.limits.find((x) => x.uid === uid && x.pid === pid);
  $("choices").innerHTML = `${l ? usage({ ...l, name: "Used" }) : ""}
    ${field("Budget in USD", "cap", "number", 'min="0" step="0.000001" value="' + (l?.cap || 0) / 1e6 + '"')}
    ${field("Maximum requests", "calls", "number", 'min="0" value="' + (l?.calls ?? 100) + '"')}
    <b>Allowed models</b>${
      admin.models
        .filter((m) => m.pid === pid)
        .map(
          (m) =>
            `<label><input name="models" type="checkbox" value="${m.id}" ${admin.access.some((a) => a.uid === uid && a.mid === m.id) ? "checked" : ""}> ${esc(m.model)}</label>`,
        )
        .join("") || "<small>Add a model first.</small>"
    }`;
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
          : `<div class="card stack"><h2>${esc(me.name)}</h2><p>Sign in with this name and your password.</p>${btn(me.connected ? "Disconnect Classroom" : "Connect Classroom", me.connected ? "disconnect" : "connect")}${btn("Show walkthrough", "step:0")}${btn("Sign out", "logout")}</div>`
    }</div>`;
  choices();
  if (me.welcome) walkthrough(0);
}
function showLink(link) {
  popup(
    "Private sign-in link",
    `<p>Send this to the intended person only. It expires in 24 hours and works once. Redeeming a new link resets the password and signs out other sessions.</p><input readonly value="${esc(link)}" id="link">${btn("Copy link", "copy", "primary")}`,
  );
}
async function click(action) {
  const [act, arg] = action.split(":"),
    id = +arg;
  if (act === "close") {
    modal.close();
    if (me?.welcome) await click("welcome");
    return;
  }
  if (act === "step") return walkthrough(id);
  if (act === "copy") {
    await navigator.clipboard.writeText($("link").value);
    return tell("Copied");
  }
  if (act === "invite") {
    if (confirm("Replace this person’s sign-in link?"))
      showLink(
        (
          await api("admin/invite", {
            name: admin.users.find((u) => u.id === id).name,
            renew: true,
          })
        ).link,
      );
    return;
  }
  if (act === "upload" || (act === "start" && !id)) return upload();
  if (act === "edit") return upload(current.j, current.d);
  if (act === "job") return job(id);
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
  if (e.target.matches("#limit select")) choices();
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
    if (f.id === "auth") body.key = invite;
    if (f.id === "limit") body.models = fd.getAll("models");
    const path =
      f.id === "run"
        ? "do/run"
        : ["auth", "upload"].includes(f.id)
          ? f.id
          : "admin/" + f.id;
    const r = await api(path, f.id === "upload" ? fd : body);
    if (!r) return;
    invite = "";
    modal.close();
    await refresh();
    if (r.link) showLink(r.link);
    else if (tab === "Admin") tell("Saved");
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
