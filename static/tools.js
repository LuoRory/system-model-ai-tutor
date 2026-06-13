const toolGrid = document.querySelector("#toolGrid");

async function loadTools() {
  const response = await fetch("/api/tools");
  if (!response.ok) {
    renderEmpty("无法读取工具列表。");
    return;
  }
  const tools = await response.json();
  if (!tools.length) {
    renderEmpty("暂无可视化工具。把 HTML 文件放入 static/pages/ 后会自动显示。");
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

loadTools();
