# Engineering Company Workflow

A cross-platform plugin (Qoder / ZCode / DeepSeek Harness) containing the `run-engineering-company` Skill.

## Included

- Company roles and decision chain.
- Task contracts and W0–W12 stage gates.
- Multi-agent concurrency and file ownership rules.
- Evidence, hash, rollback, release, and cleanup contracts.
- Read-only evidence validator.

## Usage

Invoke `/run-engineering-company` for complex engineering work that needs auditable multi-agent delivery.

## 跨平台安装

本 ZIP 保留完整 Qoder 插件内容，并额外包含 ZCode 清单、ZCode 本地市场元数据和 DeepSeek Harness 原生 bundle。先解压，再按目标平台选择一种方式。

### Qoder

直接导入本 ZIP，或在 Qoder 的扩展管理中选择本地插件 ZIP。安装后启用 `run-engineering-company`。

### ZCode

1. 解压本 ZIP。
2. 在 ZCode 插件市场中选择“添加本地市场”。
3. 选择包含 `marketplace.json` 的解压目录。
4. 安装 `run-engineering-company`。

### DeepSeek Harness

需要 Node.js 和已配置的 DeepSeek Harness。进入解压后的插件根目录，执行：

```bash
dsh plugin --profile <配置名> add .
```

首次使用会自动创建该 profile；之后用 `dsh --profile <配置名>` 启动。

该目录包含 `package.json`、`cordis.patch.yml` 和 `index.js`，DSH 会通过 Skill provider 注册 `run-engineering-company`，同时保留 `references/`、`assets/` 和 `scripts/` 等支撑文件。

如果只需要 Skill 而不安装 DSH bundle，可把 `skills/run-engineering-company` 复制到 `~/.dsh/skills/`（用户级）或项目的 `.dsh/skills/`（项目级）。

## Validation

- 本分发包包含 1 个 DeepSeek Harness 适配器测试，使用 `npm test` 运行。
- Qoder/ZCode/DSH 清单、Skill frontmatter、市场元数据和包内路径均通过静态校验。
- 原始安装包未包含其 README 所称的 22 项测试源码，因此本分发包不重复声明该测试结果。
