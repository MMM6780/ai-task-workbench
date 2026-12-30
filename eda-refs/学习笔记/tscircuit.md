# tscircuit 源码学习笔记

> 仓库：`C:\Users\qweQW\Desktop\工作台项目\eda-refs\tscircuit`（tscircuit/tscircuit）

## 0. 先说明：这个仓库里能看到什么

**本仓是伞形/聚合包（umbrella package），不是核心实现。** 全仓只有 46 个文件（不含 `.git`，且目录下**没有 `.git` 目录、没有 `node_modules`**），核心源码全部在 npm 依赖包中，本仓只做三件事：

1. **转发导出**：`index.ts`（13 行）把 `@tscircuit/core`、`@tscircuit/eval`、`circuit-json` 的类型、`@tscircuit/props` 的部分类型和 `kicadFootprintStrings` 重新导出，`export { Fragment } from "react"`，`export { jscad } from "@tscircuit/core"`。
2. **提供 `tsci` / `tscircuit` 命令**：`package.json:33-36` 的 `bin` 指向 `cli.mjs`，而 `cli.mjs:29-31` 只是 `await import("@tscircuit/cli")`；`cli.mjs:18-27` 把本包 `dist/browser.min.js` 设为 `TSCIRCUIT_GLOBAL_STANDALONE_FILE_PATH`，供 `tsci dev` 在没有本地 tscircuit 的项目里使用。
3. **锁定版本**：`package.json:47-125` 把 `@tscircuit/core`、`@tscircuit/cli`、`@tscircuit/eval`、`@tscircuit/runframe`、`@tscircuit/props`、`@tscircuit/footprinter` 以及一堆 `circuit-json-*` 转换器钉死为同一组版本；`scripts/copy-core-versions.ts`（145 行）负责把 `@tscircuit/core` 的依赖版本同步进本包 `package.json`（`DO_NOT_SYNC_PACKAGE :5-71` 列出不同步的包，如 `@tscircuit/jscad`、`circuit-json-to-gerber`、`circuit-json-to-kicad`、`easyeda`、`kicad-to-circuit-json` 等；`schematicPackages :85-90` 对 `kicad-to-circuit-json`/`circuit-json`/`@tscircuit/circuit-json-util`/`circuit-to-svg` 做特殊版本比较；缺失依赖直接 `throw` `:126-131`）。

**因此本笔记只能基于本仓可见内容 + README 自述 + package.json 依赖清单 + tests 中的用法来写；核心算法（DSL 解析、布局、布线、DRC、导出）的源码不在本仓，均标注为"未发现（在依赖包中）"。**

## 1. 一句话定位 + 许可证

README 首行："**tscircuit - React for Circuits**：Design circuit boards with TypeScript and React." 用 TSX/React 组件描述电路（`<board>`、`<resistor>`、`<chip>`、`<trace>`），由 `@tscircuit/core` 渲染为 `circuit-json` 中间表示，再由一系列 `circuit-json-to-*` 转换器导出 Gerber、Pick'n'Place、BOM、3D/STEP、KiCad/Altium 等，`tsci dev` 提供本地浏览器预览（http://localhost:3020）。

- **许可证：MIT**（`LICENSE`：`MIT License / Copyright (c) 2024 tscircuit Inc.`；`package.json:7` 也声明 `"license": "MIT"`）。
- 本仓是单一 MIT。**核心包（`@tscircuit/core`、`@tscircuit/eval`、`@tscircuit/cli` 等）不在本仓，其各自许可证无法在本仓核实**——按惯例多为 MIT，但本仓内没有它们的 LICENSE 文件，引用前需到对应仓库确认。

## 2. 技术栈、目录结构、运行方式、依赖

- 语言：TypeScript（`index.ts`）+ React 19（`package.json:112-113`）；包管理/测试用 **Bun**（`"test": "bun test"`、`bun.lock`、`@types/bun`），`tsup` 构建，`biome` 格式化。
- 目录（全部文件）：
  - `index.ts`、`cli.mjs`、`package.json`、`globals.d.ts`（声明 `*.obj/*.stl/*.kicad_mod/*.kicad_sym/*.kicad_pcb/*.glb/*.gltf/*.step` 模块导入，其中 `*.kicad_pcb` 导出 `Board`、`boardContentCircuitJson`、`circuitJson`）、`tsconfig.json`、`tsup.config.ts`、`ava.config.js`、`biome.json`、`LICENSE`、`README.md`、`bun.lock`。
  - `scripts/`：`copy-core-versions.ts`、`copy-eval-webworker.ts`、`copy-runframe-standalone.ts`、`create-libonly-package.js`、`smoke-init-test.ts`。
  - `types/`：`core-package-json.d.ts`、`static-assets.d.ts`。
  - `tests/`：`smoke1.test.tsx`、`smoke2.test.tsx`、`assembly-printedpart.test.tsx`、`system-blocks.test.tsx`、`prop-type-exports.test.ts`、`manifold-dependency.test.ts`、`copy-core-versions-drawing-dependency.test.ts`。
  - `docs/`：`introduction.md`（11 行占位）、`how-to-publish.md`、`manual-installation.md`、`CONTRIBUTOR_PROGRAM.md`、`showcase/`（图片与一份 RP2040 原理图 SVG）。
  - `.github/workflows/`：`bun-pver-release.yml`、`bun-test.yml`、`update-deps.yml`、`update-package.yml`、`check-package-dependency-sources.yml`、`smoke-init-test.yml` 等。
- 运行方式：`npm install -g tscircuit` 后 `tsci dev`（README:153-157）；库用法 `new Circuit(); circuit.add(<board>…</board>); circuit.render(); circuit.getCircuitJson()`（`tests/smoke1.test.tsx`）；或 `runTscircuitCode(\`export default () => (<board>…)</board>\`)` 直接跑 TSX 字符串（`tests/smoke2.test.tsx`）。
- 依赖（`package.json:47-125`，共约 60 个直接依赖），按角色归类：
  - **核心/运行时**：`@tscircuit/core ^0.0.2561`、`@tscircuit/eval ^0.0.1907`、`@tscircuit/cli ^0.1.2516`、`@tscircuit/runframe ^0.0.3408`、`@tscircuit/props ^0.0.755`、`@tscircuit/footprinter ^0.0.451`、`react ^19.1.0`、`react-dom`。
  - **中间表示**：`circuit-json 0.0.574`（精确版本）、`@tscircuit/circuit-json-util`、`connectivity-map`、`circuit-json-to-connectivity-map`、`@tscircuit/soup-util`。
  - **算法/求解**：`@tscircuit/capacity-autorouter`、`@tscircuit/fanout-solver`、`@tscircuit/copper-pour-solver`、`@tscircuit/infgrid-ijump-astar`、`@tscircuit/matchpack`、`calculate-packing`、`calculate-cell-boundaries`、`flatbush`、`@dagrejs/dagre`、`@flatten-js/core`、`@lume/kiwi`。
  - **几何/3D**：`@resvg/resvg-js`、`jscad-fiber`、`jscad-planner`、`@tscircuit/simple-3d-svg`、`@tscircuit/manifold-2d`、`poppygl`、`gl-matrix`、`circuit-json-to-gltf`、`circuit-json-to-simple-3d`。
  - **转换器**：`circuit-to-svg`、`circuit-json-to-pnp-csv`、`circuit-json-to-spice`、`kicad-to-circuit-json`、`kicad-component-converter`、`kicadts`、`schematic-symbols`、`@tscircuit/ngspice-spice-engine`、`spicets`、`spicey`。
  - **工程**：`rollup` + 插件、`sucrase`、`comlink`（WebWorker）、`zod`、`svg-path-commander`、`transformation-matrix`、`@tscircuit/krt-wasm`、`@tscircuit/alphabet`、`format-si-unit`、`minicssgrid`。

## 3. 核心模块与关键函数/类（本仓实际存在的）

本仓**没有**可读的核心实现类，只有聚合层：

- `index.ts:1-13`：`export * from "@tscircuit/core"`；`export { jscad } from "@tscircuit/core"`；`export * from "@tscircuit/eval"`；`export { Fragment } from "react"`；`export type { AnyCircuitElement, CircuitJson } from "circuit-json"`；`export type { BoardProps, ChipProps, CommonLayoutProps, ImplicitBreakoutPointSolverFn, PinLabelsProp } from "@tscircuit/props"`；`export { kicadFootprintStrings } from "@tscircuit/props"`。**本包公开 API = core ∪ eval ∪ 少量 props/circuit-json 类型。**
- `cli.mjs:12` 设置 `global.TSCIRCUIT_VERSION = packageJson.version`；`:18-27` 设置 `TSCIRCUIT_GLOBAL_STANDALONE_FILE_PATH`；`:29-31` 转调 `@tscircuit/cli`。
- `scripts/copy-core-versions.ts:73-76` 合并 core 的 devDeps+deps，`:94-107` 逐个比对并更新版本，`:109-131` 检查缺失依赖并报错，`:133-145` 用正则直接改写 `package.json` 文本。
- `tests/smoke1.test.tsx`：`import { Circuit } from "../dist"`，`new Circuit()`、`circuit.add(<board width={10} height={10}><resistor name="R1" resistance="10kohm" /></board>)`、`circuit.render()`、`circuit.getCircuitJson()`。
- `tests/smoke2.test.tsx`：`runTscircuitCode(\`export default () => (<board>…</board>)\`)`。
- `tests/assembly-printedpart.test.tsx`：`assembly.device` / `assembly.motor` / `assembly.printedpart` / `jscad.union/cuboid/rotate/rectangle/translate`，`circuit.render()` 后从 `circuitJson` 过滤 `source_component`、`cad_component`、`pcb_board` 元素；验证 `cad_component.model_jscad` 保留 `{ type: "rotate" }` 且剔除 `"reference":true`。**说明 circuit-json 的元素类型命名：`source_component`（带 `name`、`ftype`）、`cad_component`（带 `source_component_id`、`model_jscad`）、`pcb_board`。**
- `tests/system-blocks.test.tsx`：`systemblock.page` / `systemblock.group` / `systemblock.component` / `systemblock.connection`，`await circuit.renderUntilSettled()`，`circuitJson` 中 `system_block_component` 元素带 `center.x`；用 `convertCircuitJsonToSystemSvg(json)` 渲染系统框图。**说明 core 已支持"系统框图"级别的抽象。**
- `tests/prop-type-exports.test.ts`：校验 `BoardProps`、`ImplicitBreakoutPointSolverFn` 从 `../dist` 与 `@tscircuit/props` 类型一致。
- `tests/manifold-dependency.test.ts`：打包 `npm pack` 后 `npm install --ignore-scripts`，断言 lockfile 不含 `manifold-3d` 与 `https://jscdn.tscircuit.com/`。**说明其发布包对"直连 CDN 依赖"有强约束（曾踩坑）。**
- `tests/copy-core-versions-drawing-dependency.test.ts`：用临时目录模拟 `@tscircuit/core` 的 `package.json`，其中可见 core 声明的 **CLI-only 转换器**：`circuit-json-to-gerber`、`circuit-json-to-kicad`、`circuit-json-to-altium`、`circuit-json-to-step`、`circuit-json-to-footprinter`、`circuit-json-to-pnp-csv`、`circuit-json-to-readable-netlist`、`circuit-json-to-tscircuit`、`dsn-converter`、**`easyeda ^0.0.389`**、`kicad-to-circuit-json`、`circuit-json-to-3d-png`、`circuit-json-to-bom-csv` 等。**这是本仓能看到的"tscircuit 生态里已有 EasyEDA 转换器包（npm 名 `easyeda`）"的直接证据。**
- README:232-248 列出核心子项目及其职责：`tscircuit`（聚合包）、`@tscircuit/core`（无 React 的 TS 库，把 TS 转成 circuit-json）、`@tscircuit/cli`、`@tscircuit/schematic-viewer`、`@tscircuit/pcb-viewer`、`@tscircuit/react-fiber`、`@tscircuit/routing`、`@tscircuit/autolayout`、`@tscircuit/footprinter`（封装 DSL）、`kicad-mod-converter`、`@tscircuit/kicad-viewer`。

## 4. 关键算法 / 数据流（据 README、依赖与测试推断，核心实现未见）

```
TSX/React 组件 (<board><resistor/><chip/><trace/>)
   └─ @tscircuit/core（React Fiber 风格渲染器，README:182 自述）
        └─ circuit-json 元素数组（source_component / pcb_board / cad_component / system_block_component / …）
             ├─ circuit-to-svg / circuit-json-to-system-svg → 2D 原理图/PCB 预览
             ├─ @tscircuit/capacity-autorouter / fanout-solver / copper-pour-solver → 布线
             └─ circuit-json-to-gerber / -pnp-csv / -bom-csv / -step / -kicad / -altium / easyeda → 制造文件
```

- README:205-208 明说"目前需要为器件指定 `pcbX`/`pcbY`，自动布局（flex/CSS Grid 式）仍在开发中"；README:210-213 说自动布线"正在朝 state-of-the-art 演进，进展见 autorouting.com"。
- README:182 说渲染复用 React Native / react-three-fiber 的 React Fiber 机制。
- 本仓没有发现：DSL 语法解析器、网表/连通性算法、布局/布线算法、DRC 规则、器件库数据、Gerber 写出代码（均在 `@tscircuit/*` 依赖包中）。

## 5. 对工作台的可吸收点

- **适配器层**：生态中已有的转换器命名与职责划分可作为工作台 EasyEDA 适配器的参照——`kicad-to-circuit-json`（KiCad→中间格式）、`circuit-json-to-kicad`、`circuit-json-to-gerber`、`circuit-json-to-pnp-csv`、`easyeda`（core 的 devDeps 中出现，npm 包 `easyeda ^0.0.389`）。工作台若走 EasyEDA CLI，可采用"**统一中间表示（circuit-json 式元素数组）+ 输入/输出转换器**"的分层，而不是让三代理直接拼 EasyEDA 私有格式。注意：`easyeda` npm 包的源码与许可证不在本仓，需另行核查，不能假设与 MIT 一致。
- **工具层**：`circuit-json` 的"扁平元素数组 + 每元素带 `type` 字段"的数据模型（`tests/assembly-printedpart.test.tsx` 中 `json.filter(e => e.type === "source_component")`）非常适合作为工具层输出与静态检查的载体（可 diff、可 JSON Schema 校验、可逐元素定位）；`runTscircuitCode` 的"直接执行 TSX 字符串并拿回 JSON"（`tests/smoke2.test.tsx`）对应工作台"执行方案代码 → 得到结构化产物"的工具接口。
- **技能层**：README:127-138 的电压分压器 TSX 示例（`<board width="20mm" height="15mm">` + `<resistor>` + `<trace from="net.VCC" to="R1.pin1">`）是"声明式电路描述 → 技能层 prompt 示例"的好素材；`systemblock` 测试（`tests/system-blocks.test.tsx`）展示"系统框图 → 电路"的分层抽象，可启发工作台三代理中的"系统代理"先产出框图级 JSON，再由"电路代理"细化。
- **方案契约与审批**：`tests/prop-type-exports.test.ts` 用 `expectTypeOf<...>().toEqualTypeOf<...>()` 做"公开契约类型一致"断言，对应工作台方案契约的 schema 一致性测试；`tests/manifold-dependency.test.ts` 对发布包做"不含 CDN 依赖、安装成功"的端到端验收，是交付包验收测试的范本（打包 → 安装 → 断言 lockfile → 断言无 CDN 引用）。
- **制板交付包**：转换器清单（gerber、pnp-csv、bom-csv、step、3d-png、kicad、altium、easyeda、readable-netlist、dsn）本身就是一份"制板交付物菜单"，可据此设计交付包目录结构与命名；`circuit-json-to-readable-netlist` 提示"人类可读网表"应作为交付物之一；`circuit-json-to-3d-png` 提示 3D 预览图可作为交付物。

## 6. 可直接复用的代码 / 思路（许可证兼容性）

- 本仓 **MIT**（`LICENSE`、`package.json:7`），可复用本仓的 `index.ts` 导出结构、`cli.mjs` 的版本/独立 bundle 环境变量注入思路（`cli.mjs:12-27`）、`scripts/copy-core-versions.ts` 的"依赖版本同步 + 缺失即报错"模式、`globals.d.ts` 的资源模块类型声明。但本仓**不含**可复用的电路算法代码。
- **不能直接复用**：`@tscircuit/core`、`@tscircuit/eval`、`@tscircuit/cli` 等的源码不在本仓；它们的许可证未在本仓核实，使用前必须到各自仓库看 LICENSE。工作台是 Python 3 标准库 + PySide6，TypeScript 运行时（Bun/Node）与 React 19 也无法直接嵌入。
- 中间表示 `circuit-json` 的 schema（npm 包 `circuit-json 0.0.574`）可参考其元素类型命名来设计工作台自己的 JSON 契约，但需确认该包许可证（本仓未见其 LICENSE）。

## 7. 风险与局限

- **本仓不含核心实现**：仅 46 个文件，核心算法无法从本仓评估质量、性能与正确性；本笔记中的"数据流"是依据 README、依赖与测试用例的推断，非源码证实。
- **依赖面极大**：`package.json` 约 60 个直接依赖、大量 `^0.0.x` 版本（如 `@tscircuit/core ^0.0.2561`），`copy-core-versions` 与 `update-deps.yml` 工作流表明版本同步是持续痛点；`circuit-json` 被精确钉死为 `0.0.574`（`package.json:88`），生态碎片化明显。
- **平台与运行时**：依赖 Bun 测试/CLI（`cli.mjs` shebang `#!/usr/bin/env bun`）、React 19、原生/WASM 模块（`@resvg/resvg-js`、`@tscircuit/krt-wasm`、`manifold-2d`），与 Windows Python 桌面 exe 工作台技术栈完全不同。
- **未完成/受限功能（README 自述）**：自动布局仍在开发（需手写 `pcbX/pcbY`，README:205-208）；自动布线仍在演进（README:210-213）；`docs/introduction.md` 只是 11 行占位。
- 未发现：许可证文件对 `@tscircuit/*` 核心包的说明；DSL/网表/DRC/器件库/制造文件写出在本仓的实现；本仓没有 `.git` 与 `node_modules`，无法查看锁定版本对应的实际代码。

## 8. 实际读过的文件清单

- `README.md`（全 253 行）、`LICENSE`（头部）、`package.json`（全 126 行）、`index.ts`（全 13 行）、`cli.mjs`（全 33 行）、`globals.d.ts`（全 45 行）
- `scripts/copy-core-versions.ts`（全 145 行）
- `docs/introduction.md`（全 11 行）
- `tests/smoke1.test.tsx`、`tests/smoke2.test.tsx`、`tests/assembly-printedpart.test.tsx`、`tests/system-blocks.test.tsx`、`tests/prop-type-exports.test.ts`、`tests/manifold-dependency.test.ts`、`tests/copy-core-versions-drawing-dependency.test.ts`（均读了开头/主体）
- 全仓文件清单（`Get-ChildItem -Recurse`，确认 46 个文件、无 `.git`、无 `node_modules`）
- 未读：`bun.lock`（90KB 锁文件）、`.github/workflows/*` 各文件正文、`docs/showcase/*` 图片、`scripts/create-libonly-package.js`、`types/*`
