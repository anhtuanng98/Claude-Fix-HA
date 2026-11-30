// Claude Assistant – sidebar panel (vanilla web component, no build step)

const T = {
  vi: {
    title: "Claude Assistant",
    tabs: { chat: "Trò chuyện", overview: "Lỗi & sửa lỗi", settings: "Cài đặt", profiles: "Hồ sơ thiết bị", history: "Lịch sử" },
    chatHello: "Xin chào! Mình là Claude Assistant. Bạn có thể nhờ mình bật/tắt thiết bị, hỏi trạng thái, kiểm tra thiết bị mất kết nối hay tìm lỗi Home Assistant.",
    chatPlaceholder: "Nhập yêu cầu, ví dụ: tắt hết đèn phòng khách",
    send: "Gửi",
    newChat: "Cuộc trò chuyện mới",
    thinking: "Đang xử lý…",
    pending: "Lỗi hiện tại",
    lastRun: "Lần phân tích gần nhất",
    never: "Chưa chạy",
    analyze: "Phân tích ngay",
    analyzing: "Claude đang phân tích…",
    question: "Hỏi thêm (tuỳ chọn), ví dụ: Vì sao camera Front Yard load chậm trên HomeKit?",
    modeOnce: "Chế độ cho lần chạy này",
    clear: "Xoá lịch sử lỗi đã xem",
    noReport: "Chưa có báo cáo.",
    api: "Claude API",
    apiKey: "API key mới",
    apiKeyHint: "Để trống nếu không đổi. Key hiện tại: ",
    model: "Model",
    language: "Ngôn ngữ báo cáo",
    fix: "Sửa lỗi",
    mode: "Chế độ sửa lỗi",
    modes: {
      suggest: "Chỉ gợi ý cách sửa",
      auto_safe: "Tự sửa an toàn (reload integration, restart add-on, chỉnh camera)",
      auto_full: "Tự sửa toàn quyền (thêm sửa YAML có backup, restart HA)",
    },
    schedule: "Quét lỗi",
    auto: "Tự động quét theo chu kỳ",
    manual: "Chỉ quét thủ công (bấm nút / gọi dịch vụ)",
    interval: "Chu kỳ quét (phút)",
    intervalHelp: "Claude chỉ được gọi khi có lỗi mới, nên hệ thống ổn thì không tốn token.",
    sources: "Nguồn log",
    warnings: "Phân tích cả cảnh báo (warning)",
    addons: "Đọc log add-on (gồm Scrypted)",
    host: "Đọc log hệ điều hành (host)",
    privacy: "Riêng tư & thông báo",
    redact: "Ẩn mật khẩu, token, email trước khi gửi cho Claude",
    notify: "Hiện thông báo trong Home Assistant",
    maxTurns: "Số bước điều tra tối đa",
    cameras: "Camera Imou / Dahua",
    camerasHelp: "Mỗi dòng: tên (giống trong Scrypted) | IP | user | mật khẩu. Imou: admin | mã an toàn trên tem camera.",
    profilesSec: "Hồ sơ thiết bị",
    profileDomains: "Integration được lưu hồ sơ (cách nhau dấu phẩy, để trống = tất cả thiết bị có số seri)",
    autoRestore: "Tự khôi phục khi thiết bị cùng số seri được ghép lại",
    save: "Lưu cài đặt",
    saved: "Đã lưu và áp dụng ngay.",
    profilesIntro:
      "Mỗi thiết bị có số seri được lưu: tên, khu vực, nhãn, entity ID, 'Hiển thị dưới dạng', ẩn/tắt, bí danh, tuỳ chọn và helper 'Hiển thị dưới dạng đèn/quạt…'. Khi bạn reset và ghép lại thiết bị, mọi thứ được khôi phục và automation được nối lại.",
    saveNow: "Lưu hồ sơ ngay",
    restore: "Khôi phục vào thiết bị",
    restoreBtn: "Khôi phục",
    pickDevice: "— chọn thiết bị —",
    del: "Xoá",
    serial: "Số seri",
    entities: "Entity",
    savedAt: "Lưu lúc",
    confirmDel: "Xoá hồ sơ của thiết bị này?",
    lastRestores: "Lần khôi phục gần đây",
    none: "Chưa có.",
    notLoaded: "Integration chưa tải xong (trạng thái: ",
    time: "Thời gian",
    status: "Trạng thái",
    summary: "Tóm tắt",
    issues: "Số lỗi",
  },
  en: {
    title: "Claude Assistant",
    tabs: { chat: "Chat", overview: "Errors & fixes", settings: "Settings", profiles: "Device profiles", history: "History" },
    chatHello: "Hi! I'm Claude Assistant. Ask me to control devices, check states or find Home Assistant problems.",
    chatPlaceholder: "Type a request, e.g. turn off all living room lights",
    send: "Send",
    newChat: "New conversation",
    thinking: "Working…",
    pending: "Current errors",
    lastRun: "Last analysis",
    never: "Never",
    analyze: "Analyze now",
    analyzing: "Claude is analyzing…",
    question: "Extra question (optional)",
    modeOnce: "Mode for this run",
    clear: "Clear seen-error history",
    noReport: "No report yet.",
    api: "Claude API",
    apiKey: "New API key",
    apiKeyHint: "Leave empty to keep. Current key: ",
    model: "Model",
    language: "Report language",
    fix: "Fixing",
    mode: "Fix mode",
    modes: {
      suggest: "Suggest fixes only",
      auto_safe: "Auto-fix, safe actions",
      auto_full: "Auto-fix, full (YAML edits with backup, restart)",
    },
    schedule: "Scanning",
    auto: "Scan automatically",
    manual: "Manual only",
    interval: "Interval (minutes)",
    intervalHelp: "Claude is only called when there are new errors.",
    sources: "Log sources",
    warnings: "Include warnings",
    addons: "Read add-on logs (incl. Scrypted)",
    host: "Read host OS logs",
    privacy: "Privacy & notifications",
    redact: "Redact secrets before sending to Claude",
    notify: "Show persistent notifications",
    maxTurns: "Max investigation steps",
    cameras: "Imou / Dahua cameras",
    camerasHelp: "One per line: name | IP | user | password",
    profilesSec: "Device profiles",
    profileDomains: "Integrations to profile (comma separated, empty = every device with a serial number)",
    autoRestore: "Restore automatically when a device with the same serial is re-paired",
    save: "Save settings",
    saved: "Saved and applied.",
    profilesIntro: "Devices with a serial number are remembered and restored after a reset.",
    saveNow: "Save profiles now",
    restore: "Restore into device",
    restoreBtn: "Restore",
    pickDevice: "— pick a device —",
    del: "Delete",
    serial: "Serial",
    entities: "Entities",
    savedAt: "Saved",
    confirmDel: "Delete this profile?",
    lastRestores: "Recent restores",
    none: "None.",
    notLoaded: "Integration not loaded (state: ",
    time: "Time",
    status: "Status",
    summary: "Summary",
    issues: "Issues",
  },
};

const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

// tiny, safe markdown renderer for reports (escape first, then format)
function md(text) {
  const lines = esc(text).split("\n");
  let html = "", inCode = false, list = null;
  const close = () => { if (list) { html += `</${list}>`; list = null; } };
  const inline = (l) =>
    l.replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>")
     .replace(/&lt;sub&gt;(.*?)&lt;\/sub&gt;/g, "<small>$1</small>");
  for (const l of lines) {
    if (l.trim().startsWith("```")) { close(); html += inCode ? "</pre>" : "<pre>"; inCode = !inCode; continue; }
    if (inCode) { html += l + "\n"; continue; }
    let m;
    if ((m = l.match(/^#{1,4}\s+(.*)/))) { close(); html += `<h4>${inline(m[1])}</h4>`; }
    else if ((m = l.match(/^\s*\d+\.\s+(.*)/))) { if (list !== "ol") { close(); html += "<ol>"; list = "ol"; } html += `<li>${inline(m[1])}</li>`; }
    else if ((m = l.match(/^\s*[-*]\s+(.*)/))) { if (list !== "ul") { close(); html += "<ul>"; list = "ul"; } html += `<li>${inline(m[1])}</li>`; }
    else if (l.trim() === "---") { close(); html += "<hr>"; }
    else if (l.trim() === "") { close(); }
    else { close(); html += `<p>${inline(l)}</p>`; }
  }
  close();
  if (inCode) html += "</pre>";
  return html;
}

class ClaudeFixHaPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._tab = "chat";
    this._chat = [];
    this._convId = null;
    this._info = null;
    this._busy = false;
    this._msg = "";
    this._err = "";
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._load();
    const btn = this.shadowRoot.querySelector("ha-menu-button");
    if (btn) btn.hass = hass;
  }

  set narrow(v) {
    this._narrow = v;
    const btn = this.shadowRoot.querySelector("ha-menu-button");
    if (btn) btn.narrow = v;
  }

  get t() {
    const lang = this._info?.settings?.language || (this._hass?.language || "vi").slice(0, 2);
    return T[lang] || T.vi;
  }

  async _ws(type, extra = {}) {
    return this._hass.callWS({ type: `claude_fix_ha/${type}`, ...extra });
  }

  async _load() {
    try {
      this._info = await this._ws("info");
      this._err = "";
    } catch (e) {
      this._err = e.message || String(e);
    }
    this._render();
  }

  connectedCallback() {
    this._timer = setInterval(() => { if (!this._busy && !["settings", "chat"].includes(this._tab)) this._load(); }, 15000);
  }

  disconnectedCallback() {
    clearInterval(this._timer);
  }

  _setTab(tab) { this._tab = tab; this._msg = ""; this._err = ""; this._render(); }

  async _run(fn, okMsg) {
    this._busy = true; this._msg = ""; this._err = ""; this._render();
    try {
      const r = await fn();
      if (okMsg) this._msg = typeof okMsg === "function" ? okMsg(r) : okMsg;
    } catch (e) {
      this._err = e.message || String(e);
    }
    this._busy = false;
    await this._load();
  }

  _collectSettings() {
    const $ = (id) => this.shadowRoot.getElementById(id);
    const auto = $("auto").checked;
    const s = {
      model: $("model").value.trim(),
      language: $("language").value,
      mode: this.shadowRoot.querySelector("input[name=mode]:checked").value,
      scan_interval: auto ? Math.max(5, parseInt($("interval").value || "60", 10)) : 0,
      include_warnings: $("warnings").checked,
      include_addons: $("addons").checked,
      include_host: $("host").checked,
      redact: $("redact").checked,
      notify: $("notify").checked,
      max_turns: parseInt($("maxturns").value || "12", 10),
      cameras: $("cameras").value,
      profile_domains: $("pdomains").value,
      auto_restore: $("autorestore").checked,
    };
    const key = $("apikey").value.trim();
    if (key) s.api_key = key;
    return s;
  }

  _render() {
    const t = this.t;
    const i = this._info;
    const tabs = Object.entries(t.tabs)
      .map(([k, v]) => `<button class="tab ${this._tab === k ? "active" : ""}" data-tab="${k}">${v}</button>`)
      .join("");
    let body = "";
    if (this._err && !i) body = `<div class="card err">${esc(this._err)}</div>`;
    else if (!i) body = `<div class="card">…</div>`;
    else if (!i.loaded && this._tab !== "settings")
      body = `<div class="card err">${t.notLoaded}${esc(i.state)})</div>` + this._settingsHtml();
    else body = { chat: () => this._chatHtml(), overview: () => this._overviewHtml(), settings: () => this._settingsHtml(), profiles: () => this._profilesHtml(), history: () => this._historyHtml() }[this._tab]();

    this.shadowRoot.innerHTML = `
      <style>${STYLE}</style>
      <div class="toolbar"><ha-menu-button></ha-menu-button><div class="title">✨ ${t.title}</div></div>
      <div class="tabs">${tabs}</div>
      <div class="content">
        ${this._msg ? `<div class="card ok">${esc(this._msg)}</div>` : ""}
        ${this._err && i ? `<div class="card err">${esc(this._err)}</div>` : ""}
        ${body}
      </div>`;
    const btn = this.shadowRoot.querySelector("ha-menu-button");
    if (btn) { btn.hass = this._hass; btn.narrow = this._narrow; }
    this._bind();
  }

  _chatHtml() {
    const t = this.t;
    const msgs = [{ role: "assistant", text: t.chatHello }, ...this._chat]
      .map((m) => `<div class="msg ${m.role}">${m.role === "assistant" ? md(m.text) : esc(m.text)}</div>`)
      .join("");
    return `
      <div class="card chat">
        <div class="msgs" id="msgs">${msgs}${this._busy ? `<div class="msg assistant muted">${t.thinking}</div>` : ""}</div>
        <div class="row">
          <textarea id="chatinput" rows="2" placeholder="${esc(t.chatPlaceholder)}" ${this._busy ? "disabled" : ""}></textarea>
        </div>
        <div class="row">
          <button id="send" class="primary" ${this._busy ? "disabled" : ""}>${t.send}</button>
          <button id="newchat" ${this._busy ? "disabled" : ""}>${t.newChat}</button>
        </div>
      </div>`;
  }

  async _send() {
    const box = this.shadowRoot.getElementById("chatinput");
    const text = box.value.trim();
    if (!text || !this._info?.agent_id) return;
    this._chat.push({ role: "user", text });
    this._busy = true; this._err = ""; this._render();
    try {
      const r = await this._hass.callWS({
        type: "conversation/process", text, agent_id: this._info.agent_id,
        language: this._hass.language, ...(this._convId ? { conversation_id: this._convId } : {}),
      });
      this._convId = r.conversation_id;
      this._chat.push({ role: "assistant", text: r.response?.speech?.plain?.speech || "…" });
    } catch (e) {
      this._chat.push({ role: "assistant", text: "⚠️ " + (e.message || String(e)) });
    }
    this._busy = false;
    this._render();
    const msgs = this.shadowRoot.getElementById("msgs");
    if (msgs) msgs.scrollTop = msgs.scrollHeight;
    const input = this.shadowRoot.getElementById("chatinput");
    if (input) input.focus();
  }

  _overviewHtml() {
    const t = this.t, i = this._info, r = i.report;
    const running = i.running || this._busy;
    const modeOpts = i.modes.map((m) => `<option value="${m}" ${m === i.settings.mode ? "selected" : ""}>${t.modes[m]}</option>`).join("");
    let report = `<p class="muted">${t.noReport}</p>`;
    if (r?.status === "ok" && i.report_markdown) report = md(i.report_markdown);
    else if (r) report = `<p>${esc(r.summary || r.error || r.status)}</p>`;
    return `
      <div class="grid">
        <div class="card stat"><div class="num">${i.pending ?? "–"}</div><div>${t.pending}</div></div>
        <div class="card stat"><div class="num small">${r?.time ? new Date(r.time).toLocaleString() : t.never}</div><div>${t.lastRun}</div></div>
        <div class="card stat"><div class="num small">${esc(t.modes[i.settings.mode])}</div><div>${i.settings.scan_interval ? `${t.auto}: ${i.settings.scan_interval} min` : t.manual}</div></div>
      </div>
      <div class="card">
        <textarea id="question" rows="2" placeholder="${esc(t.question)}"></textarea>
        <div class="row">
          <label>${t.modeOnce} <select id="runmode">${modeOpts}</select></label>
          <button id="analyze" class="primary" ${running ? "disabled" : ""}>${running ? t.analyzing : t.analyze}</button>
          <button id="clear" ${running ? "disabled" : ""}>${t.clear}</button>
        </div>
      </div>
      <div class="card report">${report}</div>`;
  }

  _settingsHtml() {
    const t = this.t, i = this._info, s = i.settings;
    const chk = (id, v, label) => `<label class="chk"><input type="checkbox" id="${id}" ${v ? "checked" : ""}> ${label}</label>`;
    const models = [...new Set([...i.models, s.model])].map((m) => `<option value="${esc(m)}">`).join("");
    const langs = Object.entries(i.languages).map(([k, v]) => `<option value="${k}" ${k === s.language ? "selected" : ""}>${esc(v)}</option>`).join("");
    const modes = i.modes.map((m) => `<label class="radio"><input type="radio" name="mode" value="${m}" ${m === s.mode ? "checked" : ""}> ${t.modes[m]}</label>`).join("");
    const auto = s.scan_interval > 0;
    return `
      <div class="card"><h3>${t.api}</h3>
        <label>${t.apiKey}<input id="apikey" type="password" autocomplete="off" placeholder="sk-ant-…"></label>
        <div class="help">${t.apiKeyHint}${esc(s.api_key_hint || "–")}</div>
        <label>${t.model}<input id="model" list="models" value="${esc(s.model)}"><datalist id="models">${models}</datalist></label>
        <label>${t.language}<select id="language">${langs}</select></label>
      </div>
      <div class="card"><h3>${t.fix}</h3>${modes}</div>
      <div class="card"><h3>${t.schedule}</h3>
        <label class="radio"><input type="radio" name="sched" id="auto" ${auto ? "checked" : ""}> ${t.auto}</label>
        <label class="radio"><input type="radio" name="sched" id="manual" ${!auto ? "checked" : ""}> ${t.manual}</label>
        <label>${t.interval}<input id="interval" type="number" min="5" max="1440" step="5" value="${auto ? s.scan_interval : 60}" ${auto ? "" : "disabled"}></label>
        <div class="help">${t.intervalHelp}</div>
      </div>
      <div class="card"><h3>${t.sources}</h3>
        ${chk("warnings", s.include_warnings, t.warnings)}${chk("addons", s.include_addons, t.addons)}${chk("host", s.include_host, t.host)}
      </div>
      <div class="card"><h3>${t.privacy}</h3>
        ${chk("redact", s.redact, t.redact)}${chk("notify", s.notify, t.notify)}
        <label>${t.maxTurns}<input id="maxturns" type="number" min="1" max="30" value="${s.max_turns}"></label>
      </div>
      <div class="card"><h3>${t.cameras}</h3>
        <textarea id="cameras" rows="4" placeholder="Front Yard | 192.168.1.50 | admin | MAANTOAN">${esc(s.cameras)}</textarea>
        <div class="help">${t.camerasHelp}</div>
      </div>
      <div class="card"><h3>${t.profilesSec}</h3>
        <label>${t.profileDomains}<input id="pdomains" value="${esc(s.profile_domains)}"></label>
        ${chk("autorestore", s.auto_restore, t.autoRestore)}
      </div>
      <div class="row"><button id="save" class="primary" ${this._busy ? "disabled" : ""}>${t.save}</button></div>`;
  }

  _profilesHtml() {
    const t = this.t, i = this._info;
    const devOpts = i.devices.map((d) => `<option value="${d.id}">${esc(d.name)} – ${esc(d.serial)}</option>`).join("");
    const rows = i.profiles.length
      ? i.profiles.map((p) => `
        <div class="card profile">
          <div class="row space"><b>${esc(p.name)}</b><span class="muted">${esc(p.manufacturer || "")} ${esc(p.model || "")}</span></div>
          <div class="muted">${t.serial}: <code>${esc(p.serial)}</code> · ${esc((p.integrations || []).join(", "))} · ${t.savedAt}: ${p.saved_at ? new Date(p.saved_at).toLocaleString() : "–"}</div>
          <details><summary>${t.entities} (${p.entities.length})</summary><ul>${p.entities.map((e) => `<li><code>${esc(e)}</code></li>`).join("")}${p.helpers.map((h) => `<li>↪ <code>${esc(h)}</code></li>`).join("")}</ul></details>
          <div class="row">
            <select class="dev" data-serial="${esc(p.serial)}"><option value="">${t.pickDevice}</option>${devOpts}</select>
            <button class="restore primary" data-serial="${esc(p.serial)}" ${this._busy ? "disabled" : ""}>${t.restoreBtn}</button>
            <button class="delete" data-serial="${esc(p.serial)}">${t.del}</button>
          </div>
        </div>`).join("")
      : `<p class="muted">${t.none}</p>`;
    const restores = i.restore_results.length
      ? i.restore_results.slice().reverse().map((r) => `<details><summary>${new Date(r.time).toLocaleString()} – ${esc(r.device)} (${esc(r.serial)})</summary><ul>${r.report.map((l) => `<li>${esc(l)}</li>`).join("")}</ul></details>`).join("")
      : `<p class="muted">${t.none}</p>`;
    return `
      <div class="card"><p>${t.profilesIntro}</p><button id="savenow" ${this._busy ? "disabled" : ""}>${t.saveNow}</button></div>
      ${rows}
      <div class="card"><h3>${t.lastRestores}</h3>${restores}</div>`;
  }

  _historyHtml() {
    const t = this.t, h = this._info.history || [];
    if (!h.length) return `<div class="card"><p class="muted">${t.none}</p></div>`;
    return `<div class="card"><table><tr><th>${t.time}</th><th>${t.status}</th><th>${t.issues}</th><th>${t.summary}</th></tr>
      ${h.slice().reverse().map((x) => `<tr><td>${new Date(x.time).toLocaleString()}</td><td>${esc(x.status)}</td><td>${x.issue_count ?? ""}</td><td>${esc(x.summary)}</td></tr>`).join("")}
      </table></div>`;
  }

  _bind() {
    const root = this.shadowRoot;
    root.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => this._setTab(b.dataset.tab)));
    const on = (id, fn) => { const el = root.getElementById(id); if (el) el.addEventListener("click", fn); };
    on("send", () => this._send());
    on("newchat", () => { this._chat = []; this._convId = null; this._render(); });
    const ci = root.getElementById("chatinput");
    if (ci) ci.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); this._send(); } });
    on("analyze", () => {
      const question = root.getElementById("question").value.trim();
      const mode = root.getElementById("runmode").value;
      this._run(() => this._ws("analyze", { mode, ...(question ? { question } : {}) }));
    });
    on("clear", () => this._run(() => this._ws("clear_history"), "OK"));
    on("save", () => { const settings = this._collectSettings(); this._run(() => this._ws("save_settings", { settings }), (r) => this.t.saved + (r && r.warning ? ` ⚠ ${r.warning}` : "")); });
    on("savenow", () => this._run(() => this._ws("profiles/save"), (r) => `OK (${r.saved})`));
    const auto = root.getElementById("auto"), manual = root.getElementById("manual"), interval = root.getElementById("interval");
    if (auto && manual) {
      const sync = () => { interval.disabled = !auto.checked; };
      auto.addEventListener("change", sync); manual.addEventListener("change", sync);
    }
    root.querySelectorAll("button.restore").forEach((b) =>
      b.addEventListener("click", () => {
        const sel = root.querySelector(`select.dev[data-serial="${CSS.escape(b.dataset.serial)}"]`);
        if (!sel?.value) return;
        this._run(() => this._ws("profiles/restore", { device_id: sel.value, serial: b.dataset.serial }),
          (r) => (r.status === "ok" ? `✓ ${r.device}: ${r.restored}` : r.error));
      })
    );
    root.querySelectorAll("button.delete").forEach((b) =>
      b.addEventListener("click", () => {
        if (confirm(this.t.confirmDel)) this._run(() => this._ws("profiles/delete", { serial: b.dataset.serial }), "OK");
      })
    );
  }
}

const STYLE = `
  :host { display:block; background: var(--primary-background-color); color: var(--primary-text-color);
          min-height:100vh; font-family: var(--paper-font-body1_-_font-family, Roboto, sans-serif); }
  .toolbar { display:flex; align-items:center; height:56px; padding:0 12px; background: var(--app-header-background-color, var(--primary-color));
             color: var(--app-header-text-color, #fff); font-size:20px; }
  .title { margin-left:8px; }
  .tabs { display:flex; gap:4px; padding:8px 12px 0; border-bottom:1px solid var(--divider-color); overflow-x:auto; }
  .tab { background:none; border:none; padding:10px 14px; color: var(--secondary-text-color); cursor:pointer; font-size:15px; border-bottom:2px solid transparent; }
  .tab.active { color: var(--primary-color); border-bottom-color: var(--primary-color); }
  .content { max-width: 960px; margin: 0 auto; padding: 16px; }
  .card { background: var(--card-background-color); border-radius: var(--ha-card-border-radius, 12px);
          box-shadow: var(--ha-card-box-shadow, 0 1px 3px rgba(0,0,0,.15)); padding:16px; margin-bottom:16px; }
  .card h3 { margin:0 0 12px; font-size:16px; }
  .grid { display:grid; grid-template-columns: repeat(auto-fit, minmax(200px,1fr)); gap:16px; }
  .stat .num { font-size:32px; font-weight:500; color: var(--primary-color); }
  .stat .num.small { font-size:16px; margin-bottom:4px; }
  label { display:block; margin:8px 0; }
  label.chk, label.radio { display:flex; gap:8px; align-items:center; }
  input:not([type=checkbox]):not([type=radio]), select, textarea {
    display:block; width:100%; box-sizing:border-box; margin-top:4px; padding:8px; border-radius:6px;
    border:1px solid var(--divider-color); background: var(--secondary-background-color, transparent); color: inherit; font: inherit; }
  .row label { flex: 1 1 100%; min-width: 0; margin: 0; }
  .row label select { max-width: 100%; }
  .row { display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin-top:8px; }
  .row.space { justify-content: space-between; }
  .row select.dev { flex:1; min-width:200px; width:auto; display:inline-block; margin:0; }
  button { padding:8px 16px; border-radius:18px; border:1px solid var(--primary-color); background:none; color: var(--primary-color); cursor:pointer; font: inherit; }
  button.primary { background: var(--primary-color); color: var(--text-primary-color, #fff); }
  button:disabled { opacity:.5; cursor: default; }
  .help, .muted { color: var(--secondary-text-color); font-size: 13px; }
  .ok { border-left: 4px solid var(--success-color, #43a047); }
  .err { border-left: 4px solid var(--error-color, #db4437); }
  .report h4 { margin: 16px 0 4px; }
  pre { background: var(--secondary-background-color); padding: 8px; border-radius: 6px; overflow-x: auto; }
  code { background: var(--secondary-background-color); padding: 1px 4px; border-radius: 4px; }
  table { width:100%; border-collapse: collapse; } td, th { text-align:left; padding:6px; border-bottom:1px solid var(--divider-color); vertical-align: top; }
  details { margin: 6px 0; }
  .chat .msgs { max-height: 60vh; overflow-y: auto; display:flex; flex-direction:column; gap:8px; padding-bottom:8px; }
  .msg { max-width: 85%; padding: 8px 12px; border-radius: 14px; line-height: 1.4; }
  .msg p { margin: 4px 0; }
  .msg.user { align-self: flex-end; background: var(--primary-color); color: var(--text-primary-color, #fff); white-space: pre-wrap; }
  .msg.assistant { align-self: flex-start; background: var(--secondary-background-color); }
`;

customElements.define("claude-fix-ha-panel", ClaudeFixHaPanel);
