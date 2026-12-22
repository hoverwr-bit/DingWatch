/* DingWatch Global v1.1 WebUI — Simple & Expert Dual-Mode, EN/ZH Bilingual, Zero-Build ES2020 */
(() => {
  "use strict";

  const PAGE_SIZE = 100;

  const I18N = {
    en: {
      mode_simple: "Simple",
      mode_expert: "Expert",
      disk_label: "Disk",
      nav_simple_group: "Quick Workspace",
      nav_simple_search: "Search & Files",
      nav_simple_scan: "Scan & Connect",
      nav_simple_health: "Security, Health & AI",
      sidebar_privacy_foot: "On-Device Only · Zero Cloud",
      nav_workspace: "Workspace",
      nav_overview: "Overview",
      nav_inbox: "Inbox & Search",
      nav_quick_scan: "Quick Scan Wizard",
      nav_sources: "Sources & Storage",
      nav_watchers: "Watchers",
      nav_spaces: "Spaces",
      nav_backups: "Backups",
      nav_runs: "Run Logs",
      nav_health_doctor: "Health & Storage Doctor",
      nav_settings: "Settings & MCP",
      scan_title: "Scan & Connect Sources",
      scan_subtitle: "No paths to type — scan your Mac, check the boxes you want, and start searching locally in seconds.",
      btn_pick_folder: "+ Pick Folder (Finder)…",
      btn_scan_mac: "Scan My Mac",
      presets_heading: "1-Click Starter Packs",
      presets_hint: "Pick a scenario to auto-check recommended folders below",
      preset_office_title: "Office & Receipts",
      preset_office_desc: "Documents + Downloads + Apple Mail for quotes, PDFs, and invoices.",
      preset_dev_title: "Developer Docs",
      preset_dev_desc: "Documents + Desktop + local notes, ready for Claude Code & Cursor MCP.",
      preset_personal_title: "Personal Archive",
      preset_personal_desc: "Desktop screenshots + iCloud Drive + Downloads with Vision OCR.",
      scan_folders_heading: "My Mac Folders & Apple Mail",
      scan_safe_badge: "Protected paths (.ssh / .env) auto-skipped",
      scan_prompt: 'Click "Scan My Mac" to detect local folders, drives, and Apple Mail.',
      scan_pro_heading: "Cloud Drives & SSH Vaults",
      scan_pro_hint: "Auto-detected Dropbox / Google Drive / OneDrive folders and ~/.ssh/config host aliases (never reads private keys).",
      scan_pro_empty: 'Run "Scan My Mac" to detect synced cloud drives and SSH aliases.',
      conn_keychain_badge: "macOS Keychain · Zero Plaintext",
      conn_imap_heading: "Email (IMAP SSL · Read-Only)",
      conn_imap_hint: "Supports Gmail, Outlook, QQ, 163, iCloud & enterprise mail. App Password is saved strictly in macOS Keychain, never in SQLite.",
      conn_imap_email: "Email Address",
      conn_imap_host: "IMAP Server (SSL 993 · Auto-Filled)",
      conn_imap_pass: "App-Specific Authorization Password",
      btn_conn_test: "Test Connection",
      btn_imap_connect: "Save to Keychain & Sync",
      conn_feishu_heading: "Feishu / Lark (Official Read-Only API)",
      conn_feishu_hint: "Syncs accessible Feishu (CN) or Lark (Global) Wiki Spaces & Cloud Docs locally. App Secret is stored strictly in macOS Keychain.",
      conn_feishu_region: "Platform Region",
      conn_feishu_appid: "App ID",
      conn_feishu_secret: "App Secret (Stored in Keychain)",
      btn_feishu_connect: "Save to Keychain & Sync",
      conn_oauth_heading: "OAuth 2.0 PKCE Browser Sign-In (Gmail / Outlook)",
      conn_oauth_badge: "RFC 7636 PKCE · Read-Only",
      conn_oauth_hint: "Authorize Gmail or Outlook / Microsoft 365 directly in your browser without App Passwords. Loopback callback saves refresh tokens strictly in macOS Keychain.",
      conn_oauth_provider: "Provider",
      conn_oauth_client_id: "OAuth Client ID",
      conn_oauth_label: "Account Label",
      btn_oauth_start: "Authorize in Browser (PKCE) →",
      rss_heading: "Follow Any Website or Blog (Auto-Detect RSS)",
      rss_hint: "Paste any website homepage or blog URL — DingWatch automatically discovers its RSS/Atom feed.",
      btn_detect_rss: "Detect Feed",
      btn_start_organizing: "Start Organizing Selected Sources",
      health_title: "Security, Health & AI",
      health_subtitle: "Check external intrusion risks, connect AI assistants in one click, inspect duplicates, and organize Desktop/Downloads safely.",
      btn_recheck: "Run Full Check",
      btn_quick_backup: "Backup Now",
      security_watch_heading: "External Intrusion & Exposure Watch",
      security_readonly_badge: "Read-Only · Zero Private Key Access",
      security_scanning: "Checking your Mac exposure…",
      security_watch_hint: "Checks Remote Login/Screen Sharing, externally open ports, SSH authorized keys, unsigned background startup items, recent remote logins, and macOS shields.",
      btn_security_rescan: "Scan Exposure",
      health_checks_heading: "System Health Check",
      ai_connect_heading: "1-Click Connect AI Assistants (MCP)",
      ai_connect_hint: "Automatically backs up your existing config (.dingwatch.bak) before connecting. Zero cloud uploads.",
      storage_doctor_heading: "Storage Doctor — Duplicates & Large Files",
      storage_readonly_badge: "Read-Only · Never Auto-Deletes",
      storage_doctor_hint: 'Exact SHA-256 duplicates and largest indexed files on your Mac. Click "Reveal in Finder" to inspect or move safely.',
      dup_files_heading: "Exact Duplicate Files (SHA-256)",
      large_files_heading: "Largest Indexed Files",
      organize_heading: "Smart Organizer — Desktop & Downloads",
      organize_safe_badge: "Dry-Run Preview · 1-Click Undo",
      organize_hint: "Preview how messy Desktop & Downloads files will be grouped into ~/Documents/Organized by year, type, and OCR hints. Never overwrites or moves silently.",
      btn_organize_preview: "Preview Desktop & Downloads Plan",
      btn_organize_apply: "Apply Checked Moves",
      organize_history_heading: "Recent Filing Batches (1-Click Undo)",
      inbox_title: "Search & Files",
      inbox_subtitle: "Instant local search across folders, Apple Mail, screenshots (Vision OCR), PDFs, and notes.",
      btn_quick_note: "+ Quick Note",
      btn_upload_file: "+ Upload File",
      btn_save_view: "Save View",
      btn_digest: "Digest",
      btn_search: "Search",
      view_list: "List",
      view_gallery: "Gallery",
      chip_all: "All",
      chip_today: "Today",
      chip_starred: "Starred ★",
      chip_files: "Files",
      chip_mail: "Apple Mail",
      chip_web: "Web / RSS",
      chip_notes: "Notes",
      chip_archived: "Archived",
      dropzone_hint: "Drop PDF, DOCX, XLSX, PNG, JPG, or TXT files here for instant local indexing & on-device Vision OCR",
      btn_add_sources: "+ Add Folders / Mail",
      btn_load_more: "Load More",
      detail_empty: "Select an item on the left to read full content, run Vision OCR, or add notes.",
      overview_title: "Overview",
      overview_subtitle: "Local-first indexing across folders, SMB shares, Apple Mail, HTTP/RSS snapshots, Vision OCR, and stdio MCP.",
      btn_generate_digest: "Generate Digest",
      btn_new_watcher: "+ New Watcher",
      stat_watchers: "Watchers",
      stat_spaces: "Spaces",
      stat_items: "Indexed Items",
      stat_starred: "Starred",
      stat_storage: "Local Storage",
      stat_backups: "Verified Backups",
      disk_guard_heading: "Disk Safety Guard",
      indexed_sources_heading: "Indexed Sources",
      recent_runs_heading: "Recent Runs",
      watchers_title: "Watchers",
      watchers_subtitle: "Manage incremental collectors across local folders, SMB shares, Apple Mail, HTTP/RSS endpoints, and command probes.",
      btn_run_all: "Run All Enabled",
      spaces_title: "Spaces",
      spaces_subtitle: "Group watchers by project or topic with automatic pattern=tag rules and retention policies.",
      btn_new_space: "+ New Space",
      backups_title: "Backups & Restore",
      backups_subtitle: "Atomic snapshots verified file-by-file with SHA-256 manifests and safe offline restore.",
      runs_title: "Run Logs",
      settings_title: "Settings & MCP",
      settings_subtitle: "Local storage health, offline license status, security guarantees, and zero-dependency stdio MCP setup.",
      tiers_heading: "3-Level Edition Architecture — Starter · Pro · Team",
      tier_simple_title: "Level 1 · Starter (Free / MIT)",
      tier_simple_desc: "Local folders, SMB, Apple Mail, RSS auto-detect, Apple Vision OCR, 1-click AI MCP, Read-Only Storage Doctor & Basic Desktop Organizer.",
      tier_pro_title: "Level 2 · Pro (Personal One-Time)",
      tier_pro_desc: "Cloud Drives, SSH Remote Offload, OCR-Smart Invoice/Contract Filing, Menu-Bar Screenshot OCR, Async OCR Queue, Saved Views, Local LLM Digest & Encrypted .dwbak.",
      tier_team_title: "Level 3 · Team (Shared Studio)",
      tier_team_desc: "Shared Team Space/Rule Policy Export & Import, Shared NAS Templates & Compliance Backup Verification Audit Report.",
      btn_team_policy_export: "Export Team Policy JSON",
      btn_team_audit_report: "Compliance Audit Report",
      btn_check_updates: "Check Updates",
      btn_checking_updates: "Checking…",
      upd_title_new: "Update Available",
      upd_title_latest: "You're Up to Date",
      upd_title_error: "Update Check Failed",
      upd_current: "Installed",
      upd_latest: "Latest",
      upd_published: "Published",
      upd_notes_label: "What's New",
      upd_no_notes: "No release notes provided. Open the release page for full details.",
      upd_cmd_label: "Upgrade Commands",
      upd_copy: "Copy",
      upd_copied: "Copied ✓",
      upd_open_release: "Open Download Page",
      upd_retry: "Retry",
      upd_close: "Close",
      upd_privacy_note: "Manual read-only check · Zero background requests · Zero telemetry",
    },
    zh: {
      mode_simple: "极简模式",
      mode_expert: "专业模式",
      disk_label: "磁盘",
      nav_simple_group: "极简工作台",
      nav_simple_search: "搜索与文件",
      nav_simple_scan: "一键扫描勾选",
      nav_simple_health: "安全 · 体检 · AI",
      sidebar_privacy_foot: "纯本地运行 · 零云端上传",
      nav_workspace: "工作区",
      nav_overview: "总览",
      nav_inbox: "收件箱与检索",
      nav_quick_scan: "扫描勾选向导",
      nav_sources: "采集与存储",
      nav_watchers: "采集器",
      nav_spaces: "空间与规则",
      nav_backups: "备份与远程卷",
      nav_runs: "运行日志",
      nav_health_doctor: "体检与重复文件",
      nav_settings: "设置与 MCP",
      scan_title: "一键扫描本机并勾选",
      scan_subtitle: "不用手打任何路径——扫描电脑常见文件夹、共享盘和邮件，打勾即刻开始本地整理与全文搜索。",
      btn_pick_folder: "+ 从访达选文件夹…",
      btn_scan_mac: "扫描我的电脑",
      presets_heading: "一键场景包",
      presets_hint: "点击下方场景卡片，自动勾选推荐目录",
      preset_office_title: "职场办公与发票",
      preset_office_desc: "文稿 + 下载 + Apple Mail，自动归集报价、合同与 PDF。",
      preset_dev_title: "开发者知识库",
      preset_dev_desc: "文稿 + 桌面 + 本地笔记，随时一键接入 Claude Code / Cursor。",
      preset_personal_title: "个人截图与资料",
      preset_personal_desc: "桌面截图 + iCloud + 下载目录，自动本地 Vision 识字。",
      scan_folders_heading: "本机文件夹、共享盘与 Apple Mail",
      scan_safe_badge: "已自动跳过 .ssh / .env 等私密文件",
      scan_prompt: "点击「扫描我的电脑」自动发现常用文件夹、外接磁盘和 Apple Mail。",
      scan_pro_heading: "本地网盘目录与 SSH 远程主机",
      scan_pro_hint: "自动识别 Dropbox / Google Drive / OneDrive 与 ~/.ssh/config 主机别名（绝不读取私钥）。",
      scan_pro_empty: "运行「扫描我的电脑」以发现已同步网盘和 SSH 主机。",
      conn_keychain_badge: "系统钥匙串存储 · 零明文落库",
      conn_imap_heading: "邮箱接入（IMAP SSL · 只读）",
      conn_imap_hint: "支持 Gmail、Outlook、QQ、163、iCloud 与企业邮；应用授权码仅存 macOS 钥匙串，绝不写进数据库。",
      conn_imap_email: "邮箱地址",
      conn_imap_host: "IMAP 服务器（SSL 993 · 自动识别）",
      conn_imap_pass: "邮箱应用专用授权码",
      btn_conn_test: "测试连通性",
      btn_imap_connect: "存入钥匙串并同步",
      conn_feishu_heading: "飞书 / Lark（官方只读 API）",
      conn_feishu_hint: "只读同步授权范围内的飞书/Lark 知识库与云文档至本机；App Secret 仅存 macOS 钥匙串。",
      conn_feishu_region: "平台区域",
      conn_feishu_appid: "应用 App ID",
      conn_feishu_secret: "应用 App Secret（存入钥匙串）",
      btn_feishu_connect: "存入钥匙串并同步",
      conn_oauth_heading: "OAuth 2.0 PKCE 浏览器一键授权（Gmail / Outlook）",
      conn_oauth_badge: "RFC 7636 PKCE · 仅只读权限",
      conn_oauth_hint: "无需应用密码，在浏览器完成 Gmail 或 Outlook / Microsoft 365 只读授权，回调至 127.0.0.1 并直接存入 macOS 钥匙串。",
      conn_oauth_provider: "邮箱平台",
      conn_oauth_client_id: "OAuth Client ID",
      conn_oauth_label: "账号备注",
      btn_oauth_start: "打开浏览器授权（PKCE）→",
      rss_heading: "订阅任意网站 / 博客（自动嗅探 RSS）",
      rss_hint: "只需粘贴网站首页网址，自动识别 RSS/Atom 订阅源。",
      btn_detect_rss: "自动识别订阅",
      btn_start_organizing: "开始整理已勾选项",
      health_title: "安全守卫、体检与整理",
      health_subtitle: "一键排查外部侵入与暴露风险、自动接入 AI 助手、只读查重与安全整理桌面/下载目录。",
      btn_recheck: "重新全面体检",
      btn_quick_backup: "立即本地备份",
      security_watch_heading: "本机外部侵入风险守卫",
      security_readonly_badge: "100% 只读 · 绝不读取私钥",
      security_scanning: "正在检测本机外部暴露面…",
      security_watch_hint: "只读检测远程登录/屏幕共享、对外开放端口、SSH 免密授权公钥、未签名后台自启项、近期远程登录与系统防护盾。",
      btn_security_rescan: "重新安全扫描",
      health_checks_heading: "系统一键体检",
      ai_connect_heading: "一键接入 AI 助手（MCP）",
      ai_connect_hint: "写入前自动备份原配置（.dingwatch.bak），绝不上传云端。",
      storage_doctor_heading: "磁盘瘦身顾问 — 重复文件与大文件",
      storage_readonly_badge: "严格只读 · 绝不自动删除",
      storage_doctor_hint: "基于 SHA-256 精确识别完全相同的重复文件与占用最大文件，点击「在访达显示」自行确认转移或清理。",
      dup_files_heading: "完全重复文件（SHA-256）",
      large_files_heading: "体积最大文件 Top 15",
      organize_heading: "桌面与下载智能归集",
      organize_safe_badge: "先预览 · 支持一键撤回",
      organize_hint: "自动预览桌面与下载目录的归类方案（按年份、类型与 OCR 发票/合同识别）整理至 ~/Documents/Organized，绝不静默移动或覆盖。",
      btn_organize_preview: "预览整理方案",
      btn_organize_apply: "执行已勾选归档",
      organize_history_heading: "归档历史（支持一键撤回）",
      inbox_title: "搜索与文件",
      inbox_subtitle: "秒搜本机文件、Apple Mail 邮件、截图 OCR 文字、PDF 与笔记。",
      btn_quick_note: "+ 速记",
      btn_upload_file: "+ 上传/识字",
      btn_save_view: "保存视图",
      btn_digest: "生成简报",
      btn_search: "搜索",
      view_list: "列表",
      view_gallery: "画廊",
      chip_all: "全部",
      chip_today: "今日",
      chip_starred: "星标 ★",
      chip_files: "文件",
      chip_mail: "邮件",
      chip_web: "网页/订阅",
      chip_notes: "笔记",
      chip_archived: "已归档",
      dropzone_hint: "拖拽 PDF / Word / Excel / 截图图片到这里，立刻本地建索引并自动 Vision 识字",
      btn_add_sources: "+ 添加文件夹 / 邮件",
      btn_load_more: "加载更多",
      detail_empty: "点击左侧任意条目即可阅读全文、触发 Vision 识字或添加个人笔记。",
      overview_title: "总览",
      overview_subtitle: "本地优先多源索引、Vision OCR、SQLite FTS5 全文搜索与零依赖 stdio MCP。",
      btn_generate_digest: "生成简报",
      btn_new_watcher: "+ 新建采集器",
      stat_watchers: "采集器",
      stat_spaces: "空间",
      stat_items: "已索引条目",
      stat_starred: "星标",
      stat_storage: "本地占用",
      stat_backups: "已校验备份",
      disk_guard_heading: "磁盘水位守护",
      indexed_sources_heading: "信息源分布",
      recent_runs_heading: "最近运行",
      watchers_title: "采集器 Watchers",
      watchers_subtitle: "精细管理本地目录、SMB、Apple Mail、HTTP/RSS 与自定义探针。",
      btn_run_all: "运行全部启用项",
      spaces_title: "空间 Spaces",
      spaces_subtitle: "按项目分组并配置 pattern=tag 自动打标规则。",
      btn_new_space: "+ 新建空间",
      backups_title: "备份与恢复",
      backups_subtitle: "逐文件 SHA-256 校验的原子快照，支持离线验证与安全目录恢复。",
      runs_title: "运行日志",
      settings_title: "设置与 MCP",
      settings_subtitle: "本地存储健康度、离线 Ed25519 授权与 MCP 配置。",
      tiers_heading: "三档版本体系 — 基础版 · Pro 专业版 · Team 团队版",
      tier_simple_title: "Level 1 · 基础版（免费 / MIT）",
      tier_simple_desc: "本机目录、SMB、Apple Mail、RSS 自动嗅探、端侧 Vision OCR、一键接 AI MCP、只读存储医生与基础桌面整理。",
      tier_pro_title: "Level 2 · Pro 专业版（个人一次买断）",
      tier_pro_desc: "本地网盘目录、SSH 远程冷备、OCR 发票/合同智能归档、菜单栏截图识字、异步 OCR 队列、保存视图、本地 LLM 简报与加密备份。",
      tier_team_title: "Level 3 · Team 团队版（工作室 / 团队）",
      tier_team_desc: "团队空间与自动打标规则包导入导出、共享 NAS 模板与备份合规审计报告。",
      btn_team_policy_export: "导出团队规则包 JSON",
      btn_team_audit_report: "生成团队合规审计报告",
      btn_check_updates: "检查更新",
      btn_checking_updates: "检查中…",
      upd_title_new: "发现新版本",
      upd_title_latest: "已是最新版本",
      upd_title_error: "检查更新失败",
      upd_current: "当前版本",
      upd_latest: "最新版本",
      upd_published: "发布日期",
      upd_notes_label: "更新说明",
      upd_no_notes: "暂无更新说明，点击「前往下载」查看完整发布记录。",
      upd_cmd_label: "命令行升级方式",
      upd_copy: "复制",
      upd_copied: "已复制 ✓",
      upd_open_release: "前往下载",
      upd_retry: "重试",
      upd_close: "关闭",
      upd_privacy_note: "仅手动触发只读查询 · 零后台联网 · 零遥测",
    },
  };

  const state = {
    csrf: "",
    uiMode: localStorage.getItem("dw_ui_mode") || "simple",
    lang: localStorage.getItem("dw_lang") || "en",
    section: "inbox",
    inboxView: "list",
    collections: [],
    watchers: [],
    items: [],
    totalItems: 0,
    selectedItemId: null,
    selectedIds: new Set(),
    preset: "all",
    capabilities: { edition: "community", pro_build: false },
    scanData: null,
    scanSelected: new Map(), // key -> source spec
  };

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  function t(key) {
    return (I18N[state.lang] && I18N[state.lang][key]) || I18N.en[key] || key;
  }

  function applyLanguage(lang) {
    state.lang = lang === "zh" ? "zh" : "en";
    localStorage.setItem("dw_lang", state.lang);
    document.documentElement.lang = state.lang === "zh" ? "zh-CN" : "en";
    $("#lang-en")?.classList.toggle("active", state.lang === "en");
    $("#lang-zh")?.classList.toggle("active", state.lang === "zh");
    $$("[data-i18n]").forEach((el) => {
      const k = el.getAttribute("data-i18n");
      if (k) el.textContent = t(k);
    });
    if ($("#inbox-query")) {
      $("#inbox-query").placeholder =
        state.lang === "zh"
          ? "搜索任意文件名、邮件内容、截图 OCR 文字或笔记…"
          : "Search any file, email, screenshot OCR text, or note…";
    }
    if (latestSecurityScan) renderSecurityWatch(latestSecurityScan);
    if (latestHealthBundle) renderHealthBundle(latestHealthBundle);
    if (latestFilingPlan) renderFilingPlan(latestFilingPlan);
    if (state.section === "health") loadFilingHistory();
  }

  function applyMode(mode) {
    state.uiMode = mode === "expert" ? "expert" : "simple";
    localStorage.setItem("dw_ui_mode", state.uiMode);
    document.body.setAttribute("data-ui-mode", state.uiMode);
    $("#mode-simple")?.classList.toggle("active", state.uiMode === "simple");
    $("#mode-expert")?.classList.toggle("active", state.uiMode === "expert");
    const simpleAllowed = new Set(["inbox", "scan", "health"]);
    if (state.uiMode === "simple" && !simpleAllowed.has(state.section)) {
      switchSection("inbox");
    } else if (state.uiMode === "expert" && state.section === "inbox") {
      switchSection("overview");
    } else {
      switchSection(state.section);
    }
  }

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
    if (!iso) return "—";
    return String(iso).replace("T", " ").slice(0, 19);
  }

  function formatRulesDisplay(rules) {
    if (!rules) return "—";
    if (Array.isArray(rules)) {
      const txt = rules
        .map((r) => (typeof r === "string" ? r : r && r.match && r.tag ? `${r.match}=${r.tag}` : ""))
        .filter(Boolean)
        .join("; ");
      return txt || "—";
    }
    return String(rules).replace(/\n/g, "; ") || "—";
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
      if (method !== "DELETE") headers["Content-Type"] = "application/json";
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
        toast(
          state.lang === "zh"
            ? "该功能属于 Pro 专业版——可在「专业模式 → 设置与 MCP」离线激活 DW2 / DK2 密钥。"
            : "Pro feature — activate an offline DW2 or DingKit Bundle DK2 key in Expert → Settings & MCP.",
          true
        );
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
    if (name === "scan") loadScanWizard(false);
    if (name === "health") loadHealthSection();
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
      if (selId === "#backup-collection") sel.innerHTML = '<option value="all">All Spaces</option>';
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

  /* ==================== SIMPLE MODE: SCAN & CONNECT WIZARD ==================== */

  function updateScanFooter() {
    const n = state.scanSelected.size;
    $("#scan-selected-count").textContent =
      state.lang === "zh" ? `已勾选 ${n} 个信息源` : `${n} source(s) selected`;
    $("#btn-scan-apply").disabled = n === 0;
  }

  function renderSourceCard(item) {
    const key = `${item.adapter}:${item.source}`;
    const checked = state.scanSelected.has(key);
    const countTxt =
      item.sample_files !== undefined
        ? `${item.sample_files}${item.truncated ? "+" : ""} files` +
          (item.sample_bytes ? ` · ${fmtBytes(item.sample_bytes)}` : "")
        : "";
    const statusBadge = item.already_watched
      ? '<span class="badge ok">Connected</span>'
      : item.permission_denied
      ? '<span class="badge warn">Needs Access</span>'
      : item.pro_only
      ? '<span class="badge info">Pro</span>'
      : "";
    const fdaBtn = item.permission_denied
      ? '<button type="button" class="btn sm mt-8" data-open-fda="1">Grant Full Disk Access</button>'
      : "";
    return `<label class="source-card ${checked ? "selected" : ""}" data-src-key="${esc(key)}">
      <input type="checkbox" class="scan-check" data-src-key="${esc(key)}" ${checked ? "checked" : ""} ${
      item.permission_denied ? "disabled" : ""
    }>
      <div class="source-card-body">
        <div class="source-card-title">${esc(item.label)} ${statusBadge}</div>
        <div class="source-card-desc">${esc(item.description || item.source)}</div>
        <div class="source-card-meta">${esc(countTxt || item.source)}</div>
        ${fdaBtn}
      </div>
    </label>`;
  }

  async function loadScanWizard(forceRescan = false) {
    if (!forceRescan && state.scanData) {
      renderScanResults();
      return;
    }
    const grid = $("#scan-folders-grid");
    grid.innerHTML = '<div class="empty-state">Scanning local folders, volumes, and Apple Mail…</div>';
    try {
      const data = await api("/api/discover/sources");
      state.scanData = data;
      renderScanResults();
    } catch (err) {
      grid.innerHTML = `<div class="empty-state">${esc(err.message)}</div>`;
    }
  }

  function renderScanResults() {
    const data = state.scanData;
    if (!data) return;
    const allLocal = [...(data.folders || []), ...(data.volumes || [])];
    if (data.mail && data.mail.available) allLocal.push(data.mail);

    const byKey = new Map();
    allLocal.forEach((it) => byKey.set(`${it.adapter}:${it.source}`, it));
    (data.cloud_drives || []).forEach((it) => byKey.set(`${it.adapter}:${it.source}`, it));

    const grid = $("#scan-folders-grid");
    grid.innerHTML = allLocal.length
      ? allLocal.map(renderSourceCard).join("")
      : '<div class="empty-state">No standard folders detected. Use "+ Pick Folder (Finder)…" above.</div>';


    $$(".scan-check").forEach((cb) => {
      cb.addEventListener("change", () => {
        const key = cb.dataset.srcKey;
        const spec = byKey.get(key) || state.scanSelected.get(key);
        if (cb.checked && spec) state.scanSelected.set(key, spec);
        else state.scanSelected.delete(key);
        cb.closest(".source-card")?.classList.toggle("selected", cb.checked);
        updateScanFooter();
      });
    });

    $$("[data-open-fda]").forEach((btn) => {
      btn.addEventListener("click", async (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        await api("/api/discover/open-fda", { method: "POST", body: {} });
        toast("Opened macOS Privacy & Security → Full Disk Access");
      });
    });

    updateScanFooter();
  }

  function applyStarterPack(pack) {
    if (!state.scanData) {
      loadScanWizard(true).then(() => applyStarterPack(pack));
      return;
    }
    const wantIds = {
      office: new Set(["folder:documents", "folder:downloads", "mail:apple_mail"]),
      dev: new Set(["folder:documents", "folder:desktop"]),
      personal: new Set(["folder:desktop", "folder:downloads", "folder:icloud"]),
    }[pack];
    if (!wantIds) return;
    const pool = [...(state.scanData.folders || []), ...(state.scanData.volumes || [])];
    if (state.scanData.mail && state.scanData.mail.available && !state.scanData.mail.permission_denied) {
      pool.push(state.scanData.mail);
    }
    pool.forEach((it) => {
      if (wantIds.has(it.id)) {
        state.scanSelected.set(`${it.adapter}:${it.source}`, it);
      }
    });
    renderScanResults();
    toast(state.lang === "zh" ? "已按场景勾选推荐源，点击下方「开始整理」即可生效" : "Starter pack checked — click Start Organizing below.");
  }

  /* ==================== SIMPLE MODE: SECURITY WATCH, HEALTH, AI & STORAGE DOCTOR ==================== */

  let latestSecurityScan = null;

  function renderSecurityWatch(sec) {
    latestSecurityScan = sec;
    const zh = state.lang === "zh";
    const ring = $("#security-score-ring");
    const num = $("#security-score-num");
    const verdict = $("#security-verdict");
    const sub = $("#security-verdict-sub");
    const driftBox = $("#security-drift-box");
    const list = $("#security-checks-list");
    if (!list || !ring) return;

    const score = Number(sec.score ?? 100);
    const st = sec.status || "ok";
    ring.className = `security-ring ${st}`;
    if (num) num.textContent = String(score);

    if (verdict) {
      if (st === "ok") verdict.textContent = zh ? "本机外部暴露面安全良好" : "Your Mac Exposure Looks Healthy";
      else if (st === "warn") verdict.textContent = zh ? "发现部分外部暴露项，建议逐项确认" : "Some External Exposure Detected — Worth Reviewing";
      else verdict.textContent = zh ? "发现高风险暴露或未签名自启项，请尽快核查" : "Elevated Intrusion Risk Detected — Inspect Now";
    }
    if (sub) {
      const modeNote = sec.deep_pro_locked
        ? zh
          ? "当前为基础版 3 项快速扫描（激活 Pro 解锁 SSH 公钥、未签名自启项与基线变动告警）。"
          : "Starter 3-point scan (activate Pro for SSH keys, unsigned startup items & baseline drift alerts)."
        : zh
        ? `已完成全部 ${sec.checks?.length || 0} 项只读侵入风险检测 · 上次扫描 ${fmtTime(sec.scanned_at)}`
        : `Completed ${sec.checks?.length || 0} read-only intrusion checks · ${fmtTime(sec.scanned_at)}`;
      sub.textContent = modeNote;
    }

    const drifts = sec.drift_alerts || [];
    if (driftBox) {
      if (drifts.length) {
        driftBox.hidden = false;
        driftBox.innerHTML = `<strong>${zh ? "⚠ 检测到较上次基线的新增变动" : "⚠ New Changes Detected Since Last Baseline"}</strong>` +
          drifts.map((d) => `<div>• ${esc(zh ? d.title_zh : d.title_en)}</div>`).join("");
      } else {
        driftBox.hidden = true;
        driftBox.innerHTML = "";
      }
    }

    list.innerHTML = (sec.checks || [])
      .map((c) => {
        const badgeTxt =
          c.status === "ok" ? (zh ? "安全" : "OK") : c.status === "warn" ? (zh ? "注意" : "WARN") : zh ? "高危" : "ALERT";
        const btnLabel = zh ? c.action_zh || "前往系统设置" : c.action_en || "Open Settings";
        const actBtn = c.action
          ? `<button type="button" class="btn sm" data-sec-setting="${esc(c.action)}">${esc(btnLabel)}</button>`
          : "";
        return `<div class="health-row">
          <div class="health-row-main">
            <div class="health-row-title"><span class="badge ${esc(c.status)}">${esc(badgeTxt)}</span> ${esc(
          zh ? c.title_zh : c.title_en
        )}</div>
            <div class="health-row-detail">${esc(zh ? c.detail_zh : c.detail_en)}</div>
          </div>
          ${actBtn}
        </div>`;
      })
      .join("");

    $$("[data-sec-setting]", list).forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await api("/api/security/open-setting", { method: "POST", body: { target: btn.dataset.secSetting } });
          toast(zh ? "已为您打开对应的 macOS 系统设置面板" : "Opened macOS System Settings pane");
        } catch (err) {
          toast(err.message, true);
        }
      });
    });
  }

  async function loadSecurityWatch() {
    try {
      const sec = await api("/api/security/scan");
      renderSecurityWatch(sec);
    } catch (err) {
      if ($("#security-checks-list")) {
        $("#security-checks-list").innerHTML = `<div class="info-box">${esc(err.message)}</div>`;
      }
    }
  }

  let latestHealthBundle = null;

  function renderHealthBundle(bundle) {
    latestHealthBundle = bundle;
    const { hc, ai, st } = bundle;
    const zh = state.lang === "zh";
    const hList = $("#health-checks-list");
    if (!hList) return;
    hList.innerHTML = (hc.checks || [])
      .map((c) => {
        let actBtn = "";
        if (c.action === "open_fda") actBtn = `<button class="btn sm" data-h-act="open_fda">${zh ? "打开隐私设置" : "Open Privacy Settings"}</button>`;
        else if (c.action === "goto_scan") actBtn = `<button class="btn sm primary" data-h-act="goto_scan">${zh ? "扫描我的电脑" : "Scan My Mac"}</button>`;
        else if (c.action === "storage_doctor") actBtn = `<button class="btn sm" data-h-act="maintain">${zh ? "优化索引" : "Optimize DB"}</button>`;
        const badgeLabel = c.status === "ok" ? (zh ? "正常" : "OK") : c.status === "warn" ? (zh ? "提示" : "WARN") : zh ? "信息" : "INFO";
        return `<div class="health-row">
          <div class="health-row-main">
            <div class="health-row-title"><span class="badge ${esc(c.status)}">${esc(badgeLabel)}</span> ${esc(zh ? c.title_zh || c.title : c.title)}</div>
            <div class="health-row-detail">${esc(zh ? c.detail_zh || c.detail : c.detail)}</div>
          </div>
          ${actBtn}
        </div>`;
      })
      .join("");

    $$("[data-h-act]", hList).forEach((btn) => {
      btn.addEventListener("click", async () => {
        const act = btn.dataset.hAct;
        if (act === "open_fda") {
          await api("/api/discover/open-fda", { method: "POST", body: {} });
          toast(zh ? "已打开 macOS 隐私与安全性 → 完全磁盘访问权限" : "Opened macOS Privacy & Security → Full Disk Access");
        } else if (act === "goto_scan") {
          switchSection("scan");
        } else if (act === "maintain") {
          await api("/api/storage/maintain", { method: "POST", body: {} });
          toast(zh ? "本地索引数据库优化完成" : "SQLite index optimized");
          loadHealthSection();
        }
      });
    });

    const aiList = $("#ai-clients-list");
    aiList.innerHTML = (ai.clients || [])
      .map((c) => {
        const stTxt = c.configured ? (zh ? "已连接" : "Connected") : c.installed ? (zh ? "已检测到" : "Detected") : zh ? "未安装" : "Not Found";
        const btnTxt = c.configured ? (zh ? "断开" : "Disconnect") : zh ? "一键接入" : "Connect";
        return `<div class="health-row">
          <div class="health-row-main">
            <div class="health-row-title">${esc(c.name)} <span class="badge ${c.configured ? "ok" : c.installed ? "info" : ""}">${esc(stTxt)}</span></div>
            <div class="health-row-detail mono simple-hide">${esc(c.config_path)}</div>
          </div>
          <button type="button" class="btn sm ${c.configured ? "danger" : "primary"}" data-ai-id="${esc(c.id)}" data-ai-act="${
          c.configured ? "remove" : "install"
        }">${esc(btnTxt)}</button>
        </div>`;
      })
      .join("");

    $$("[data-ai-id]", aiList).forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          const res = await api("/api/discover/ai-clients/apply", {
            method: "POST",
            body: { client_id: btn.dataset.aiId, action: btn.dataset.aiAct },
          });
          toast(
            res.configured
              ? zh
                ? `已接入 ${btn.dataset.aiId}（原配置已备份为 .dingwatch.bak），重启对应客户端即可生效。`
                : `Connected ${btn.dataset.aiId} (backup saved as .dingwatch.bak). Restart the app to use DingWatch MCP.`
              : zh
              ? `已断开 ${btn.dataset.aiId}。`
              : `Disconnected ${btn.dataset.aiId}.`
          );
          await loadHealthSection();
        } catch (err) {
          toast(err.message, true);
        }
      });
    });

    const dupList = $("#dup-groups-list");
    const dups = st.duplicate_groups || [];
    $("#storage-doctor-summary").textContent = dups.length
      ? zh
        ? `发现 ${dups.length} 组完全相同的重复文件（预计可释放约 ${fmtBytes(st.duplicate_reclaimable_bytes || 0)}）。严格只读，点击「在访达显示」核实处理。`
        : `Found ${dups.length} exact duplicate group(s) (~${fmtBytes(st.duplicate_reclaimable_bytes || 0)} potentially reclaimable). Read-only — click Reveal in Finder to inspect.`
      : zh
      ? "暂未发现完全相同的重复文件。添加更多目录后将自动分析重复与大文件。"
      : "No exact duplicate files found yet. Scan more folders to analyze duplicates and large files.";
    dupList.innerHTML = dups.length
      ? dups
          .map(
            (g) => `<div class="health-row">
              <div class="health-row-main">
                <div class="health-row-title">${esc(g.items[0]?.title || g.sha256_short)} <span class="badge warn">${
              zh ? `${g.count} 份 · 可省 ${fmtBytes(g.reclaimable_bytes)}` : `${g.count} copies · ${fmtBytes(g.reclaimable_bytes)}`
            }</span></div>
                <div class="health-row-detail mono">${g.items.map((m) => esc(m.relative_path || m.title)).join(" | ")}</div>
              </div>
              <button type="button" class="btn sm" data-reveal-id="${esc(g.items[0]?.id || "")}">${zh ? "在访达显示" : "Reveal"}</button>
            </div>`
          )
          .join("")
      : `<div class="info-box">${zh ? "暂未检测到重复文件。" : "No exact duplicates detected."}</div>`;

    const lgList = $("#large-files-list");
    const large = st.largest_files || [];
    lgList.innerHTML = large.length
      ? large
          .slice(0, 8)
          .map(
            (f) => `<div class="health-row">
              <div class="health-row-main">
                <div class="health-row-title">${esc(f.title)} <span class="pill mono">${fmtBytes(f.size)}</span></div>
                <div class="health-row-detail mono">${esc(f.relative_path || f.channel || "")}</div>
              </div>
              <button type="button" class="btn sm" data-reveal-id="${esc(f.id)}">${zh ? "在访达显示" : "Reveal"}</button>
            </div>`
          )
          .join("")
      : `<div class="info-box">${zh ? "暂未索引到大文件。" : "No large files indexed yet."}</div>`;

    $$("[data-reveal-id]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        if (!btn.dataset.revealId) return;
        try {
          await api(`/api/items/${encodeURIComponent(btn.dataset.revealId)}/reveal`, { method: "POST", body: {} });
        } catch (err) {
          toast(err.message, true);
        }
      });
    });

    if (st.disk) updateDiskWidgets(st.disk);
  }

  async function loadHealthSection() {
    const [hc, ai, st] = await Promise.all([
      api("/api/discover/health-check"),
      api("/api/discover/ai-clients"),
      api("/api/discover/storage-insights"),
    ]);
    await loadSecurityWatch();
    renderHealthBundle({ hc, ai, st });
    await loadFilingHistory();
  }

  let latestFilingPlan = null;

  async function loadFilingHistory() {
    const list = $("#organize-history-list");
    if (!list) return;
    try {
      const res = await api("/api/organize/history");
      const batches = res.batches || [];
      list.innerHTML = batches.length
        ? batches
            .map(
              (b) => `<div class="health-row">
                <div class="health-row-main">
                  <div class="health-row-title">${esc(b.id)} <span class="badge ${b.status === "undone" ? "" : "ok"}">${esc(b.status)}</span></div>
                  <div class="health-row-detail mono">${b.moved_count} file(s) · ${fmtBytes(b.total_bytes)} · ${esc(fmtTime(b.created_at))}</div>
                </div>
                ${
                  b.can_undo
                    ? `<button type="button" class="btn sm danger" data-undo-batch="${esc(b.id)}">${
                        state.lang === "zh" ? "一键撤回" : "Undo Batch"
                      }</button>`
                    : ""
                }
              </div>`
            )
            .join("")
        : `<div class="info-box">${state.lang === "zh" ? "暂无归档记录。" : "No filing batches applied yet."}</div>`;
      $$("[data-undo-batch]", list).forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            const out = await api(`/api/organize/undo/${encodeURIComponent(btn.dataset.undoBatch)}`, {
              method: "POST",
              body: {},
            });
            toast(`Restored ${out.restored_count} file(s)${out.conflict_count ? ` (${out.conflict_count} conflict skipped)` : ""}`);
            await loadFilingHistory();
          } catch (err) {
            toast(err.message, true);
          }
        });
      });
    } catch {
      list.innerHTML = "";
    }
  }

  function renderFilingPlan(plan) {
    latestFilingPlan = plan;
    const zh = state.lang === "zh";
    const summary = $("#organize-plan-summary");
    const list = $("#organize-plan-list");
    const applyBtn = $("#btn-organize-apply");
    if (!list || !summary) return;
    const moves = plan.moves || [];
    summary.textContent = moves.length
      ? zh
        ? `已就绪 ${moves.length} 个文件待归档（${fmtBytes(plan.total_bytes || 0)}）→ ${plan.dest_root} · 已安全跳过 ${plan.skipped_count || 0} 项。`
        : `${moves.length} file(s) ready to organize (${fmtBytes(plan.total_bytes || 0)}) → ${plan.dest_root} · ${plan.skipped_count || 0} skipped safely.`
      : zh
      ? `桌面与下载目录已很整洁，暂无待归档文件（已跳过 ${plan.skipped_count || 0} 项）。`
      : `Desktop & Downloads look tidy — 0 files queued to move (${plan.skipped_count || 0} skipped).`;
    if (applyBtn) applyBtn.disabled = moves.length === 0;
    list.innerHTML = moves
      .slice(0, 60)
      .map(
        (m, idx) => `<div class="health-row">
          <input type="checkbox" class="org-move-cb" data-idx="${idx}" checked aria-label="Select move">
          <div class="health-row-main">
            <div class="health-row-title">${esc(m.filename)} <span class="badge info">${esc(m.bucket_label)}</span>${
          m.stale_installer_hint ? ` <span class="badge warn">${zh ? "超30天安装包" : "&gt;30d installer"}</span>` : ""
        }</div>
            <div class="health-row-detail mono">${esc(m.src)} → ${esc(m.dst)}</div>
          </div>
          <span class="pill mono">${fmtBytes(m.size)}</span>
        </div>`
      )
      .join("");
  }

  /* ==================== OVERVIEW & INBOX ==================== */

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
      : '<span class="hint">No items indexed yet. Use Quick Scan Wizard or drop a file into Inbox.</span>';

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
              <td>${esc(r.error || "—")}</td>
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

  function isLikelyImage(it) {
    const name = String(it.relative_path || it.title || "").toLowerCase();
    return /\.(png|jpe?g|webp|gif|heic)$/.test(name) && Boolean(it.object_path);
  }

  function renderInboxList() {
    const listEl = $("#inbox-list");
    $("#inbox-count").textContent = `${state.items.length} / ${state.totalItems}`;
    const pager = $("#inbox-pager");
    if (pager) pager.hidden = state.items.length >= state.totalItems;

    if (!state.items.length) {
      listEl.className = "inbox-list";
      listEl.innerHTML = `<div class="empty-state">
        <p>${state.lang === "zh" ? "还没有索引到任何内容。" : "Nothing indexed yet."}</p>
        <button type="button" class="btn primary mt-12" id="btn-inline-scan">${
          state.lang === "zh" ? "一键扫描我的电脑 →" : "Scan My Mac in 1 Click →"
        }</button>
      </div>`;
      $("#btn-inline-scan")?.addEventListener("click", () => switchSection("scan"));
      $("#inbox-detail").innerHTML = `<div class="empty-state">${esc(t("detail_empty"))}</div>`;
      return;
    }

    if (state.inboxView === "gallery") {
      listEl.className = "gallery-grid";
      listEl.innerHTML = state.items
        .map((it) => {
          const thumb = isLikelyImage(it)
            ? `<img class="gallery-thumb" src="/api/items/${esc(it.id)}/blob" alt="${esc(it.title)}" loading="lazy">`
            : `<div class="gallery-placeholder">${esc(it.item_kind || it.adapter)}</div>`;
          return `<div class="gallery-card ${it.id === state.selectedItemId ? "active" : ""}" data-id="${esc(it.id)}">
            ${thumb}
            <div class="gallery-caption" title="${esc(it.title)}">${it.starred ? "★ " : ""}${esc(it.title)}</div>
          </div>`;
        })
        .join("");
      $$(".gallery-card", listEl).forEach((card) => {
        card.addEventListener("click", () => selectItem(card.dataset.id));
      });
      return;
    }

    listEl.className = "inbox-list";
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
    $$(".inbox-row, .gallery-card").forEach((r) => r.classList.toggle("active", r.dataset.id === id));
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
          <div class="input-with-btn">
            <input type="text" id="m-w-source" placeholder="~/Documents/Specs or https://example.com/feed.xml">
            <button class="btn sm" type="button" id="m-w-pick">Choose…</button>
          </div>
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
    $("#m-w-pick")?.addEventListener("click", async () => {
      try {
        const res = await api("/api/discover/pick-folder", { method: "POST", body: { prompt: "Select folder to watch" } });
        if (!res.cancelled && res.path) {
          $("#m-w-source").value = res.path;
          if (!$("#m-w-name").value.trim()) $("#m-w-name").value = res.path.split("/").pop() || "Folder";
        }
      } catch (err) {
        toast(err.message, true);
      }
    });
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
              <td>${esc(w.collection_name || "—")}</td>
              <td>${esc(w.schedule_type || "manual")}${w.schedule_type === "interval" ? ` (${w.interval_minutes}m)` : ""}</td>
              <td><span class="badge ${w.health === "healthy" ? "ok" : w.health === "error" ? "err" : w.enabled ? "info" : "warn"}">${esc(
              w.enabled ? w.health || w.last_status || "idle" : "paused"
            )}</span></td>
              <td class="btn-group">
                <button class="btn sm" data-run="${esc(w.id)}">Run</button>
                <button class="btn sm" data-toggle="${esc(w.id)}" data-enabled="${w.enabled ? "1" : "0"}">${w.enabled ? "Pause" : "Enable"}</button>
                <button class="btn sm danger" data-del="${esc(w.id)}">Delete</button>
              </td>
            </tr>`
          )
          .join("")
      : '<tr><td colspan="7" class="empty">No watchers configured yet. Use Quick Scan Wizard or + New Watcher.</td></tr>';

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
        const nextEnabled = b.dataset.enabled !== "1";
        await api(`/api/watchers/${encodeURIComponent(b.dataset.toggle)}`, { method: "PATCH", body: { enabled: nextEnabled } });
        toast(nextEnabled ? "Watcher enabled" : "Watcher paused");
        await loadWatchers();
      })
    );
    $$("[data-del]", tbody).forEach((b) =>
      b.addEventListener("click", async () => {
        if (!confirm("Delete this watcher? Existing indexed items stay in your local database.")) return;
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
              <td>${(c.tags || []).map((t) => `<span class="pill">${esc(t)}</span>`).join(" ") || "—"}</td>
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
              <td>${esc(r.error || "—")}</td>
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
    $("#set-kpi-edition").textContent = ed === "community" ? "STARTER" : ed.toUpperCase();
    $("#set-kpi-edition-sub").textContent = s.edition?.license?.bundle
      ? "DingKit Bundle (DK2)"
      : ed === "team"
      ? "DingWatch Team (DW2)"
      : ed === "pro"
      ? "DingWatch Pro (DW2)"
      : "Level 1 · Free / MIT";
    if ($("#tiers-active-badge")) {
      $("#tiers-active-badge").textContent = ed === "community" ? "STARTER" : ed.toUpperCase();
    }
    $$("#edition-tiers-grid .preset-card").forEach((card) => {
      card.classList.toggle("active", card.dataset.tier === ed);
    });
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
    $("#setting-data-root").textContent = s.data_root || "—";
    $("#setting-objects-dir").textContent = s.objects_dir || "—";
    $("#setting-backups-dir").textContent = s.backups_dir || "—";
    $("#settings-privacy").innerHTML = (s.privacy_principles || []).map((p) => `<li>${esc(p)}</li>`).join("");

  }


  function bindKeyboardShortcuts() {
    document.addEventListener("keydown", (ev) => {
      if (state.section !== "inbox" || $("#modal")?.open) return;
      const tag = (ev.target?.tagName || "").toUpperCase();
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || ev.metaKey || ev.ctrlKey || ev.altKey) return;
      if (!state.items.length) return;
      const curIdx = state.items.findIndex((x) => x.id === state.selectedItemId);
      if (ev.key === "j") {
        ev.preventDefault();
        selectItem(state.items[Math.min(state.items.length - 1, curIdx < 0 ? 0 : curIdx + 1)].id);
      } else if (ev.key === "k") {
        ev.preventDefault();
        selectItem(state.items[Math.max(0, curIdx <= 0 ? 0 : curIdx - 1)].id);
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

    // Topbar Mode & Language toggles
    $("#mode-simple")?.addEventListener("click", () => applyMode("simple"));
    $("#mode-expert")?.addEventListener("click", () => applyMode("expert"));
    $("#lang-en")?.addEventListener("click", () => applyLanguage("en"));
    $("#lang-zh")?.addEventListener("click", () => applyLanguage("zh"));

    // View List / Gallery toggle
    $("#view-list")?.addEventListener("click", () => {
      state.inboxView = "list";
      $("#view-list").classList.add("active");
      $("#view-gallery").classList.remove("active");
      renderInboxList();
    });
    $("#view-gallery")?.addEventListener("click", () => {
      state.inboxView = "gallery";
      $("#view-gallery").classList.add("active");
      $("#view-list").classList.remove("active");
      renderInboxList();
    });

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

    // Scan Wizard buttons
    $("#btn-scan-now")?.addEventListener("click", () => loadScanWizard(true));
    $("#btn-empty-goto-scan")?.addEventListener("click", () => switchSection("scan"));
    $$("[data-preset-pack]").forEach((btn) =>
      btn.addEventListener("click", () => applyStarterPack(btn.dataset.presetPack))
    );
    $("#btn-scan-pick-folder")?.addEventListener("click", async () => {
      try {
        const res = await api("/api/discover/pick-folder", { method: "POST", body: { prompt: "Select a folder to organize" } });
        if (!res.cancelled && res.path) {
          const custom = {
            id: `custom:${res.path}`,
            label: res.path.split("/").pop() || res.path,
            description: res.path,
            adapter: "local_dir",
            source: res.path,
            pro_only: false,
          };
          if (!state.scanData) state.scanData = { folders: [], volumes: [], cloud_drives: [], ssh_hosts: [] };
          state.scanData.folders.unshift(custom);
          state.scanSelected.set(`local_dir:${res.path}`, custom);
          renderScanResults();
          toast(`Added "${custom.label}" — click Start Organizing to index.`);
        }
      } catch (err) {
        toast(err.message, true);
      }
    });

    $("#btn-rss-sniff")?.addEventListener("click", async () => {
      const url = $("#rss-sniff-url").value.trim();
      if (!url) return;
      const box = $("#rss-sniff-results");
      box.innerHTML = '<div class="info-box">Detecting RSS/Atom feeds…</div>';
      try {
        const res = await api("/api/discover/rss", { method: "POST", body: { url } });
        const feeds = res.feeds || [];
        if (!feeds.length) {
          box.innerHTML = `<div class="source-card">
            <div class="source-card-body">
              <div class="source-card-title">${esc(res.url)}</div>
              <div class="source-card-desc">No RSS feed tag found — you can still track this page as an HTTP snapshot.</div>
              <button type="button" class="btn sm primary mt-8" data-add-feed="${esc(res.url)}" data-feed-title="${esc(res.url)}">Track Page Snapshot</button>
            </div>
          </div>`;
        } else {
          box.innerHTML = feeds
            .map(
              (f) => `<div class="source-card">
                <div class="source-card-body">
                  <div class="source-card-title">${esc(f.title)}</div>
                  <div class="source-card-desc mono">${esc(f.url)}</div>
                  <button type="button" class="btn sm primary mt-8" data-add-feed="${esc(f.url)}" data-feed-title="${esc(f.title)}">Subscribe</button>
                </div>
              </div>`
            )
            .join("");
        }
        $$("[data-add-feed]", box).forEach((b) => {
          b.addEventListener("click", async () => {
            try {
              const r = await api("/api/discover/apply", {
                method: "POST",
                body: { sources: [{ adapter: "http", source: b.dataset.addFeed, label: b.dataset.feedTitle }], run_now: true },
              });
              toast(`Subscribed & indexed +${r.added_items || 0} item(s)`);
            } catch (err) {
              toast(err.message, true);
            }
          });
        });
      } catch (err) {
        box.innerHTML = `<div class="info-box">${esc(err.message)}</div>`;
      }
    });

    $("#btn-scan-apply")?.addEventListener("click", async () => {
      const btn = $("#btn-scan-apply");
      btn.disabled = true;
      try {
        const sources = Array.from(state.scanSelected.values());
        const res = await api("/api/discover/apply", { method: "POST", body: { sources, run_now: true } });
        toast(`Enabled ${res.created_count + res.reused_count} source(s), indexed +${res.added_items || 0} item(s)!`);
        state.scanSelected.clear();
        state.scanData = null;
        switchSection("inbox");
      } catch (err) {
        if (err.status !== 402) toast(err.message, true);
        btn.disabled = false;
      }
    });

    // Health section buttons
    $("#btn-health-refresh")?.addEventListener("click", loadHealthSection);
    $("#btn-quick-backup")?.addEventListener("click", async () => {
      try {
        const res = await api("/api/backups", { method: "POST", body: { collection_id: "all" } });
        toast(`Verified local backup created (${res.status})`);
        loadHealthSection();
      } catch (err) {
        toast(err.message, true);
      }
    });

    // Pick backup folder button
    $("#btn-pick-backup-dir")?.addEventListener("click", async () => {
      try {
        const res = await api("/api/discover/pick-folder", { method: "POST", body: { prompt: "Select backup destination folder" } });
        if (!res.cancelled && res.path) $("#backup-target").value = res.path;
      } catch (err) {
        toast(err.message, true);
      }
    });

    // Core Inbox / Watchers / Spaces / Backups / Settings events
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
      const tag = prompt("Tag to add:");
      if (tag && tag.trim()) bulkDo("add_tag", tag.trim());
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


    $("#btn-check-updates")?.addEventListener("click", () => runManualUpdateCheck());

    $("#btn-security-rescan")?.addEventListener("click", async () => {
      await loadSecurityWatch();
      toast(state.lang === "zh" ? "外部侵入风险扫描已完成" : "Exposure & intrusion scan refreshed");
    });

    $("#btn-organize-preview")?.addEventListener("click", async () => {
      try {
        const plan = await api("/api/organize/plan", { method: "POST", body: { min_age_minutes: 10, use_ocr_hints: true } });
        renderFilingPlan(plan);
      } catch (err) {
        toast(err.message, true);
      }
    });

    $("#btn-organize-apply")?.addEventListener("click", async () => {
      if (!latestFilingPlan || !(latestFilingPlan.moves || []).length) return;
      const checked = $$(".org-move-cb:checked")
        .map((cb) => latestFilingPlan.moves[Number(cb.dataset.idx)])
        .filter(Boolean);
      if (!checked.length) {
        toast("Select at least one file move", true);
        return;
      }
      try {
        const res = await api("/api/organize/apply", {
          method: "POST",
          body: { moves: checked, dest_root: latestFilingPlan.dest_root },
        });
        toast(`Organized ${res.moved_count} file(s). Batch ${res.batch_id} can be undone in 1 click.`);
        $("#organize-plan-list").innerHTML = "";
        $("#btn-organize-apply").disabled = true;
        await loadFilingHistory();
      } catch (err) {
        toast(err.message, true);
      }
    });
  }

  let updateCheckBusy = false;

  async function copyUpdateCmd(text, btn) {
    try {
      await navigator.clipboard.writeText(text);
    } catch (_) {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
    }
    const orig = btn.textContent;
    btn.textContent = t("upd_copied");
    btn.disabled = true;
    setTimeout(() => {
      btn.textContent = orig;
      btn.disabled = false;
    }, 1800);
  }

  function renderUpdateModal(res, errMsg) {
    const body = document.createElement("div");
    body.className = "update-modal-content";

    const privacy = document.createElement("p");
    privacy.className = "update-privacy-note";
    privacy.textContent = t("upd_privacy_note");

    if (errMsg) {
      const box = document.createElement("div");
      box.className = "update-error-box";
      const strong = document.createElement("strong");
      strong.textContent = t("upd_title_error");
      const detail = document.createElement("p");
      detail.textContent = errMsg;
      box.append(strong, detail);
      body.append(box, privacy);
      openModal(t("upd_title_error"), "", [
        { label: t("upd_retry"), primary: true, onClick: (dlg) => { dlg.close(); setTimeout(() => runManualUpdateCheck(), 0); } },
        { label: t("upd_close"), onClick: () => {} },
      ]);
      $("#modal-body").replaceChildren(body);
      return;
    }

    const isNew = Boolean(res.update_available);
    const meta = document.createElement("div");
    meta.className = "update-version-row";
    const badge = document.createElement("span");
    badge.className = isNew ? "badge info" : "badge ok";
    badge.textContent = isNew ? `v${res.current} → v${res.latest}` : `v${res.current}`;
    meta.appendChild(badge);
    if (res.published_at) {
      const pub = document.createElement("span");
      pub.className = "update-pub-date";
      pub.textContent = `${t("upd_published")}: ${String(res.published_at).slice(0, 10)}`;
      meta.appendChild(pub);
    }
    body.appendChild(meta);

    const notesLabel = document.createElement("div");
    notesLabel.className = "update-section-label";
    notesLabel.textContent = t("upd_notes_label");
    const notesPre = document.createElement("pre");
    notesPre.className = "update-notes-box";
    notesPre.textContent = (res.notes || "").trim() || t("upd_no_notes");
    body.append(notesLabel, notesPre);

    const cmds = [res.brew_cmd, res.pip_cmd].filter(Boolean);
    if (cmds.length) {
      const cmdLabel = document.createElement("div");
      cmdLabel.className = "update-section-label";
      cmdLabel.textContent = t("upd_cmd_label");
      body.appendChild(cmdLabel);
      cmds.forEach((cmd) => {
        const row = document.createElement("div");
        row.className = "update-cmd-row";
        const code = document.createElement("code");
        code.textContent = cmd;
        const copyBtn = document.createElement("button");
        copyBtn.type = "button";
        copyBtn.className = "btn sm";
        copyBtn.textContent = t("upd_copy");
        copyBtn.addEventListener("click", () => copyUpdateCmd(cmd, copyBtn));
        row.append(code, copyBtn);
        body.appendChild(row);
      });
    }
    body.appendChild(privacy);

    const actions = [];
    if (res.release_url) {
      actions.push({
        label: t("upd_open_release"),
        primary: isNew,
        onClick: () => {
          window.open(res.release_url, "_blank", "noopener,noreferrer");
        },
      });
    }
    actions.push({ label: t("upd_close"), onClick: () => {} });
    openModal(isNew ? `${t("upd_title_new")} v${res.latest}` : t("upd_title_latest"), "", actions);
    $("#modal-body").replaceChildren(body);
  }

  async function runManualUpdateCheck() {
    if (updateCheckBusy) return;
    const btn = $("#btn-check-updates");
    updateCheckBusy = true;
    if (btn) {
      btn.disabled = true;
      btn.textContent = t("btn_checking_updates");
    }
    try {
      const res = await api("/api/updates/check", { method: "POST", body: {} });
      renderUpdateModal(res, null);
    } catch (err) {
      renderUpdateModal(null, err.message || "Network error");
    } finally {
      updateCheckBusy = false;
      if (btn) {
        btn.disabled = false;
        btn.textContent = t("btn_check_updates");
      }
    }
  }

  document.addEventListener("DOMContentLoaded", async () => {
    bindEvents();
    applyLanguage(state.lang);
    try {
      await initSession();
      const ov = await api("/api/overview");
      updateDiskWidgets(ov.disk);
      await loadCollectionsSelects();
      applyMode(state.uiMode);
      const hashSec = (window.location.hash || "").replace(/^#/, "").trim();
      if (hashSec && $(`#section-${hashSec}`)) {
        switchSection(hashSec);
      } else if (state.uiMode === "simple" && Number(ov.items || 0) === 0 && Number(ov.watchers || 0) === 0) {
        switchSection("scan");
      }
      window.addEventListener("hashchange", () => {
        const nextSec = (window.location.hash || "").replace(/^#/, "").trim();
        if (nextSec && $(`#section-${nextSec}`)) switchSection(nextSec);
      });
    } catch (err) {
      toast(err.message, true);
    }
  });
})();
