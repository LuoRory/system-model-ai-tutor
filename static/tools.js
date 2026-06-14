const toolGrid = document.querySelector("#toolGrid");
const brandLink = document.querySelector("#brandLink");
const toolsTitle = document.querySelector("#toolsTitle");
const toolsSubtitle = document.querySelector("#toolsSubtitle");

let courseConfig = null;

async function loadCourseConfig() {
  const response = await fetch("/api/course-config");
  if (!response.ok) return;
  courseConfig = await response.json();
  const ui = courseConfig.ui || {};
  document.title = ui.tools_title || "概念可视化";
  brandLink.textContent = ui.brand || courseConfig.assistant_name || "课程 AI 助教";
  toolsTitle.textContent = ui.tools_title || "概念可视化";
  toolsSubtitle.textContent =
    ui.tools_subtitle || "打开课程关键概念的交互演示页面，配合资料和问答理解概念含义。";
}

async function loadTools() {
  const response = await fetch("/api/tools");
  if (!response.ok) {
    renderEmpty("无法读取工具列表。");
    return;
  }
  const tools = await response.json();
  if (!tools.length) {
    renderEmpty(
      courseConfig?.ui?.empty_tools ||
        "暂无可视化工具。把 HTML 文件放入 static/pages/ 后会自动显示。"
    );
    return;
  }

  toolGrid.innerHTML = "";
  for (const tool of tools) {
    const card = document.createElement("a");
    card.className = "tool-card";
    card.href = tool.url;
    const title = document.createElement("h2");
    title.textContent = tool.title;
    const description = document.createElement("p");
    description.textContent = tool.description;
    card.append(title, description);
    toolGrid.appendChild(card);
  }
}

function renderEmpty(text) {
  toolGrid.innerHTML = "";
  const empty = document.createElement("div");
  empty.className = "empty-state";
  empty.textContent = text;
  toolGrid.appendChild(empty);
}

loadCourseConfig().finally(loadTools);
