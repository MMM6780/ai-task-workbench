# 交接文档：AI 任务工作台 exe 已打包，接手做验收与收尾

> 更新日期：2026-12-30
> 一句话交底：**exe 已经打出来了，核心闭环已在打包产物上跑通。你要做的不是重新打包，而是「真实双击验收 + 收尾 + 更新文档」。**

---

## 一、现在到哪一步了

| 项目 | 状态 |
|---|---|
| Python 代码骨架（四层架构 + 四级审批 + 团队 + Key 池 + 界面） | ✅ 已完成 |
| 单元测试 | ✅ 19 项全部通过（改完打包适配后复跑仍全绿；至 v1.0.0 已扩展为 175 项全绿） |
| 打包适配（数据目录、资源路径、自动开浏览器、退出入口、日志） | ✅ 已完成 |
| PyInstaller onedir 构建 | ✅ 已构建成功，产物 32MB |
| 打包产物冒烟测试（命令行启动 → 完整闭环 → 退出） | ✅ 通过（见第三节） |
| **真实双击（不带参数）验收** | ✅ 通过（2026-12-30，7 项逐项实测，见第四节末尾记录） |
| 图标 / 托盘 / 发布目录 | ✅ 图标（`workbench/ui/icon.ico`）、发布脚本（`scripts/release.ps1` → `release/v<版本>/` 便携 zip + SHA256）、Inno Setup 脚本（`scripts/installer.iss`）已完成；托盘按规划明确不做 |
| 文档回填 | ✅ README 已补「运行 exe（打包版）」章节；项目记忆见 `.workbuddy\memory\2026-12-30.md` |

**环境事实（已核实，不用再确认）：**

- Python：`C:\Users\qweQW\AppData\Local\Programs\Python\Python313\python.exe`，**3.13.7**
- PyInstaller：**6.22.0**；cryptography：**46.0.7**（唯一第三方依赖）
- 构建产物位置：`C:\Users\qweQW\Desktop\工作台项目\AI任务工作台\`（`AI任务工作台.exe` + `_internal\`，onedir）
- 构建临时目录：`C:\Users\qweQW\Desktop\工作台项目\ai-task-workbench\build\`（PyInstaller 中间缓存，**里面的 exe 不能运行**——缺 `_internal`，双击报"找不到 python313.dll"；可删，不影响产物）
- 完整性标签：工作台项目目录继承 Low Mandatory Level，构建/复制后必须把 `AI任务工作台` 目录（含子文件）设为 Medium。`scripts\build.ps1` 已内置 Win32 `SetNamedSecurityInfoW` 设置（不依赖 icacls，受限环境里 icacls 可能不可用），**构建时不要加 `-SkipIntegrity`**；若把产物先构建/复制到 `.tmp-test` 再搬到根目录，根目录最终产物必须重新设为 Medium。否则 exe 以 Low 完整性运行，写 `%LOCALAPPDATA%\AITaskWorkbench` 被拒，弹窗「数据目录不可写：PermissionError [WinError 5]」。
- 升级替换步骤（已实测，2026-12-30 v1.0.0 → v1.1.0）：停掉旧 exe → 旧 `AI任务工作台` 目录移入 `.tmp-test\backup-install-<旧版本>` → 新产物复制到根目录 → 确认 Medium 完整性 → 启动新 exe → 验证 `/api/health` 版本、真实数据目录完成 v2 迁移（`config\layout.json`、`backups\pre-v0.2-*.zip`、`data\workbench.db`、`user_version=7`）且任务/团队/提供方/密钥数量与迁移前一致。真实数据目录迁移前另存一份完整备份到 `.tmp-test\backup-realdata-<时间>`。

**已验证可用的运行方式：**

```bash
cd "C:\Users\qweQW\Desktop\工作台项目\ai-task-workbench"
python -m workbench serve                 # 源码模式：启动服务 + 界面，http://127.0.0.1:8765
python -m unittest discover -s tests      # 19 项测试
python -m PyInstaller --noconfirm --clean --distpath "C:\Users\qweQW\Desktop\工作台项目" --workpath "C:\Users\qweQW\Desktop\工作台项目\ai-task-workbench\build" "AI任务工作台.spec"   # 重新构建
```

---

## 二、这次打包改了什么（都在 ai-task-workbench 里）

工作目录：`C:\Users\qweQW\Desktop\工作台项目\ai-task-workbench`

### 2.1 修改的文件

| 文件 | 改动 | 为什么 |
|---|---|---|
| `workbench/config.py` | 新增 `_is_frozen()`、`resource_base()`、`resource_path()`；`_default_data_dir()` 改为 `WORKBENCH_DATA_DIR` → `%LOCALAPPDATA%\AITaskWorkbench`（非 Windows 回退 `~/.ai-task-workbench`）；新增 `log_dir` 属性（`data_dir/logs`） | 双击 exe 时当前工作目录不可靠，不能再用 `cwd/data` |
| `workbench/db/database.py` | `SCHEMA_PATH` 改为 `resource_path("workbench", "db", "schema.sql")` | 打包后文件在 `_MEIPASS` 解包目录 |
| `workbench/server.py` | `STATIC_DIR` 改为 `resource_path("workbench", "ui")`；新增 `POST /api/shutdown`；`create_server(port_tries=)` 端口被占自动往上找（共 20 个端口）；`run()` 增加日志写文件、单实例互斥量、已有实例时直接打开它的地址、自动 `webbrowser.open`（仅打包环境默认开）、启动失败弹 Windows 中文提示框；把实际端口写入 `data_dir/port.txt` | 用户双击就能看到界面；重复双击不启第二个服务；出错不静默 |
| `workbench/__main__.py` | 新增 `--no-browser` 参数 | 自动化测试/服务器场景下可不弹浏览器 |
| `workbench/ui/index.html` | 侧边栏底部新增「退出程序」链接 → `POST /api/shutdown` → 页面显示「已退出，可以关闭此页面了」 | 无控制台模式下用户没有办法关掉后台服务 |
| `workbench/adapters/eda.py` | `subprocess.run` 加 `creationflags=CREATE_NO_WINDOW`（仅 win32） | 无控制台模式下调用 easyeda CLI 不弹黑框 |

### 2.2 新增的文件（都在 `ai-task-workbench/` 下）

| 文件 | 作用 |
|---|---|
| `app_main.py` | 打包专用入口：调 `workbench.__main__.main()`；未捕获异常弹中文提示框，不静默闪退 |
| `AI任务工作台.spec` | PyInstaller 配置：onedir、`console=False`、中文名、版本信息、`--add-data` 界面与 schema、`collect_all("cryptography")`、排除 `tests/tkinter/pytest` |
| `version_info.txt` | exe 的版本资源（产品名「AI 任务工作台」、版本 0.1.0） |

### 2.3 打包命令与参数要点

```
python -m PyInstaller --noconfirm --clean \
  --distpath "C:\Users\qweQW\Desktop\工作台项目" --workpath "C:\Users\qweQW\Desktop\工作台项目\ai-task-workbench\build" "AI任务工作台.spec"
```

- Windows 的 `--add-data` 用分号 `源;目标`，已在 spec 里写好：`workbench/ui` → `workbench/ui`，`workbench/db/schema.sql` → `workbench/db`。
- 构建输出现已放回工作台项目目录；产物名可以是中文。构建后记得用 `icacls` 把产物标签设为 Medium（见第一节）。
- 产物结构：`C:\Users\qweQW\Desktop\工作台项目\AI任务工作台\AI任务工作台.exe` + `_internal\`，复制整个目录即可分发。
- 界面打开方式（后续变更）：不再调默认浏览器，改为用本机 Edge/Chrome 的 `--app` 模式打开独立应用窗口（无地址栏/标签页，专属配置目录 `数据目录\app-window\`）；关闭窗口主实例即退出。实现见 `workbench/server.py` 的 `_find_app_browser` / `_launch_app_window` / `_open_window`。

---

## 三、已经验证过的事实（不用重复做）

1. 单元测试 19 项全过；源码模式下端口避让（占 8901 → 自动用 8902）、首页、`/api/shutdown` 全部验证通过。
2. 打包产物实测（`AI任务工作台.exe --port 8903 --no-browser`，数据目录指向临时目录）：
   - `/api/health` 返回 `{"ok": true, "version": "0.1.0"}`；首页 37KB 正常返回；
   - 提交需求 → ①提交确认 → ②方案审批 → ③执行前确认 → ④结果验收 → `completed`，报告与 9 次调用日志正常；
   - `/api/stats`、`/api/audit` 正常；`POST /api/shutdown` 后进程退出码 0；
   - 数据目录生成 `workbench.db`、`port.txt`、`logs\workbench.log`，日志内容正常；
   - 产物内 `_internal\workbench\ui\index.html` 与 `_internal\workbench\db\schema.sql` 均在。

**注意**：以上是用 `--port/--no-browser` 命令行走的，**不代表「双击」这条路径已验收**（见第四节）。

---

## 四、下一个 AI 要做的事（按顺序）

### 第 1 步：真实双击验收（最高优先级，唯一没实测的路径）

直接双击 `C:\Users\qweQW\Desktop\工作台项目\AI任务工作台\AI任务工作台.exe`（不带任何参数），逐项检查：

| # | 检查项 | 通过判据 |
|---|---|---|
| 1 | 自动打开 | 双击后几秒内弹出独立应用窗口（无地址栏/标签页）打开界面，没有黑框 |
| 2 | 数据位置 | 数据写到 `%LOCALAPPDATA%\AITaskWorkbench\`（`workbench.db`、`master.key`、`port.txt`、`logs\workbench.log`），不在 exe 旁边、不在系统目录 |
| 3 | 重复双击 | 再次双击 exe：不会启动第二个服务（互斥量生效），只会重新打开已有界面 |
| 4 | 退出 | 点界面左下角「退出程序」→ 确认 → 进程退出，任务管理器里没有残留 |
| 5 | 重启保留 | 重新双击后，之前提交的任务、审批记录、审计日志还在 |
| 6 | 端口冲突 | 若 8765 被占：自动换到 8766 并打开对应地址；8765~8784 全被占时弹中文提示框 |
| 7 | 移机可跑 | 把整个 `AI任务工作台\` 目录拷到别的目录双击仍能跑（不依赖源码目录） |

验收时可用 `tasklist | findstr 任务工作台` 或 PowerShell `Get-Process` 确认进程；检查 `%LOCALAPPDATA%\AITaskWorkbench\logs\workbench.log` 是否有启动/关闭记录。

**第 1 步验收记录（2026-12-30，7 项全部实测通过）：**

1. 自动打开：当时 8765 被无关进程（aseprite-mcp）占用，exe 自动改用 8766；Edge 自动打开 `http://127.0.0.1:8766`，无控制台黑框（PE 子系统 GUI）。
2. 数据位置：`%LOCALAPPDATA%\AITaskWorkbench\` 生成 `workbench.db`、`port.txt`、`logs\workbench.log`，exe 目录内无任何数据文件。`master.key` 在首次保存模型密钥时才生成，验收时未存密钥所以不存在，属正常。
3. 重复双击：第二个进程立即退出（exit 0），始终只有 1 个服务进程、1 个端口监听，日志无新增。
4. 退出：点界面左下角「退出程序」→ 确认 → 页面显示「工作台已退出，可以关闭此页面了。」，约 2 秒内进程退出、端口释放，日志写入「服务已关闭」。
5. 重启保留：再次双击后 2 个任务、审批记录（G1 已通过）、3 个子任务、8 行审计日志均还在。
6. 端口冲突：占住 8766~8784 后启动，弹出中文提示框（窗口标题「AI 任务工作台」），日志记录 `PermissionError: [WinError 10013]` 与端口范围提示。
7. 移机可跑：整个 `AI任务工作台\` 目录复制到 `%TEMP%\wb-move-test\` 后双击启动正常、数据保留（副本测完已删）。

遗留：`%LOCALAPPDATA%\AITaskWorkbench` 里留有本次验收的 2 条测试任务（其中一条标题「未命名需求」是测试脚本 BOM 编码问题造成），可在界面里删除；8765 仍被 aseprite-mcp 占用（与本项目无关，未动它）。

### 第 2 步：可选收尾（不阻塞交付）

- 加 `.ico` 图标（spec 里 `icon=None`，改成图标路径即可）。
- 托盘图标（需新依赖 pystray，**非必需，违背「标准库 + cryptography」原则，可不做**）。
- 把产物复制到固定发布目录（例如 `C:\Users\qweQW\Desktop\工作台项目\发布\AI任务工作台\`）——位置由用户决定，先问再做。
- 清理 `D:\build\wb\build\`（构建缓存，可删）。

### 第 3 步：文档回填

- 在 `ai-task-workbench\README.md` 末尾补「运行 exe」章节：产物位置、数据目录、退出方式、重新构建命令。
- 可写一条项目记忆到 `C:\Users\qweQW\Desktop\工作台项目\.workbuddy\memory\2026-12-30.md`。

---

## 五、底线（不要破坏）

1. 只监听 `127.0.0.1`，不加鉴权、不改 `0.0.0.0`（单机自用定位）。
2. 不引新运行时依赖；保持 `stdlib + cryptography`。
3. 不改数据库 schema、审批状态机语义、API 路径；改任何代码后 19 项测试必须全绿。
4. 密钥永不明文落盘、界面只显尾 4 位；`master.key` 与 `workbench.db` 必须在同一数据目录。
5. EDA 写入类动作没有 `verify_args` 回读校验参数必须拒绝；easyeda CLI 是外部程序，**不要打进 exe**。
6. 测试用 `python -m unittest discover -s tests`。

---

## 六、已知限制

1. **DPAPI 绑定当前 Windows 账户**：`master.key` 拷到别的电脑/别的账户解不开，属预期行为；删掉它等于丢掉所有已存密钥。
2. **杀软误报**：走 onedir 已降低风险；出现误报先加信任或考虑代码签名，不要改 onefile。
3. **EDA 能力依赖本机环境**：EasyEDA Pro + 连接器 `.eext` + easyeda-agent CLI（本机在 `C:\Users\qweQW\.qoder-cn\tools\easyeda-agent\v1.28.0\easyeda.exe`）。exe 只调它不打包它；未配置时界面提示「未检测到 easyeda CLI」并把子任务标为受阻，属正常降级。设置项是 `config.eda_executable`（默认 `"easyeda"`，支持绝对路径）。
4. **模型协议只支持 OpenAI 兼容**：其他协议明确提示暂不支持。
5. **无控制台模式**：`print` 不崩溃但用户看不到，关键信息已写 `logs\workbench.log`；启动失败走 Windows 弹窗。

---

## 七、相关文件索引

- exe 产物：`C:\Users\qweQW\Desktop\工作台项目\AI任务工作台\AI任务工作台.exe`（+ `_internal\`）
- 项目源码：`C:\Users\qweQW\Desktop\工作台项目\ai-task-workbench\`
- 打包入口：`ai-task-workbench\app_main.py`；打包配置：`ai-task-workbench\AI任务工作台.spec`；版本资源：`ai-task-workbench\version_info.txt`
- 设计稿：`C:\Users\qweQW\Desktop\工作台项目\ai-task-workbench-框架设计.md`
- 书童参考：`C:\Users\qweQW\Desktop\工作台项目\书童-界面与AI配置结构参考.md`
