# 通用课程 AI 助教

这是一个“单课程本地部署”的通用课程 AI 助教框架。学生可以在自己的电脑上启动本地网页向导，填写模型 API、上传课程资料，并一键生成 RAG 知识库和课程学习引导。

`main` 分支面向学生自用优先，不包含具体课程资料、向量索引或课程专用工具页。课程专用发布版可以通过独立分支维护。

## 学生快速开始

```powershell
git clone <GitHub 仓库地址>
cd <项目目录>
conda create -n campus-rag python=3.11 -y
conda activate campus-rag
pip install -r requirements.txt
.\start_student.ps1
```

脚本会检查 Python、依赖、端口和项目目录，然后启动本地服务并打开：

```text
http://127.0.0.1:8000/setup
```

本地设置页会完成：

1. 填写课程名称。
2. 填写 embedding/chat API；vision API 可选。
3. 分项测试 embedding/chat/vision。
4. 上传 PPTX、PDF、TXT、MD、HTML 课程资料。
5. 一键生成 RAG 索引和课程引导。
6. 进入课程问答页。

## 主要功能

- 本地配置向导：写入 `.env` 和 `data/course_config.json`，无需手动编辑文件。
- 资料上传：PPTX 自动进入 `knowledge/slides/`，其他支持格式进入 `knowledge/reference/`，同名文件覆盖。
- 一键构建：顺序生成 `storage/index.json` 和 `data/course_guidance.json`，页面显示阶段和日志。
- 课程 RAG 问答：基于上传资料回答，正文 `[1]`、`[1]-[3]` 可跳转到底部来源。
- 图片提问：配置 vision 后支持选择、拖拽、粘贴 PNG/JPEG/WebP，最多 3 张，每张最多 5MB。
- Markdown 与公式渲染：本地 `markdown-it`、`DOMPurify` 和 MathJax 渲染回答。
- 工具中心：`static/pages/*.html` 会自动出现在“概念可视化”入口。
- 隐私边界：后端不保存学生问题、图片、回答内容或学生 key。

## 目录结构

- `app/`：FastAPI 后端、RAG、模型客户端、prompt、setup 接口
- `knowledge/slides/`：课程 PPTX
- `knowledge/reference/`：教材 PDF、课程大纲、讲义、补充资料
- `storage/`：本地向量索引输出目录，默认不提交
- `data/course_config.example.json`：课程配置模板
- `data/course_config.json`：本地课程配置，默认不提交
- `data/course_guidance.json`：离线生成的课程引导，默认不提交
- `static/setup.html`：本地首次配置向导
- `static/index.html`：课程问答主页
- `static/tools.html`：概念可视化工具中心
- `start_student.ps1`：学生自用本地启动脚本

## Conda 安装

```powershell
conda create -n campus-rag python=3.11 -y
conda activate campus-rag
pip install -r requirements.txt
```

如果 Conda 没有包目录写入权限，先配置用户目录缓存：

```powershell
mkdir $env:USERPROFILE\.conda\pkgs
conda config --add pkgs_dirs $env:USERPROFILE\.conda\pkgs
```

也可以使用 Python venv：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## 启动脚本

```powershell
.\start_student.ps1
```

脚本会：

- 检查 Python 是否可用。
- 检查关键项目文件是否存在。
- 检查依赖是否已安装。
- 检查端口 `8000` 是否被占用。
- 创建 `knowledge/`、`data/`、`storage/` 等本地目录。
- 以 `127.0.0.1:8000` 启动服务。

脚本不会自动创建 conda 环境或安装依赖；检查失败时会给出需要执行的命令。

## Setup 向导安全边界

Setup 写配置、上传资料和触发构建的接口只允许本机访问，即 `127.0.0.1`、`localhost` 或 `::1`。这适合学生在自己电脑上使用，避免局域网其他设备误改配置或覆盖资料。

普通问答页仍可以手动改用局域网方式启动：

```powershell
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

此时同一局域网设备访问：

```text
http://<部署电脑内网IP>:8000
```

## 手动配置方式

如果不使用 setup 向导，也可以手动复制配置：

```powershell
Copy-Item .env.example .env
Copy-Item data\course_config.example.json data\course_config.json
notepad .env
notepad data\course_config.json
```

`.env` 示例：

```env
EMBEDDING_API_KEY=replace_with_embedding_api_key
EMBEDDING_BASE_URL=https://your-embedding-provider.example/v1
EMBEDDING_MODEL=replace_with_embedding_model

CHAT_API_KEY=replace_with_chat_api_key
CHAT_BASE_URL=https://your-chat-provider.example/v1
CHAT_MODEL=replace_with_chat_model

VISION_API_KEY=replace_with_vision_api_key
VISION_BASE_URL=https://your-vision-provider.example/v1
VISION_MODEL=replace_with_vision_model
```

`EMBEDDING_*` 和 `CHAT_*` 必填；`VISION_*` 可选，未配置时图片提问不可用。

## 手动资料和构建

支持格式：

- `pptx`：按幻灯片提取文本，并记录“幻灯片 N”
- `pdf`：按页提取文本，并记录“第 N 页”
- `txt`、`md`、`html`：作为普通文本资料

推荐目录：

```text
knowledge/
  slides/
    01-课程导论.pptx
    02-核心概念.pptx
  reference/
    教材.pdf
    课程大纲.md
```

手动重建索引和课程引导：

```powershell
python -m app.rag
python scripts/generate_course_guidance.py
```

Setup 页面的一键构建会自动执行这两个步骤。索引成功即可进入问答；课程引导失败时会使用默认快捷问题。上传或覆盖资料后，设置页会提示需要重新构建；构建消耗与资料数量和文本长度相关。

## 概念可视化工具

把交互 HTML 页面放入：

```text
static/pages/
```

然后访问：

```text
http://127.0.0.1:8000/static/tools.html
```

工具中心会自动扫描并显示入口。本项目当前只保留工具中心架构；后续可以扩展“大模型生成概念可视化页”的离线流程。

## 开发检查

```powershell
node --check static\app.js
node --check static\tools.js
node --check static\setup.js
conda run -n campus-rag python -m compileall app scripts
```

功能验收：

- 删除 `.env` 和 `data/course_config.json` 后，启动服务能进入 `/setup`。
- Setup 只要求填写课程名，并可保存模型配置。
- embedding/chat 可分项测试；vision 未配置时可跳过。
- 上传 PPTX/PDF/MD 后自动进入正确目录。
- 一键构建生成 `storage/index.json`；引导失败时仍可问答。
- 纯文本问答正文出现 `[1]` 引用，并可跳转到底部来源。
- 图片提问在 vision 配置完成后可用。

## 安全与提交边界

- 不要提交真实 `.env` 或 API Key。
- `main` 默认忽略 `knowledge/`、`storage/`、`data/course_config.json` 和 `data/course_guidance.json`。
- 如果要发布某门课程的成熟版本，建议新建课程分支，再根据授权决定是否提交向量索引、课程引导或课程专用工具页。
- 后端不保存学生问题、图片、回答内容或学生 key。
- PPTX 中如果大量内容是图片或公式截图，RAG 索引只能读取可提取文本；图片题目可通过视觉模型理解。
