const materialList = document.querySelector("#materialList");
const materialHint = document.querySelector("#materialHint");
const materialStats = document.querySelector("#materialStats");
const materialFeedback = document.querySelector("#materialFeedback");
const buildStatus = document.querySelector("#buildStatus");
const buildMiniStatus = document.querySelector("#buildMiniStatus");
const buildLogs = document.querySelector("#buildLogs");
const buildLogDetails = document.querySelector("#buildLogDetails");
const apiStatus = document.querySelector("#apiStatus");
const materialStatus = document.querySelector("#materialStatus");
const apiTestStatus = document.querySelector("#apiTestStatus");
const materialFilesInput = document.querySelector("#materialFiles");
const materialUploadButton = document.querySelector("#materialUploadButton");

const fields = {
  courseName: document.querySelector("#courseName"),
  embeddingBaseUrl: document.querySelector("#embeddingBaseUrl"),
  embeddingModel: document.querySelector("#embeddingModel"),
  embeddingApiKey: document.querySelector("#embeddingApiKey"),
  chatBaseUrl: document.querySelector("#chatBaseUrlSetup"),
  chatModel: document.querySelector("#chatModelSetup"),
  chatApiKey: document.querySelector("#chatApiKeySetup"),
  visionBaseUrl: document.querySelector("#visionBaseUrlSetup"),
  visionModel: document.querySelector("#visionModelSetup"),
  visionApiKey: document.querySelector("#visionApiKeySetup"),
};

const modelOptionLists = {
  embedding: document.querySelector("#embeddingModelOptions"),
  chat: document.querySelector("#chatModelOptions"),
  vision: document.querySelector("#visionModelOptions"),
};

const modelOptionsByKind = {
  embedding: [],
  chat: [],
  vision: [],
};

let buildTimer = null;
document.querySelector("#saveCourseConfig").addEventListener("click", saveCourseConfig);
document.querySelector("#saveModelConfig").addEventListener("click", saveModelConfig);
document.querySelector("#testModelConfig").addEventListener("click", testAllModels);
document.querySelector("#startBuild").addEventListener("click", startBuild);
materialFilesInput.addEventListener("change", uploadSelectedMaterials);

for (const button of document.querySelectorAll("[data-fetch-models]")) {
  button.addEventListener("click", () => fetchModels(button.dataset.fetchModels, button));
}
initializeModelMenus();

async function loadInitialState() {
  await loadCourseConfig();
  await loadModelConfig();
  await loadModelOptions();
  await refreshAllStatus();
}

async function loadCourseConfig() {
  const response = await fetch("/api/course-config");
  if (!response.ok) return;
  const config = await response.json();
  const courseName = config.course_name || "默认课程";
  fields.courseName.value = courseName;
  applyCourseName(courseName);
}

function applyCourseName(courseName) {
  const displayName = courseName || "默认课程";
  const title = `${displayName} AI 助教设置`;
  document.title = title;
  document.querySelector("#brandLink").textContent = title;
}

async function loadModelConfig() {
  const response = await fetch("/api/setup/model-config");
  if (!response.ok) return;
  const config = await response.json();
  fields.embeddingBaseUrl.value = config.embedding?.base_url || "";
  fields.embeddingModel.value = config.embedding?.model || "";
  fields.embeddingApiKey.value = config.embedding?.api_key || "";
  fields.chatBaseUrl.value = config.chat?.base_url || "";
  fields.chatModel.value = config.chat?.model || "";
  fields.chatApiKey.value = config.chat?.api_key || "";
  fields.visionBaseUrl.value = config.vision?.base_url || "";
  fields.visionModel.value = config.vision?.model || "";
  fields.visionApiKey.value = config.vision?.api_key || "";
}

async function loadModelOptions() {
  const response = await fetch("/api/model-options");
  if (!response.ok) return;
  const options = await response.json();
  fillModelOptions("chat", options.models?.chat || [], fields.chatModel.value);
  fillModelOptions("vision", options.models?.vision || [], fields.visionModel.value);
  fillModelOptions(
    "embedding",
    [{ value: options.defaults?.embedding?.model || fields.embeddingModel.value }],
    fields.embeddingModel.value,
  );
}

function fillModelOptions(kind, models, preferredValue = "") {
  const normalized = normalizeModelOptions(models);
  if (preferredValue) normalized.unshift({ value: preferredValue, label: preferredValue });
  const seen = new Set();
  modelOptionsByKind[kind] = normalized.filter((model) => {
    if (!model.value || seen.has(model.value)) return false;
    seen.add(model.value);
    return true;
  });
  fillDatalist(modelOptionLists[kind], modelOptionsByKind[kind]);
}

function fillDatalist(list, models, preferredValue = "") {
  if (!list) return;
  list.innerHTML = "";
  const seen = new Set();
  const normalized = normalizeModelOptions(models);
  if (preferredValue) normalized.unshift({ value: preferredValue, label: preferredValue });
  for (const model of normalized) {
    if (!model.value || seen.has(model.value)) continue;
    seen.add(model.value);
    const option = document.createElement("option");
    option.value = model.value;
    option.label = model.label || model.value;
    list.appendChild(option);
  }
}

function initializeModelMenus() {
  for (const kind of Object.keys(modelOptionsByKind)) {
    const endpoint = endpointFields(kind);
    const input = endpoint.model;
    const row = input.closest(".model-pick-row");
    if (!row) continue;
    const menu = document.createElement("div");
    menu.className = "model-option-menu";
    menu.hidden = true;
    row.appendChild(menu);

    input.addEventListener("focus", () => showModelMenu(kind, true));
    input.addEventListener("click", () => showModelMenu(kind, true));
    input.addEventListener("input", () => showModelMenu(kind, false));
    input.addEventListener("blur", () => window.setTimeout(() => hideModelMenu(kind), 140));
  }

  document.addEventListener("click", (event) => {
    if (event.target.closest(".model-pick-row")) return;
    hideAllModelMenus();
  });
}

function showModelMenu(kind, showAll = false) {
  const endpoint = endpointFields(kind);
  const row = endpoint.model.closest(".model-pick-row");
  const menu = row?.querySelector(".model-option-menu");
  if (!menu) return;
  const query = endpoint.model.value.trim().toLowerCase();
  const options = modelOptionsByKind[kind].filter((model) => {
    return showAll || !query || model.value.toLowerCase().includes(query);
  });
  if (!options.length) {
    menu.hidden = true;
    return;
  }
  menu.innerHTML = options
    .map((model) => {
      const label = model.label && model.label !== model.value ? `${model.label} (${model.value})` : model.value;
      return `<button type="button" data-model-value="${escapeHtml(model.value)}">${escapeHtml(label)}</button>`;
    })
    .join("");
  for (const button of menu.querySelectorAll("button")) {
    button.addEventListener("mousedown", (event) => event.preventDefault());
    button.addEventListener("click", () => {
      endpoint.model.value = button.dataset.modelValue || "";
      hideModelMenu(kind);
      endpoint.model.focus();
    });
  }
  menu.hidden = false;
}

function hideModelMenu(kind) {
  const row = endpointFields(kind).model.closest(".model-pick-row");
  const menu = row?.querySelector(".model-option-menu");
  if (menu) menu.hidden = true;
}

function hideAllModelMenus() {
  for (const kind of Object.keys(modelOptionsByKind)) hideModelMenu(kind);
}

function normalizeModelOptions(models) {
  return models
    .map((model) => {
      if (typeof model === "string") return { value: model, label: model };
      const value = model.value || model.label;
      return value ? { value, label: model.label || value } : null;
    })
    .filter(Boolean);
}

async function refreshAllStatus() {
  const response = await fetch("/api/setup/status");
  if (!response.ok) {
    setStatus("overallStatus", "warn", "本机访问受限");
    return;
  }
  const status = await response.json();
  renderStatus(status);
  renderMaterials(status.materials, status.needs_build);
  renderBuild(status.build);
}

function renderStatus(status) {
  const missing = status.config?.missing || [];
  const hasRequiredApi = missing.length === 0;
  const hasMaterials = Boolean(status.materials?.total);
  const indexExists = Boolean(status.index?.exists);
  const indexStale = Boolean(status.index?.stale);
  const needsBuild = Boolean(status.needs_build);

  apiStatus.innerHTML = hasRequiredApi
    ? statusState("done", "必填项完整")
    : statusState("missing", `缺少 ${missing.length} 项`);
  materialStatus.innerHTML = hasMaterials
    ? statusState("done", `${status.materials.total} 个文件`)
    : statusState("missing", "未上传");
  buildMiniStatus.innerHTML = indexExists && !indexStale
    ? statusState("done", "已生成")
    : statusState(needsBuild ? "warn" : "missing", needsBuild ? "需构建" : "未生成");
  setStatus("apiOverallStatus", hasRequiredApi ? "done" : "missing", hasRequiredApi ? "完成" : "未完成");
  setStatus("materialOverallStatus", hasMaterials ? "done" : "missing", hasMaterials ? `${status.materials.total} 个文件` : "未上传");
  setStatus("indexOverallStatus", indexExists && !indexStale ? "done" : needsBuild ? "warn" : "missing", indexExists && !indexStale ? "已生成" : needsBuild ? "需构建" : "未生成");
  setStatus("overallStatus", status.ready ? "done" : "warn", status.ready ? "已完成" : "未完成");
}

function statusState(kind, text, id = "") {
  const idAttr = id ? ` id="${id}"` : "";
  return `<span${idAttr} class="state state-${kind}"><i></i>${escapeHtml(text)}</span>`;
}

function setStatus(id, kind, text) {
  const node = document.querySelector(`#${id}`);
  if (!node) return;
  node.outerHTML = statusState(kind, text, id);
}

function renderMaterials(materials = {}, needsBuild = false) {
  const files = materials.files || [];
  const slides = materials.counts?.slides || 0;
  const reference = materials.counts?.reference || 0;
  materialStats.innerHTML = [
    `<span><strong>${files.length}</strong> 总文件</span>`,
    `<span><strong>${slides}</strong> PPTX</span>`,
    `<span><strong>${reference}</strong> 参考资料</span>`,
  ].join("");
  materialHint.textContent = needsBuild
    ? "资料已变化，需重新构建。"
    : files.length
      ? "新增或覆盖资料后需重新构建。"
      : "尚未上传课程资料。";
  if (!files.length) {
    materialList.innerHTML = '<div class="muted">尚未上传课程资料。</div>';
    return;
  }
  const rows = files
    .map(
      (file) => `
        <div class="material-row">
          <span>${escapeHtml(file.type)}</span>
          <strong title="${escapeHtml(file.path)}">${escapeHtml(file.path)}</strong>
        </div>`,
    )
    .join("");
  materialList.innerHTML = `<details class="material-details"><summary>查看资料列表（${files.length}）</summary><div class="material-list-scroll">${rows}</div></details>`;
}

function renderBuild(build = {}) {
  buildStatus.textContent = build.running
    ? `正在构建：${build.stage}`
    : build.ok
      ? `构建完成：${build.documents} 个文件，${build.chunks} 个片段，用时 ${build.elapsed_seconds}s`
      : build.error
        ? `构建失败：${build.error}`
        : "尚未开始构建。";
  buildLogs.textContent = (build.logs || []).join("\n") || "暂无构建日志。";
  buildLogDetails.open = Boolean(build.running || build.error);
}

async function saveCourseConfig() {
  const courseName = fields.courseName.value.trim() || "默认课程";
  await postJson("/api/setup/course-config", { course_name: courseName });
  fields.courseName.value = courseName;
  applyCourseName(courseName);
  await refreshAllStatus();
  materialFeedback.textContent = "课程名称已保存。";
}

async function saveModelConfig() {
  const payload = {
    embedding_base_url: fields.embeddingBaseUrl.value.trim(),
    embedding_model: fields.embeddingModel.value.trim(),
    embedding_api_key: fields.embeddingApiKey.value.trim(),
    chat_base_url: fields.chatBaseUrl.value.trim(),
    chat_model: fields.chatModel.value.trim(),
    chat_api_key: fields.chatApiKey.value.trim(),
    vision_base_url: fields.visionBaseUrl.value.trim(),
    vision_model: fields.visionModel.value.trim(),
    vision_api_key: fields.visionApiKey.value.trim(),
  };
  await postJson("/api/setup/model-config", payload);
  apiTestStatus.innerHTML = '<span class="state state-done"><i></i>模型 API 已保存。</span>';
  await refreshAllStatus();
}

async function testAllModels() {
  const button = document.querySelector("#testModelConfig");
  button.disabled = true;
  const oldText = button.textContent;
  button.textContent = "测试中...";
  apiTestStatus.innerHTML = '<span class="state state-warn"><i></i>正在测试 API...</span>';
  const tests = ["embedding", "chat"];
  if (hasAnyVisionConfig()) tests.push("vision");

  const results = [];
  for (const kind of tests) {
    try {
      const result = await postJson("/api/setup/test-model", {
        kind,
        endpoint: endpointPayload(kind),
      });
      results.push({
        kind,
        ok: Boolean(result.ok),
        message: result.message || (result.ok ? "测试成功" : "测试失败"),
      });
    } catch (error) {
      results.push({ kind, ok: false, message: error.message });
    }
  }
  if (!hasAnyVisionConfig()) {
    results.push({ kind: "vision", ok: true, message: "未配置，已跳过" });
  }

  apiTestStatus.innerHTML = results
    .map((result) => {
      const kindLabel = { embedding: "Embedding", chat: "Chat", vision: "Vision" }[result.kind];
      const stateClass = result.ok ? "state-done" : "state-warn";
      return `<span class="state ${stateClass}"><i></i>${kindLabel}: ${escapeHtml(result.message)}</span>`;
    })
    .join("");
  button.disabled = false;
  button.textContent = oldText;
  await refreshAllStatus();
}

function endpointPayload(kind) {
  const endpoint = endpointFields(kind);
  return {
    base_url: endpoint.baseUrl.value.trim(),
    model: endpoint.model.value.trim(),
    api_key: endpoint.apiKey.value.trim(),
  };
}

function hasAnyVisionConfig() {
  return Boolean(
    fields.visionBaseUrl.value.trim() ||
      fields.visionModel.value.trim() ||
      fields.visionApiKey.value.trim(),
  );
}

async function fetchModels(kind, button) {
  const endpoint = endpointFields(kind);
  if (!endpoint.baseUrl.value.trim() || !endpoint.apiKey.value.trim()) {
    apiTestStatus.innerHTML = `<span class="state state-warn"><i></i>${kindLabel(kind)}: 请先填写 Base URL 和 API Key。</span>`;
    endpoint.baseUrl.focus();
    return;
  }
  button.disabled = true;
  const oldText = button.textContent;
  button.textContent = "获取中...";
  try {
    const result = await postJson("/api/setup/list-models", {
      base_url: endpoint.baseUrl.value.trim(),
      api_key: endpoint.apiKey.value.trim(),
    });
    const models = result.models || [];
    fillModelOptions(kind, models.map((value) => ({ value })), endpoint.model.value || models[0] || "");
    if (!endpoint.model.value.trim() && models.length) endpoint.model.value = models[0];
    apiTestStatus.innerHTML = `<span class="state state-done"><i></i>${kindLabel(kind)}: 已获取 ${models.length} 个模型，可在 Model 输入框中选择。</span>`;
    showModelMenu(kind, true);
  } catch (error) {
    apiTestStatus.innerHTML = `<span class="state state-warn"><i></i>${kindLabel(kind)}: 获取失败，可继续手动输入模型名。${escapeHtml(error.message)}</span>`;
  } finally {
    button.disabled = false;
    button.textContent = oldText;
  }
}

function endpointFields(kind) {
  return {
    embedding: {
      baseUrl: fields.embeddingBaseUrl,
      model: fields.embeddingModel,
      apiKey: fields.embeddingApiKey,
    },
    chat: {
      baseUrl: fields.chatBaseUrl,
      model: fields.chatModel,
      apiKey: fields.chatApiKey,
    },
    vision: {
      baseUrl: fields.visionBaseUrl,
      model: fields.visionModel,
      apiKey: fields.visionApiKey,
    },
  }[kind];
}

function kindLabel(kind) {
  return { embedding: "Embedding", chat: "Chat", vision: "Vision" }[kind] || kind;
}

async function uploadSelectedMaterials() {
  const input = materialFilesInput;
  if (!input.files.length) return;
  const oldText = materialUploadButton.textContent;
  materialUploadButton.textContent = "上传中...";
  materialUploadButton.classList.add("is-busy");
  const form = new FormData();
  for (const file of input.files) form.append("files", file);
  try {
    const response = await fetch("/api/setup/upload-materials", {
      method: "POST",
      body: form,
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "上传失败");
    input.value = "";
    renderMaterials(data.materials, true);
    await refreshAllStatus();
    materialFeedback.textContent = `已上传 ${data.saved.length} 个文件，需重新构建。`;
  } catch (error) {
    materialFeedback.textContent = `上传失败：${error.message}`;
  } finally {
    materialUploadButton.textContent = oldText;
    materialUploadButton.classList.remove("is-busy");
  }
}

async function startBuild() {
  await postJson("/api/setup/build", {});
  buildLogDetails.open = true;
  window.clearInterval(buildTimer);
  buildTimer = window.setInterval(refreshBuildStatus, 1500);
  await refreshAllStatus();
  await refreshBuildStatus();
}

async function refreshBuildStatus() {
  const response = await fetch("/api/setup/build-status");
  if (!response.ok) return;
  const build = await response.json();
  renderBuild(build);
  await refreshAllStatus();
  if (!build.running) {
    window.clearInterval(buildTimer);
  }
}

async function postJson(url, payload) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || "请求失败");
  return data;
}

function escapeHtml(text) {
  return String(text)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

loadInitialState().catch((error) => {
  setStatus("overallStatus", "warn", `初始化失败：${error.message}`);
});
