# 游戏申报智能审批系统

这是一个纯技术验证项目，探索通过LLM的方式来做常规的文档申报自动审批，以此对这种方式的能力边界有一个概念。

操作流程：上传申报文档 → 解析章节 → 逐条规则比对 → 生成审批报告 → 点击结论定位原文。

技术架构：**React + Vite / FastAPI / SQLite**

假定：
申报的文档已经解析并转换成了markdown格式。
不需要对图片的内容进行审查。

## 功能演示视频

[▶ 点击观看功能讲解演示视频（约 3 分 17 秒，女声配音）](docs/demo/game-review-demo.mp4)

[![功能演示视频](docs/screenshots/01-docs.png)](docs/demo/game-review-demo.mp4)

## 界面截图

### 申报管理

![申报管理](docs/screenshots/01-docs.png)

### 上传文档

![上传文档](docs/screenshots/02-upload.png)

### 规则提示词维护

![规则提示词维护](docs/screenshots/03-rules.png)

### 大模型配置

![大模型配置](docs/screenshots/04-settings.png)

### 审批报告

![审批报告](docs/screenshots/05-report.png)

### 审计日志

![审计日志](docs/screenshots/06-audit.png)

## 一、目录结构

```
game-review/
├─ backend/
│  ├─ app/
│  │  ├─ main.py       接口层：上传、列表、发起审批、报告、章节、示例载入
│  │  ├─ engine.py     审批引擎：逐条执行规则、更新进度、汇总
│  │  ├─ rules.py      规则库：11 条规则全部采用提示词，声明送审章节范围
│  │  ├─ llm.py        大模型调用（OpenAI 兼容接口，未配置则降级）
│  │  ├─ parsers.py    文档解析：md/txt 原生，docx，pdf（需 PyMuPDF）
│  │  └─ db.py         SQLite 数据访问层
│  ├─ seed/            3 份示例申报文档（可直接载入体验）
│  └─ requirements.txt
├─ docs/
│  ├─ rule/            审批规则与 LLM 提示词库
│  ├─ submit/          示例申报文档
│  └─ screenshots/     README 界面截图
└─ frontend/
   ├─ index.html / report.html / settings.html   主页面、审批报告页、模型配置页入口
   ├─ src/App.jsx      主页面：上传、申报管理、规则维护、审计日志
   ├─ src/ReportPage.jsx   审批报告独立页面
   ├─ src/SettingsPage.jsx 大模型配置页面
   ├─ src/api.js
   └─ src/styles.css   蓝白配色，与原型一致
```

## 二、启动

```bash
# 1) 后端
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# 2) 前端（另开终端）
cd frontend
npm install
npm run dev        # 开发：http://localhost:5173，/api 自动代理到 8000
# 或构建后由后端直接托管
npm run build      # 产物在 frontend/dist，后端启动时自动挂载到 /
```

打开 <http://localhost:5173> → 点「载入示例」→ 对任一文档点「智能审批」→ 「查看报告」（独立页面 `/report.html?doc={文档ID}`，左侧为审查条目列表，右侧自上而下为统计、规则详情与文档原文）→ 「审计日志」查看每条规则的输入（提示词、送审材料）与模型输出，也可直接访问审计链接 `/?doc={文档ID}&view=logs`。

## 三、审核规则（当前 11 条）

| 编号    | 名称                  | 判定方式 | 定位章节  |
| ----- | ------------------- | ---- | ----- |
| V-002 | 章节完整性（00～10）        | 提示词  | —     |
| V-001 | 必填要素齐全（版号/类型/付费/适龄） | 提示词  | 01    |
| V-025 | 名称含阿拉伯数字            | 提示词  | 00    |
| V-017 | 红线词库命中              | 提示词  | 命中章节  |
| V-019 | 章节内容完整性（空章节）        | 提示词  | 对应章节  |
| V-013 | 枚举值合法性（付费模式/联网方式）   | 提示词  | 01    |
| L-03  | 敏感题材说明充分性           | 提示词  | 03    |
| L-06  | 概率公示清晰度             | 提示词  | 05    |
| L-08  | 防沉迷说明实质充分           | 提示词  | 06    |
| L-09  | 自审清单与整改自洽           | 提示词  | 08    |
| L-13  | 文档内部表述矛盾            | 提示词  | 01/07 |

**判定方式**：全部规则由大模型按提示词审查，不再包含代码判定逻辑。规则提示词保存在 SQLite 的 `rules` 表中（首次启动时由 `rules.py` 的默认规则自动写入），可在前端「规则维护」中查看、编辑与恢复默认；每条规则同时声明送审材料范围（指定章节正文、章节清单或全文），由引擎组装后逐条调用模型。

## 四、接入大模型

所有规则均依赖大模型。推荐打开「模型配置」页面（`/settings.html`，顶部菜单栏「模型配置」入口）填写 API Key、接口地址与模型名称，保存到 SQLite 后立即生效，无需重启。

也可通过环境变量配置（SQLite 中的配置优先于环境变量）：

```bash
export LLM_API_KEY=sk-xxx
export LLM_BASE_URL=https://api.openai.com/v1   # 或任意兼容网关
export LLM_MODEL=gpt-4o-mini
```

模型输出被强制为 `{"verdict","evidence","section_no","message","suggestion","confidence","need_human"}` JSON，证据必须是逐字摘录；未配置大模型或调用失败时，该条规则标记为「需人工复核」，不会中断审批。

## 五、接口

| 方法     | 路径                           | 说明                                        |
| ------ | ---------------------------- | ----------------------------------------- |
| GET    | /api/health                  | 健康检查，返回是否已接入大模型                           |
| GET    | /api/settings                | 读取大模型配置（Key 脱敏）                           |
| PUT    | /api/settings                | 保存大模型配置（`api_key` / `base_url` / `model`） |
| GET    | /api/rules                   | 规则清单（读取 SQLite 中的提示词）                     |
| PUT    | /api/rules/{rule\_id}        | 修改规则提示词（body：`{"prompt": "..."}`）         |
| POST   | /api/rules/{rule\_id}/reset  | 将规则提示词恢复为默认                               |
| POST   | /api/documents               | 上传（multipart 字段 `file`）                   |
| GET    | /api/documents               | 列表（含进度与汇总）                                |
| GET    | /api/documents/{id}          | 详情                                        |
| DELETE | /api/documents/{id}          | 删除                                        |
| POST   | /api/documents/{id}/review   | 发起审批（后台异步）                                |
| GET    | /api/documents/{id}/report   | 审批报告（规则逐条结果）                              |
| GET    | /api/documents/{id}/logs     | 审计日志（最近一次审批每条规则的输入与模型输出）                  |
| GET    | /api/documents/{id}/sections | 章节原文（用于定位）                                |
| POST   | /api/seed                    | 载入 seed/ 下示例文档                            |

## 六、已知边界

- 进度按阶段跳变（解析→抽取→比对→报告），不是真实百分比。
- PDF 仅解析文字层，扫描件不可用；docx 按标题样式/编号切分章节。
- 模型结论仅作辅助，`need_human=1` 的条目必须人工复核后才能进入审批意见。
- 全部规则均为提示词审查，未配置 `LLM_API_KEY` 时所有规则结果均为「需人工复核」。
