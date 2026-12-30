# 书童（Pagekin / AI Novel Writer）界面与 AI 配置结构参考

> 整理日期：2026-12-30 · 来源：本机 `D:\Pagekin`（Electron 安装包，version 1.5.6）+ `%APPDATA%\ai-novel-writer-data` 实际配置文件
> 用途：给「AI 任务工作台」的界面与 AI 配置设计做参考。所有密钥字段仅列结构，不落任何真实值。

---

## 一、界面结构（做什么用）

书童是一个 Electron + React + TypeScript 的本地优先写作工作台。设置页分区用 `settingsSection` 状态切换，已知分区 id：`llm`（AI 模型）、`stage-models`（分工模型），另有检索模型、重排模型等子面板。

### 1.1 主界面（作品内导航）

| 区块 | 说明 |
|---|---|
| 正文 | 章节写作 / 草稿 / 定稿 |
| 设定 | 作品设定、故事秘密、写作风格 |
| 角色 | 角色卡、别名、出场带入策略、角色状态时间线 |
| 蓝图 | 章节蓝图、剧情大纲 |
| 知识库 | 创作资料 / 定稿章节 / 拆书参考，支持向量检索 |
| 运行侧 | 任务运行面板：查看当前任务、取消任务、查看用了哪份资料 |
| 统计 | 使用统计、手写字数 |
| 设置 | 模型、项目备份、数据与隐私等 |
| 作品 | 作品列表与最近项目 |

### 1.2 设置页 · AI 模型（`llm` 分区）

页面结构：**模型列表 → 每条模型「设为默认 / 删除」→ 添加模型（进入编辑表单）**。检索模型单独一栏，有「检索模型是必需配置」的提示与免费 SiliconFlow 引导。

### 1.3 设置页 · 分工模型（`stage-models` 分区）

给写作流程各环节单独指定模型（不指定即用默认模型）。

| 环节 id | 中文含义 |
|---|---|
| `planning` | 策划（设定、大纲、蓝图、文风分析） |
| `drafting` | 写正文（写章、批量章节、编辑） |
| `review` | 审稿 |
| `refinement` | 修稿（按意见改稿） |
| `finalization` | 定稿后整理（剧情要点、角色状态） |

---

## 二、模型配置结构（核心）

### 2.1 数据存放位置

书童的全局配置不在安装目录，而在两处：

| 文件 | 说明 |
|---|---|
| `%APPDATA%\ai-novel-writer-data\generations\<uuid>\models.json` | 模型列表（数组） |
| `%APPDATA%\ai-novel-writer-data\generations\<uuid>\config.json` | 默认模型、分工、主题、代理等 |
| `...\recent-projects.json` | 最近作品列表 |
| `...\usage-stats.json` / `writing-stats.json` | 用量与写作统计 |
| `...\prompts\` | 提示词目录 |

另有 `.migration`（迁移日志/回执）与多份带时间戳的 `*.bak_YYYYMMDD_HHMMSS` 备份。

### 2.2 一条模型的字段（`models.json` 数组元素）

实际样例结构（apiKey 已脱敏）：

```json
{
  "id": "a1000000-0000-4000-8000-000000000001",
  "provider": "custom",
  "protocol": "openai",
  "baseUrl": "http://127.0.0.1:8787/v1",
  "apiKey": "***REDACTED***",
  "modelName": "qwen4-max",
  "maxTokens": 131072,
  "purposes": ["generation"]
}
```

字段含义与校验规则（来自主进程校验逻辑）：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `id` | string | 是 | 唯一标识（UUID）；重复 id 会被拒绝保存 |
| `provider` | string | 否 | 服务商标识，见 2.3 预置清单；自定义为 `custom` |
| `protocol` | string | 否 | 调用协议，默认 `openai`；枚举：`openai` / `openai-responses` / `gemini` / `anthropic` |
| `baseUrl` | string | 是 | 接口地址（如 `https://api.openai.com` 或本地 `http://127.0.0.1:8787/v1`） |
| `apiKey` | string | 视服务 | 密钥；本机/局域网模型可以不填；永远只脱敏展示 |
| `modelName` | string | 是 | 模型名，可从端点拉列表选，也可手填 |
| `maxTokens` | number | 是 | 最大输出 Tokens（上下文窗口另算） |
| `purposes` | string[] | 否 | 用途，默认 `["generation"]`；枚举：`generation`（生成）/ `embedding`（向量）/ `rerank`（重排） |
| `name` | string | 否 | 展示用名称（校验逻辑里允许出现） |
| `capabilities` | object | 否 | 能力声明，见 2.4 |
| `reasoningMapping` | object | 否 | 思考档位映射，见 2.5 |
| `learnedContextWindow` | object | 否 | 自动学到的上下文窗口（内部自用） |

### 2.3 服务商（provider）预置清单

| provider | 显示名 | 默认 baseUrl | 协议 |
|---|---|---|---|
| `openai` | OpenAI | https://api.openai.com | openai |
| `xai` | xAI(Grok) | https://api.x.ai/v1 | openai |
| `siliconflow` | SiliconFlow | （见预置） | openai |
| `novelai` | NovelAI | https://text.novelai.net/oa | openai |
| `deepseek` | DeepSeek | https://api.deepseek.com | openai |
| `bigmodel` | BigModel（智谱） | https://open.bigmodel.cn/api/paas/v4 | openai |
| `bigmodel-anthropic` | BigModel（智谱 Anthropic） | https://open.bigmodel.cn/api/anthropic | anthropic |
| `gemini` | Google Gemini | https://generativelanguage.googleapis.com | gemini |
| `ollama` | Ollama（本地） | http://localhost:11434/v1 | openai |
| `custom` | 自定义 | — | openai |

产品说明里还提到新增了 **LM Studio**、**OpenCode Go** 预设（在 1.6.0 的更新说明中）。

### 2.4 `capabilities`（能力声明）

```json
{
  "contextWindowTokens": 1048576,
  "maxOutputTokens": 65536,
  "reasoning": true,
  "structuredOutput": true,
  "usage": true
}
```

### 2.5 `reasoningMapping`（思考档位映射）

```json
{
  "adapter": "gemini-thinking-level",
  "supportedEfforts": ["low", "medium", "high"],
  "providerValues": { "low": "low", "medium": "medium", "high": "high" }
}
```

`adapter` 允许值：`openai-reasoning-effort`、`openai-thinking-budget`、`deepseek-v4-thinking`、`siliconflow-v4-thinking`、`gemini-thinking-budget`、`gemini-thinking-level`。

### 2.6 `config.json` 结构（节选）

```json
{
  "theme": "dark",
  "defaultModelId": "<模型 id>",
  "defaultEmbeddingModelId": "<模型 id>",
  "defaultRerankModelId": null,
  "stageModelIds": {
    "planning": "<模型 id>",
    "drafting": "<模型 id>",
    "review": "<模型 id>",
    "refinement": "<模型 id>",
    "finalization": "<模型 id>"
  },
  "autoOpenNextChapterAfterFinalize": false,
  "editorFontSize": 16,
  "editorFontFamily": "Noto Serif SC",
  "autoSaveInterval": 30,
  "proxy": { "enabled": false, "type": "http", "host": "", "port": 7890 },
  "updatePreferences": { "...": "更新检查偏好" }
}
```

---

## 三、AI 相关的操作接口（供参考）

书童前端通过 Electron IPC 调这些通道（可借鉴其「能力边界」划分方式）：

| 通道 | 作用 |
|---|---|
| `llm:list-models` | 列出模型 |
| `llm:save-model` | 保存/新增模型 |
| `llm:delete-model` | 删除模型（同时清理默认与分工引用） |
| `llm:get-default-model` / `set-default-model` | 默认生成模型 |
| `llm:get-default-embedding-model` / `set-default-embedding-model` | 默认向量模型 |
| `llm:get-default-rerank-model` / `set-default-rerank-model` | 默认重排模型 |
| `llm:get-stage-models` / `set-stage-model` | 各环节分工模型 |
| `llm:test-connection` | 测试连接（可带用途参数） |
| `llm:discover-models` | 从端点拉取可用模型列表 |
| `llm:discover-local-context-window` | 探测本地模型上下文窗口 |
| `config:get` / `config:set` | 读写全局配置（写时保护 stageModelIds 与 usageStats） |

### 3.1 前端 store 的可借鉴设计

`model-routing` 模块的要点：
- `models[]`、`defaultModelId`、`defaultEmbeddingModelId`、`defaultRerankModelId`、`stageModelIds{}`、`loaded` 六个状态字段。
- **模型路由**：某环节 → 该环节指定模型 → 若无则回退默认模型 → 若无则「无模型」。且只有带 `generation` 用途的模型才能被选为生成模型。
- 校验「失效引用」：环节指定的模型 id 不存在时标记 `staleAssignmentId`，不强行使用。
- 删除模型时同步清理默认引用与分工引用，并支持回滚。

### 3.2 任务类型 → 环节 的映射（可借鉴的「用途分组」）

书童把所有 AI 任务归到 5 个环节（见 1.3），每种任务命令（如 `generate-global-config`、`chapter-draft`、`review-chapter`、`refine-draft`、`finalized-chapter-notes` 等）都注册到其中一个环节，从而按环节选模型。这个「任务命令 → 用途分组 → 模型」的三级映射，可以直接借鉴到工作台的多模型调度。

---

## 四、对「AI 任务工作台」的直接启示

1. **模型 = 能力声明 + 用途标签**：一条模型记录不只会话，还有 `purposes`（生成/向量/重排）、`capabilities`（上下文窗口、结构化输出、思考）、`reasoningMapping`（思考档位）。工作台可沿用同样的「能力描述」做调度依据。
2. **默认模型 + 分工模型 两级**：先给全局默认，再按任务环节/角色覆盖，缺省回退默认。这正对应工作台「按子任务所需能力选模型」。
3. **配置存本地 JSON，天然可审计**：`models.json` 是数组、`config.json` 是单对象；工作台如用 SQLite，可保留同样的「模型记录 + 全局默认 + 分工映射」三张表结构。
4. **密钥脱敏展示**：界面只显示脱敏尾号，删除时提示「名称、接口地址和密钥会从本机删除」；与工作台安全设计一致。
5. **连接测试与模型发现**：保存前先 `test-connection`、支持 `discover-models` 拉列表，保存失败给出可读原因并允许「仍然保存」。
6. **代理配置**：`proxy {enabled, type, host, port}` 是现成的结构，可直接参考。
7. **更新与项目备份**：`updatePreferences`、项目备份与云备份（WebDAV）结构也可作为工作台「设置页」的参考项。
