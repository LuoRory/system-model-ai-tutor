const STORAGE_KEY = "system-model-ai-tutor-chat";
const SETTINGS_KEY = "system-model-ai-tutor-settings";
const MAX_IMAGES = 3;
const MAX_IMAGE_BYTES = 5 * 1024 * 1024;
const ALLOWED_IMAGE_TYPES = new Set(["image/png", "image/jpeg", "image/webp"]);

const form = document.querySelector("#chatForm");
const questionInput = document.querySelector("#question");
const submitButton = document.querySelector("#submitButton");
const clearButton = document.querySelector("#clearButton");
const settingsButton = document.querySelector("#settingsButton");
const statusBox = document.querySelector("#status");
const messagesBox = document.querySelector("#messages");
const chapterSelect = document.querySelector("#chapterSelect");
const suggestionsBox = document.querySelector("#suggestions");
const imageInput = document.querySelector("#imageInput");
const imageButton = document.querySelector("#imageButton");
const dropZone = document.querySelector("#dropZone");
const imagePreview = document.querySelector("#imagePreview");
const settingsDialog = document.querySelector("#settingsDialog");
const chatBaseUrl = document.querySelector("#chatBaseUrl");
const chatModel = document.querySelector("#chatModel");
const chatApiKey = document.querySelector("#chatApiKey");
const visionBaseUrl = document.querySelector("#visionBaseUrl");
const visionModel = document.querySelector("#visionModel");
const visionApiKey = document.querySelector("#visionApiKey");
const saveSettingsButton = document.querySelector("#saveSettingsButton");
const resetSettingsButton = document.querySelector("#resetSettingsButton");

let messages = loadMessages();
let chapters = [];
let selectedImages = [];
let modelOptions = null;
let userSettings = loadSettings();
const markdownRenderer = createMarkdownRenderer();

function loadMessages() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
  } catch {
    return [];
  }
}

function saveMessages() {
  const persisted = messages.slice(-40).map(({ images, ...message }) => message);
  localStorage.setItem(STORAGE_KEY, JSON.stringify(persisted));
}

function loadSettings() {
  try {
    return JSON.parse(localStorage.getItem(SETTINGS_KEY) || "{}");
  } catch {
    return {};
  }
}

function saveSettings() {
  localStorage.setItem(SETTINGS_KEY, JSON.stringify(userSettings));
}

function setLoading(isLoading) {
  submitButton.disabled = isLoading;
  questionInput.disabled = isLoading;
  submitButton.textContent = isLoading ? "生成中..." : "发送";
}

function renderMessages() {
  messagesBox.innerHTML = "";
  if (!messages.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.textContent = "选择章节或直接输入问题，开始课程答疑。";
    messagesBox.appendChild(empty);
    return;
  }

  for (const [messageIndex, message] of messages.entries()) {
    const item = document.createElement("article");
    item.className = `message ${message.role}`;

    const body = document.createElement("div");
    body.className = "message-body";
    if (message.role === "assistant") {
      body.innerHTML = renderMarkdown(message.content, message.sources || [], messageIndex);
    } else {
      body.textContent = message.content;
    }
    item.appendChild(body);

    if (message.role === "user" && message.images?.length) {
      item.appendChild(renderMessageImages(message.images));
    }

    if (message.role === "assistant") {
      const actions = document.createElement("div");
      actions.className = "message-actions";
      const copy = document.createElement("button");
      copy.type = "button";
      copy.className = "ghost";
      copy.textContent = "复制答案";
      copy.addEventListener("click", () => navigator.clipboard.writeText(message.content));
      actions.appendChild(copy);
      if (message.action === "backup-key") {
        const backup = document.createElement("button");
        backup.type = "button";
        backup.className = "ghost";
        backup.textContent = "配置备用 Key";
        backup.addEventListener("click", openBackupKeySettings);
        actions.appendChild(backup);
      }
      item.appendChild(actions);
    }

    if (message.sources?.length) {
      item.appendChild(renderSources(message.sources, messageIndex));
    }

    messagesBox.appendChild(item);
  }
  messagesBox.scrollTop = messagesBox.scrollHeight;
  typesetMath();
}

function renderMessageImages(images) {
  const wrapper = document.createElement("div");
  wrapper.className = "message-images";
  for (const [index, image] of images.entries()) {
    const img = document.createElement("img");
    img.src = image;
    img.alt = `已上传图片 ${index + 1}`;
    wrapper.appendChild(img);
  }
  return wrapper;
}

function renderImages() {
  imagePreview.innerHTML = "";
  for (const [index, image] of selectedImages.entries()) {
    const chip = document.createElement("div");
    chip.className = "image-chip";
    const img = document.createElement("img");
    img.src = image;
    img.alt = `上传图片 ${index + 1}`;
    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "×";
    remove.addEventListener("click", () => {
      selectedImages.splice(index, 1);
      renderImages();
    });
    chip.append(img, remove);
    imagePreview.appendChild(chip);
  }
}

function renderSources(sources, messageIndex) {
  const wrapper = document.createElement("div");
  wrapper.className = "sources";
  const title = document.createElement("h3");
  title.textContent = "课程资料来源";
  wrapper.appendChild(title);

  for (const [sourceIndex, source] of sources.entries()) {
    const item = document.createElement("article");
    item.className = "source-item";
    item.id = sourceAnchorId(messageIndex, sourceIndex + 1);
    const meta = document.createElement("div");
    meta.className = "source-meta";
    const location = source.page_or_slide || "全文";
    meta.textContent = `[${sourceIndex + 1}] ${source.chapter} · ${location} · ${source.title}`;
    const excerpt = document.createElement("p");
    excerpt.textContent = source.text;
    item.append(meta, excerpt);
    wrapper.appendChild(item);
  }
  return wrapper;
}

async function loadChapters() {
  const response = await fetch("/api/chapters");
  if (!response.ok) return;
  chapters = await response.json();
  chapterSelect.innerHTML = "";
  for (const chapter of chapters) {
    const option = document.createElement("option");
    option.value = chapter.id;
    option.textContent = chapter.title;
    chapterSelect.appendChild(option);
  }
  renderSuggestions();
}

async function loadModelOptions() {
  const response = await fetch("/api/model-options");
  if (!response.ok) return;
  modelOptions = await response.json();
  populateSettingsForm();
}

function populateSettingsForm() {
  const chatDefault = modelOptions?.defaults?.chat || {};
  const visionDefault = modelOptions?.defaults?.vision || {};
  chatBaseUrl.value = chatDefault.base_url || "";
  visionBaseUrl.value = visionDefault.base_url || "";
  fillModelSelect(
    chatModel,
    modelOptions?.models?.chat || [],
    allowedModelValue(modelOptions?.models?.chat || [], userSettings.chat?.model, chatDefault.model)
  );
  fillModelSelect(
    visionModel,
    modelOptions?.models?.vision || [],
    allowedModelValue(
      modelOptions?.models?.vision || [],
      userSettings.vision?.model,
      visionDefault.model
    )
  );
  chatApiKey.value = userSettings.chat?.api_key || "";
  visionApiKey.value = userSettings.vision?.api_key || "";
}

function allowedModelValue(models, preferred, fallback) {
  if (models.some((model) => model.value === preferred)) return preferred;
  if (models.some((model) => model.value === fallback)) return fallback;
  return models[0]?.value || "";
}

function fillModelSelect(select, models, selected) {
  select.innerHTML = "";
  for (const model of models) {
    const option = document.createElement("option");
    option.value = model.value;
    option.textContent = model.label;
    option.title = `${model.mode} · ${model.description}`;
    option.selected = model.value === selected;
    select.appendChild(option);
  }
}

function renderSuggestions() {
  const selected = chapterSelect.value || "全部章节";
  const chapter = chapters.find((item) => item.id === selected) || chapters[0];
  suggestionsBox.innerHTML = "";
  const groups = chapter?.groups || [];
  if (!groups.length) return;

  const title = document.createElement("h3");
  title.textContent = "快捷提问";
  suggestionsBox.appendChild(title);

  for (const [groupIndex, group] of groups.entries()) {
    const details = document.createElement("details");
    details.className = "guidance-group";
    details.open = groupIndex === 0;

    const summary = document.createElement("summary");
    summary.textContent = group.title;
    details.appendChild(summary);

    const questionList = document.createElement("div");
    questionList.className = "guidance-questions";

    for (const question of group.questions || []) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "suggestion";
      button.textContent = question;
      button.addEventListener("click", () => {
        questionInput.value = question;
        questionInput.focus();
      });
      questionList.appendChild(button);
    }

    details.appendChild(questionList);
    details.addEventListener("toggle", () => {
      if (!details.open) return;
      suggestionsBox
        .querySelectorAll(".guidance-group")
        .forEach((groupElement) => {
          if (groupElement !== details) {
            groupElement.removeAttribute("open");
          }
        });
    });
    suggestionsBox.appendChild(details);
  }
}

function requestHistory() {
  return messages
    .filter((item) => item.role === "user" || item.role === "assistant")
    .slice(-8)
    .map((item) => ({ role: item.role, content: item.content }));
}

async function sendQuestion() {
  const question = questionInput.value.trim();
  if (!question && !selectedImages.length) {
    statusBox.textContent = "请先输入问题或上传图片。";
    return;
  }

  const chapter = chapterSelect.value || "全部章节";
  const imagesForRequest = [...selectedImages];
  messages.push({
    role: "user",
    content: question || "请根据上传图片进行讲解。",
    images: imagesForRequest,
  });
  questionInput.value = "";
  selectedImages = [];
  renderImages();
  renderMessages();
  saveMessages();

  setLoading(true);
  statusBox.textContent = imagesForRequest.length
    ? "正在识别图片、检索课程资料并生成回答..."
    : "正在检索课程资料并生成回答...";

  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question,
        chapter,
        history: requestHistory(),
        images: imagesForRequest,
        client_config: buildClientConfig(),
      }),
    });
    const data = await response.json();
    if (!response.ok) {
      throw apiErrorFromResponse(data, response.status);
    }
    messages.push({
      role: "assistant",
      content: data.answer,
      sources: data.sources || [],
    });
    statusBox.textContent = "已完成。";
  } catch (error) {
    messages.push({
      role: "assistant",
      content: fallbackErrorMessage(error),
      sources: [],
      action: shouldSuggestBackupKey(error) ? "backup-key" : null,
    });
    statusBox.textContent = "请求失败。";
  } finally {
    setLoading(false);
    renderMessages();
    saveMessages();
    questionInput.focus();
  }
}

function buildClientConfig() {
  const config = {};
  const chat = {
    api_key: chatApiKey.value.trim(),
    model: chatModel.value,
  };
  const vision = {
    api_key: visionApiKey.value.trim(),
    model: visionModel.value,
  };
  if (chat.api_key) {
    config.chat = compactEndpoint(chat);
  }
  if (vision.api_key) {
    config.vision = compactEndpoint(vision);
  }
  return Object.keys(config).length ? config : null;
}

function compactEndpoint(endpoint = {}) {
  return {
    api_key: endpoint.api_key || undefined,
    model: endpoint.model || undefined,
  };
}

function apiErrorFromResponse(data, status) {
  const detail = data?.detail;
  if (detail && typeof detail === "object") {
    const error = new Error(detail.message || "请求失败");
    error.type = detail.type;
    error.status = status;
    return error;
  }
  const error = new Error(detail || "请求失败");
  error.status = status;
  return error;
}

function fallbackErrorMessage(error) {
  if (shouldSuggestBackupKey(error)) {
    return [
      `请求失败：${error.message}`,
      "",
      "系统默认 API 可能正忙、额度不足或临时不可用。你可以稍后重试；如果有个人 API Key，也可以点击下方“配置备用 Key”后再发送问题。",
    ].join("\n");
  }
  return `请求失败：${error.message}`;
}

function shouldSuggestBackupKey(error) {
  return (
    error.type === "model_error" &&
    !chatApiKey.value.trim() &&
    !visionApiKey.value.trim()
  );
}

function openBackupKeySettings() {
  populateSettingsForm();
  settingsDialog.showModal();
  if (!chatApiKey.value.trim()) {
    chatApiKey.focus();
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  sendQuestion();
});

messagesBox.addEventListener("click", (event) => {
  const link = event.target.closest(".source-link");
  if (!link) return;
  const targetId = link.getAttribute("href")?.slice(1);
  if (!targetId) return;
  const target = document.getElementById(targetId);
  if (!target) return;
  event.preventDefault();
  target.scrollIntoView({ behavior: "smooth", block: "start" });
  target.classList.add("highlight");
  window.history.replaceState(null, "", `#${targetId}`);
  window.setTimeout(() => target.classList.remove("highlight"), 2200);
});

questionInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    sendQuestion();
  }
});

chapterSelect.addEventListener("change", renderSuggestions);

clearButton.addEventListener("click", () => {
  messages = [];
  saveMessages();
  statusBox.textContent = "已清空本地会话。";
  renderMessages();
  questionInput.focus();
});

imageButton.addEventListener("click", () => imageInput.click());
imageInput.addEventListener("change", () => addImageFiles([...imageInput.files]));

dropZone.addEventListener("dragover", (event) => {
  event.preventDefault();
  dropZone.classList.add("dragover");
});

dropZone.addEventListener("dragleave", () => dropZone.classList.remove("dragover"));

dropZone.addEventListener("drop", (event) => {
  event.preventDefault();
  dropZone.classList.remove("dragover");
  addImageFiles([...event.dataTransfer.files]);
});

document.addEventListener("paste", (event) => {
  const files = [...event.clipboardData.files].filter((file) =>
    ALLOWED_IMAGE_TYPES.has(file.type)
  );
  if (files.length) {
    addImageFiles(files);
  }
});

settingsButton.addEventListener("click", () => {
  openBackupKeySettings();
});

saveSettingsButton.addEventListener("click", () => {
  userSettings = {
    chat: {
      model: chatModel.value,
      api_key: chatApiKey.value.trim(),
    },
    vision: {
      model: visionModel.value,
      api_key: visionApiKey.value.trim(),
    },
  };
  saveSettings();
  statusBox.textContent = "个人备用 API Key 设置已保存在本浏览器。";
  settingsDialog.close();
});

resetSettingsButton.addEventListener("click", () => {
  userSettings = {};
  saveSettings();
  populateSettingsForm();
  statusBox.textContent = "已恢复课程服务器默认配置。";
});

loadChapters();
loadModelOptions();
renderMessages();
renderImages();

async function addImageFiles(files) {
  for (const file of files) {
    if (!ALLOWED_IMAGE_TYPES.has(file.type)) {
      statusBox.textContent = "图片只支持 PNG、JPEG 或 WebP。";
      continue;
    }
    if (selectedImages.length >= MAX_IMAGES) {
      statusBox.textContent = `最多只能上传 ${MAX_IMAGES} 张图片。`;
      break;
    }
    if (file.size > MAX_IMAGE_BYTES) {
      statusBox.textContent = "单张图片不能超过 5MB。";
      continue;
    }
    selectedImages.push(await readFileAsDataUrl(file));
  }
  imageInput.value = "";
  renderImages();
}

function readFileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = reject;
    reader.readAsDataURL(file);
  });
}

function typesetMath() {
  if (window.MathJax?.typesetPromise) {
    window.MathJax.typesetPromise([messagesBox]).catch(() => {});
  }
}

function createMarkdownRenderer() {
  if (!window.markdownit) {
    throw new Error("markdown-it 未加载。");
  }
  return window.markdownit({
    html: false,
    linkify: true,
    breaks: true,
  });
}

function renderMarkdown(text, sources = [], messageIndex = 0) {
  const protectedMath = protectMath(text);
  const rawHtml = markdownRenderer.render(protectedMath.text);
  const safeHtml = window.DOMPurify
    ? window.DOMPurify.sanitize(rawHtml)
    : rawHtml;
  const restoredHtml = restoreMath(safeHtml, protectedMath.tokens);
  const template = document.createElement("template");
  template.innerHTML = restoredHtml;
  injectSourceLinks(template.content, sources, messageIndex);
  return template.innerHTML;
}

function protectMath(text) {
  const tokens = [];
  const normalized = text.replace(/\r\n/g, "\n");
  const protectedText = normalized.replace(
    /(\\\[[\s\S]*?\\\]|\$\$[\s\S]*?\$\$|\\\([\s\S]*?\\\))/g,
    (match) => {
      const token = `@@MATH_${tokens.length}@@`;
      const value = match.replace(/\n{2,}/g, "\n");
      tokens.push({ token, value });
      return token;
    }
  );
  return { text: protectedText, tokens };
}

function restoreMath(html, tokens) {
  let restored = html;
  for (const { token, value } of tokens) {
    restored = restored.replaceAll(token, escapeHtml(value));
  }
  return restored;
}

function injectSourceLinks(root, sources, messageIndex) {
  if (!sources.length) return;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode(node) {
      if (!node.nodeValue.includes("[")) return NodeFilter.FILTER_REJECT;
      if (isInsideSkippedSourceLinkNode(node.parentElement)) {
        return NodeFilter.FILTER_REJECT;
      }
      return NodeFilter.FILTER_ACCEPT;
    },
  });
  const nodes = [];
  while (walker.nextNode()) {
    nodes.push(walker.currentNode);
  }
  for (const node of nodes) {
    const fragment = sourceLinkedFragment(node.nodeValue, sources, messageIndex);
    if (fragment) {
      node.replaceWith(fragment);
    }
  }
}

function isInsideSkippedSourceLinkNode(element) {
  return Boolean(element?.closest("a, code, pre, kbd, samp, mjx-container"));
}

function sourceLinkedFragment(text, sources, messageIndex) {
  const pattern = /\[(\d+)\](?:\s*-\s*\[(\d+)\])?/g;
  const fragment = document.createDocumentFragment();
  let lastIndex = 0;
  let changed = false;
  for (const match of text.matchAll(pattern)) {
    fragment.append(document.createTextNode(text.slice(lastIndex, match.index)));
    const start = Number(match[1]);
    const end = match[2] ? Number(match[2]) : start;
    if (isValidSourceRange(start, end, sources)) {
      const min = Math.min(start, end);
      const max = Math.max(start, end);
      for (let number = min; number <= max; number += 1) {
        if (number > min) fragment.append(document.createTextNode("-"));
        fragment.append(createSourceLink(number, messageIndex));
      }
      changed = true;
    } else {
      fragment.append(document.createTextNode(match[0]));
    }
    lastIndex = match.index + match[0].length;
  }
  if (!changed) return null;
  fragment.append(document.createTextNode(text.slice(lastIndex)));
  return fragment;
}

function isValidSourceRange(start, end, sources) {
  return (
    Number.isInteger(start) &&
    Number.isInteger(end) &&
    start >= 1 &&
    end >= 1 &&
    start <= sources.length &&
    end <= sources.length
  );
}

function createSourceLink(number, messageIndex) {
  const link = document.createElement("a");
  link.className = "source-link";
  link.href = `#${sourceAnchorId(messageIndex, number)}`;
  link.textContent = `[${number}]`;
  return link;
}

function sourceAnchorId(messageIndex, sourceNumber) {
  return `source-${messageIndex}-${sourceNumber}`;
}

function escapeHtml(text) {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}
