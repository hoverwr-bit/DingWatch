/* DingWatch Global v1.0 WebUI — Zero-build ES2020, 127.0.0.1 CSRF-protected, Apple-light UX */
(() => {
  "use strict";

  const PAGE_SIZE = 100;

  const state = {
    csrf: "",
    section: "overview",
    collections: [],
    watchers: [],
    items: [],
    totalItems: 0,
    offset: 0,
    selectedItemId: null,
    selectedIds: new Set(),
    preset: "all",
    capabilities: { edition: "community", pro_build: false },
  };

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtBytes(n) {
    const num = Number(n || 0);
    if (num < 1024) return `${num} B`;
    if (num < 1024 ** 2) return `${(num / 1024).toFixed(1)} KB`;
    if (num < 1024 ** 3) return `${(num / 1024 ** 2).toFixed(1)} MB`;
    return `${(num / 1024 ** 3).toFixed(2)} GB`;
  }

  function fmtTime(iso) {
    if (!iso) return "--";
    return String(iso).replace("T", " ").slice(0, 19);
  }

  function formatRulesDisplay(rules) {
    if (!rules) return "";
    if (Array.isArray(rules)) {
      return rules
        .map((r) => (typeof r === "string" ? r : r && r.match && r.tag ? `${r.match}=${r.tag}` : ""))
        .filter(Boolean)
        .join("; ");
    }
    return String(rules).replace(/\n/g, "; ");
  }

  function formatRulesLines(rules) {
    if (!rules) return "";
    if (Array.isArray(rules)) {
      return rules
        .map((r) => (typeof r === "string" ? r : r && r.match && r.tag ? `${r.match}=${r.tag}` : ""))
        .filter(Boolean)
        .join("\n");
    }
    return String(rules);
  }

  function toast(msg, isError = false) {
    const stack = $("#toast-stack");
    const el = document.createElement("div");
    el.className = "toast" + (isError ? " err" : "");
    el.textContent = msg;
    stack.appendChild(el);
    setTimeout(() => el.remove(), 4200);
  }

  async function api(path, opts = {}) {
    const method = (opts.method || "GET").toUpperCase();
    const headers = Object.assign({}, opts.headers || {});
    if (method !== "GET" && method !== "HEAD") {
      headers["X-DingWatch-Token"] = state.csrf;
      if (method !== "DELETE") {
        headers["Content-Type"] = "application/json";
      }
    }
    const resp = await fetch(path, {
      method,
      headers,
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok || data.ok === false) {
      const err = new Error(data.error || `Request failed (${resp.status})`);
      err.code = data.code || "";
      err.status = resp.status;
      if (resp.status === 402 && data.code === "pro_license_required") {
        toast("Pro feature — activate an offline DW2 or DingKit Bundle DK2 key in Settings & MCP.", true);
      }
      throw err;
    }
    return data;
  }

  function openModal(title, bodyHTML, actions = []) {
    const dlg = $("#modal");
    $("#modal-title").textContent = title;
    $("#modal-body").innerHTML = bodyHTML;
    const footer = $("#modal-actions");
    footer.innerHTML = "";
    actions.forEach((act) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn" + (act.primary ? " primary" : "") + (act.danger ? " danger" : "");
      btn.textContent = act.label;
      btn.addEventListener("click", async () => {
        try {
          const keepOpen = await act.onClick(dlg);
          if (keepOpen !== true) dlg.close();
        } catch (err) {
          toast(err.message, true);
        }
      });
      footer.appendChild(btn);
    });
    dlg.showModal();
  }

  function switchSection(name) {
    state.section = name;
    $$(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.section === name));
    $$(".section").forEach((s) => s.classList.toggle("active", s.id === `section-${name}`));
    $("#sidebar").classList.remove("open");
    $("#overlay").classList.remove("open");
    if (name === "overview") loadOverview();
    if (name === "inbox") loadInbox(false);
    if (name === "watchers") loadWatchers();
    if (name === "collections") loadCollections();
    if (name === "backups") loadBackups();
    if (name === "runs") loadRuns();
    if (name === "settings") loadSettings();
  }

  async function initSession() {
    const [sess, health, caps] = await Promise.all([
      api("/api/session"),
      api("/api/health"),
      api("/api/capabilities"),
    ]);
    state.csrf = sess.csrf_token;
    state.capabilities = caps;
    const badge = $("#service-badge");
    badge.textContent = `v${health.version} · Live`;
    badge.className = "badge ok";
    const edPill = $("#edition-pill");
    if (edPill) {
      const ed = String(caps.edition || "community");
      edPill.textContent = ed === "pro" ? "Pro" : ed === "team" ? "Team" : "Local-First";
    }
  }

  function updateDiskWidgets(disk) {
    if (!disk) return;
    const pct = Math.min(100, Math.round(disk.percent || 0));
    $("#disk-fill").style.width = `${pct}%`;
    $("#disk-text").textContent = `${pct}%`;
    if ($("#disk-fill-large")) {
      $("#disk-fill-large").style.width = `${pct}%`;
      $("#disk-used").textContent = fmtBytes(disk.used);
      $("#disk-free").textContent = fmtBytes(disk.free);
      $("#disk-size").textContent = `${pct}% of ${fmtBytes(disk.total)}`;
      const lvl = $("#disk-level");
      lvl.textContent = String(disk.level || "ok").toUpperCase();
      lvl.className =
        "badge " + (disk.level === "critical" ? "err" : disk.level === "warning" || disk.level === "limited" ? "warn" : "ok");
    }
  }

  async function loadCollectionsSelects() {
    const data = await api("/api/collections");
    state.collections = data.items || [];
    const fill = (selId, includeAll) => {
      const sel = $(selId);
      if (!sel) return;
      const prev = sel.value;
      sel.innerHTML = includeAll ? '<option value="">All Spaces</option>' : "";
      if (selId === "#backup-collection") {
        sel.innerHTML = '<option value="all">All Spaces</option>';
      }
      state.collections.forEach((c) => {
        const opt = document.createElement("option");
        opt.value = c.id;
        opt.textContent = c.name;
        sel.appendChild(opt);
      });
      if (prev) sel.value = prev;
    };
    fill("#inbox-collection", true);
    fill("#backup-collection", false);
    fill("#policy-collection", false);
  }

  async function loadOverview() {
    const [ov, runs] = await Promise.all([api("/api/overview"), api("/api/runs")]);
    $("#stat-watchers").textContent = ov.watchers ?? 0;
    $("#stat-collections").textContent = ov.collections ?? 0;
    $("#stat-items").textContent = ov.items ?? 0;
    $("#stat-starred").textContent = ov.starred_items ?? 0;
    $("#stat-bytes").textContent = fmtBytes(ov.bytes || 0);
    $("#stat-backups").textContent = ov.verified_backups ?? 0;
    updateDiskWidgets(ov.disk);

    const breakdown = $("#adapter-breakdown");
    const byAdapter = ov.by_adapter || {};
    const entries = Object.entries(byAdapter);
    breakdown.innerHTML = entries.length
      ? entries.map(([k, v]) => `<span class="pill">${esc(k)} <strong>${v}</strong></span>`).join("")
      : '<span class="hint">No items indexed yet. Create a watcher or drop a file into Inbox.</span>';

    const tbody = $("#overview-runs tbody");
    const list = (runs.items || []).slice(0, 8);
    tbody.innerHTML = list.length
      ? list
          .map(
            (r) => `<tr>
              <td><span class="pill">${esc(r.kind)}</span></td>
              <td><span class="badge ${r.status === "success" ? "ok" : r.status === "failed" ? "err" : "warn"}">${esc(r.status)}</span></td>
              <td class="mono">${esc(fmtTime(r.started_at))}</td>
              <td class="mono">${esc(JSON.stringify(r.stats || {}))}</td>
              <td>${esc(r.error || "")}</td>
            </tr>`
          )
          .join("")
      : '<tr><td colspan="5" class="empty">No runs recorded yet.</td></tr>';
  }

  function currentInboxParams(offset = 0) {
    const p = new URLSearchParams();
    const q = ($("#inbox-query")?.value || "").trim();
    const col = $("#inbox-collection")?.value || "";
    const adapter = $("#inbox-adapter")?.value || "";
    if (q) p.set("query", q);
    if (col) p.set("collection_id", col);
    if (adapter) p.set("adapter", adapter);
    if (state.preset === "today") p.set("since", "today");
    if (state.preset === "starred") p.set("starred", "1");
    if (state.preset === "email") p.set("item_kind", "email");
    if (state.preset === "file") p.set("item_kind", "file");
    if (state.preset === "http") p.set("adapter", "http");
    if (state.preset === "note") p.set("item_kind", "note");
    p.set("archived", state.preset === "archived" ? "1" : "0");
    p.set("limit", String(PAGE_SIZE));
    if (offset > 0) p.set("offset", String(offset));
    return p;
  }

  function updateBulkBar() {
    const n = state.selectedIds.size;
    $("#bulk-bar").hidden = n === 0;
    $("#bulk-count").textContent = `${n} selected`;
  }

  function renderInboxList() {
    const listEl = $("#inbox-list");
    $("#inbox-count").textContent = `${state.items.length} of ${state.totalItems} items`;
    const pager = $("#inbox-pager");
    if (pager) pager.hidden = state.items.length >= state.totalItems;

    if (!state.items.length) {
      listEl.innerHTML = '<div class="empty-state">No matching items.</div>';
      $("#inbox-detail").innerHTML =
        '<div class="empty-state">Select an item on the left to read full content, run Vision OCR, or add notes.</div>';
      return;
    }

    listEl.innerHTML = state.items
      .map(
        (it) => `<div class="inbox-row ${it.id === state.selectedItemId ? "active" : ""}" data-id="${esc(it.id)}">
          <input type="checkbox" class="row-check" data-id="${esc(it.id)}" ${state.selectedIds.has(it.id) ? "checked" : ""} aria-label="Select item">
          <div class="inbox-row-main">
            <div class="inbox-row-title">${it.starred ? "★ " : ""}${esc(it.title)}</div>
            <div class="inbox-row-meta">
              <span>${esc(it.adapter)}</span>
              <span>${esc(it.channel || it.collection_name || "")}</span>
              <span>${esc(fmtTime(it.occurred_at || it.collected_at))}</span>
            </div>
            <div class="inbox-row-snippet">${esc(it.summary || "")}</div>
          </div>
        </div>`
      )
      .join("");

    $$(".inbox-row", listEl).forEach((row) => {
      row.addEventListener("click", (ev) => {
        if (ev.target.classList.contains("row-check")) return;
        selectItem(row.dataset.id);
      });
    });
    $$(".row-check", listEl).forEach((cb) => {
      cb.addEventListener("change", () => {
        if (cb.checked) state.selectedIds.add(cb.dataset.id);
        else state.selectedIds.delete(cb.dataset.id);
        updateBulkBar();
      });
    });
  }

  async function loadInbox(append = false) {
    await loadCollectionsSelects();
    const nextOffset = append ? state.items.length : 0;
    const p = currentInboxParams(nextOffset);
    const data = await api(`/api/items?${p.toString()}`);
    const rows = data.items || [];
    state.totalItems = data.total_count ?? rows.length;
    if (append) {
      state.items = state.items.concat(rows);
    } else {
      state.items = rows;
      state.selectedIds.clear();
      updateBulkBar();
      $("#inbox-select-all").checked = false;
    }
    renderInboxList();

  }

  async function selectItem(id) {
    state.selectedItemId = id;
    $$(".inbox-row").forEach((r) => r.classList.toggle("active", r.dataset.id === id));
    const [{ item }, rel] = await Promise.all([
      api(`/api/items/${encodeURIComponent(id)}`),
      api(`/api/items/${encodeURIComponent(id)}/related`).catch(() => ({ items: [] })),
    ]);

    const detail = $("#inbox-detail");
    const tagsStr = (item.tags || []).join(", ");
    const imgHTML = item.is_image ? `<img class="detail-img" src="/api/items/${esc(item.id)}/blob" alt="${esc(item.title)}">` : "";
    const relatedHTML = (rel.items || []).length
      ? `<div class="mt-12"><h3>Related Items</h3><div class="pill-wrap">${rel.items
          .map((r) => `<button class="chip related-btn" data-id="${esc(r.id)}">${esc(r.title)}</button>`)
          .join("")}</div></div>`
      : "";

    detail.innerHTML = `
      <div class="card-head">
        <h2>${esc(item.title)}</h2>
        <div class="btn-group">
          <button class="btn sm" id="btn-item-star">${item.starred ? "★ Starred" : "☆ Star"}</button>
          <button class="btn sm" id="btn-item-archive">${item.archived ? "Unarchive" : "Archive"}</button>
          ${item.ocr_supported ? '<button class="btn sm" id="btn-item-ocr">Run Vision OCR</button>' : ""}
          ${item.has_attachment ? `<a class="btn sm" href="/api/items/${esc(item.id)}/download">Download</a>` : ""}
          ${item.has_attachment ? '<button class="btn sm" id="btn-item-reveal">Reveal in Finder</button>' : ""}
          ${item.adapter === "mail_emlx" ? '<button class="btn sm" id="btn-item-open-mail">Open Mail</button>' : ""}
        </div>
      </div>
      <div class="pill-wrap">
        <span class="pill">${esc(item.adapter)}</span>
        <span class="pill">${esc(item.item_kind)}</span>
        ${item.channel ? `<span class="pill">${esc(item.channel)}</span>` : ""}
        ${item.author ? `<span class="pill">${esc(item.author)}</span>` : ""}
        <span class="pill mono">${esc(fmtTime(item.occurred_at || item.collected_at))}</span>
      </div>
      ${imgHTML}
      <div class="detail-body">${esc(item.content_text || "(No text body extracted yet)")}</div>
      <form id="curate-form" class="form">
        <label>Tags (comma-separated)
          <input type="text" id="curate-tags" value="${esc(tagsStr)}">
        </label>
        <label>Personal Note
          <textarea id="curate-note" rows="2" placeholder="Add context or takeaways…">${esc(item.user_note || "")}</textarea>
        </label>
        <div class="btn-group">
          <button class="btn sm primary" type="submit">Save Curation</button>
        </div>
      </form>
      ${relatedHTML}
    `;

    $("#btn-item-star")?.addEventListener("click", async () => {
      await api(`/api/items/${encodeURIComponent(id)}`, { method: "PATCH", body: { starred: !item.starred } });
      await loadInbox(false);
      await selectItem(id);
    });
    $("#btn-item-archive")?.addEventListener("click", async () => {
      await api(`/api/items/${encodeURIComponent(id)}`, { method: "PATCH", body: { archived: !item.archived } });
      toast(item.archived ? "Restored from archive" : "Archived");
      state.selectedItemId = null;
      await loadInbox(false);
    });
    $("#btn-item-ocr")?.addEventListener("click", async () => {
      try {
        const res = await api(`/api/items/${encodeURIComponent(id)}/ocr`, { method: "POST", body: {} });
        toast(`Vision OCR extracted ${res.chars || 0} characters`);
        await selectItem(id);
      } catch (err) {
        toast(err.message, true);
      }
    });
    $("#btn-item-reveal")?.addEventListener("click", async () => {
      try {
        await api(`/api/items/${encodeURIComponent(id)}/reveal`, { method: "POST", body: {} });
      } catch (err) {
        toast(err.message, true);
      }
    });
    $("#btn-item-open-mail")?.addEventListener("click", async () => {
      try {
        await api("/api/open-app", { method: "POST", body: { platform: "mail" } });
      } catch (err) {
        toast(err.message, true);
      }
    });
    $("#curate-form")?.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const tags = $("#curate-tags")
        .value.split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const user_note = $("#curate-note").value;
      await api(`/api/items/${encodeURIComponent(id)}`, { method: "PATCH", body: { tags, user_note } });
      toast("Curation saved");
      await loadInbox(false);
      await selectItem(id);
    });
    $$(".related-btn", detail).forEach((btn) => {
      btn.addEventListener("click", () => selectItem(btn.dataset.id));
    });
  }

  async function uploadFiles(fileList) {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    const colId = $("#inbox-collection")?.value || state.collections[0]?.id || "";
    let okCount = 0;
    for (const file of files) {
      const buf = await file.arrayBuffer();
      let bin = "";
      const bytes = new Uint8Array(buf);
      for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
      const content_base64 = btoa(bin);
      await api("/api/items/upload", {
        method: "POST",
        body: { filename: file.name, content_base64, collection_id: colId, enable_ocr: true },
      });
      okCount += 1;
    }
    toast(`Indexed ${okCount} file(s) with local text extraction / OCR`);
    await loadInbox(false);
  }

  function openQuickNoteModal() {
    const colOpts = state.collections.map((c) => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join("");
    openModal(
      "Quick Note",
      `<div class="form">
        <label>Title <input type="text" id="m-note-title" required placeholder="Short title"></label>
        <label>Space <select id="m-note-col">${colOpts}</select></label>
        <label>Tags <input type="text" id="m-note-tags" placeholder="idea, spec"></label>
        <label>Content <textarea id="m-note-body" rows="5" placeholder="Markdown or plain text…"></textarea></label>
      </div>`,
      [
        { label: "Cancel", onClick: () => {} },
        {
          label: "Save Note",
          primary: true,
          onClick: async () => {
            const title = $("#m-note-title").value.trim();
            const content_text = $("#m-note-body").value.trim();
            if (!title || !content_text) throw new Error("Title and content are required");
            const tags = $("#m-note-tags")
              .value.split(",")
              .map((s) => s.trim())
              .filter(Boolean);
            await api("/api/items/note", {
              method: "POST",
              body: { title, content_text, collection_id: $("#m-note-col").value, tags },
            });
            toast("Note saved to FTS5 index");
            if (state.section === "inbox") await loadInbox(false);
            else await loadOverview();
          },
        },
      ]
    );
  }

  function openNewWatcherModal() {
    const colOpts = state.collections.map((c) => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join("");
    openModal(
      "New Watcher",
      `<div class="form">
        <label>Name <input type="text" id="m-w-name" placeholder="e.g. Project Docs or Engineering Blog RSS"></label>
        <label>Adapter
          <select id="m-w-adapter">
            <option value="local_dir">Local Folder / SMB (local_dir)</option>
            <option value="mail_emlx">Apple Mail Archive (mail_emlx)</option>
            <option value="http">HTTP / API / RSS Snapshot (http)</option>
            <option value="command">Local Command Probe (command)</option>
          </select>
        </label>
        <label>Source (Folder path, URL, or command)
          <input type="text" id="m-w-source" placeholder="~/Documents/Specs or https://example.com/feed.xml">
        </label>
        <label>Space <select id="m-w-col">${colOpts}</select></label>
        <label>Schedule
          <select id="m-w-sched">
            <option value="manual">Manual</option>
            <option value="interval">Every 60 minutes</option>
            <option value="daily">Daily</option>
          </select>
        </label>
        <div class="info-box mono" id="m-w-test-out">Click "Test Source" to verify readability before saving.</div>
      </div>`,
      [
        { label: "Cancel", onClick: () => {} },
        {
          label: "Test Source",
          onClick: async () => {
            const adapter = $("#m-w-adapter").value;
            const source = $("#m-w-source").value.trim();
            if (!source) throw new Error("Enter a source path, URL, or command first");
            const res = await api("/api/watchers/test", { method: "POST", body: { adapter, source } });
            $("#m-w-test-out").textContent = `OK: ${JSON.stringify(res)}`;
            return true;
          },
        },
        {
          label: "Create Watcher",
          primary: true,
          onClick: async () => {
            const name = $("#m-w-name").value.trim();
            const adapter = $("#m-w-adapter").value;
            const source = $("#m-w-source").value.trim();
            const collection_id = $("#m-w-col").value;
            const schedule_type = $("#m-w-sched").value;
            if (!name || !source) throw new Error("Name and source are required");
            await api("/api/watchers", {
              method: "POST",
              body: { name, adapter, source, collection_id, schedule_type, interval_minutes: 60 },
            });
            toast("Watcher created");
            await loadWatchers();
          },
        },
      ]
    );
  }

  async function loadWatchers() {
    await loadCollectionsSelects();
    const data = await api("/api/watchers");
    state.watchers = data.items || [];
    const tbody = $("#watchers-table tbody");
    tbody.innerHTML = state.watchers.length
      ? state.watchers
          .map(
            (w) => `<tr>
              <td><strong>${esc(w.name)}</strong></td>
              <td><span class="pill">${esc(w.adapter)}</span></td>
              <td class="mono">${esc(w.source)}</td>
              <td>${esc(w.collection_name || "")}</td>
              <td>${esc(w.schedule_type || "manual")}${w.schedule_type === "interval" ? ` (${w.interval_minutes}m)` : ""}</td>
              <td><span class="badge ${w.health === "healthy" ? "ok" : w.health === "error" ? "err" : w.enabled ? "info" : "warn"}">${esc(w.enabled ? w.health || w.last_status || "idle" : "paused")}</span></td>
              <td class="btn-group">
                <button class="btn sm" data-run="${esc(w.id)}">Run</button>
                <button class="btn sm" data-toggle="${esc(w.id)}" data-enabled="${w.enabled ? "1" : "0"}">${w.enabled ? "Pause" : "Enable"}</button>
                <button class="btn sm danger" data-del="${esc(w.id)}">Delete</button>
              </td>
            </tr>`
          )
          .join("")
      : '<tr><td colspan="7" class="empty">No watchers configured yet. Click + New Watcher to start indexing.</td></tr>';

    $$("[data-run]", tbody).forEach((b) =>
      b.addEventListener("click", async () => {
        try {
          const res = await api(`/api/watchers/${encodeURIComponent(b.dataset.run)}/run`, { method: "POST", body: {} });
          toast(`Run ${res.status}: +${res.stats?.added || 0} items`);
          await loadWatchers();
        } catch (err) {
          toast(err.message, true);
        }
      })
    );
    $$("[data-toggle]", tbody).forEach((b) =>
      b.addEventListener("click", async () => {
        try {
          const nextEnabled = b.dataset.enabled !== "1";
          await api(`/api/watchers/${encodeURIComponent(b.dataset.toggle)}`, {
            method: "PATCH",
            body: { enabled: nextEnabled },
          });
          toast(nextEnabled ? "Watcher enabled" : "Watcher paused");
          await loadWatchers();
        } catch (err) {
          toast(err.message, true);
        }
      })
    );
    $$("[data-del]", tbody).forEach((b) =>
      b.addEventListener("click", async () => {
        if (!confirm("Delete this watcher?")) return;
        await api(`/api/watchers/${encodeURIComponent(b.dataset.del)}`, { method: "DELETE" });
        toast("Watcher deleted");
        await loadWatchers();
      })
    );
  }

  function openEditCollectionModal(col) {
    openModal(
      `Edit Space: ${col.name}`,
      `<div class="form">
        <label>Name <input type="text" id="m-ec-name" value="${esc(col.name)}"></label>
        <label>Category <input type="text" id="m-ec-cat" value="${esc(col.category || "General")}"></label>
        <label>Tags (comma-separated) <input type="text" id="m-ec-tags" value="${esc((col.tags || []).join(", "))}"></label>
        <label>Sensitivity
          <select id="m-ec-sens">
            <option value="general" ${col.sensitivity === "general" ? "selected" : ""}>general</option>
            <option value="internal" ${col.sensitivity === "internal" ? "selected" : ""}>internal</option>
            <option value="confidential" ${col.sensitivity === "confidential" ? "selected" : ""}>confidential</option>
          </select>
        </label>
        <label>Auto-tag Rules (one pattern=tag per line)
          <textarea id="m-ec-rules" rows="4">${esc(formatRulesLines(col.rules))}</textarea>
        </label>
      </div>`,
      [
        { label: "Cancel", onClick: () => {} },
        {
          label: "Save Changes",
          primary: true,
          onClick: async () => {
            const name = $("#m-ec-name").value.trim();
            if (!name) throw new Error("Space name is required");
            const tags = $("#m-ec-tags")
              .value.split(",")
              .map((s) => s.trim())
              .filter(Boolean);
            await api(`/api/collections/${encodeURIComponent(col.id)}`, {
              method: "PATCH",
              body: {
                name,
                category: $("#m-ec-cat").value.trim() || "General",
                tags,
                sensitivity: $("#m-ec-sens").value,
                rules: $("#m-ec-rules").value,
              },
            });
            toast("Space updated");
            await loadCollections();
          },
        },
      ]
    );
  }

  async function loadCollections() {
    await loadCollectionsSelects();
    const tbody = $("#collections-table tbody");
    tbody.innerHTML = state.collections.length
      ? state.collections
          .map(
            (c) => `<tr>
              <td><strong>${esc(c.name)}</strong></td>
              <td>${esc(c.category)}</td>
              <td class="mono">${c.item_count ?? 0}</td>
              <td>${(c.tags || []).map((t) => `<span class="pill">${esc(t)}</span>`).join(" ")}</td>
              <td>${esc(c.sensitivity)}</td>
              <td class="mono">${esc(formatRulesDisplay(c.rules))}</td>
              <td><button class="btn sm" data-edit-col="${esc(c.id)}">Edit</button></td>
            </tr>`
          )
          .join("")
      : '<tr><td colspan="7" class="empty">No spaces yet.</td></tr>';

    $$("[data-edit-col]", tbody).forEach((btn) => {
      btn.addEventListener("click", () => {
        const col = state.collections.find((x) => x.id === btn.dataset.editCol);
        if (col) openEditCollectionModal(col);
      });
    });
  }

  function openRestoreBackupModal(bak) {
    openModal(
      "Restore Snapshot to New Directory",
      `<div class="form">
        <p class="hint">Restores never overwrite existing folders. Enter a brand-new destination directory path.</p>
        <label>Restore Destination Path
          <input type="text" id="m-rest-target" placeholder="/tmp/dingwatch-restore">
        </label>
        <label class="checkbox"><input type="checkbox" id="m-rest-confirm"> Confirm writes over 1 GiB</label>
      </div>`,
      [
        { label: "Cancel", onClick: () => {} },
        {
          label: "Restore Snapshot",
          primary: true,
          onClick: async () => {
            const target = $("#m-rest-target").value.trim();
            if (!target) throw new Error("Destination path is required");
            const body = { target, confirm_large: $("#m-rest-confirm").checked };
            const res = await api(`/api/backups/${encodeURIComponent(bak.id)}/restore`, { method: "POST", body });
            if (res.status !== "restored") throw new Error(res.error || "Restore failed");
            toast(`Restored cleanly to ${res.target || target}`);
          },
        },
      ]
    );
  }

  async function loadBackups() {
    await loadCollectionsSelects();
    const [baks, prefs] = await Promise.all([api("/api/backups"), api("/api/preferences")]);
    const tbody = $("#backups-table tbody");
    const list = baks.items || [];
    tbody.innerHTML = list.length
      ? list
          .map(
            (b) => `<tr>
              <td>${esc(b.collection_name || b.collection_id)}</td>
              <td class="mono">${esc(b.path)}</td>
              <td><span class="badge ${b.status === "verified" ? "ok" : "warn"}">${esc(b.status)}</span></td>
              <td class="mono">${b.file_count ?? 0} / ${fmtBytes(b.total_bytes || 0)}</td>
              <td class="mono">${esc(fmtTime(b.created_at))}</td>
              <td class="btn-group">
                <button class="btn sm" data-verify="${esc(b.id)}">Verify SHA-256</button>
                <button class="btn sm" data-restore="${esc(b.id)}">Restore</button>
              </td>
            </tr>`
          )
          .join("")
      : '<tr><td colspan="6" class="empty">No backups created yet.</td></tr>';

    $$("[data-verify]", tbody).forEach((btn) =>
      btn.addEventListener("click", async () => {
        try {
          const res = await api(`/api/backups/${encodeURIComponent(btn.dataset.verify)}/verify`, { method: "POST", body: {} });
          toast(`Verified ${res.checked ?? 0} / ${res.total ?? 0} files (${res.status})`);
          await loadBackups();
        } catch (err) {
          toast(err.message, true);
        }
      })
    );
    $$("[data-restore]", tbody).forEach((btn) =>
      btn.addEventListener("click", () => {
        const bak = list.find((x) => x.id === btn.dataset.restore);
        if (bak) openRestoreBackupModal(bak);
      })
    );

  }

  async function loadRuns() {
    const data = await api("/api/runs");
    const tbody = $("#runs-table tbody");
    const list = data.items || [];
    tbody.innerHTML = list.length
      ? list
          .map(
            (r) => `<tr>
              <td><span class="pill">${esc(r.kind)}</span></td>
              <td><span class="badge ${r.status === "success" ? "ok" : r.status === "failed" ? "err" : "warn"}">${esc(r.status)}</span></td>
              <td class="mono">${esc(fmtTime(r.started_at))}</td>
              <td class="mono">${esc(JSON.stringify(r.stats || {}))}</td>
              <td>${esc(r.error || "")}</td>
            </tr>`
          )
          .join("")
      : '<tr><td colspan="5" class="empty">No runs yet.</td></tr>';
  }

  async function loadSettings() {
    const [s, prefs] = await Promise.all([api("/api/settings"), api("/api/preferences")]);
    $("#set-kpi-version").textContent = `v${s.version}`;
    $("#set-kpi-bind").textContent = s.bind || "127.0.0.1";
    const ed = s.edition?.edition || "community";
    $("#set-kpi-edition").textContent = ed.toUpperCase();
    $("#set-kpi-edition-sub").textContent = s.edition?.license?.bundle
      ? "DingKit Bundle (DK2)"
      : ed === "pro"
      ? "DingWatch Pro (DW2)"
      : "MIT Community";
    $("#set-kpi-ocr").textContent = s.ocr_available ? "Ready" : "Unavailable";
    const totalLocal =
      (s.storage_breakdown?.db_bytes || 0) +
      (s.storage_breakdown?.objects_bytes || 0) +
      (s.storage_breakdown?.downloads_bytes || 0) +
      (s.storage_breakdown?.backups_bytes || 0);
    $("#set-kpi-storage").textContent = fmtBytes(totalLocal);
    $("#set-kpi-disk").textContent = `${fmtBytes(s.disk?.free || 0)} free`;
    $("#set-disk-badge").textContent = `${Math.round(s.disk?.percent || 0)}% used`;
    $("#sb-db").textContent = fmtBytes(s.storage_breakdown?.db_bytes || 0);
    $("#sb-objects").textContent = fmtBytes(s.storage_breakdown?.objects_bytes || 0);
    $("#sb-downloads").textContent = fmtBytes(s.storage_breakdown?.downloads_bytes || 0);
    $("#sb-backups").textContent = fmtBytes(s.storage_breakdown?.backups_bytes || 0);
    $("#setting-data-root").textContent = s.data_root || "--";
    $("#setting-objects-dir").textContent = s.objects_dir || "--";
    $("#setting-backups-dir").textContent = s.backups_dir || "--";
    $("#settings-privacy").innerHTML = (s.privacy_principles || []).map((p) => `<li>${esc(p)}</li>`).join("");

  }


  function bindKeyboardShortcuts() {
    document.addEventListener("keydown", (ev) => {
      if (state.section !== "inbox") return;
      if ($("#modal")?.open) return;
      const tag = (ev.target?.tagName || "").toUpperCase();
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || ev.metaKey || ev.ctrlKey || ev.altKey) return;
      if (!state.items.length) return;
      const curIdx = state.items.findIndex((x) => x.id === state.selectedItemId);
      if (ev.key === "j") {
        ev.preventDefault();
        const next = Math.min(state.items.length - 1, curIdx < 0 ? 0 : curIdx + 1);
        selectItem(state.items[next].id);
      } else if (ev.key === "k") {
        ev.preventDefault();
        const prev = Math.max(0, curIdx <= 0 ? 0 : curIdx - 1);
        selectItem(state.items[prev].id);
      } else if (ev.key === "s" && state.selectedItemId) {
        ev.preventDefault();
        $("#btn-item-star")?.click();
      } else if (ev.key === "e" && state.selectedItemId) {
        ev.preventDefault();
        $("#btn-item-archive")?.click();
      }
    });
  }

  function bindEvents() {
    bindKeyboardShortcuts();
    $$(".nav-item").forEach((b) => b.addEventListener("click", () => switchSection(b.dataset.section)));
    $("#nav-toggle")?.addEventListener("click", () => {
      $("#sidebar").classList.toggle("open");
      $("#overlay").classList.toggle("open");
    });
    $("#overlay")?.addEventListener("click", () => {
      $("#sidebar").classList.remove("open");
      $("#overlay").classList.remove("open");
    });
    $("#modal-close")?.addEventListener("click", () => $("#modal").close());

    $("#btn-overview-note")?.addEventListener("click", openQuickNoteModal);
    $("#btn-new-note")?.addEventListener("click", openQuickNoteModal);
    $("#btn-quick-watcher")?.addEventListener("click", openNewWatcherModal);
    $("#btn-new-watcher")?.addEventListener("click", openNewWatcherModal);
    $("#btn-inbox-search")?.addEventListener("click", () => loadInbox(false));
    $("#btn-inbox-more")?.addEventListener("click", () => loadInbox(true));
    $("#inbox-query")?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") loadInbox(false);
    });

    $$("#smart-tabs .chip").forEach((c) => {
      c.addEventListener("click", () => {
        $$("#smart-tabs .chip").forEach((x) => x.classList.remove("active"));
        c.classList.add("active");
        state.preset = c.dataset.preset;
        loadInbox(false);
      });
    });

    $("#btn-upload-file")?.addEventListener("click", () => $("#inbox-file-input").click());
    $("#inbox-file-input")?.addEventListener("change", (e) => uploadFiles(e.target.files));

    const dz = $("#inbox-dropzone");
    if (dz) {
      dz.addEventListener("dragover", (e) => {
        e.preventDefault();
        dz.classList.add("dragover");
      });
      dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
      dz.addEventListener("drop", (e) => {
        e.preventDefault();
        dz.classList.remove("dragover");
        uploadFiles(e.dataTransfer.files);
      });
    }

    $("#inbox-select-all")?.addEventListener("change", (e) => {
      $$(".row-check").forEach((cb) => {
        cb.checked = e.target.checked;
        if (cb.checked) state.selectedIds.add(cb.dataset.id);
        else state.selectedIds.delete(cb.dataset.id);
      });
      updateBulkBar();
    });

    const bulkDo = async (action, value) => {
      if (!state.selectedIds.size) return;
      await api("/api/items/bulk", { method: "POST", body: { item_ids: Array.from(state.selectedIds), action, value } });
      toast("Bulk update applied");
      await loadInbox(false);
    };
    $("#btn-bulk-star")?.addEventListener("click", () => bulkDo("star", true));
    $("#btn-bulk-archive")?.addEventListener("click", () => bulkDo("archive", true));
    $("#btn-bulk-tag")?.addEventListener("click", () => {
      const t = prompt("Tag to add:");
      if (t && t.trim()) bulkDo("add_tag", t.trim());
    });
    $("#btn-bulk-clear")?.addEventListener("click", () => {
      state.selectedIds.clear();
      $$(".row-check").forEach((cb) => (cb.checked = false));
      updateBulkBar();
    });

    $("#btn-export-md")?.addEventListener("click", () => {
      const p = currentInboxParams(0);
      p.set("format", "md");
      window.location.href = `/api/items/export?${p.toString()}`;
    });
    $("#btn-export-csv")?.addEventListener("click", () => {
      const p = currentInboxParams(0);
      p.set("format", "csv");
      window.location.href = `/api/items/export?${p.toString()}`;
    });
    $("#btn-export-json")?.addEventListener("click", () => {
      const p = currentInboxParams(0);
      p.set("format", "json");
      window.location.href = `/api/items/export?${p.toString()}`;
    });

    $("#btn-run-all-watchers")?.addEventListener("click", async () => {
      try {
        const res = await api("/api/watchers/run-all", { method: "POST", body: {} });
        toast(`Ran ${res.ran} watcher(s), added ${res.added} item(s)`);
        await loadWatchers();
      } catch (err) {
        toast(err.message, true);
      }
    });

    $("#btn-new-collection")?.addEventListener("click", () => {
      openModal(
        "New Space",
        `<div class="form">
          <label>Name <input type="text" id="m-c-name" placeholder="e.g. Architecture Specs"></label>
          <label>Category <input type="text" id="m-c-cat" value="General"></label>
          <label>Auto-tag Rules (one pattern=tag per line) <textarea id="m-c-rules" rows="3" placeholder=".pdf=pdf&#10;invoice=finance"></textarea></label>
        </div>`,
        [
          { label: "Cancel", onClick: () => {} },
          {
            label: "Create Space",
            primary: true,
            onClick: async () => {
              const name = $("#m-c-name").value.trim();
              if (!name) throw new Error("Space name is required");
              await api("/api/collections", {
                method: "POST",
                body: { name, category: $("#m-c-cat").value.trim() || "General", rules: $("#m-c-rules").value },
              });
              toast("Space created");
              await loadCollections();
            },
          },
        ]
      );
    });

    $("#backup-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const body = {
          collection_id: $("#backup-collection").value,
          target: $("#backup-target").value.trim() || undefined,
          confirm_large: $("#backup-confirm").checked,
        };
        await api("/api/backups", { method: "POST", body });
        toast("Verified backup snapshot created");
        await loadBackups();
      } catch (err) {
        if (err.status !== 402) toast(err.message, true);
      }
    });

    $("#policy-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await api("/api/backup-policies", {
          method: "POST",
          body: {
            collection_id: $("#policy-collection").value,
            target: $("#policy-target").value.trim(),
            interval_minutes: Number($("#policy-interval").value || 1440),
            enabled: $("#policy-enabled").checked,
          },
        });
        toast("Backup policy saved");
      } catch (err) {
        toast(err.message, true);
      }
    });

    $("#btn-settings-refresh")?.addEventListener("click", loadSettings);
    $("#btn-copy-mcp")?.addEventListener("click", async () => {
      await navigator.clipboard.writeText($("#mcp-config-snippet").textContent);
      toast("MCP JSON copied to clipboard");
    });
    $("#btn-gc-preview")?.addEventListener("click", async () => {
      const res = await api("/api/storage/gc-preview");
      $("#gc-summary").textContent = `Found ${res.orphan_count} orphan object(s) (${fmtBytes(res.orphan_bytes)}).`;
      $("#btn-gc-run").disabled = !res.orphan_count;
    });
    $("#btn-gc-run")?.addEventListener("click", async () => {
      const res = await api("/api/storage/gc", { method: "POST", body: { confirm: true } });
      toast(`Removed ${res.removed ?? 0} orphan object(s) (${fmtBytes(res.freed_bytes || 0)})`);
      $("#btn-gc-run").disabled = true;
      await loadSettings();
    });
    $("#btn-db-maintain")?.addEventListener("click", async () => {
      await api("/api/storage/maintain", { method: "POST", body: {} });
      toast("SQLite WAL checkpoint & FTS5 optimization complete");
      await loadSettings();
    });

  }

  document.addEventListener("DOMContentLoaded", async () => {
    bindEvents();
    try {
      await initSession();
      await loadCollectionsSelects();
      await loadOverview();
    } catch (err) {
      toast(err.message, true);
    }
  });
})();
