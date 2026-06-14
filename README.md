# 《模型分析与系统控制》课程 AI 助教

> 当前分支：`course-model-analysis-control`
>
> 这是《模型分析与系统控制》课程成熟发布版，已包含课程资料生成的本地向量索引 `storage/` 和章节学习引导 `data/chapter_guidance.json`。仓库不包含原始 PPT/PDF/教材文件，也不包含真实 `.env` 或 API Key。

这是面向《模型分析与系统控制》本科课程的校园局域网 AI 助教网站。学生可以在自己的电脑上部署，用课程 PPT、教材和课程大纲建立本地知识库，再通过浏览器进行 RAG 问答和概念可视化学习。

系统默认使用本机 `.env` 中配置的模型额度。浏览器里也可以填写个人备用 API Key，该 key 只保存在当前浏览器 `localStorage`，后端不保存。

## 学生快速开始

```powershell
git clone <GitHub 仓库地址>
cd <项目目录>
git switch course-model-analysis-control
conda create -n campus-rag python=3.11 -y
conda activate campus-rag
pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
```

课程发布分支已包含向量索引和章节引导。配置 `.env` 后可直接启动：

```powershell
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

本机访问：

```text
http://127.0.0.1:8000
```

如教师更新课程资料，再将 PPT/PDF 放入 `knowledge/` 后重新运行：

```powershell
python -m app.rag
python scripts/generate_chapter_guidance.py
```

本仓库不包含课程 PPT、教材或真实 API Key。请使用自己的 API Key。

## 主要功能

- 课程问答：支持连续追问、Enter 发送、Shift+Enter 换行、复制答案、清空本地会话。
- 来源引用：回答正文中的 `[1]`、`[1]-[3]` 可跳转到底部课程资料来源。
- 图片提问：支持选择、拖拽、粘贴 PNG/JPEG/WebP 图片，最多 3 张，每张最多 5MB。
- 个人备用 Key：服务器额度不足时，学生可在右上角“备用 Key”中填写个人 chat/vision API Key。
- 繁忙提示：系统默认 API 繁忙、额度不足或出错时，页面会提示学生配置个人备用 Key。
- 章节引导：学生可选择章节，并使用快捷提问理解概念、模型假设、公式和例题思路。
- 概念可视化：`static/pages/` 中的 HTML 演示会自动出现在“概念可视化”工具中心。
- 隐私边界：后端不保存学生问题、图片、回答内容或学生 key。

## 目录结构

- `app/`：FastAPI 后端、RAG、模型客户端、课程 prompt
- `knowledge/slides/`：每章 PPTX，主要 RAG 资料
- `knowledge/reference/`：教材 PDF、课程大纲、补充资料
- `storage/`：本地向量索引输出目录
- `data/chapter_guidance.json`：离线生成的章节学习引导问题
- `static/index.html`：课程问答主页
- `static/tools.html`：概念可视化工具中心
- `static/pages/`：可视化交互 HTML 页面
- `static/vendor/`：本地 Markdown 渲染和 HTML 清理依赖

## 详细安装

### Conda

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

### Python venv

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## 配置模型服务

复制 `.env.example` 为 `.env`：

```powershell
Copy-Item .env.example .env
notepad .env
```

配置三组模型服务：

```env
EMBEDDING_API_KEY=your_embedding_api_key
EMBEDDING_BASE_URL=http://10.119.13.136/v1
EMBEDDING_MODEL=text-embedding-3-small

CHAT_API_KEY=your_chat_api_key
CHAT_BASE_URL=https://models.sjtu.edu.cn/api/v1/chat/completions
CHAT_MODEL=deepseek-chat

VISION_API_KEY=your_vision_api_key
VISION_BASE_URL=https://models.sjtu.edu.cn/api/v1/chat/completions
VISION_MODEL=qwen3vl
```

缺少任一 `BASE_URL`、`API_KEY` 或 `MODEL` 时，应用会明确报错并停止正常启动。

浏览器设置页不能修改 Base URL。可选模型按能力分组：

- 对话模型：`deepseek-chat`、`deepseek-reasoner`、`minimax-m2.5`、`qwen3coder`
- 图片模型：`qwen3vl`

## 添加课程资料

推荐目录：

```text
knowledge/
  slides/
    ME2232-Lecture-2-Laplace Transform.pptx
    ME2232-Lecture-3-Inverse Laplace Transform for Solving ODEs.pptx
  reference/
    教材.pdf
    课程大纲.md
```

当前支持：

- `pptx`：按幻灯片提取文本，并记录“幻灯片 N”
- `pdf`：按页提取文本，并记录“第 N 页”
- `txt`、`md`、`html`：作为普通文本资料

章节会优先从文件名推断，例如 `ME2232-Lecture-14-Frequency Response.pptx` 会显示为 `14-Frequency Response`，并按 Lecture 数字升序排列。

## 重建索引

替换或新增课程资料后，在部署机器命令行执行：

```powershell
python -m app.rag
```

成功时会输出类似：

```text
Indexed 4 document(s), 120 chunk(s).
```

正式版不提供 HTTP 重建索引接口。

## 生成章节学习引导

上线前建议为每章 PPT 生成一次学习引导问题：

```powershell
python scripts/generate_chapter_guidance.py
```

脚本读取：

```text
knowledge/slides/ME2232-Lecture-*.pptx
```

并生成：

```text
data/chapter_guidance.json
```

上线或自用前建议检查该文件，确认重点章节的问题贴合 PPT 内容。

测试前几章可用：

```powershell
python scripts/generate_chapter_guidance.py --limit 2
```

## 启动服务

```powershell
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

本机访问：

```text
http://127.0.0.1:8000
```

查询 Windows 内网 IP：

```powershell
ipconfig
```

同一校园局域网内的其他设备访问：

```text
http://<部署电脑内网IP>:8000
```

如果其他电脑无法访问，检查 Windows 防火墙是否允许 Python 或端口 `8000` 的入站连接。

## 添加概念可视化页面

把交互 HTML 文件放入：

```text
static/pages/
```

然后访问：

```text
http://127.0.0.1:8000/static/tools.html
```

工具中心会自动读取这些页面并显示入口。

## 上线验收

```powershell
python -m app.rag
python scripts/generate_chapter_guidance.py
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

开发检查：

```powershell
conda run -n campus-rag python -m compileall app scripts
node --check static\app.js
```

浏览器检查：

- 纯文本问答能返回答案，并在正文中出现可点击 `[1]` 来源。
- 上传图片后可结合图片和课程资料回答。
- 刷新页面后本地会话保留，但图片不会恢复。
- 右上角“备用 Key”不填写时使用服务器配置；填写后使用个人 key。
- 概念可视化工具中心能列出 `static/pages/` 中的 HTML 页面。

## 注意事项

- 不要把真实 `.env` 放到公开仓库。
- 仓库默认忽略 `knowledge/` 中的课程资料、`storage/` 向量索引和 `data/chapter_guidance.json`。
- 后端不保存学生问题、图片、回答内容或学生 key。
- 学生个人 API Key 只保存在学生浏览器本地。
- 问答答案使用本地 `markdown-it` 和 `DOMPurify` 渲染 Markdown，不依赖外网 CDN；不要删除 `static/vendor/markdown-it.min.js` 和 `static/vendor/purify.min.js`。
- PPTX 中如果大量内容是图片或公式截图，RAG 索引只能读取可提取文本；学生上传题目截图时会走视觉模型理解图片内容。
- 本地 JSON 向量索引适合课程级资料规模；资料量很大时再考虑专用向量数据库。
