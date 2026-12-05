/* Muse 全能参考工作台 — local-first browser client. */
(() => {
"use strict";

const KEY_STORE = "muse2api_key";
const DB_NAME = "muse_studio";
const DB_VERSION = 1;
const MAX_REFS = 10;
const MAX_ONE_BYTES = 40 * 1024 * 1024;
const MAX_TOTAL_BYTES = 100 * 1024 * 1024;
const ACTIVE_STATES = new Set(["queued", "processing", "poll_error"]);
const COMPLETE_STATES = new Set(["completed", "succeeded"]);

const ROLES = {
  first: "首帧 / 起幅",
  character: "角色 / 主体",
  scene: "场景 / 空间",
  style: "风格 / 色彩",
  motion: "运镜 / 节奏",
  audio: "声音 / 音色",
  script: "剧本 / 分镜",
  other: "其他参考"
};

const ROLE_SENTENCE = {
  first: "作为首帧/起幅：第一帧构图、姿态、场景关系与它一致，不要重新设计开场",
  character: "锁定角色/主体：脸型、发型、肤色、服装、配饰和体型保持一致",
  scene: "作为场景/空间参考：保持空间布局、材质、道具与相对位置",
  style: "作为风格圣经：统一色彩、光影、材质、镜头质感和后期",
  motion: "作为运镜/节奏参考：参考机位运动、动作速度、剪辑点和转场",
  audio: "作为声音/音色参考：参考音色、语速、情绪、环境声与音乐氛围",
  script: "作为剧本/分镜依据：按其中台词、动作和镜头顺序执行",
  other: "作为补充参考"
};

const KIND_LABEL = { image: "图片", video: "视频", audio: "音频", document: "文档" };
const KIND_TOKEN = { image: "图", video: "视频", audio: "音频", document: "文档" };
const KIND_ICON = { image: "◈", video: "▶", audio: "♫", document: "▤" };

const FIELD_MAP = {
  fSubject: "subject",
  fAction: "action",
  fCamera: "camera",
  fLight: "light",
  fStyle: "style",
  fAudio: "audio",
  fNegative: "negative"
};

const $ = (id) => document.getElementById(id);
const now = () => new Date().toISOString();
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (ch) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
}[ch]));
const uid = () => {
  if (globalThis.crypto && typeof crypto.randomUUID === "function") return crypto.randomUUID();
  return "id-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 10);
};

const S = {
  db: null,
  memory: { projects: [], refs: [], jobs: [], meta: [] },
  projects: [],
  refs: [],
  jobs: [],
  project: null,
  shot: null,
  apiKey: localStorage.getItem(KEY_STORE) || "",
  authOK: false,
  svcOK: false,
  busy: false,
  addScope: "shot",
  objectUrls: [],
  previewUrl: null,
  dragRefId: null,
  saveTimer: null,
  polling: new Set(),
  promptLibrary: [],
  libSelected: null
};

/* IndexedDB --------------------------------------------------------------- */

function openDB() {
  return new Promise((resolve, reject) => {
    if (!("indexedDB" in window)) {
      reject(new Error("IndexedDB unavailable"));
      return;
    }
    const req = indexedDB.open(DB_NAME, DB_VERSION);
    req.onupgradeneeded = () => {
      const db = req.result;
      if (!db.objectStoreNames.contains("projects")) db.createObjectStore("projects", { keyPath: "id" });
      if (!db.objectStoreNames.contains("refs")) {
        const refs = db.createObjectStore("refs", { keyPath: "id" });
        refs.createIndex("project", "projectId", { unique: false });
      }
      if (!db.objectStoreNames.contains("jobs")) {
        const jobs = db.createObjectStore("jobs", { keyPath: "taskId" });
        jobs.createIndex("project", "projectId", { unique: false });
      }
      if (!db.objectStoreNames.contains("meta")) db.createObjectStore("meta", { keyPath: "key" });
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error || new Error("IndexedDB open failed"));
  });
}

function requestP(req) {
  return new Promise((resolve, reject) => {
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error || new Error("IndexedDB request failed"));
  });
}

function memoryKey(storeName, record) {
  if (storeName === "jobs") return record.taskId;
  if (storeName === "meta") return record.key;
  return record.id;
}

async function storeAll(storeName) {
  if (!S.db) return S.memory[storeName].slice();
  return requestP(S.db.transaction(storeName, "readonly").objectStore(storeName).getAll());
}

async function storeGet(storeName, key) {
  if (!S.db) return S.memory[storeName].find((record) => memoryKey(storeName, record) === key);
  return requestP(S.db.transaction(storeName, "readonly").objectStore(storeName).get(key));
}

async function storePut(storeName, record) {
  if (!S.db) {
    const key = memoryKey(storeName, record);
    const list = S.memory[storeName];
    const index = list.findIndex((item) => memoryKey(storeName, item) === key);
    if (index >= 0) list[index] = record;
    else list.push(record);
    return;
  }
  const tx = S.db.transaction(storeName, "readwrite");
  tx.objectStore(storeName).put(record);
  await new Promise((resolve, reject) => {
    tx.oncomplete = resolve;
    tx.onerror = () => reject(tx.error || new Error("IndexedDB write failed"));
    tx.onabort = () => reject(tx.error || new Error("IndexedDB write aborted"));
  });
}

async function storeDelete(storeName, key) {
  if (!S.db) {
    S.memory[storeName] = S.memory[storeName].filter((record) => memoryKey(storeName, record) !== key);
    return;
  }
  const tx = S.db.transaction(storeName, "readwrite");
  tx.objectStore(storeName).delete(key);
  await new Promise((resolve, reject) => {
    tx.oncomplete = resolve;
    tx.onerror = () => reject(tx.error || new Error("IndexedDB delete failed"));
  });
}

/* Data model -------------------------------------------------------------- */

function emptyFields() {
  return { subject: "", action: "", camera: "", light: "", style: "", audio: "", negative: "" };
}

function newShot(index) {
  return {
    id: uid(),
    title: `镜头 ${String(index + 1).padStart(2, "0")}`,
    fields: emptyFields(),
    settings: { duration: 5, size: "16:9" },
    locks: { character: true, style: true, motion: false, audio: false },
    promptMode: "auto",
    finalPrompt: "",
    createdAt: now(),
    updatedAt: now()
  };
}

function newProject(title) {
  const timestamp = now();
  return {
    id: uid(),
    title: title || "未命名项目",
    createdAt: timestamp,
    updatedAt: timestamp,
    shots: [newShot(0)]
  };
}

function ensureShot(shot) {
  shot.fields = Object.assign(emptyFields(), shot.fields || {});
  shot.settings = Object.assign({ duration: 5, size: "16:9" }, shot.settings || {});
  shot.locks = Object.assign({ character: true, style: true, motion: false, audio: false }, shot.locks || {});
  shot.promptMode = shot.promptMode === "manual" ? "manual" : "auto";
  shot.finalPrompt = typeof shot.finalPrompt === "string" ? shot.finalPrompt : "";
  return shot;
}

function ensureProject(project) {
  project.shots = Array.isArray(project.shots) && project.shots.length ? project.shots : [newShot(0)];
  project.shots.forEach(ensureShot);
  project.title = project.title || "未命名项目";
  project.createdAt = project.createdAt || now();
  project.updatedAt = project.updatedAt || project.createdAt;
  return project;
}

function activeShot() {
  if (!S.project) return null;
  return S.project.shots.find((shot) => shot.id === S.shot?.id) || S.project.shots[0] || null;
}

function shotIndex(shot) {
  return Math.max(0, (S.project?.shots || []).findIndex((item) => item.id === shot?.id));
}

function refsForShot(shot) {
  if (!S.project) return { anchors: [], local: [], all: [] };
  const all = S.refs.filter((ref) => ref.projectId === S.project.id);
  const anchors = all.filter((ref) => !ref.shotId).sort((a, b) => (a.order || 0) - (b.order || 0));
  const local = all.filter((ref) => ref.shotId === shot?.id).sort((a, b) => (a.order || 0) - (b.order || 0));
  return { anchors, local, all: [...anchors, ...local] };
}

function orderedRefs() {
  return refsForShot(activeShot()).all;
}

function jobsForShot(shot) {
  if (!S.project || !shot) return [];
  return S.jobs
    .filter((job) => job.projectId === S.project.id && job.shotId === shot.id)
    .sort((a, b) => String(b.createdAt).localeCompare(String(a.createdAt)));
}

function hasActiveJob(shotId) {
  return S.jobs.some((job) => job.shotId === shotId && ACTIVE_STATES.has(job.status));
}

/* Boot / storage ---------------------------------------------------------- */

async function init() {
  bindEvents();
  const urlKey = new URLSearchParams(location.search).get("key");
  if (urlKey) {
    S.apiKey = urlKey;
    localStorage.setItem(KEY_STORE, urlKey);
    history.replaceState({}, "", location.pathname + location.hash);
  }
  try {
    S.db = await openDB();
  } catch (error) {
    console.warn("IndexedDB unavailable; using temporary memory store.", error);
    toast("本机存储不可用，当前工作台以临时模式运行", "warn");
  }
  await loadWorkspace();
  renderAll();
  checkService();
  loadPromptLibrary();
  setInterval(checkService, 30000);
  setTimeout(pollActiveJobs, 1200);
}

async function loadWorkspace() {
  S.projects = await storeAll("projects");
  S.refs = await storeAll("refs");
  S.jobs = await storeAll("jobs");
  if (!S.projects.length) {
    const project = newProject("我的第一支 Muse 短片");
    S.projects.push(project);
    await storePut("projects", project);
  }
  const activeProjectId = (await storeGet("meta", "activeProjectId"))?.value;
  const activeShotId = (await storeGet("meta", "activeShotId"))?.value;
  S.project = S.projects.find((project) => project.id === activeProjectId) || S.projects[0];
  ensureProject(S.project);
  S.shot = S.project.shots.find((shot) => shot.id === activeShotId) || S.project.shots[0];
  ensureShot(S.shot);
}

function setSaveState(text, kind) {
  const node = $("saveState");
  node.textContent = text;
  node.classList.remove("saving", "error");
  if (kind) node.classList.add(kind);
}

function scheduleSave() {
  setSaveState("保存中…", "saving");
  clearTimeout(S.saveTimer);
  S.saveTimer = setTimeout(() => {
    commitProject().catch((error) => {
      console.error(error);
      setSaveState("保存失败", "error");
      toast("保存失败：" + error.message, "bad");
    });
  }, 220);
}

async function commitProject() {
  if (!S.project) return;
  S.project.updatedAt = now();
  const index = S.projects.findIndex((project) => project.id === S.project.id);
  if (index >= 0) S.projects[index] = S.project;
  await storePut("projects", S.project);
  await storePut("meta", { key: "activeProjectId", value: S.project.id });
  if (S.shot) await storePut("meta", { key: "activeShotId", value: S.shot.id });
  setSaveState("已保存");
}

/* Service / API ----------------------------------------------------------- */

function extractError(data, text, status) {
  if (data) {
    if (typeof data.detail === "string") return data.detail;
    if (Array.isArray(data.detail)) return data.detail.map((item) => item.msg || "Invalid value").join("; ");
    if (typeof data.message === "string") return data.message;
    if (data.error) return typeof data.error === "string" ? data.error : (data.error.message || JSON.stringify(data.error));
  }
  if (text) return text.slice(0, 600);
  return `HTTP ${status}`;
}

async function api(path, options = {}) {
  const headers = Object.assign({}, options.headers || {});
  if (S.apiKey) headers.Authorization = "Bearer " + S.apiKey;
  if (options.body && !(options.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }
  const response = await fetch(path, Object.assign({}, options, { headers }));
  const text = await response.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch (error) { data = null; }
  if (!response.ok) {
    if (response.status === 401) setAuth(false);
    throw new Error(extractError(data, text, response.status));
  }
  return data;
}

function setService(ok) {
  S.svcOK = ok;
  const pill = $("svcPill");
  pill.classList.remove("on", "warn", "bad");
  pill.classList.add(ok ? "on" : "bad");
  $("svcText").textContent = ok ? "MUSE2API 在线" : "服务离线";
  renderPreflight();
}

function setAuth(ok) {
  S.authOK = ok;
  const pill = $("authPill");
  pill.classList.remove("on", "warn", "bad");
  if (ok) {
    pill.classList.add("on");
    $("authText").textContent = "Key 已验证";
  } else if (S.apiKey) {
    pill.classList.add("warn");
    $("authText").textContent = "Key 未验证";
  } else {
    pill.classList.add("bad");
    $("authText").textContent = "Key 未设置";
  }
  renderPreflight();
}

async function checkService() {
  let healthOK = false;
  try {
    const response = await fetch("/healthz", { cache: "no-store" });
    healthOK = response.ok;
  } catch (error) {
    healthOK = false;
  }
  setService(healthOK);
  if (!S.apiKey) {
    setAuth(false);
    return;
  }
  if (!healthOK) {
    setAuth(false);
    return;
  }
  try {
    await api("/v1/models");
    setAuth(true);
  } catch (error) {
    setAuth(false);
  }
}

/* Rendering: shell -------------------------------------------------------- */

function renderAll() {
  renderProjectName();
  renderShotList();
  renderShotFields();
  renderSettings();
  renderRefs();
  renderJobs();
  renderPreflight();
  setAuth(Boolean(S.authOK));
}

function renderProjectName() {
  $("projectName").textContent = S.project?.title || "未命名项目";
}

function shotRunState(shot) {
  const jobs = jobsForShot(shot);
  if (jobs.some((job) => ACTIVE_STATES.has(job.status))) return "running";
  const latest = jobs[0];
  if (latest?.status === "failed") return "failed";
  if (latest && COMPLETE_STATES.has(latest.status)) return "done";
  return "";
}

function renderShotList() {
  const list = $("shotList");
  list.innerHTML = "";
  if (!S.project) return;
  S.project.shots.forEach((shot, index) => {
    ensureShot(shot);
    const state = shotRunState(shot);
    const button = document.createElement("button");
    button.type = "button";
    button.className = "shot-item" + (shot.id === S.shot?.id ? " active" : "");
    button.dataset.shotId = shot.id;
    const summary = shot.fields.subject || shot.fields.action || "尚未填写镜头设计";
    button.innerHTML = `
      <span class="shot-number">${String(index + 1).padStart(2, "0")}</span>
      <span class="shot-copy"><strong>${esc(shot.title || "镜头")}</strong><span>${esc(summary)}</span></span>
      <span class="shot-status ${state}"></span>`;
    button.addEventListener("click", () => selectShot(shot.id));
    list.appendChild(button);
  });
}

function renderShotFields() {
  if (!S.shot) return;
  const shot = ensureShot(S.shot);
  for (const [id, key] of Object.entries(FIELD_MAP)) {
    const node = $(id);
    if (node) node.value = shot.fields[key] || "";
  }
  $("lockCharacter").checked = Boolean(shot.locks.character);
  $("lockStyle").checked = Boolean(shot.locks.style);
  $("lockMotion").checked = Boolean(shot.locks.motion);
  $("lockAudio").checked = Boolean(shot.locks.audio);
  $("shotTitle").value = shot.title || "镜头";
  $("shotIndex").textContent = `SHOT ${String(shotIndex(shot) + 1).padStart(2, "0")}`;
  $("finalPrompt").value = shot.finalPrompt || "";
  $("promptMode").textContent = shot.promptMode === "manual" ? "手动编辑" : "自动合成";
  updatePromptCount();
}

function updatePromptCount() {
  const value = $("finalPrompt").value || "";
  $("promptCount").textContent = `${value.length} 字`;
}

function renderSettings() {
  if (!S.shot) return;
  const settings = ensureShot(S.shot).settings;
  $("durationSeg").querySelectorAll("button").forEach((button) => {
    button.classList.toggle("active", Number(button.dataset.value) === Number(settings.duration));
  });
  $("sizeSeg").querySelectorAll("button").forEach((button) => {
    button.classList.toggle("active", button.dataset.value === settings.size);
  });
  renderPreflight();
}

function renderRefBudget() {
  const refs = orderedRefs();
  const bytes = refs.reduce((sum, ref) => sum + Number(ref.size || 0), 0);
  const node = $("refBudget");
  node.textContent = `${refs.length} / ${MAX_REFS} · ${formatBytes(bytes)}`;
  node.classList.toggle("over", refs.length > MAX_REFS || bytes > MAX_TOTAL_BYTES);
  $("shotRefNote").textContent = `${refsForShot(activeShot()).local.length} 个`;
}

function tokenForRefs(refs) {
  const counts = { image: 0, video: 0, audio: 0, document: 0 };
  const map = new Map();
  refs.forEach((ref) => {
    const kind = ref.kind || "document";
    counts[kind] += 1;
    map.set(ref.id, `[${KIND_TOKEN[kind]}${counts[kind]}]`);
  });
  return map;
}

function renderRefs() {
  S.objectUrls.forEach((url) => URL.revokeObjectURL(url));
  S.objectUrls = [];
  if (!S.shot) return;
  const groups = refsForShot(activeShot());
  const tokens = tokenForRefs(groups.all);
  renderRefGroup($("anchorList"), groups.anchors, tokens, "anchor");
  renderRefGroup($("refList"), groups.local, tokens, "shot");
  renderRefBudget();
}

function renderRefGroup(container, refs, tokens, scope) {
  container.innerHTML = "";
  if (!refs.length) {
    const empty = document.createElement("div");
    empty.className = "ref-empty";
    empty.textContent = scope === "anchor"
      ? "还没有项目锚点；建议先放入角色三视图或风格板"
      : "拖入本镜参考素材，或用上方「添加素材」";
    container.appendChild(empty);
    return;
  }
  refs.forEach((ref) => container.appendChild(refCard(ref, tokens.get(ref.id), scope)));
}

function refCard(ref, token, scope) {
  const card = document.createElement("div");
  card.className = "ref-card";
  card.draggable = true;
  card.dataset.refId = ref.id;
  card.dataset.scope = scope;
  const thumb = document.createElement("div");
  thumb.className = "ref-thumb";
  thumb.title = "点击预览";
  thumb.dataset.previewRef = ref.id;
  const objectUrl = URL.createObjectURL(ref.blob);
  S.objectUrls.push(objectUrl);
  if (ref.kind === "image") {
    const img = document.createElement("img");
    img.src = objectUrl;
    img.alt = ref.name || "参考图";
    thumb.appendChild(img);
  } else if (ref.kind === "video") {
    const video = document.createElement("video");
    video.src = objectUrl;
    video.muted = true;
    video.playsInline = true;
    video.preload = "metadata";
    thumb.appendChild(video);
    const play = document.createElement("span");
    play.className = "kind-icon";
    play.textContent = "▶";
    play.style.position = "absolute";
    play.style.textShadow = "0 1px 5px #000";
    thumb.appendChild(play);
  } else {
    const icon = document.createElement("span");
    icon.className = "kind-icon";
    icon.textContent = KIND_ICON[ref.kind] || "▤";
    thumb.appendChild(icon);
  }
  card.appendChild(thumb);
  const body = document.createElement("div");
  body.className = "ref-body";
  body.innerHTML = `
    <div class="ref-top">
      <span class="ref-token">${esc(token || "[参考]")}</span>
      <span class="ref-kind">${esc(KIND_LABEL[ref.kind] || "素材")}</span>
      <button class="ref-remove" type="button" title="移除" aria-label="移除 ${esc(ref.name || "素材")}">×</button>
    </div>
    <div class="ref-name" title="${esc(ref.name || "")}">${esc(ref.name || "未命名素材")}</div>
    <div class="ref-meta"><span>${formatBytes(ref.size)}</span><span>${scope === "anchor" ? "项目锚点" : "本镜"}</span></div>
    <select class="ref-role" aria-label="素材用途">${Object.entries(ROLES).map(([value, label]) =>
      `<option value="${value}" ${value === ref.role ? "selected" : ""}>${esc(label)}</option>`).join("")}</select>`;
  card.appendChild(body);
  thumb.addEventListener("click", () => previewRef(ref));
  body.querySelector(".ref-remove").addEventListener("click", (event) => {
    event.stopPropagation();
    removeRef(ref.id);
  });
  body.querySelector(".ref-role").addEventListener("change", (event) => {
    ref.role = event.target.value;
    storePut("refs", ref).catch((error) => toast("保存素材用途失败：" + error.message, "bad"));
    if (S.shot?.promptMode !== "manual") composeIntoEditor();
    else scheduleSave();
  });
  card.addEventListener("dragstart", (event) => {
    S.dragRefId = ref.id;
    card.classList.add("dragging");
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", ref.id);
  });
  card.addEventListener("dragend", () => {
    S.dragRefId = null;
    card.classList.remove("dragging");
  });
  card.addEventListener("dragover", (event) => {
    if (!S.dragRefId || S.dragRefId === ref.id) return;
    event.preventDefault();
    card.classList.add("drop-target");
  });
  card.addEventListener("dragleave", () => card.classList.remove("drop-target"));
  card.addEventListener("drop", (event) => {
    if (!S.dragRefId) return;
    event.preventDefault();
    card.classList.remove("drop-target");
    reorderRef(S.dragRefId, ref.id);
  });
  return card;
}

function renderJobs() {
  const list = $("jobsList");
  list.innerHTML = "";
  const jobs = jobsForShot(activeShot());
  if (!jobs.length) {
    const empty = document.createElement("div");
    empty.className = "empty-card";
    empty.innerHTML = "<span>✦</span><strong>还没有结果</strong><p>提交后会在这里看到真视频、状态和复用入口。</p>";
    list.appendChild(empty);
    return;
  }
  jobs.forEach((job) => list.appendChild(jobCard(job)));
}

function jobStatusLabel(status) {
  if (COMPLETE_STATES.has(status)) return "完成";
  if (status === "failed") return "失败";
  if (status === "cancelled") return "已取消";
  if (status === "unknown") return "状态未知";
  if (status === "poll_error") return "查询异常";
  if (status === "queued") return "排队中";
  if (status === "processing") return "生成中";
  return status || "未知";
}

function jobStatusClass(status) {
  if (COMPLETE_STATES.has(status)) return "completed";
  if (status === "failed" || status === "cancelled") return "failed";
  if (ACTIVE_STATES.has(status)) return "running";
  return "";
}

function jobCard(job) {
  const card = document.createElement("article");
  card.className = "job-card";
  card.dataset.taskId = job.taskId;
  const status = jobStatusClass(job.status);
  const prompt = String(job.prompt || "").slice(0, 500);
  const when = job.createdAt ? new Date(job.createdAt).toLocaleString("zh-CN", {
    month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit"
  }) : "";
  card.innerHTML = `
    <div class="job-top">
      <span class="job-state ${status}">${esc(jobStatusLabel(job.status))}</span>
      <span class="job-time">${esc(when)}</span>
    </div>
    <div class="job-prompt">${esc(prompt || "（无提示词记录）")}</div>
    ${job.status === "failed" || job.status === "poll_error" ? `<div class="job-error">${esc(job.error || "未知错误")}</div>` : ""}
    <div class="job-media" hidden></div>
    <div class="job-actions">
      ${COMPLETE_STATES.has(job.status) ? "<button class=\"link-button\" data-job-action=\"reuse\">复用提示词</button>" : ""}
      ${COMPLETE_STATES.has(job.status) ? "<button class=\"link-button\" data-job-action=\"addref\">加入参考</button>" : ""}
      ${COMPLETE_STATES.has(job.status) ? "<button class=\"link-button\" data-job-action=\"download\">下载</button>" : ""}
      <button class="link-button" data-job-action="delete">删除记录</button>
    </div>`;
  const media = card.querySelector(".job-media");
  if (COMPLETE_STATES.has(job.status) && job.resultUrl) {
    const url = absoluteUrl(job.resultUrl);
    if (job.kind === "image") {
      const img = document.createElement("img");
      img.src = url;
      img.alt = "Muse 生成结果";
      img.style.width = "100%";
      img.style.display = "block";
      media.appendChild(img);
    } else {
      const video = document.createElement("video");
      video.src = url;
      video.controls = true;
      video.playsInline = true;
      video.preload = "metadata";
      media.appendChild(video);
    }
    media.hidden = false;
  }
  return card;
}

function renderPreflight() {
  if (!$("preflight")) return;
  const shot = activeShot();
  const refs = orderedRefs();
  const bytes = refs.reduce((sum, ref) => sum + Number(ref.size || 0), 0);
  const prompt = $("finalPrompt").value.trim();
  const active = shot ? hasActiveJob(shot.id) : false;
  const items = [];
  items.push(["ok", S.svcOK ? "MUSE2API 服务在线" : "服务未启动，请先运行 start.ps1", S.svcOK ? "ok" : "bad"]);
  items.push([S.authOK ? "ok" : (S.apiKey ? "warn" : "bad"), S.authOK ? "API Key 已验证" : (S.apiKey ? "API Key 尚未验证" : "未设置 API Key"), S.authOK ? "ok" : (S.apiKey ? "warn" : "bad")]);
  items.push([prompt.length >= 15 ? "ok" : "warn", prompt.length >= 15 ? `提示词 ${prompt.length} 字` : "提示词过短，建议至少 15 字", prompt.length >= 15 ? "ok" : "warn"]);
  items.push([refs.length <= MAX_REFS && bytes <= MAX_TOTAL_BYTES ? "ok" : "bad", `参考素材 ${refs.length}/${MAX_REFS} · ${formatBytes(bytes)}`, refs.length <= MAX_REFS && bytes <= MAX_TOTAL_BYTES ? "ok" : "bad"]);
  items.push([active ? "warn" : "ok", active ? "本镜已有任务在运行" : "本镜没有运行中的任务", active ? "warn" : "ok"]);
  $("preflight").innerHTML = items.map(([, text, kind]) => `<div class="preflight-item ${kind}"><i></i><span>${esc(text)}</span></div>`).join("");
  const blocked = S.busy || active || !S.apiKey || !S.svcOK || !prompt || refs.length > MAX_REFS || bytes > MAX_TOTAL_BYTES;
  $("generateBtn").disabled = blocked;
  $("generateLabel").textContent = S.busy ? "处理中…" : (active ? "本镜生成中" : "生成视频");
  $("generateHint").textContent = S.busy ? "正在打包素材，请稍候" : (active ? "完成或失败后可再次提交" : "约 60–120 秒");
}

/* Prompt composition ------------------------------------------------------ */

function composePrompt() {
  const shot = ensureShot(activeShot());
  const refs = orderedRefs();
  const tokens = tokenForRefs(refs);
  const sections = [];
  const fieldLabels = [
    ["subject", "主体"],
    ["action", "动作与时间"],
    ["camera", "镜头与运镜"],
    ["light", "光线与色彩"],
    ["style", "风格与媒介"],
    ["audio", "声音与对白"]
  ];
  fieldLabels.forEach(([key, label]) => {
    const value = (shot.fields[key] || "").trim();
    if (value) sections.push(`【${label}】${value}`);
  });
  if (refs.length) {
    const usage = refs.map((ref) => {
      const token = tokens.get(ref.id);
      return `${token} ${ROLE_SENTENCE[ref.role] || ROLE_SENTENCE.other}`;
    });
    sections.push(`【参考素材用途】本次共 ${refs.length} 个附件，按顺序对应：\n${usage.join("\n")}`);
  }
  const locks = [];
  if (shot.locks.character) locks.push("角色一致性：同一角色保持脸型、发型、肤色、服装、配饰与体型一致，不换脸、不换装。");
  if (shot.locks.style) locks.push("风格一致性：统一色彩、光影、材质、镜头质感和后期方向。");
  if (shot.locks.motion) locks.push("运动连续性：参考素材中的运镜速度、动作节奏和剪辑点，转场要连贯。");
  if (shot.locks.audio) locks.push("声音一致性：对白、音色、语速、环境声和音乐氛围保持同一方向。");
  if (locks.length) sections.push(`【一致性锁定】\n${locks.join("\n")}`);
  const negative = (shot.fields.negative || "").trim();
  if (negative) sections.push(`【避免】${negative}`);
  sections.push(`【交付规格】${shot.settings.size} 画幅，${shot.settings.duration} 秒，单段视频。`);
  return sections.join("\n\n").trim();
}

function composeIntoEditor() {
  const shot = ensureShot(activeShot());
  shot.finalPrompt = composePrompt();
  $("finalPrompt").value = shot.finalPrompt;
  $("promptMode").textContent = "自动合成";
  updatePromptCount();
  renderPreflight();
  scheduleSave();
}

function fieldInput() {
  const shot = ensureShot(activeShot());
  for (const [id, key] of Object.entries(FIELD_MAP)) {
    shot.fields[key] = $(id).value;
  }
  shot.locks.character = $("lockCharacter").checked;
  shot.locks.style = $("lockStyle").checked;
  shot.locks.motion = $("lockMotion").checked;
  shot.locks.audio = $("lockAudio").checked;
  if (shot.promptMode !== "manual") composeIntoEditor();
  else scheduleSave();
  renderShotList();
}

/* References -------------------------------------------------------------- */

function classifyKind(file) {
  const mime = String(file.type || "").toLowerCase();
  const name = String(file.name || "").toLowerCase();
  if (mime.startsWith("image/")) return "image";
  if (mime.startsWith("video/")) return "video";
  if (mime.startsWith("audio/")) return "audio";
  if (mime.startsWith("text/") || /\.(pdf|txt|md|json|docx?|rtf|csv)$/i.test(name)) return "document";
  return "";
}

function defaultRole(kind, scope) {
  if (kind === "image") return "character";
  if (kind === "video") return "motion";
  if (kind === "audio") return "audio";
  return "script";
}

async function addFiles(files, scope) {
  const shot = activeShot();
  if (!shot) return;
  const list = Array.from(files || []);
  if (!list.length) return;
  const existing = orderedRefs();
  let count = existing.length;
  let total = existing.reduce((sum, ref) => sum + Number(ref.size || 0), 0);
  const accepted = [];
  for (const file of list) {
    const kind = classifyKind(file);
    if (!kind) {
      toast(`不支持的素材类型：${file.name}`, "warn");
      continue;
    }
    if (count >= MAX_REFS) {
      toast(`参考素材最多 ${MAX_REFS} 个，已跳过：${file.name}`, "warn");
      continue;
    }
    if (file.size > MAX_ONE_BYTES) {
      toast(`${file.name} 超过 40 MiB，已跳过`, "warn");
      continue;
    }
    if (total + file.size > MAX_TOTAL_BYTES) {
      toast("参考素材总大小超过 100 MiB，已跳过 " + file.name, "warn");
      continue;
    }
    count += 1;
    total += file.size;
    accepted.push({ file, kind });
  }
  if (!accepted.length) return;
  const group = refsForShot(shot)[scope === "anchor" ? "anchors" : "local"];
  let order = group.reduce((max, ref) => Math.max(max, Number(ref.order || 0)), 0) + 1;
  for (const { file, kind } of accepted) {
    const ref = {
      id: uid(),
      projectId: S.project.id,
      shotId: scope === "anchor" ? null : shot.id,
      name: file.name || `素材-${order}`,
      mime: file.type || "application/octet-stream",
      size: file.size,
      kind,
      role: defaultRole(kind, scope),
      order: order++,
      createdAt: now(),
      blob: file
    };
    S.refs.push(ref);
    await storePut("refs", ref);
  }
  renderRefs();
  if (shot.promptMode !== "manual") composeIntoEditor();
  toast(`已添加 ${accepted.length} 个${scope === "anchor" ? "项目锚点" : "本镜素材"}`, "ok");
}

async function addBlobAsRef(blob, name, scope, kind, role) {
  const shot = activeShot();
  if (!shot || !blob) return;
  if (blob.size > MAX_ONE_BYTES) {
    toast(`${name} 超过 40 MiB，无法加入参考`, "warn");
    return;
  }
  const refs = orderedRefs();
  const total = refs.reduce((sum, ref) => sum + Number(ref.size || 0), 0);
  if (refs.length >= MAX_REFS) {
    toast(`参考素材最多 ${MAX_REFS} 个`, "warn");
    return;
  }
  if (total + blob.size > MAX_TOTAL_BYTES) {
    toast("参考素材总大小会超过 100 MiB", "warn");
    return;
  }
  const group = refsForShot(shot)[scope === "anchor" ? "anchors" : "local"];
  const order = group.reduce((max, ref) => Math.max(max, Number(ref.order || 0)), 0) + 1;
  const ref = {
    id: uid(),
    projectId: S.project.id,
    shotId: scope === "anchor" ? null : shot.id,
    name: name || "结果素材",
    mime: blob.type || "application/octet-stream",
    size: blob.size,
    kind: kind || (blob.type.startsWith("video/") ? "video" : blob.type.startsWith("audio/") ? "audio" : "image"),
    role: role || defaultRole(kind || "image", scope),
    order,
    createdAt: now(),
    blob
  };
  S.refs.push(ref);
  await storePut("refs", ref);
  renderRefs();
  if (shot.promptMode !== "manual") composeIntoEditor();
  toast("已加入参考素材", "ok");
}

async function removeRef(refId) {
  const ref = S.refs.find((item) => item.id === refId);
  if (!ref) return;
  S.refs = S.refs.filter((item) => item.id !== refId);
  await storeDelete("refs", refId);
  renderRefs();
  if (S.shot.promptMode !== "manual") composeIntoEditor();
  else scheduleSave();
  toast("已移除素材", "ok");
}

async function reorderRef(sourceId, targetId) {
  if (sourceId === targetId) return;
  const source = S.refs.find((ref) => ref.id === sourceId);
  const target = S.refs.find((ref) => ref.id === targetId);
  if (!source || !target) return;
  if (!source.shotId !== !target.shotId) {
    toast("项目锚点与本镜素材不能混合排序", "warn");
    return;
  }
  const sameGroup = !source.shotId
    ? refsForShot(activeShot()).anchors
    : refsForShot(activeShot()).local;
  const ordered = sameGroup.slice().sort((a, b) => (a.order || 0) - (b.order || 0));
  const from = ordered.findIndex((ref) => ref.id === sourceId);
  const to = ordered.findIndex((ref) => ref.id === targetId);
  if (from < 0 || to < 0) return;
  const [moved] = ordered.splice(from, 1);
  ordered.splice(to, 0, moved);
  for (let index = 0; index < ordered.length; index += 1) {
    ordered[index].order = index;
    await storePut("refs", ordered[index]);
  }
  renderRefs();
  if (S.shot.promptMode !== "manual") composeIntoEditor();
  else scheduleSave();
}

/* Media helpers ----------------------------------------------------------- */

function blobToDataURL(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(reader.error || new Error("读取素材失败"));
    reader.readAsDataURL(blob);
  });
}

async function maybeCompressImage(blob) {
  if (!blob.type.startsWith("image/") || blob.size < 2.5 * 1024 * 1024) return blob;
  if (typeof createImageBitmap !== "function") return blob;
  try {
    const bitmap = await createImageBitmap(blob);
    const maxSide = 2048;
    const scale = Math.min(1, maxSide / Math.max(bitmap.width, bitmap.height));
    if (scale >= 1 && blob.size < 4 * 1024 * 1024) {
      bitmap.close?.();
      return blob;
    }
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    const ctx = canvas.getContext("2d", { alpha: true });
    ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    bitmap.close?.();
    const compressed = await new Promise((resolve) => canvas.toBlob(resolve, "image/webp", 0.92));
    return compressed && compressed.size < blob.size ? compressed : blob;
  } catch (error) {
    console.warn("image compression skipped", error);
    return blob;
  }
}

function absoluteUrl(url) {
  if (!url) return "";
  try { return new URL(url, location.origin).href; } catch (error) { return url; }
}

async function previewRef(ref) {
  if (!ref?.blob) return;
  if (S.previewUrl) URL.revokeObjectURL(S.previewUrl);
  const url = URL.createObjectURL(ref.blob);
  S.previewUrl = url;
  $("previewTitle").textContent = ref.name || "素材预览";
  const body = $("previewBody");
  body.innerHTML = "";
  if (ref.kind === "image") {
    const img = document.createElement("img");
    img.src = url;
    img.alt = ref.name || "参考图";
    body.appendChild(img);
  } else if (ref.kind === "video") {
    const video = document.createElement("video");
    video.src = url;
    video.controls = true;
    video.autoplay = true;
    video.playsInline = true;
    body.appendChild(video);
  } else if (ref.kind === "audio") {
    const audio = document.createElement("audio");
    audio.src = url;
    audio.controls = true;
    audio.autoplay = true;
    body.appendChild(audio);
  } else {
    const isText = ref.mime.startsWith("text/") || /\.(txt|md|json|csv)$/i.test(ref.name || "");
    if (isText) {
      try {
        const text = await ref.blob.text();
        const pre = document.createElement("pre");
        pre.className = "prompt-text";
        pre.style.margin = "16px";
        pre.style.maxHeight = "60vh";
        pre.style.overflow = "auto";
        pre.textContent = text.slice(0, 200000);
        body.appendChild(pre);
      } catch (error) {
        body.textContent = "文档读取失败";
      }
    } else {
      const wrap = document.createElement("div");
      wrap.style.padding = "30px";
      wrap.style.textAlign = "center";
      wrap.innerHTML = `<div style="font-size:42px;opacity:.7">▤</div><p>${esc(ref.name || "文档")}</p><a class="solid-button" download="${esc(ref.name || "reference")}" href="${url}">下载文件</a>`;
      body.appendChild(wrap);
    }
  }
  if (!$("previewDialog").open) $("previewDialog").showModal();
}

/* Generate / poll --------------------------------------------------------- */

async function generateVideo() {
  if (S.busy) return;
  const shot = ensureShot(activeShot());
  if (!shot) return;
  const prompt = $("finalPrompt").value.trim();
  if (!prompt) {
    toast("请先填写镜头设计或最终提示词", "warn");
    return;
  }
  if (!S.apiKey) {
    openKeyDialog();
    return;
  }
  if (!S.svcOK) {
    toast("MUSE2API 未在线，请先运行 start.ps1", "bad");
    return;
  }
  if (hasActiveJob(shot.id)) {
    toast("本镜已有任务在运行，不要重复提交", "warn");
    return;
  }
  const confirmSubmit = window.confirm("确认提交真实视频任务并消耗 Muse 额度？提交后不会自动重试。");
  if (!confirmSubmit) return;
  const refs = orderedRefs();
  if (refs.length > MAX_REFS) {
    toast(`参考素材最多 ${MAX_REFS} 个`, "warn");
    return;
  }
  S.busy = true;
  renderPreflight();
  const label = $("generateLabel");
  const hint = $("generateHint");
  label.textContent = "正在打包素材…";
  hint.textContent = "图片超过 2.5 MB 时会自动压缩";
  try {
    const payloadRefs = [];
    let total = 0;
    for (let index = 0; index < refs.length; index += 1) {
      const ref = refs[index];
      if (!(ref.blob instanceof Blob)) continue;
      const prepared = ref.kind === "image" ? await maybeCompressImage(ref.blob) : ref.blob;
      if (prepared.size > MAX_ONE_BYTES) throw new Error(`${ref.name} 超过 40 MiB`);
      total += prepared.size;
      if (total > MAX_TOTAL_BYTES) throw new Error("参考素材总大小超过 100 MiB");
      label.textContent = `正在打包素材 ${index + 1}/${refs.length}…`;
      const dataUrl = await blobToDataURL(prepared);
      payloadRefs.push({ url: dataUrl });
    }
    label.textContent = "正在提交任务…";
    hint.textContent = "请保持页面打开";
    const body = {
      model: "muse-video",
      prompt,
      duration: Number(shot.settings.duration) || 5,
      size: shot.settings.size || "16:9",
      confirm_submit: true,
      images: payloadRefs
    };
    const created = await api("/v1/videos", { method: "POST", body: JSON.stringify(body) });
    const taskId = created.id || created.task_id;
    if (!taskId) throw new Error("视频任务没有返回 ID");
    const job = {
      taskId,
      projectId: S.project.id,
      shotId: shot.id,
      kind: "video",
      prompt,
      duration: body.duration,
      size: body.size,
      refCount: payloadRefs.length,
      status: created.status || "queued",
      resultUrl: "",
      error: "",
      createdAt: now(),
      updatedAt: now()
    };
    S.jobs.push(job);
    await storePut("jobs", job);
    renderJobs();
    renderShotList();
    renderPreflight();
    toast(`已提交 ${taskId.slice(0, 8)}…，通常需要 60–120 秒`, "ok");
    pollJob(taskId, true);
  } catch (error) {
    toast("提交失败：" + error.message, "bad");
  } finally {
    S.busy = false;
    renderPreflight();
  }
}

async function pollJob(taskId, announce) {
  if (!taskId || S.polling.has(taskId)) return;
  const job = S.jobs.find((item) => item.taskId === taskId);
  if (!job) return;
  S.polling.add(taskId);
  try {
    const state = await api("/v1/videos/" + encodeURIComponent(taskId));
    job.status = state.status || "processing";
    job.updatedAt = now();
    job.error = "";
    if (COMPLETE_STATES.has(job.status)) {
      const result = state.result || state.video || {};
      job.status = "completed";
      job.resultUrl = result.url || state.url || job.resultUrl || "";
      job.bytes = result.bytes || job.bytes || 0;
      job.finishedAt = now();
    } else if (job.status === "failed" || job.status === "cancelled" || job.status === "unknown") {
      job.error = state.error || "Muse 视频生成失败";
      job.finishedAt = now();
    }
    await storePut("jobs", job);
    if (job.projectId === S.project?.id && job.shotId === S.shot?.id) {
      renderJobs();
      renderShotList();
    }
    renderPreflight();
    if (COMPLETE_STATES.has(job.status)) {
      S.polling.delete(taskId);
      if (announce) toast("视频生成完成：" + (job.resultUrl ? "可播放/下载" : "未返回 URL"), job.resultUrl ? "ok" : "warn");
      return;
    }
    if (job.status === "failed" || job.status === "cancelled" || job.status === "unknown") {
      S.polling.delete(taskId);
      if (announce) toast("视频生成失败：" + (job.error || "未知错误"), "bad");
      return;
    }
    setTimeout(() => pollJob(taskId, announce), 4500);
  } catch (error) {
    job.status = "poll_error";
    job.error = error.message;
    job.updatedAt = now();
    await storePut("jobs", job);
    if (job.projectId === S.project?.id && job.shotId === S.shot?.id) renderJobs();
    renderPreflight();
    setTimeout(() => {
      S.polling.delete(taskId);
      pollJob(taskId, false);
    }, 12000);
  } finally {
    if (!ACTIVE_STATES.has(job.status)) S.polling.delete(taskId);
  }
}

function pollActiveJobs() {
  S.jobs
    .filter((job) => ACTIVE_STATES.has(job.status) && !S.polling.has(job.taskId))
    .slice(0, 4)
    .forEach((job) => pollJob(job.taskId, false));
}

async function jobAction(taskId, action) {
  const job = S.jobs.find((item) => item.taskId === taskId);
  if (!job) return;
  if (action === "reuse") {
    S.shot.promptMode = "manual";
    S.shot.finalPrompt = job.prompt || "";
    $("finalPrompt").value = S.shot.finalPrompt;
    $("promptMode").textContent = "手动编辑";
    updatePromptCount();
    scheduleSave();
    toast("已复用该任务的提示词", "ok");
    return;
  }
  if (action === "delete") {
    if (!confirm("删除这条任务记录？已生成的媒体文件仍保留在 MUSE2API 媒体库。")) return;
    S.jobs = S.jobs.filter((item) => item.taskId !== taskId);
    await storeDelete("jobs", taskId);
    renderJobs();
    renderShotList();
    renderPreflight();
    return;
  }
  if (!job.resultUrl) return;
  if (action === "download") {
    const url = absoluteUrl(job.resultUrl);
    const link = document.createElement("a");
    link.href = url;
    link.download = `muse-${taskId}.mp4`;
    link.rel = "noopener";
    document.body.appendChild(link);
    link.click();
    link.remove();
    return;
  }
  if (action === "addref") {
    try {
      toast("正在读取生成结果…", "ok");
      const response = await fetch(absoluteUrl(job.resultUrl));
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const blob = await response.blob();
      const kind = blob.type.startsWith("video/") ? "video" : blob.type.startsWith("audio/") ? "audio" : "image";
      const extension = kind === "video" ? "mp4" : kind === "audio" ? "mp3" : "webp";
      await addBlobAsRef(blob, `结果-${taskId.slice(0, 8)}.${extension}`, "shot", kind, kind === "video" ? "motion" : "style");
    } catch (error) {
      toast("读取结果失败：" + error.message, "bad");
    }
  }
}

/* Shot / project actions -------------------------------------------------- */

async function selectShot(shotId) {
  const shot = S.project?.shots.find((item) => item.id === shotId);
  if (!shot) return;
  S.shot = shot;
  await storePut("meta", { key: "activeShotId", value: shot.id });
  renderAll();
}

async function addShot() {
  const shot = newShot(S.project.shots.length);
  S.project.shots.push(shot);
  S.shot = shot;
  scheduleSave();
  await commitProject();
  renderAll();
  toast(`已新增 ${shot.title}`, "ok");
}

async function duplicateShot() {
  if (!S.shot) return;
  const source = ensureShot(S.shot);
  const copy = JSON.parse(JSON.stringify(source));
  copy.id = uid();
  copy.title = (source.title || "镜头") + " 副本";
  copy.createdAt = now();
  copy.updatedAt = now();
  const index = S.project.shots.findIndex((shot) => shot.id === source.id);
  S.project.shots.splice(index + 1, 0, copy);
  const localRefs = refsForShot(source).local;
  for (const ref of localRefs) {
    const clone = Object.assign({}, ref, {
      id: uid(),
      shotId: copy.id,
      createdAt: now(),
      blob: ref.blob.slice(0, ref.blob.size, ref.mime)
    });
    S.refs.push(clone);
    await storePut("refs", clone);
  }
  S.shot = copy;
  scheduleSave();
  await commitProject();
  renderAll();
  toast("已复制镜头结构与本镜素材", "ok");
}

async function deleteShot() {
  if (!S.shot) return;
  if (!confirm(`删除「${S.shot.title}」及其本镜参考素材和任务记录？`)) return;
  const shotId = S.shot.id;
  const index = S.project.shots.findIndex((shot) => shot.id === shotId);
  S.project.shots = S.project.shots.filter((shot) => shot.id !== shotId);
  const refs = S.refs.filter((ref) => ref.shotId === shotId);
  for (const ref of refs) await storeDelete("refs", ref.id);
  S.refs = S.refs.filter((ref) => ref.shotId !== shotId);
  const jobs = S.jobs.filter((job) => job.shotId === shotId);
  for (const job of jobs) await storeDelete("jobs", job.taskId);
  S.jobs = S.jobs.filter((job) => job.shotId !== shotId);
  if (!S.project.shots.length) {
    const shot = newShot(0);
    S.project.shots.push(shot);
    S.shot = shot;
  } else {
    S.shot = S.project.shots[Math.min(index, S.project.shots.length - 1)] || S.project.shots[0];
  }
  scheduleSave();
  await commitProject();
  renderAll();
  toast("镜头已删除", "ok");
}

async function createProject(title) {
  const project = newProject(title || "未命名项目");
  S.projects.push(project);
  await storePut("projects", project);
  await switchProject(project.id);
  renderProjectList();
  toast("已新建项目", "ok");
}

async function switchProject(projectId) {
  const project = S.projects.find((item) => item.id === projectId);
  if (!project) return;
  ensureProject(project);
  S.project = project;
  S.shot = project.shots[0];
  S.refs = await storeAll("refs");
  S.jobs = await storeAll("jobs");
  await storePut("meta", { key: "activeProjectId", value: project.id });
  await storePut("meta", { key: "activeShotId", value: S.shot.id });
  renderAll();
  renderProjectList();
  closeDialog("projectsDialog");
}

async function renameProject(projectId) {
  const project = S.projects.find((item) => item.id === projectId);
  if (!project) return;
  const title = prompt("项目名称", project.title || "未命名项目");
  if (!title || !title.trim()) return;
  project.title = title.trim();
  project.updatedAt = now();
  await storePut("projects", project);
  if (S.project?.id === project.id) S.project = project;
  renderProjectName();
  renderProjectList();
}

async function deleteProject(projectId) {
  const project = S.projects.find((item) => item.id === projectId);
  if (!project) return;
  if (!confirm(`删除项目「${project.title}」？项目结构和参考素材会删除，已生成的媒体仍保留在 MUSE2API。`)) return;
  S.projects = S.projects.filter((item) => item.id !== projectId);
  await storeDelete("projects", projectId);
  for (const ref of S.refs.filter((item) => item.projectId === projectId)) await storeDelete("refs", ref.id);
  for (const job of S.jobs.filter((item) => item.projectId === projectId)) await storeDelete("jobs", job.taskId);
  S.refs = S.refs.filter((item) => item.projectId !== projectId);
  S.jobs = S.jobs.filter((item) => item.projectId !== projectId);
  if (!S.projects.length) {
    await createProject("我的第一支 Muse 短片");
    return;
  }
  if (S.project?.id === projectId) await switchProject(S.projects[0].id);
  else renderProjectList();
}

/* Projects dialog --------------------------------------------------------- */

function renderProjectList() {
  const list = $("projectList");
  if (!list) return;
  list.innerHTML = "";
  S.projects.forEach((project) => {
    ensureProject(project);
    const row = document.createElement("div");
    row.className = "project-row";
    row.innerHTML = `
      <div class="project-row-name"><strong>${esc(project.title)}${project.id === S.project?.id ? " · 当前" : ""}</strong><span>${project.shots.length} 个镜头 · ${new Date(project.updatedAt).toLocaleDateString("zh-CN")}</span></div>
      <button class="ghost-button" type="button" data-project-action="open">打开</button>
      <button class="ghost-button" type="button" data-project-action="rename">改名</button>
      <button class="danger-button" type="button" data-project-action="delete">删除</button>`;
    row.querySelector('[data-project-action="open"]').addEventListener("click", () => switchProject(project.id));
    row.querySelector('[data-project-action="rename"]').addEventListener("click", () => renameProject(project.id));
    row.querySelector('[data-project-action="delete"]').addEventListener("click", () => deleteProject(project.id));
    list.appendChild(row);
  });
}

/* Prompt library ---------------------------------------------------------- */

async function loadPromptLibrary() {
  try {
    const response = await fetch("/studio/prompts.json", { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    S.promptLibrary = Array.isArray(data) ? data : [];
    const categories = [...new Set(S.promptLibrary.map((item) => item.category_zh || item.category).filter(Boolean))];
    $("libCategory").innerHTML = `<option value="">全部分类（${S.promptLibrary.length}）</option>` +
      categories.map((category) => `<option value="${esc(category)}">${esc(category)}</option>`).join("");
    renderLibraryList();
  } catch (error) {
    $("libCount").textContent = "提示词库加载失败";
    $("libList").innerHTML = `<div class="empty-state"><span>!</span><strong>无法读取提示词库</strong><p>${esc(error.message)}</p></div>`;
  }
}

function filteredLibrary() {
  const query = $("libSearch").value.trim().toLowerCase();
  const category = $("libCategory").value;
  return S.promptLibrary.filter((item) => {
    if (category && (item.category_zh || item.category) !== category) return false;
    if (!query) return true;
    return [item.id, item.title_zh, item.title_en, item.text, item.author, item.category_zh, item.category_en]
      .filter(Boolean).join("\n").toLowerCase().includes(query);
  });
}

function renderLibraryList() {
  if (!$("libList")) return;
  const items = filteredLibrary();
  $("libCount").textContent = `${items.length} 条 · 显示 ${Math.min(items.length, 160)}`;
  const list = $("libList");
  list.innerHTML = "";
  if (!items.length) {
    list.innerHTML = `<div class="empty-state"><span>⌕</span><strong>没有匹配的提示词</strong><p>换个关键词，或清空分类筛选。</p></div>`;
    return;
  }
  items.slice(0, 160).forEach((item) => {
    const card = document.createElement("button");
    card.type = "button";
    card.className = "lib-card" + (item.id === S.libSelected?.id ? " active" : "");
    card.dataset.libId = item.id;
    const title = item.title_zh || item.title_en || item.id;
    const meta = [
      item.id,
      item.category_zh || item.category,
      item.seconds ? `${item.seconds}s` : "",
      item.aspect || "",
      item.needs_reference ? "需参考图" : ""
    ].filter(Boolean);
    card.innerHTML = `<strong>${esc(title)}</strong><p>${esc(String(item.text || "").replace(/\s+/g, " ").slice(0, 150))}</p>
      <div class="lib-card-meta">${meta.map((value) => `<span>${esc(value)}</span>`).join("")}</div>`;
    card.addEventListener("click", () => selectLibraryItem(item.id));
    list.appendChild(card);
  });
}

function selectLibraryItem(id) {
  const item = S.promptLibrary.find((entry) => entry.id === id);
  if (!item) return;
  S.libSelected = item;
  renderLibraryList();
  renderLibraryDetail(item);
}

function safeHttpUrl(value) {
  try {
    const url = new URL(String(value || ""));
    return ["http:", "https:"].includes(url.protocol) ? url.href : "";
  } catch (error) {
    return "";
  }
}

function renderLibraryDetail(item) {
  const detail = $("libDetail");
  const authorUrl = safeHttpUrl(item.author_url);
  const sourceUrl = safeHttpUrl(item.url);
  const galleryUrl = safeHttpUrl(item.gallery_url);
  const title = item.title_zh || item.title_en || item.id;
  detail.innerHTML = `
    <h3>${esc(title)}</h3>
    <div class="detail-meta">
      <span>${esc(item.id || "")}</span>
      <span>${esc(item.category_zh || item.category || "")}</span>
      ${item.seconds ? `<span>${esc(item.seconds)}s</span>` : ""}
      ${item.aspect ? `<span>${esc(item.aspect)}</span>` : ""}
      ${item.author ? `<span>作者：${authorUrl ? `<a href="${esc(authorUrl)}" target="_blank" rel="noopener">${esc(item.author)}</a>` : esc(item.author)}</span>` : ""}
      ${sourceUrl ? `<span><a href="${esc(sourceUrl)}" target="_blank" rel="noopener">原文 / 成片 ↗</a></span>` : ""}
    </div>
    <pre class="prompt-text">${esc(item.text || "")}</pre>
    <div class="detail-actions">
      <button class="solid-button" data-lib-action="insert" type="button">插入当前镜头</button>
      <button class="ghost-button" data-lib-action="copy" type="button">复制全文</button>
      ${galleryUrl ? `<a class="ghost-button" href="${esc(galleryUrl)}" target="_blank" rel="noopener">打开在线案例</a>` : ""}
    </div>`;
  detail.querySelector('[data-lib-action="insert"]').addEventListener("click", () => insertLibraryItem(item));
  detail.querySelector('[data-lib-action="copy"]').addEventListener("click", () => copyText(item.text || "", "提示词已复制"));
}

function insertLibraryItem(item) {
  const shot = ensureShot(activeShot());
  shot.finalPrompt = item.text || "";
  shot.promptMode = "manual";
  if (item.seconds && Number(item.seconds) <= 10) shot.settings.duration = Math.max(1, Math.round(Number(item.seconds)));
  if (["16:9", "9:16", "1:1", "4:3", "3:4"].includes(item.aspect)) shot.settings.size = item.aspect;
  $("finalPrompt").value = shot.finalPrompt;
  $("promptMode").textContent = "手动编辑";
  updatePromptCount();
  renderSettings();
  scheduleSave();
  closeDialog("libraryDialog");
  toast("已插入当前镜头；需要时再调整六段式字段", "ok");
}

/* Import / export --------------------------------------------------------- */

function exportProject() {
  if (!S.project) return;
  const data = {
    schemaVersion: 1,
    exportedAt: now(),
    project: {
      title: S.project.title,
      shots: S.project.shots.map((shot) => ({
        title: shot.title,
        fields: shot.fields,
        settings: shot.settings,
        locks: shot.locks,
        promptMode: shot.promptMode,
        finalPrompt: shot.finalPrompt
      }))
    },
    refs: orderedRefs().map(({ blob, ...meta }) => meta),
    jobs: jobsForShot(activeShot()).map((job) => Object.assign({}, job))
  };
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${S.project.title || "muse-project"}-${new Date().toISOString().slice(0, 10)}.json`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
  toast("已导出项目结构；参考素材二进制不会写入 JSON", "ok");
}

async function importProject(file) {
  if (!file) return;
  try {
    const data = JSON.parse(await file.text());
    const source = data.project || data;
    if (!source || !Array.isArray(source.shots) || !source.shots.length) throw new Error("文件里没有可用镜头");
    const project = newProject((source.title || "导入项目") + " · 导入");
    project.shots = source.shots.map((shot, index) => {
      const copy = newShot(index);
      copy.title = shot.title || copy.title;
      copy.fields = Object.assign(emptyFields(), shot.fields || {});
      copy.settings = Object.assign({ duration: 5, size: "16:9" }, shot.settings || {});
      copy.locks = Object.assign({ character: true, style: true, motion: false, audio: false }, shot.locks || {});
      copy.promptMode = shot.promptMode === "manual" ? "manual" : "auto";
      copy.finalPrompt = shot.finalPrompt || "";
      return copy;
    });
    S.projects.push(project);
    await storePut("projects", project);
    await switchProject(project.id);
    toast("已导入镜头结构；参考素材需要重新选择", "ok");
  } catch (error) {
    toast("导入失败：" + error.message, "bad");
  }
}

/* Utilities --------------------------------------------------------------- */

async function copyText(text, message) {
  try {
    await navigator.clipboard.writeText(text);
  } catch (error) {
    const area = document.createElement("textarea");
    area.value = text;
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    document.execCommand("copy");
    area.remove();
  }
  if (message) toast(message, "ok");
}

function openKeyDialog() {
  $("keyInput").value = S.apiKey || "";
  if (!$("keyDialog").open) $("keyDialog").showModal();
  setTimeout(() => $("keyInput").focus(), 30);
}

function closeDialog(id) {
  const dialog = $(id);
  if (dialog?.open) dialog.close();
}

function toast(message, kind) {
  const node = document.createElement("div");
  node.className = "toast " + (kind || "");
  node.textContent = message;
  $("toasts").appendChild(node);
  setTimeout(() => {
    node.style.opacity = "0";
    node.style.transform = "translateY(6px)";
    node.style.transition = ".25s";
  }, 3600);
  setTimeout(() => node.remove(), 4000);
}

function formatBytes(bytes) {
  const value = Number(bytes || 0);
  if (value < 1024) return `${value} B`;
  if (value < 1024 * 1024) return `${(value / 1024).toFixed(1)} KB`;
  if (value < 1024 * 1024 * 1024) return `${(value / 1024 / 1024).toFixed(1)} MB`;
  return `${(value / 1024 / 1024 / 1024).toFixed(1)} GB`;
}

function agentBrief() {
  const shot = activeShot();
  const refs = orderedRefs().map((ref) => `- ${ref.name}（${KIND_LABEL[ref.kind]}，${ROLES[ref.role] || "参考"}）`).join("\n") || "（无参考素材）";
  return [
    `继续 Muse Studio 项目「${S.project?.title || "未命名"}」的「${shot?.title || "镜头"}」。`,
    `当前镜头规格：${shot?.settings.size || "16:9"}，${shot?.settings.duration || 5} 秒。`,
    "参考素材：",
    refs,
    "",
    "最终提示词：",
    shot?.finalPrompt || "（尚未生成）",
    "",
    "先完成策划与离线预检。"
  ].join("\n");
}

/* Events ------------------------------------------------------------------ */

function bindEvents() {
  document.querySelectorAll("[data-close]").forEach((button) => {
    button.addEventListener("click", () => closeDialog(button.dataset.close));
  });
  $("keyBtn").addEventListener("click", openKeyDialog);
  $("authPill").addEventListener("click", openKeyDialog);
  $("keyForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const value = $("keyInput").value.trim();
    S.apiKey = value;
    if (value) localStorage.setItem(KEY_STORE, value);
    else localStorage.removeItem(KEY_STORE);
    closeDialog("keyDialog");
    await checkService();
    toast(value ? "API Key 已保存并检测" : "已清除 API Key", value ? "ok" : "warn");
  });
  $("projectMenuBtn").addEventListener("click", () => {
    renderProjectList();
    if (!$("projectsDialog").open) $("projectsDialog").showModal();
  });
  $("newProjectBtn").addEventListener("click", async () => {
    const title = prompt("新项目名称", "新项目");
    if (title === null) return;
    await createProject(title.trim() || "新项目");
  });
  $("dialogNewProjectBtn").addEventListener("click", async () => {
    const title = prompt("新项目名称", "新项目");
    if (title === null) return;
    await createProject(title.trim() || "新项目");
  });
  $("addShotBtn").addEventListener("click", addShot);
  $("duplicateShotBtn").addEventListener("click", duplicateShot);
  $("deleteShotBtn").addEventListener("click", deleteShot);
  $("shotTitle").addEventListener("input", (event) => {
    S.shot.title = event.target.value.trim() || "未命名镜头";
    S.shot.updatedAt = now();
    renderShotList();
    scheduleSave();
  });
  Object.keys(FIELD_MAP).forEach((id) => $(id).addEventListener("input", fieldInput));
  ["lockCharacter", "lockStyle", "lockMotion", "lockAudio"].forEach((id) => $(id).addEventListener("change", fieldInput));
  $("finalPrompt").addEventListener("input", (event) => {
    S.shot.finalPrompt = event.target.value;
    S.shot.promptMode = "manual";
    $("promptMode").textContent = "手动编辑";
    updatePromptCount();
    renderPreflight();
    scheduleSave();
  });
  $("recomposeBtn").addEventListener("click", () => {
    S.shot.promptMode = "auto";
    composeIntoEditor();
    toast("已按当前字段与参考素材重新合成", "ok");
  });
  $("copyPromptBtn").addEventListener("click", () => copyText($("finalPrompt").value, "提示词已复制"));
  $("clearPromptBtn").addEventListener("click", () => {
    S.shot.finalPrompt = "";
    S.shot.promptMode = "manual";
    $("finalPrompt").value = "";
    $("promptMode").textContent = "手动编辑";
    updatePromptCount();
    renderPreflight();
    scheduleSave();
  });
  $("durationSeg").querySelectorAll("button").forEach((button) => {
    button.addEventListener("click", () => {
      S.shot.settings.duration = Number(button.dataset.value);
      renderSettings();
      scheduleSave();
    });
  });
  $("sizeSeg").querySelectorAll("button").forEach((button) => {
    button.addEventListener("click", () => {
      S.shot.settings.size = button.dataset.value;
      renderSettings();
      scheduleSave();
    });
  });
  $("generateBtn").addEventListener("click", generateVideo);
  $("addRefBtn").addEventListener("click", () => openFilePicker("shot"));
  $("addAnchorBtn").addEventListener("click", () => openFilePicker("anchor"));
  $("fileInput").addEventListener("change", async (event) => {
    const files = Array.from(event.target.files || []);
    event.target.value = "";
    await addFiles(files, S.addScope);
  });
  const dropZone = $("dropZone");
  dropZone.addEventListener("click", () => openFilePicker("shot"));
  dropZone.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      openFilePicker("shot");
    }
  });
  dropZone.addEventListener("dragover", (event) => {
    event.preventDefault();
    dropZone.classList.add("dragover");
  });
  dropZone.addEventListener("dragleave", () => dropZone.classList.remove("dragover"));
  dropZone.addEventListener("drop", async (event) => {
    event.preventDefault();
    dropZone.classList.remove("dragover");
    if (event.dataTransfer.files.length) await addFiles(event.dataTransfer.files, "shot");
  });
  const anchorZone = $("anchorZone");
  anchorZone.addEventListener("dragover", (event) => {
    if (event.dataTransfer.files.length) {
      event.preventDefault();
      anchorZone.style.borderColor = "rgba(192,132,252,.4)";
    }
  });
  anchorZone.addEventListener("dragleave", () => { anchorZone.style.borderColor = ""; });
  anchorZone.addEventListener("drop", async (event) => {
    if (!event.dataTransfer.files.length) return;
    event.preventDefault();
    anchorZone.style.borderColor = "";
    await addFiles(event.dataTransfer.files, "anchor");
  });
  $("jobsList").addEventListener("click", (event) => {
    const button = event.target.closest("[data-job-action]");
    if (!button) return;
    const card = button.closest("[data-task-id]");
    if (card) jobAction(card.dataset.taskId, button.dataset.jobAction);
  });
  $("refreshJobsBtn").addEventListener("click", () => {
    pollActiveJobs();
    renderJobs();
    toast("已刷新任务状态", "ok");
  });
  $("libraryBtn").addEventListener("click", () => {
    if (!$("libraryDialog").open) $("libraryDialog").showModal();
    if (!S.promptLibrary.length) loadPromptLibrary();
    else renderLibraryList();
  });
  $("libSearch").addEventListener("input", renderLibraryList);
  $("libCategory").addEventListener("change", renderLibraryList);
  $("guideBtn").addEventListener("click", () => $("guideDialog").showModal());
  $("skillBtn").addEventListener("click", () => $("guideDialog").showModal());
  $("copyAgentBriefBtn").addEventListener("click", () => copyText(agentBrief(), "Codex 任务模板已复制"));
  $("exportBtn").addEventListener("click", exportProject);
  $("importBtn").addEventListener("click", () => $("importInput").click());
  $("importInput").addEventListener("change", async (event) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    await importProject(file);
  });
  $("previewDialog").addEventListener("close", () => {
    if (S.previewUrl) URL.revokeObjectURL(S.previewUrl);
    S.previewUrl = null;
    $("previewBody").innerHTML = "";
  });
}

function openFilePicker(scope) {
  S.addScope = scope;
  $("fileInput").value = "";
  $("fileInput").click();
}

document.addEventListener("DOMContentLoaded", init);
})();
