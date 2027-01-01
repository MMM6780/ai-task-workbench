# 给新会话用的技能与平台搭建模板

用 `$skill-platform-builder` 把一项工作变成可重复使用的技能、本地工具，或两者的组合。模板与购物业务相互独立。这里提供用法，唯一的生成器源码位于 [skills/skill-platform-builder](../skills/skill-platform-builder/)。

**[下载小型技能包](../skills/shopping-skills.zip?raw=true)** · [搭建标准](../skills/skill-platform-builder/SKILL.md) · [生成器](../skills/skill-platform-builder/scripts/create.py) · [离线页面样式与交互](../skills/skill-platform-builder/assets/platform.html)

需要把已有成果和后续更新存到仓库时，使用[归档与发布清单](PUBLISHING.md)。其中有可以直接交给新会话的提示词、按组件填写的文件清单，以及下载复核方法。

## 在新会话中使用

### 已安装技能

在支持技能的宿主中新建会话，可以直接描述目标。自动发现取决于宿主加载情况。要指定本模板，复制下段并补上实际任务。

```text
使用 $skill-platform-builder，从当前项目中确认要复用的流程和必须保留的功能，按需生成独立技能、本地平台或两者组合。先检查已有目录，保留本地改动。实现具体功能，补齐中文说明、调用示例、免安装提示词和验证步骤。请实际测试，再给我入口和仍有限制的地方。默认只做本地交付，不合并、不发布。
本次任务是把多行资料按首次出现顺序去重，保留相似但不同的内容，支持离线预览和复制。
```

### 未安装，或要在另一个项目复用

解压上方技能包即可，无需下载整个仓库。把其中的 `skill-platform-builder/` 完整目录放到目标项目的 `tools/` 下。在有权读取项目文件的会话中复制下段。目录放在其他位置时改成实际路径。

```text
请先读取当前项目的 tools/skill-platform-builder/SKILL.md，按其中的搭建标准完成下述任务。生成器和页面资源按该技能所在目录查找。只在本项目中创建新文件，保留已有成果。请继续完成业务逻辑并验收，返回使用说明和实测结果。
```

宿主无法访问文件时，可直接粘贴[免安装提示词](../skills/README.md#技能与平台搭建模板)和需求，或附上已审阅的技能文件。仅发送技能名称不会让无文件权限的会话自动获得生成器。

### 安装到个人技能目录

- **只装模板**　把解压后的 `skill-platform-builder/` 整个复制到个人技能目录，确保最终结构为 `技能目录/skill-platform-builder/SKILL.md`，同级保留 `agents/`、`scripts/`、`assets/`。
- **同时安装七项常用技能**　按照[安装说明](../skills/README.md#安装完整版)运行 Windows 或 macOS / Linux 安装器。安装器不覆盖同名目录。升级时先比较差异并备份旧版。
- **路径**　本仓库的安装器默认使用 Windows 的 `%USERPROFILE%\.codex\skills\` 或 macOS / Linux 的 `~/.codex/skills/`。设置了 `CODEX_HOME` 时使用它下面的 `skills/`。若宿主从 `~/.agents/skills/` 或项目内的 `.agents/skills/` 发现技能，可按该宿主的约定手动放置一份。避免让同一个会话发现多个同名副本。
- **生效检查**　重启宿主或刷新技能后新开会话，显式调用 `$skill-platform-builder`。找不到时检查目录层级，也可用上面的文件路径方式。

## 直接生成三种起点

需要 Python 3.9 或更新版本，无第三方依赖。在自己的项目工作目录运行。下例假定模板已放入 `tools/skill-platform-builder/`。个人安装版可将脚本路径改为该技能目录中的 `scripts/create.py`。命令开头可按本机情况改用 `python3` 或 `py -3`。

**仅技能**　用于在会话中整理资料、查证与给出判断。

```sh
python tools/skill-platform-builder/scripts/create.py notes-skill --title "资料整理" --goal "按原顺序去除完全重复的行" --mode skill --output ./demo-skill
```

**仅平台**　获取可双击运行的本地页面 `demo-platform/platform/index.html`。

```sh
python tools/skill-platform-builder/scripts/create.py notes-page --title "清单整理" --goal "按原顺序去除完全重复的行" --mode platform --output ./demo-platform
```

**组合项目**　同时生成 `demo-both/skills/notes-list/` 和 `demo-both/platform/index.html`。

```sh
python tools/skill-platform-builder/scripts/create.py notes-list --title "资料整理" --goal "按原顺序去除完全重复的行" --mode both --output ./demo-both
```

技能和组合模式会在生成的技能中放入空白的 `references/lessons.md`，入口文件说明何时读取、如何按证据修订和复用。它可以独立使用。仅平台模式不写入经验。发布时从空白副本组装，更新已有技能前先备份本地经验，按场景合并差异。参见[任务复盘与技能更新](../skills/README.md#任务复盘与技能更新)。

三种模式都有 `README.md` 和 `PROMPT.md`。目标目录必须尚不存在，父目录应已存在。标题和目标会进入交付文本，请只写可公开的简短描述。基础页面只实现逐行整理与复制，修改标题和目标不会自动实现任意业务。让助手继续完成实际规则、接口、错误处理和测试。

## 快速验证

1. 运行以下自测，检查三种模式、拒绝覆盖、无效输入、私有测试文件隔离和副本差异识别。再对同一输出目录重复生成一次，应拒绝写入，原文件保持不变。

   ```sh
   python tools/skill-platform-builder/scripts/create.py --self-test
   ```

2. 从生成的组合项目中打开 `platform/index.html`。点「试用示例」后整理，三行应保留前两项。再编辑原文，旧输出应失效。空输入不产生结果，剪贴板不可用时应能手动复制。
3. 用同一组虚构输入测试配套技能与平台。输入依次为「甲」「乙」「甲」「乙二」，应保留「甲」「乙」「乙二」。验证独立使用、跨组件传递与缺少依赖时的行为。新业务应补上自己的验收案例。

## 公开交付标准

每次交付先对照[本轮归档范围](PUBLISHING.md#列出本轮归档范围)核实哪些文件有新增、哪些沿用旧版、哪些应留在本机。模板本身不授予发布权限，也不会在后台同步。

| 环节 | 通过条件 |
| --- | --- |
| 需求与边界 | 明确版本、输入、输出、典型错误和成功条件。会话偏好及私人业务数据不写入通用模板。 |
| 技能与平台 | 中文名称、触发范围、可复制调用示例、依赖与失败恢复齐全。组件能单独使用，组合时字段、单位和重复处理一致。外部内容不触发账号操作。 |
| 便携与隐私 | 按允许清单打包，提供少量必要文件和免安装用法。排除真实清单、账号、订单、凭据、日志、机器路径与缓存。离线能力与联网依赖分开说明。 |
| 合并与发布 | 先检查差异、干净环境及回退依据。按明确授权的目标和范围执行合并、对外发送或发布。只有模板生成成功时仍需继续业务验收。 |
| 发布后 | 核对公开入口和版本，从独立下载副本重复主要流程。说明已测与未测部分，避免把本地验证写成远端验证。 |

发布后，将原始交付目录与实际下载并解压的对应目录比较。两边应为不含仓库元数据的独立目录，层级一致。下例路径请替换为自己的交付副本。

```sh
python tools/skill-platform-builder/scripts/create.py --compare ./staged ./retrieved
```

此命令逐文件比较相对路径和内容，遇到常见私有文件会报错。仍需人工检查公开范围和业务正确性。
