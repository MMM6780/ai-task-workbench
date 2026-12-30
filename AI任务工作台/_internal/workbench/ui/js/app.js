// 应用主逻辑：状态、各页面视图与交互
import { $, esc, toast, fmtTime, evTitle, stageTag } from "./ui.js";
import { api, setUnauthorizedHandler } from "./api.js";
setUnauthorizedHandler(() => showLogin());

let state = { view: "board", taskId: null, teams: [], templates: [], providers: [], settings: null,
  workspace: "default", workspaces: [], theme: "light", ui: {},
  board: { q: "", status: "", offset: 0, limit: 20 },
  usage: { group_by: "task", start: "", end: "", task_id: "" } };
/* ============ 视图：任务看板 ============ */
async function renderBoard(){
  const b = state.board;
  const qs = new URLSearchParams();
  if(b.q) qs.set("q", b.q);
  if(b.status) qs.set("status", b.status);
  if(state.workspace) qs.set("workspace", state.workspace);
  qs.set("limit", b.limit); qs.set("offset", b.offset);
  const [{tasks, total}, {stats}, {teams}, {templates}, {eda}] = await Promise.all([
    api("GET","/api/tasks?" + qs.toString()), api("GET","/api/stats"), api("GET","/api/teams"), api("GET","/api/task-templates"), api("GET","/api/env/eda")]);
  state.teams = teams; state.templates = templates;
  applyEnvBadge(eda);
  const envBanner = eda && !eda.ready ? `<div class="env-banner">
      <div class="row" style="justify-content:space-between;gap:10px">
        <div><b>EDA 环境未就绪</b> <span class="small">${esc(eda.summary || "")}</span></div>
        <button class="btn sm ghost" onclick="showView('env')">查看修复指引</button>
      </div>
      ${(eda.fixes || []).length ? `<div class="small" style="margin-top:4px">${esc(eda.fixes[0])}</div>` : ""}
    </div>` : "";
  const teamOpts = teams.map(t => `<option value="${t.id}">${esc(t.name)}（${t.roles.length} 个角色）</option>`).join("");
  const tplOpts = templates.map(tp => `<option value="${esc(tp.id)}">${esc(tp.name)}</option>`).join("");
  const statuses = {running:"处理中", awaiting_approval:"待审批", paused:"已暂停", blocked:"执行受阻", completed:"已完成", cancelled:"已取消"};
  const statusOpts = Object.keys(statuses).map(k => `<option value="${k}" ${b.status === k ? "selected" : ""}>${statuses[k]}</option>`).join("");
  const page = Math.floor(b.offset / b.limit) + 1;
  const pages = Math.max(1, Math.ceil(total / b.limit));
  $("#main").innerHTML = `
    <h1>任务看板</h1>
    <div class="sub">用一句话说清你要什么，剩下的交给系统拆解、找 AI 干活，每个关键节点都等你点头。</div>
    ${envBanner}
    <div class="stats">
      <div class="stat"><div class="n">${stats.tasks_total}</div><div class="l">全部需求</div></div>
      <div class="stat"><div class="n">${stats.tasks_waiting}</div><div class="l">等你审批</div></div>
      <div class="stat"><div class="n">${stats.tasks_completed}</div><div class="l">已完成</div></div>
      <div class="stat"><div class="n">${stats.executions_total}</div><div class="l">AI 调用次数（失败 ${stats.executions_failed}）</div></div>
    </div>
    <div class="card">
      <h3>提一个新需求</h3>
      <div class="row" style="margin-bottom:10px">
        <div class="grow"><label class="f">需求标题（可留空，系统自动起名）</label><input type="text" id="newTitle" placeholder="例如：写一份竞品调研纪要"></div>
        <div style="width:260px"><label class="f">选择团队（可不选，走通用拆分）</label><select id="newTeam"><option value="">不指定团队</option>${teamOpts}</select></div>
      </div>
      ${templates.length ? `<div style="max-width:360px;margin-bottom:10px"><label class="f">选用任务模板（自动填入需求与默认团队，可再修改）</label><select id="newTpl" onchange="applyTemplate()"><option value="">不选用模板</option>${tplOpts}</select></div>` : ""}
      <label class="f">把需求讲清楚（目标、交付物、限制、验收要求）</label>
      <textarea id="newDesc" placeholder="例如：调研三款同类产品的价格和功能，交付一份不超过 800 字的纪要。不要编造数据，来源要标注。"></textarea>
      <div class="row" style="margin-top:10px">
        <button class="btn" id="submitBtn">提交需求，让 AI 复述确认</button>
        <button class="btn ghost" onclick="saveAsTemplate()">存为模板</button>
        <span class="small muted">提交后会先出「需求复述」给你确认，不会直接开干、不会直接花钱。</span>
      </div>
    </div>
    <div class="card">
      <h3>任务列表 <span class="muted small" style="font-weight:400">共 ${total} 条</span></h3>
      <div class="row" style="margin-bottom:10px">
        <div class="grow"><input type="text" id="taskQ" placeholder="搜索标题、描述或任务编号（回车搜索）" value="${esc(b.q)}"
          onkeydown="if(event.key==='Enter')searchTasks()"></div>
        <div style="width:150px"><select id="taskStatus" onchange="searchTasks()"><option value="">全部状态</option>${statusOpts}</select></div>
        <button class="btn sm" onclick="searchTasks()">搜索</button>
        ${(b.q || b.status) ? '<button class="btn ghost sm" onclick="resetTaskSearch()">清空</button>' : ''}
      </div>
      ${tasks.length ? tasks.map(t => `
        <div class="task" onclick="openTask('${esc(t.id)}')">
          <div class="t">${esc(t.title)}</div>
          <div class="meta">${fmtTime(t.created_at)}</div>
          ${stageTag(t)}
        </div>`).join("") : `<div class="muted">${(b.q || b.status) ? "没有匹配的任务。" : "还没有任务，先提一个吧。"}</div>`}
      <div class="pager">
        <button class="btn ghost sm" ${b.offset <= 0 ? "disabled" : ""} onclick="pageTasks(-1)">上一页</button>
        <span class="small muted">第 ${page} / ${pages} 页</span>
        <button class="btn ghost sm" ${b.offset + b.limit >= total ? "disabled" : ""} onclick="pageTasks(1)">下一页</button>
      </div>
    </div>`;
  $("#submitBtn").onclick = async () => {
    const title = $("#newTitle").value.trim(), description = $("#newDesc").value.trim();
    if(!description){ toast("请先把需求写下来"); return; }
    const teamVal = $("#newTeam").value;
    $("#submitBtn").disabled = true; $("#submitBtn").textContent = "AI 正在理解需求…";
    const tplVal = $("#newTpl") ? $("#newTpl").value : "";
    try{
      const body = {title, description, team_id: teamVal ? Number(teamVal) : null, workspace_id: state.workspace};
      if(tplVal) body.template_id = tplVal;
      const {task} = await api("POST","/api/tasks",body);
      openTask(task.id);
    }catch(e){ toast(e.message); $("#submitBtn").disabled = false; $("#submitBtn").textContent = "提交需求，让 AI 复述确认"; }
  };
}
function searchTasks(){
  state.board.q = ($("#taskQ") ? $("#taskQ").value.trim() : state.board.q);
  state.board.status = $("#taskStatus") ? $("#taskStatus").value : state.board.status;
  state.board.offset = 0;
  renderBoard();
}
function resetTaskSearch(){
  state.board.q = ""; state.board.status = ""; state.board.offset = 0;
  renderBoard();
}
function pageTasks(delta){
  state.board.offset = Math.max(0, state.board.offset + delta * state.board.limit);
  renderBoard();
}
function applyTemplate(){
  const sel = $("#newTpl");
  if(!sel) return;
  const tp = (state.templates || []).find(t => t.id === sel.value);
  if(!tp) return;
  if(!$("#newTitle").value.trim()) $("#newTitle").value = tp.name;
  $("#newDesc").value = tp.description || "";
  if(tp.team_id && $("#newTeam")) $("#newTeam").value = String(tp.team_id);
}
async function saveAsTemplate(){
  const description = $("#newDesc").value.trim();
  if(!description){ toast("请先填写需求内容，再存为模板"); return; }
  const name = prompt("模板名称", $("#newTitle").value.trim() || description.slice(0, 16));
  if(!name) return;
  const teamVal = $("#newTeam").value;
  try{
    await api("POST","/api/task-templates",{name, description, team_id: teamVal ? Number(teamVal) : null});
    toast("已存为模板，可在团队编制页查看"); renderBoard();
  }catch(e){ toast(e.message); }
}

/* ============ 视图：任务详情（弹层） ============ */
async function openTask(id){
  try{
    const {task} = await api("GET", `/api/tasks/${id}`);
    state.taskId = id;
    renderTaskModal(task);
  }catch(e){ toast(e.message); }
}
function closeModal(){ $("#modalRoot").innerHTML = ""; state.taskId = null; if(state.view === "board") renderBoard(); }

function renderTaskModal(t){
  const steps = ["提交确认","方案审批","执行前确认","结果验收","已完成"];
  const stepsHtml = `<div class="steps">${steps.map((n,i) => {
    const cls = i < t.progress ? "done" : (i === t.progress && t.stage !== "completed" ? "now" : (t.stage === "completed" && i === 4 ? "done" : ""));
    return `<div class="step ${cls}"><span>${n}</span></div>`;
  }).join("")}</div>`;

  let gateHtml = "";
  if(t.gate){
    const targets = (t.gate.reject_targets || []);
    gateHtml = `<div class="gate">
      <div class="gname">等待你审批：${esc(t.gate.name)}（第 ${t.gate.index} 关）</div>
      <div class="hint">${esc(t.gate.hint)}</div>
      ${t.paused ? '<div class="small" style="color:#b4690e">任务已暂停，请先点「继续执行」。</div>' : ''}
      <label class="f">审批意见（可留空）</label>
      <textarea id="opOpinion" style="min-height:52px" placeholder="写点意见：同意/哪里要改/还要补充什么"></textarea>
      <div class="ops">
        <button class="btn ok" onclick="doApprove('${t.id}')">通过，进入下一步</button>
        <button class="btn" onclick="doSupplement('${t.id}')">补充信息，让 AI 重做这一步</button>
        ${targets.length ? `<select id="rejectTarget" style="width:230px">${targets.map(x => `<option value="${esc(x.value)}">${esc(x.label)}</option>`).join("")}</select>
        <button class="btn danger" onclick="doReject('${t.id}')">驳回，退回所选节点</button>` : ""}
        ${t.paused ? `<button class="btn ghost" onclick="doIntervene('${t.id}','resume')">继续执行</button>` : ""}
      </div>
    </div>`;
  }
  if(t.stage === "blocked" || t.error){
    gateHtml += `<div class="gate danger-zone">
      <div class="gname">执行受阻</div>
      <div class="hint" style="margin-bottom:6px">${esc(t.error || "")}</div>
      <div class="small">可以先到「模型与密钥」检查配置，或点「继续执行」让系统接着未完成的部分跑。</div>
      <div class="ops" style="margin-top:8px"><button class="btn ok" onclick="resumeTask('${t.id}')">继续执行</button></div>
    </div>`;
  }

  let body = "";
  if(t.spec){
    body += `<div class="sec-title">需求规格书 <span class="tag">第①关确认对象</span></div>
      <div class="card" style="margin:0 0 4px;background:#fbfcfe">
        <div style="font-weight:600;margin-bottom:6px">AI 的复述</div>
        <div style="margin-bottom:10px">${esc(t.spec.restatement || "")}</div>
        <div class="kv">
          <div class="k">目标</div><div>${esc(t.spec.goal || "")}</div>
          <div class="k">交付物</div><div>${(t.spec.deliverables||[]).map(d => `<div>· <b>${esc(d.name||"")}</b> <span class="muted">${esc(d.detail||"")}</span></div>`).join("") || "—"}</div>
          <div class="k">约束</div><div>${(t.spec.constraints||[]).map(c => `<div>· ${esc(c)}</div>`).join("") || "—"}</div>
          <div class="k">验收标准</div><div>${(t.spec.acceptance||[]).map(c => `<div>· ${esc(c)}</div>`).join("") || "—"}</div>
          ${(t.spec.open_questions||[]).length ? `<div class="k">待确认</div><div>${t.spec.open_questions.map(c => `<div>· ${esc(c)}</div>`).join("")}</div>` : ""}
        </div>
        ${t.spec.note ? `<div class="small muted" style="margin-top:8px">${esc(t.spec.note)}</div>` : ""}
      </div>`;
  }
  if(t.plan){
    const g2Edit = t.stage === "g2_plan_approval" && t.status === "awaiting_approval";
    const capLabel = {text:"文本", image:"图像", video:"视频", search:"搜索", eda:"EDA 设计"};
    const subs = t.subtasks || [];
    body += `<div class="sec-title">任务方案 <span class="tag">第②关确认对象</span>${g2Edit ? '<span class="small muted" style="font-weight:400">（可在此增删改子任务与依赖，改完再审批通过）</span>' : ""}</div>
      <div style="margin-bottom:8px">${esc(t.plan.summary || "")}</div>
      ${(t.plan.references || []).length ? `<div class="editbox" style="background:#fbfcfe;margin-bottom:10px">
        <div class="small"><b>参考案例</b> <span class="pill wait">参考非证据</span> <span class="muted">${esc(t.plan.references_note || "案例来自 easyeda-agent 案例库关键词检索，仅供启发，不当作已核实事实")}</span></div>
        <ul class="small" style="margin:6px 0 0;padding-left:18px">${(t.plan.references || []).map(r => `<li><b>${esc(r.id || "-")}</b> ${esc(r.title)} <span class="muted">（${esc((r.tags || []).join("、") || "无标签")}）</span></li>`).join("")}</ul>
      </div>` : ""}
      ${subs.map((s,i) => {
        const st = s.status === "completed" ? '<span class="pill ok">已完成</span>'
          : s.status === "running" ? '<span class="pill wait">进行中</span>'
          : s.status === "blocked" ? '<span class="pill bad">失败</span>' : '<span class="pill">待执行</span>';
        const retryable = s.status !== "completed" && t.stage !== "completed" && t.stage !== "cancelled";
        const capOpts = Object.keys(capLabel).map(k => `<option value="${k}" ${(s.capability || "text") === k ? "selected" : ""}>${capLabel[k]}</option>`).join("");
        const depOpts = subs.filter(x => x.id !== s.id).map(x => `<option value="${esc(x.id)}" ${(s.depends_on || []).includes(x.id) ? "selected" : ""}>${esc(x.title)}</option>`).join("");
        return `<div class="subtask">
          <div class="st"><span class="muted">${i+1}.</span><span class="name">${esc(s.title)}</span>${st}
            ${retryable ? `<button class="btn ghost sm" onclick="retrySubtask('${t.id}','${esc(s.id)}')">重试</button>` : ""}
          </div>
          <div class="small muted">角色：${esc(s.assigned_role || "—")} · 能力：${esc(s.capability || "text")} · 交付：${esc(s.deliverable || "—")}${(s.depends_on || []).length ? ` · 依赖：${s.depends_on.map(id => esc((subs.find(x => x.id === id) || {}).title || id)).join("、")}` : ""}</div>
          <div class="small" style="margin-top:4px">${esc(s.description || "")}</div>
          ${s.error ? `<div class="small" style="color:#c0392b;margin-top:4px">失败原因：${esc(s.error)}</div>` : ""}
          ${s.result_text ? `<div class="result">${esc(s.result_text)}</div>` : ""}
          ${s.evidence ? `<details style="margin-top:6px"><summary class="small" style="cursor:pointer">原始证据（${esc(evTitle(s.evidence))}）${s.evidence.verified === true ? '<span class="pill ok">回读已验证</span>' : s.evidence.verified === false ? '<span class="pill bad">回读未通过</span>' : ''}</summary><pre class="result mono">${esc(JSON.stringify(s.evidence, null, 2))}</pre></details>` : ""}
          ${g2Edit ? `<div class="editbox" data-subedit="${esc(s.id)}">
            <div class="grid2">
              <div><label class="f">标题</label><input type="text" data-f="title" value="${esc(s.title)}"></div>
              <div><label class="f">角色</label><input type="text" data-f="assigned_role" value="${esc(s.assigned_role || "")}"></div>
              <div><label class="f">能力</label><select data-f="capability">${capOpts}</select></div>
              <div><label class="f">交付物</label><input type="text" data-f="deliverable" value="${esc(s.deliverable || "")}"></div>
            </div>
            <label class="f" style="margin-top:6px">依赖（可多选，Ctrl/⌘ 点选）</label>
            <select data-f="depends_on" multiple size="2" style="min-height:52px">${depOpts}</select>
            <label class="f" style="margin-top:6px">说明</label>
            <textarea data-f="description">${esc(s.description || "")}</textarea>
            <div class="ops">
              <button class="btn sm" onclick="saveSubtask('${t.id}','${esc(s.id)}')">保存修改</button>
              <button class="btn danger sm" onclick="deleteSubtask('${t.id}','${esc(s.id)}')">删除子任务</button>
            </div>
          </div>` : ""}
        </div>`;
      }).join("") || '<div class="muted">暂无子任务</div>'}`;
    if(g2Edit){
      body += `<div class="editbox" id="newSubtask">
        <div style="font-weight:600;margin-bottom:6px">添加子任务</div>
        <div class="grid2">
          <div><label class="f">标题</label><input type="text" data-nf="title" placeholder="例如：整理调研结论"></div>
          <div><label class="f">角色</label><input type="text" data-nf="assigned_role" placeholder="例如：调研员"></div>
          <div><label class="f">能力</label><select data-nf="capability">${Object.keys(capLabel).map(k => `<option value="${k}">${capLabel[k]}</option>`).join("")}</select></div>
          <div><label class="f">交付物</label><input type="text" data-nf="deliverable" placeholder="例如：结论清单"></div>
        </div>
        <label class="f" style="margin-top:6px">依赖（可多选）</label>
        <select data-nf="depends_on" multiple size="2" style="min-height:52px">${subs.map(x => `<option value="${esc(x.id)}">${esc(x.title)}</option>`).join("")}</select>
        <label class="f" style="margin-top:6px">说明</label>
        <textarea data-nf="description" placeholder="这个子任务要做什么"></textarea>
        <div class="ops"><button class="btn sm" onclick="addSubtask('${t.id}')">添加</button></div>
      </div>`;
    }
  }
  if(t.exec_plan){
    body += `<div class="sec-title">执行计划与预算 <span class="tag">第③关确认对象</span></div>
      <div class="usage" style="margin-bottom:8px">
        <div>预估消耗 <b>${t.exec_plan.total_est_tokens}</b> tokens</div>
        <div>预估费用 <b>${t.exec_plan.total_est_cost}</b> 元</div>
        <div>并发 <b>${t.exec_plan.concurrency || 1}</b> · 失败重试 <b>${t.exec_plan.max_attempts}</b> 次</div>
      </div>
      <table><thead><tr><th>#</th><th>子任务</th><th>角色</th><th>能力</th><th>预估 tokens</th><th>预估费用（元）</th></tr></thead><tbody>
      ${(t.exec_plan.items||[]).map(it => `<tr><td>${it.index+1}</td><td>${esc(it.title)}</td><td>${esc(it.role||"—")}</td><td>${esc(it.capability_label)}</td><td>${it.est_tokens_in + it.est_tokens_out}</td><td>${it.est_cost}</td></tr>`).join("")}
      </tbody></table>
      <div class="small muted" style="margin-top:6px">${esc(t.exec_plan.note || "")}</div>`;
  }
  if(t.report){
    body += `<div class="sec-title">结果报告 <span class="tag done">已交付</span></div>
      <div class="card" style="margin:0 0 12px;background:#fbfcfe">
        <div style="white-space:pre-wrap">${esc(t.report.summary || "")}</div>
      </div>
      <div class="row" style="margin-bottom:10px">
        <a class="btn ghost sm" href="/api/tasks/${t.id}/report.md" download="report-${t.id}.md">导出 Markdown 报告</a>
        ${(t.delivery && t.delivery.available) ? `<a class="btn sm" href="/api/tasks/${t.id}/delivery" download>下载交付包（zip）</a>` : `<span class="small muted">任务到达「已完成」后可下载交付包</span>`}
      </div>
      <div class="usage">
        <div>调用次数 <b>${t.report.usage.attempts}</b></div>
        <div>输入 tokens <b>${t.report.usage.tokens_in}</b></div>
        <div>输出 tokens <b>${t.report.usage.tokens_out}</b></div>
        <div>预估费用 <b>${t.report.usage.est_cost}</b> 元</div>
      </div>
      <div class="sec-title" style="margin-top:14px">交付明细</div>
      <table><thead><tr><th>#</th><th>子任务</th><th>角色</th><th>交付物</th><th>结果</th></tr></thead><tbody>
      ${(t.report.subtasks||[]).map((s,i) => `<tr><td>${i+1}</td><td>${esc(s.title)}</td><td>${esc(s.role||"—")}</td><td>${esc(s.deliverable||"—")}</td><td style="white-space:pre-wrap">${esc(s.result||"")}</td></tr>`).join("")}
      </tbody></table>`;
  }
  if((t.approvals||[]).length){
    const label = {approve:"通过", reject:"驳回", supplement:"补充信息", intervene:"人工介入", resume:"恢复执行", resume_task:"继续执行", auto_approve:"自动通过（关卡已关闭）", cancel:"取消"};
    body += `<div class="sec-title">处理记录</div><div class="timeline">
      ${[...t.approvals].reverse().map(a => `<div class="item"><span class="when">${fmtTime(a.created_at)}</span>
        <span><b>${esc(label[a.action] || a.action)}</b>${a.target ? ` → ${esc(a.target)}` : ""}${a.opinion ? `：${esc(a.opinion)}` : ""} <span class="muted">（${esc(a.operator)}）</span></span></div>`).join("")}
    </div>`;
  }
  if((t.executions||[]).length){
    body += `<div class="sec-title">AI 调用日志（最近 ${t.executions.length} 条）</div>
      <table><thead><tr><th>时间</th><th>能力</th><th>提供方</th><th>结果</th><th>耗时</th><th>tokens</th><th>证据</th></tr></thead><tbody>
      ${t.executions.slice(0,20).map(e => `<tr>
        <td class="mono">${fmtTime(e.started_at).slice(5,19)}</td>
        <td>${esc(e.capability)}</td><td>${esc(e.provider_name||"—")}</td>
        <td>${e.status === "success" ? '<span class="pill ok">成功</span>' : `<span class="pill bad">失败</span>`}${e.error ? `<div class="small muted" style="max-width:340px">${esc(e.error)}</div>` : ""}</td>
        <td>${e.latency_ms} ms</td><td>${e.tokens_in}+${e.tokens_out}</td>
        <td>${e.evidence ? `<details><summary class="small" style="cursor:pointer">${esc(evTitle(e.evidence))}${e.evidence.verified === true ? ' · 已验证' : ''}</summary><pre class="result mono">${esc(JSON.stringify(e.evidence, null, 2))}</pre></details>` : "—"}</td></tr>`).join("")}
      </tbody></table>`;
  }

  const know = t.knowledge || [];
  const knowledgeHtml = `<div class="sec-title">参考资料（知识库）</div>
    <div class="small muted" style="margin-bottom:6px">挂载本机文件（txt/md/csv/json/pdf 等），抽取文本后作为上下文注入意图理解、方案拆解与子任务执行。</div>
    <table><thead><tr><th>名称</th><th>类型</th><th>字符数</th><th>状态</th><th></th></tr></thead><tbody>
    ${know.length ? know.map(k => `<tr>
      <td>${esc(k.name)}<div class="small muted">${esc(k.source_path)}</div></td>
      <td>${esc(k.kind)}</td><td>${k.char_count}${k.truncated ? ' <span class="pill warn">已截断</span>' : ''}</td>
      <td>${k.error ? `<span class="pill bad">失败</span><div class="small muted">${esc(k.error)}</div>` : '<span class="pill ok">已就绪</span>'}</td>
      <td><button class="btn danger sm" onclick="delKnowledge('${t.id}','${k.id}')">删除</button></td></tr>`).join("")
      : '<tr><td colspan="5" class="small muted">尚未挂载参考资料</td></tr>'}
    </tbody></table>
    <div class="row" style="margin:8px 0 4px">
      <input id="knowPath" class="input" style="flex:1" placeholder="本机文件绝对路径，例如 C:\\\\docs\\\\spec.md">
      <button class="btn ghost sm" onclick="addKnowledge('${t.id}')">挂载</button>
    </div>`;

  const toolsHtml = t.stage !== "completed" && t.stage !== "cancelled" ? `
    <div class="row" style="margin-top:14px;border-top:1px solid var(--line);padding-top:12px">
      ${(!t.paused && !t.gate) ? `<button class="btn ghost sm" onclick="doIntervene('${t.id}','pause')">暂停执行</button>` : ""}
      ${(!t.gate && t.paused) ? `<button class="btn ghost sm" onclick="doIntervene('${t.id}','resume')">继续执行</button>` : ""}
      <button class="btn danger sm" onclick="doCancel('${t.id}')">取消任务</button>
      <span class="small muted">取消后任务终止，已产生的记录会保留。</span>
    </div>` : "";

  $("#modalRoot").innerHTML = `<div class="mask" onclick="if(event.target===this)closeModal()"><div class="modal">
    <button class="close" onclick="closeModal()">✕</button>
    <h2>${esc(t.title)}</h2>
    <div class="small muted" style="margin-bottom:6px">创建于 ${fmtTime(t.created_at)} ${t.team_name ? ` · 团队：${esc(t.team_name)}` : ""} · 状态：${esc(t.status_label)}</div>
    ${stepsHtml}
    ${gateHtml}
    ${body}
    ${knowledgeHtml}
    ${toolsHtml}
  </div></div>`;
}

async function act(taskId, action, payload, okMsg){
  try{
    const data = await api("POST", `/api/tasks/${taskId}/${action}`, payload || {});
    const task = data.task;
    if(action === "approve" && data.budget_blocked) toast("已通过，但预估费用超过预算上限，已退回②方案审批");
    else toast(okMsg);
    renderTaskModal(task);
    if(state.view === "approvals") renderApprovals();
  }catch(e){ toast(e.message); }
}
function readForm(el, prefix){
  const data = {};
  el.querySelectorAll(`[data-${prefix}]`).forEach(inp => {
    const f = inp.dataset[prefix];
    if(inp.tagName === "SELECT" && inp.multiple) data[f] = Array.from(inp.selectedOptions).map(o => o.value);
    else data[f] = inp.value;
  });
  return data;
}
async function saveSubtask(taskId, subId){
  const box = document.querySelector(`[data-subedit="${subId}"]`);
  if(!box) return;
  try{
    const {task} = await api("PATCH", `/api/tasks/${taskId}/subtasks/${subId}`, readForm(box, "f"));
    toast("子任务已保存"); renderTaskModal(task);
  }catch(e){ toast(e.message); }
}
async function deleteSubtask(taskId, subId){
  if(!confirm("确定删除这个子任务吗？其它子任务对它的依赖会自动移除。")) return;
  try{
    const {task} = await api("DELETE", `/api/tasks/${taskId}/subtasks/${subId}`);
    toast("子任务已删除"); renderTaskModal(task);
  }catch(e){ toast(e.message); }
}
async function addSubtask(taskId){
  const box = $("#newSubtask");
  if(!box) return;
  try{
    const {task} = await api("POST", `/api/tasks/${taskId}/subtasks`, readForm(box, "nf"));
    toast("子任务已添加"); renderTaskModal(task);
  }catch(e){ toast(e.message); }
}
async function retrySubtask(taskId, subId){
  try{
    const {task} = await api("POST", `/api/tasks/${taskId}/subtasks/${subId}/retry`, {});
    toast("已重试该子任务"); renderTaskModal(task);
  }catch(e){ toast(e.message); }
}
async function addKnowledge(taskId){
  const path = ($("#knowPath") ? $("#knowPath").value : "").trim();
  if(!path){ toast("请填写本机文件路径"); return; }
  try{
    const {item} = await api("POST", `/api/tasks/${taskId}/knowledge`, {path});
    if(item && item.error) toast("已记录，但抽取失败：" + item.error);
    else toast("参考资料已挂载");
    openTask(taskId);
  }catch(e){ toast(e.message); }
}
async function delKnowledge(taskId, itemId){
  if(!confirm("确定删除这份参考资料吗？")) return;
  try{
    await api("DELETE", `/api/tasks/${taskId}/knowledge/${itemId}`);
    toast("参考资料已删除"); openTask(taskId);
  }catch(e){ toast(e.message); }
}
function opinion(){ const n = $("#opOpinion"); return n ? n.value.trim() : ""; }
function doApprove(id){ act(id, "approve", {opinion: opinion()}, "已通过，继续推进"); }
function doSupplement(id){
  if(!opinion()){ toast("请先写下要补充的信息"); return; }
  act(id, "supplement", {opinion: opinion()}, "已收到补充信息，AI 正在重做这一步");
}
function doReject(id){
  const target = $("#rejectTarget") ? $("#rejectTarget").value : "";
  if(!confirm("确定要驳回并退回所选节点吗？退回后需要重新审批。")) return;
  act(id, "reject", {target, opinion: opinion()}, "已驳回并退回");
}
function doIntervene(id, a){ act(id, "intervene", {action: a}, a === "pause" ? "已暂停" : "已恢复执行"); }
async function resumeTask(id){
  try{
    const {task} = await api("POST", `/api/tasks/${id}/resume`, {});
    toast("已继续执行"); renderTaskModal(task);
  }catch(e){ toast(e.message); }
}
function doCancel(id){
  if(!confirm("确定取消这个任务吗？取消后无法恢复。")) return;
  act(id, "cancel", {opinion: opinion()}, "任务已取消");
}

/* ============ 视图：审批中心 ============ */
async function renderApprovals(){
  const {tasks} = await api("GET", "/api/tasks");
  const waiting = [];
  for(const t of tasks){ if(t.status === "awaiting_approval" || t.status === "blocked" || t.status === "paused") waiting.push(t); }
  $("#main").innerHTML = `<h1>审批中心</h1>
    <div class="sub">所有等你拍板的节点都汇总在这里。点任意一条查看全貌并处理。</div>
    ${waiting.length ? waiting.map(t => `<div class="task" onclick="openTask('${esc(t.id)}')">
      <div class="t">${esc(t.title)}</div><div class="meta">${esc(t.status_label)}</div>${stageTag(t)}</div>`).join("")
      : '<div class="card muted">当前没有需要你处理的节点。</div>'}`;
}

/* ============ 视图：模型与密钥 ============ */
async function renderProviders(){
  const [{providers},{keys}] = await Promise.all([api("GET","/api/providers"), api("GET","/api/keys")]);
  state.providers = providers;
  const byProvider = {}; keys.forEach(k => (byProvider[k.provider_id] = byProvider[k.provider_id] || []).push(k));
  const capLabel = {text:"文本", image:"图像", video:"视频", search:"搜索", eda:"EDA 设计"};
  const protoLabel = {openai:"OpenAI 兼容", anthropic:"Anthropic 兼容", gemini:"Gemini", openai_responses:"OpenAI Responses"};
  $("#main").innerHTML = `<h1>模型与密钥</h1>
    <div class="sub">任务只认「能力」不认厂商：同一能力可挂多个提供方和多组密钥，失败自动切换。密钥加密保存，界面只显示尾号。</div>
    <div class="card">
      <h3>现有提供方</h3>
      ${providers.length ? `<table><thead><tr><th>名称</th><th>能力</th><th>适配器 / 协议</th><th>接口地址 / 模型</th><th>启用</th><th>密钥</th><th></th></tr></thead><tbody>
        ${providers.map(p => `<tr>
          <td><b>${esc(p.name)}</b></td>
          <td>${esc(capLabel[p.capability] || p.capability)}</td>
          <td class="small">${esc(p.adapter)}${(p.config && p.config.protocol) ? `<br><span class="muted">${esc(protoLabel[p.config.protocol] || p.config.protocol)}</span>` : ""}</td>
          <td class="small">${esc(p.base_url || "—")}<br>${esc(p.model || "")}</td>
          <td><button class="btn ghost sm" onclick="toggleProvider(${p.id}, ${p.enabled ? 0 : 1})">${p.enabled ? "已启用" : "已停用"}</button></td>
          <td>${(byProvider[p.id]||[]).map(k => `<div class="small" style="margin-bottom:3px">
              <span class="mono">${esc(k.hint)}</span> <span class="muted">${esc(k.label)}</span>
              ${k.status === "cooling" ? '<span class="pill wait">冷却中</span>' : k.status === "disabled" ? '<span class="pill bad">已停用</span>' : ""}
              ${k.status !== "active" ? `<button class="btn ghost sm" onclick="enableKey(${k.id})">重新启用</button>` : ""}
              <button class="btn ghost sm" onclick="rotateKey(${k.id})">轮换</button>
              <button class="btn ghost sm" onclick="delKey(${k.id})">删</button></div>`).join("") || '<span class="muted small">未配置</span>'}
          </td>
          <td><button class="btn ghost sm" onclick="openProviderEdit(${p.id})">编辑</button>
              <button class="btn ghost sm" onclick="delProvider(${p.id})">删除</button></td>
        </tr>`).join("")}</tbody></table>` : '<div class="muted">暂无提供方</div>'}
    </div>
    <div class="card">
      <h3>添加模型提供方</h3>
      <div class="grid2">
        <div><label class="f">名称</label><input type="text" id="pvName" placeholder="例如：DeepSeek / 本地 Ollama"></div>
        <div><label class="f">能力</label><select id="pvCap"><option value="text">文本</option><option value="image">图像</option><option value="video">视频</option><option value="search">搜索</option><option value="eda">EDA 设计</option></select></div>
        <div><label class="f">接口地址 baseUrl</label><input type="text" id="pvUrl" placeholder="https://api.deepseek.com/v1"></div>
        <div><label class="f">模型名</label><input type="text" id="pvModel" placeholder="deepseek-chat"></div>
        <div><label class="f">协议</label><select id="pvProto">
          <option value="openai">OpenAI 兼容（/chat/completions）</option>
          <option value="anthropic">Anthropic 兼容（/messages）</option>
          <option value="gemini">Gemini（generateContent）</option>
          <option value="openai_responses">OpenAI Responses（/responses）</option>
        </select></div>
      </div>
      <div class="row" style="margin-top:10px">
        <button class="btn" onclick="addProvider()">添加提供方</button>
        <span class="small muted">本地 Ollama 可不填密钥；其他云端模型添加后到下方为其配置密钥。</span>
      </div>
    </div>
    <div class="card">
      <h3>为提供方添加密钥</h3>
      <div class="row">
        <div style="width:220px"><label class="f">提供方</label><select id="keyProvider">${providers.filter(p => p.adapter === "llm").map(p => `<option value="${p.id}">${esc(p.name)}</option>`).join("") || '<option value="">（请先添加上面的提供方）</option>'}</select></div>
        <div style="width:150px"><label class="f">标签</label><input type="text" id="keyLabel" placeholder="主账号"></div>
        <div class="grow"><label class="f">密钥（保存后只显示尾 4 位）</label><input type="password" id="keySecret" placeholder="sk-..."></div>
        <div style="width:90px"><label class="f">权重</label><input type="number" id="keyWeight" value="1" min="1"></div>
      </div>
      <div class="row" style="margin-top:10px"><button class="btn" onclick="addKey()">加密保存密钥</button></div>
    </div>`;
}
async function addProvider(){
  try{
    await api("POST","/api/providers",{name:$("#pvName").value.trim(), capability:$("#pvCap").value, adapter:"llm",
      base_url:$("#pvUrl").value.trim(), model:$("#pvModel").value.trim(),
      config:{protocol:$("#pvProto").value}});
    toast("已添加"); renderProviders();
  }catch(e){ toast(e.message); }
}
function openProviderEdit(pid){
  const p = (state.providers || []).find(x => x.id === pid);
  if(!p) return;
  const cfg = p.config || {};
  const capLabel = {text:"文本", image:"图像", video:"视频", search:"搜索", eda:"EDA 设计"};
  const protoOpts = [["openai","OpenAI 兼容"],["anthropic","Anthropic 兼容"],["gemini","Gemini"],["openai_responses","OpenAI Responses"]]
    .map(([k,v]) => `<option value="${k}" ${(cfg.protocol || "openai") === k ? "selected" : ""}>${v}</option>`).join("");
  $("#modalRoot").innerHTML = `<div class="mask" onclick="if(event.target===this)closeGenericModal()"><div class="modal">
    <button class="close" onclick="closeGenericModal()">✕</button>
    <h2>编辑提供方：${esc(p.name)}</h2>
    <div class="grid2">
      <div><label class="f">名称</label><input type="text" id="epName" value="${esc(p.name)}"></div>
      <div><label class="f">能力</label><select id="epCap">${Object.keys(capLabel).map(k => `<option value="${k}" ${p.capability === k ? "selected" : ""}>${capLabel[k]}</option>`).join("")}</select></div>
      <div><label class="f">接口地址 baseUrl</label><input type="text" id="epUrl" value="${esc(p.base_url || "")}"></div>
      <div><label class="f">模型名</label><input type="text" id="epModel" value="${esc(p.model || "")}"></div>
      <div><label class="f">协议</label><select id="epProto">${protoOpts}</select></div>
      <div><label class="f">推理强度 reasoning_effort</label><input type="text" id="epEffort" value="${esc(cfg.reasoning_effort || "")}" placeholder="留空=默认，如 low / medium / high"></div>
      <div><label class="f">思考预算 thinking_budget</label><input type="number" id="epThink" value="${cfg.thinking_budget ?? ""}" placeholder="留空=不启用"></div>
      <div><label class="f">流式输出</label><select id="epStream"><option value="">默认</option><option value="1" ${cfg.stream === true ? "selected" : ""}>开启</option><option value="0" ${cfg.stream === false ? "selected" : ""}>关闭</option></select></div>
      <div><label class="f">输入单价（元/千 tokens，留空用全局）</label><input type="number" step="0.0001" id="epPriceIn" value="${cfg.price_in_per_1k ?? ""}"></div>
      <div><label class="f">输出单价（元/千 tokens，留空用全局）</label><input type="number" step="0.0001" id="epPriceOut" value="${cfg.price_out_per_1k ?? ""}"></div>
    </div>
    <div class="ops" style="margin-top:14px">
      <button class="btn" onclick="saveProvider(${p.id})">保存修改</button>
      <button class="btn ghost" onclick="closeGenericModal()">取消</button>
    </div>
  </div></div>`;
}
function closeGenericModal(){ $("#modalRoot").innerHTML = ""; }
async function saveProvider(pid){
  const p = (state.providers || []).find(x => x.id === pid) || {};
  const cfg = Object.assign({}, p.config || {});
  cfg.protocol = $("#epProto").value;
  const effort = $("#epEffort").value.trim();
  if(effort) cfg.reasoning_effort = effort; else delete cfg.reasoning_effort;
  const think = $("#epThink").value.trim();
  if(think !== "") cfg.thinking_budget = Number(think); else delete cfg.thinking_budget;
  const stream = $("#epStream").value;
  if(stream === "1") cfg.stream = true; else if(stream === "0") cfg.stream = false; else delete cfg.stream;
  const pin = $("#epPriceIn").value.trim();
  if(pin !== "") cfg.price_in_per_1k = Number(pin); else delete cfg.price_in_per_1k;
  const pout = $("#epPriceOut").value.trim();
  if(pout !== "") cfg.price_out_per_1k = Number(pout); else delete cfg.price_out_per_1k;
  try{
    await api("PATCH", `/api/providers/${pid}`, {
      name: $("#epName").value.trim(), capability: $("#epCap").value,
      base_url: $("#epUrl").value.trim(), model: $("#epModel").value.trim(), config: cfg,
    });
    toast("已保存"); closeGenericModal(); renderProviders();
  }catch(e){ toast(e.message); }
}
async function enableKey(id){
  try{ await api("POST", `/api/keys/${id}/enable`, {}); toast("密钥已重新启用"); renderProviders(); }
  catch(e){ toast(e.message); }
}
async function rotateKey(id){
  const secret = prompt("请输入新的密钥内容（保存后只显示尾 4 位）：");
  if(!secret) return;
  try{ const {key} = await api("POST", `/api/keys/${id}/rotate`, {secret}); toast("已轮换：" + key.hint); renderProviders(); }
  catch(e){ toast(e.message); }
}
async function addKey(){
  const pid = $("#keyProvider").value;
  if(!pid){ toast("请先添加一个模型提供方"); return; }
  try{
    const {key} = await api("POST","/api/keys",{provider_id:Number(pid), label:$("#keyLabel").value.trim()||"默认",
      secret:$("#keySecret").value, weight:Number($("#keyWeight").value||1)});
    toast("已加密保存：" + key.hint); renderProviders();
  }catch(e){ toast(e.message); }
}
async function delKey(id){ if(!confirm("删除这个密钥？删除后无法恢复。"))return; await api("DELETE",`/api/keys/${id}`); toast("已删除"); renderProviders(); }
async function delProvider(id){ if(!confirm("删除这个提供方（连同其密钥）？"))return; await api("DELETE",`/api/providers/${id}`); toast("已删除"); renderProviders(); }
async function toggleProvider(id, enabled){
  try{
    // 后端提供 providers 启停：用 POST /api/providers/toggle
    await api("POST","/api/providers/toggle",{id, enabled:!!enabled});
    toast(enabled ? "已启用" : "已停用"); renderProviders();
  }catch(e){ toast(e.message); }
}

/* ============ 视图：团队编制 ============ */
async function renderTeams(){
  const [{teams, eda_template}, {templates}] = await Promise.all([api("GET","/api/teams"), api("GET","/api/task-templates")]);
  state.teams = teams; state.templates = templates;
  const capLabel = {text:"文本", image:"图像", video:"视频", search:"搜索", eda:"EDA 设计"};
  const teamName = id => (teams.find(t => t.id === id) || {}).name || "—";
  $("#main").innerHTML = `<h1>团队编制</h1>
    <div class="sub">团队把角色分工、产物交接、评审分离固化下来。内置团队不可删除，可复制为自定义团队后修改；角色改动对之后新提交的任务拆解生效。</div>
    <div class="row" style="gap:8px;margin-bottom:10px"><button class="btn ghost sm" onclick="importTeamFolder()">从文件夹导入团队</button><span class="small muted">团队同时投影到数据目录 teams\\ 下的文件夹（team.json + roles/*.md），可拷走、改完再导入。</span></div>
    ${teams.map(t => `<div class="card" data-team="${t.id}">
      <div class="row" style="justify-content:space-between;align-items:flex-start">
        <div><h3 style="margin-bottom:4px">${esc(t.name)} ${t.is_builtin ? '<span class="tag brand">内置</span>' : '<span class="tag">自定义</span>'}</h3>
        <div class="muted small" style="margin-bottom:6px">${esc(t.description||"")}</div>
        ${(eda_template && eda_template.available && eda_template.team_id === t.id) ? `<div class="small" style="margin-bottom:6px">
          <span class="tag">模板基线 ${esc(eda_template.source)} ${esc(eda_template.template_version)}</span>
          ${eda_template.cli_version ? (eda_template.version_match ? '<span class="pill ok">与当前 CLI 一致</span>' : `<span class="pill wait">当前 CLI ${esc(eda_template.cli_version)}</span>`) : '<span class="pill wait">CLI 版本未探测</span>'}
          ${eda_template.modified ? '<span class="pill wait">已自定义修改</span>' : '<span class="pill ok">未修改</span>'}
          ${eda_template.upgradable ? `<span class="pill bad">有新模板基线 ${esc(eda_template.latest_version)}（升级不覆盖当前模板）</span>` : ''}
        </div>` : ""}</div>
        <div class="ops">
          <button class="btn ghost sm" onclick="copyTeam(${t.id})">复制</button>
          <button class="btn ghost sm" onclick="editTeamInfo(${t.id})">编辑信息</button>
          <button class="btn ghost sm" onclick="exportTeamFolder(${t.id})">导出文件夹</button>
          ${t.is_builtin ? "" : `<button class="btn ghost sm" onclick="deleteTeam(${t.id})">删除</button>`}
        </div>
      </div>
      ${t.roles.map((r,i) => `<div class="role">
        <div class="row" style="justify-content:space-between;align-items:center">
          <div><b>${i+1}. ${esc(r.name)}</b> <span class="tag">${esc(capLabel[r.capability]||r.capability)}</span></div>
          <div class="ops">
            <button class="btn ghost sm" onclick="toggleRoleEdit(${t.id},${r.id})">编辑</button>
            <button class="btn ghost sm" onclick="deleteRole(${t.id},${r.id})">删除</button>
          </div>
        </div>
        <p>职责：${esc(r.duty||"—")}</p>
        ${r.prompt ? `<p class="small muted">提示词：${esc(r.prompt)}</p>` : ""}
        <p>输入：${esc((r.input_artifacts||[]).join("、")||"—")} → 交付：${esc((r.output_artifacts||[]).join("、")||"—")}</p>
        <p class="small muted">可用工具：${esc((r.tools||[]).join("、")||"不限")}</p>
        <div class="editbox" data-roleedit="${t.id}:${r.id}" style="display:none">
          <div class="grid2">
            <div><label class="f">角色名</label><input type="text" data-ef="name" value="${esc(r.name)}"></div>
            <div><label class="f">能力</label><select data-ef="capability">${Object.keys(capLabel).map(k => `<option value="${k}" ${r.capability===k?"selected":""}>${capLabel[k]}</option>`).join("")}</select></div>
            <div><label class="f">职责</label><input type="text" data-ef="duty" value="${esc(r.duty||"")}"></div>
            <div><label class="f">可用工具（逗号分隔，留空不限）</label><input type="text" data-ef="tools" value="${esc((r.tools||[]).join(", "))}"></div>
            <div><label class="f">输入产物（逗号分隔）</label><input type="text" data-ef="input_artifacts" value="${esc((r.input_artifacts||[]).join(", "))}"></div>
            <div><label class="f">输出产物（逗号分隔）</label><input type="text" data-ef="output_artifacts" value="${esc((r.output_artifacts||[]).join(", "))}"></div>
          </div>
          <label class="f">角色提示词</label><textarea data-ef="prompt">${esc(r.prompt||"")}</textarea>
          <div class="ops"><button class="btn sm" onclick="saveRole(${t.id},${r.id})">保存修改</button></div>
        </div>
      </div>`).join("")}
      <div class="editbox" data-roleadd="${t.id}">
        <div style="font-weight:600;margin-bottom:6px">添加角色</div>
        <div class="grid2">
          <div><label class="f">角色名</label><input type="text" data-rf="name" placeholder="例如：审校员"></div>
          <div><label class="f">能力</label><select data-rf="capability">${Object.keys(capLabel).map(k => `<option value="${k}">${capLabel[k]}</option>`).join("")}</select></div>
          <div><label class="f">职责</label><input type="text" data-rf="duty" placeholder="负责什么"></div>
          <div><label class="f">可用工具（逗号分隔，可留空）</label><input type="text" data-rf="tools" placeholder="web_search"></div>
          <div><label class="f">输入产物（逗号分隔）</label><input type="text" data-rf="input_artifacts" placeholder="草稿"></div>
          <div><label class="f">输出产物（逗号分隔）</label><input type="text" data-rf="output_artifacts" placeholder="成稿"></div>
        </div>
        <label class="f">角色提示词（可留空）</label><textarea data-rf="prompt"></textarea>
        <div class="ops"><button class="btn sm" onclick="addRole(${t.id})">添加角色</button></div>
      </div>
    </div>`).join("")}
    <div class="card">
      <h3>任务模板库 <span class="muted small" style="font-weight:400">共 ${templates.length} 个</span></h3>
      <div class="sub">模板 = 需求模板 + 默认团队（+ 可选默认审批模板）。在任务看板提交时一键选用。</div>
      ${templates.length ? templates.map(tp => `<div class="task" style="cursor:default">
        <div class="row" style="justify-content:space-between;align-items:center">
          <div><b>${esc(tp.name)}</b> <span class="tag">${esc(teamName(tp.team_id))}</span>${tp.approval_template ? ' <span class="tag brand">含审批模板</span>' : ""}
            <div class="small muted" style="margin-top:4px">${esc(tp.description||"")}</div></div>
          <button class="btn ghost sm" onclick="deleteTemplate('${esc(tp.id)}')">删除</button>
        </div></div>`).join("") : `<div class="muted">还没有模板。在任务看板填好需求后点「存为模板」即可创建。</div>`}
    </div>
    <div class="card">
      <h3>新建自定义团队</h3>
      <div class="grid2">
        <div><label class="f">团队名称</label><input type="text" id="tmName" placeholder="例如：市场调研小队"></div>
        <div><label class="f">说明</label><input type="text" id="tmDesc" placeholder="做什么的"></div>
      </div>
      <label class="f" style="margin-top:10px">角色（每行一个：角色名 | 职责 | 能力 text/eda/search/image/video）</label>
      <textarea id="tmRoles" placeholder="调研员 | 收集资料并给出来源 | search&#10;撰稿员 | 汇总成稿 | text"></textarea>
      <div class="row" style="margin-top:10px"><button class="btn" onclick="createTeam()">创建团队</button></div>
    </div>`;
}
async function copyTeam(teamId){
  try{
    const {team} = await api("POST", `/api/teams/${teamId}/copy`, {});
    toast(`已复制为「${team.name}」`); renderTeams();
  }catch(e){ toast(e.message); }
}
async function editTeamInfo(teamId){
  const team = state.teams.find(t => t.id === teamId);
  const name = prompt("团队名称", team ? team.name : "");
  if(name === null) return;
  const description = prompt("团队说明", team ? team.description : "");
  if(description === null) return;
  try{ await api("PATCH", `/api/teams/${teamId}`, {name, description}); toast("已保存"); renderTeams(); }
  catch(e){ toast(e.message); }
}
async function deleteTeam(teamId){
  const team = state.teams.find(t => t.id === teamId);
  if(!confirm(`确定删除团队「${team ? team.name : teamId}」？该团队下的任务会保留但不再关联团队。`)) return;
  try{ await api("DELETE", `/api/teams/${teamId}`); toast("已删除"); renderTeams(); }
  catch(e){ toast(e.message); }
}
function toggleRoleEdit(teamId, roleId){
  const box = document.querySelector(`[data-roleedit="${teamId}:${roleId}"]`);
  if(box) box.style.display = box.style.display === "none" ? "block" : "none";
}
async function saveRole(teamId, roleId){
  const box = document.querySelector(`[data-roleedit="${teamId}:${roleId}"]`);
  if(!box) return;
  const val = f => { const el = box.querySelector(`[data-ef="${f}"]`); return el ? el.value : ""; };
  const splitList = s => s.split(/[,，、]/).map(x => x.trim()).filter(Boolean);
  try{
    await api("PATCH", `/api/teams/${teamId}/roles/${roleId}`, {
      name: val("name").trim(), capability: val("capability"), duty: val("duty").trim(), prompt: val("prompt"),
      tools: splitList(val("tools")), input_artifacts: splitList(val("input_artifacts")),
      output_artifacts: splitList(val("output_artifacts")),
    });
    toast("角色已保存"); renderTeams();
  }catch(e){ toast(e.message); }
}
async function deleteRole(teamId, roleId){
  if(!confirm("确定删除该角色？")) return;
  try{ await api("DELETE", `/api/teams/${teamId}/roles/${roleId}`); toast("角色已删除"); renderTeams(); }
  catch(e){ toast(e.message); }
}
async function deleteTemplate(id){
  if(!confirm("确定删除该任务模板？")) return;
  try{ await api("DELETE", `/api/task-templates/${id}`); toast("模板已删除"); renderTeams(); }
  catch(e){ toast(e.message); }
}
async function createTeam(){
  const name = $("#tmName").value.trim();
  if(!name){ toast("请填写团队名称"); return; }
  const roles = $("#tmRoles").value.split("\n").map(l => l.trim()).filter(Boolean).map((l,i) => {
    const parts = l.split("|").map(x => x.trim());
    return {role_key:`role_${i}`, name:parts[0]||`角色 ${i+1}`, duty:parts[1]||"", capability:parts[2]||"text", prompt:""};
  });
  try{ await api("POST","/api/teams",{name, description:$("#tmDesc").value.trim(), roles}); toast("团队已创建"); renderTeams(); }
  catch(e){ toast(e.message); }
}
async function addRole(teamId){
  const box = document.querySelector(`[data-roleadd="${teamId}"]`);
  if(!box) return;
  const name = box.querySelector('[data-rf="name"]').value.trim();
  if(!name){ toast("请填写角色名"); return; }
  const splitList = s => s.split(/[,，、]/).map(x => x.trim()).filter(Boolean);
  try{
    await api("POST", `/api/teams/${teamId}/roles`, {
      name,
      capability: box.querySelector('[data-rf="capability"]').value,
      duty: box.querySelector('[data-rf="duty"]').value.trim(),
      prompt: box.querySelector('[data-rf="prompt"]').value,
      tools: splitList(box.querySelector('[data-rf="tools"]').value),
      input_artifacts: splitList(box.querySelector('[data-rf="input_artifacts"]').value),
      output_artifacts: splitList(box.querySelector('[data-rf="output_artifacts"]').value),
    });
    toast("角色已添加"); renderTeams();
  }catch(e){ toast(e.message); }
}

/* ============ 视图：运行环境（EDA 环境探测） ============ */
function applyEnvBadge(eda){
  state.env = eda || null;
  const pill = $("#navEnvPill");
  const top = $("#topStatus");
  const set = (cls, text, title) => {
    if(pill){ pill.className = "env-pill " + cls; pill.textContent = text; pill.title = title; }
    if(top){ top.className = "top-pill " + cls; top.textContent = text; top.title = title; }
  };
  if(!eda){ set("wait", "检测中", ""); return; }
  set(eda.ready ? "ok" : "bad", eda.ready ? "已就绪" : "未就绪", eda.summary || "");
}
function showView(name){
  const nav = document.querySelector(`.nav[data-view="${name}"]`);
  if(nav) nav.click();
}
async function renderEnv(refresh){
  const {eda} = await api("GET", "/api/env/eda" + (refresh ? "?refresh=1" : ""));
  applyEnvBadge(eda);
  const cli = eda.cli || {}, dm = eda.daemon || {}, cn = eda.connector || {}, host = eda.host || {};
  const fixes = eda.fixes || [], checks = eda.checks || [], warnings = eda.warnings || [], project = eda.project || {};
  const cliDetail = cli.found ? `版本 ${esc(cli.version || "未知")}<br><span class="mono muted">${esc(cli.path || "")}</span>` : esc(cli.error || "未找到");
  const dmDetail = dm.running ? `版本 ${esc(dm.version || "未知")}${dm.port ? "，端口 " + esc(String(dm.port)) : ""}` : esc(dm.error || dm.detail || "未运行");
  const cnDetail = cn.connected ? `已连接 ${cn.windows} 个 EasyEDA 窗口` : esc(cn.detail || cn.fix || "未连接");
  const hostPill = host.verdict === "block" ? '<span class="pill bad">不兼容</span>'
    : host.verdict ? `<span class="pill ${host.verdict === "ok" ? "ok" : "wait"}">${esc(host.verdict)}</span>` : '<span class="pill wait">未知</span>';
  const hostDetail = host.detail || (host.baseline || host.recommended ? `基线 ${host.baseline || "-"}，建议 ${host.recommended || "-"}` : "未返回");
  $("#main").innerHTML = `<h1>运行环境</h1>
    <div class="sub">EDA 设计能力依赖本机 easyeda-agent CLI、后台 daemon 与 EasyEDA Pro 连接器；应用启动时自动探测一次，也可随时重新探测。</div>
    <div class="card">
      <div class="row" style="justify-content:space-between;gap:10px">
        <div class="row" style="gap:10px">
          <span class="tag ${eda.ready ? "done" : "bad"}">${esc(eda.status_label || (eda.ready ? "已就绪" : "未就绪"))}</span>
          <b>${esc(eda.summary || "")}</b>
        </div>
        <div class="row" style="gap:8px">
          <span class="small muted">探测时间 ${fmtTime(eda.checked_at)}</span>
          <button class="btn sm" onclick="renderEnv(true)">重新探测</button>
        </div>
      </div>
      ${fixes.length ? `<div class="sec-title">修复指引</div><ol class="env-fix">${fixes.map(f => `<li>${esc(f)}</li>`).join("")}</ol>` : ""}
      ${warnings.length ? `<div class="sec-title">提示（不阻塞调用）</div><ul class="env-fix">${warnings.map(w => `<li>${esc(w)}</li>`).join("")}</ul>` : ""}
      <div class="sec-title">探测明细</div>
      <table><thead><tr><th>检查项</th><th>状态</th><th>说明</th></tr></thead><tbody>
        <tr><td>easyeda CLI</td><td>${cli.found ? '<span class="pill ok">已找到</span>' : '<span class="pill bad">未找到</span>'}</td><td class="small">${cliDetail}</td></tr>
        <tr><td>后台 daemon</td><td>${dm.running ? '<span class="pill ok">运行中</span>' : '<span class="pill bad">未运行</span>'}</td><td class="small">${dmDetail}</td></tr>
        <tr><td>EasyEDA 连接器</td><td>${cn.connected ? '<span class="pill ok">已连接</span>' : '<span class="pill bad">未连接</span>'}</td><td class="small">${cnDetail}</td></tr>
        <tr><td>EasyEDA 工程</td><td>${project.open ? '<span class="pill ok">已打开</span>' : '<span class="pill wait">未打开</span>'}</td><td class="small">${esc(project.open ? (project.detail || "窗口已打开工程") : (project.detail || project.fix || "在 EasyEDA 里打开要操作的工程"))}</td></tr>
        <tr><td>宿主兼容性</td><td>${hostPill}</td><td class="small">${esc(hostDetail)}</td></tr>
      </tbody></table>
      ${checks.length ? `<div class="sec-title">原始检查项（easyeda health）</div>
      <table><thead><tr><th>名称</th><th>状态</th><th>说明</th><th>建议</th></tr></thead><tbody>
      ${checks.map(c => `<tr><td class="mono">${esc(c.name)}</td><td><span class="pill ${c.status === "ok" ? "ok" : "bad"}">${esc(c.status)}</span></td><td class="small">${esc(c.detail)}</td><td class="small muted">${esc(c.fix || "")}</td></tr>`).join("")}
      </tbody></table>` : ""}
    </div>
    <div class="card"><h3>easyeda 可执行文件</h3>
      <div class="sub">填 easyeda（在 PATH 中时）或 easyeda.exe 的完整路径；默认名会在 PATH 与常见安装目录中自动查找。保存后立即重新探测。</div>
      <div class="row" style="align-items:flex-end;gap:10px">
        <div class="grow"><label class="f">可执行文件路径（当前配置：${esc(eda.executable || "")}${eda.resolved_path ? " → 已解析：" + esc(eda.resolved_path) : ""}）</label><input id="edaExe" value="${esc(eda.executable || "")}" placeholder="easyeda 或 C:\\...\\easyeda.exe"></div>
        <div><button class="btn" onclick="saveEdaSettings()">保存并重新探测</button></div>
      </div>
    </div>`;
}
async function saveEdaSettings(){
  try{
    const {eda} = await api("POST", "/api/settings/eda", {executable: $("#edaExe").value.trim()});
    applyEnvBadge(eda); toast("已保存并重新探测");
    await renderEnv(false);
  }catch(e){ toast(e.message); }
}

/* ============ 视图：审批与设置 ============ */
async function renderSettings(){
  const {approval_template, pricing, execution, security: sec0, update: upd, version} = await api("GET","/api/settings");
  const sec = sec0 || {enabled:false};
  const ex = execution || {concurrency: 2, max_attempts: 3, max_calls_per_task: 40};
  const gates = approval_template.gates || {};
  const names = {g1_submit_confirm:"① 提交确认", g2_plan_approval:"② 方案审批", g3_exec_confirm:"③ 执行前确认", g4_result_acceptance:"④ 结果验收"};
  $("#main").innerHTML = `<h1>审批与设置</h1>
    <div class="sub">审批关可以按需关闭（关闭后自动通过并留下审计记录）；预算估算按这里的单价换算。</div>
    <div class="card"><h3>四级审批开关</h3>
      ${Object.keys(names).map(k => `<div class="row" style="justify-content:space-between;padding:9px 0;border-bottom:1px solid #eef1f5;gap:12px">
        <div style="flex:1"><b>${names[k]}</b><div class="small muted">${k === "g2_plan_approval" ? "质量主闸门，建议保持开启" : k === "g3_exec_confirm" ? "成本主闸门，建议保持开启" : ""}</div>
          <div class="row" style="margin-top:6px;gap:8px;align-items:center">
            <span class="small muted">超时提醒</span>
            <input type="number" min="0" style="width:80px" data-gate-timeout="${k}" value="${Number((gates[k] || {}).timeout_minutes ?? 0)}" title="等待超过该分钟数仍未处理时推送一条提醒；0 表示不启用">
            <span class="small muted">分钟</span>
            <select data-gate-action="${k}" style="width:auto">
              <option value="wait" ${(gates[k] && gates[k].timeout_action) === "remind" ? "" : "selected"}>仅等待（不提醒）</option>
              <option value="remind" ${(gates[k] && gates[k].timeout_action) === "remind" ? "selected" : ""}>超时后推送提醒</option>
            </select>
          </div>
        </div>
        <label class="switch"><input type="checkbox" data-gate="${k}" ${gates[k] && gates[k].enabled ? "checked" : ""}><i></i></label>
      </div>`).join("")}
      <div class="row" style="margin-top:12px"><button class="btn" onclick="saveGates()">保存审批开关</button></div>
    </div>
    <div class="card"><h3>预算估算参数</h3>
      <div class="grid2">
        <div><label class="f">预估每次输入 tokens</label><input type="number" id="pIn" value="${pricing.est_tokens_in ?? 1200}"></div>
        <div><label class="f">预估每次输出 tokens</label><input type="number" id="pOut" value="${pricing.est_tokens_out ?? 800}"></div>
        <div><label class="f">输入单价（元 / 千 tokens）</label><input type="number" step="0.0001" id="pPriceIn" value="${pricing.price_in_per_1k ?? 0}"></div>
        <div><label class="f">输出单价（元 / 千 tokens）</label><input type="number" step="0.0001" id="pPriceOut" value="${pricing.price_out_per_1k ?? 0}"></div>
        <div><label class="f">单任务预算上限（元，0 表示不限）</label><input type="number" step="0.01" id="pBudget" value="${pricing.budget_limit_per_task ?? 0}"></div>
      </div>
      <div class="row" style="margin-top:12px"><button class="btn" onclick="savePricing()">保存预算参数</button></div>
    </div>
    <div class="card"><h3>执行策略</h3>
      <div class="sub">控制任务执行的节奏与止损：无依赖的子任务可以并行；重试有上限；总调用数超限时任务会被阻断，避免死循环烧额度。</div>
      <div class="grid2">
        <div><label class="f">并发度（1~8，1 表示完全串行）</label><input type="number" min="1" max="8" id="exConcurrency" value="${ex.concurrency}"></div>
        <div><label class="f">单子任务重试上限（1~10，含首次）</label><input type="number" min="1" max="10" id="exAttempts" value="${ex.max_attempts}"></div>
        <div><label class="f">单任务总调用上限（0~500，0 表示不限）</label><input type="number" min="0" max="500" id="exCalls" value="${ex.max_calls_per_task}"></div>
      </div>
      <div class="row" style="margin-top:12px"><button class="btn" onclick="saveExecution()">保存执行策略</button></div>
    </div>
    <div class="card"><h3>备份与恢复</h3>
      <div class="sub">导出当前数据（任务、审批、审计、通知、设置等，不含 API 密钥与主密钥）；导入会覆盖当前数据并自动另存一份安全副本，恢复后需重新录入 API 密钥。</div>
      <div class="row" style="margin-top:12px">
        <button class="btn" onclick="exportBackup()">导出备份</button>
        <button class="btn ghost" onclick="$('#backupFile').click()">导入恢复</button>
        <input type="file" id="backupFile" accept=".zip" style="display:none" onchange="importBackup(this)">
      </div>
    </div>
    <div class="card"><h3>访问口令</h3>
      <div class="sub">默认关闭（仅本机 127.0.0.1 可访问）。开启后进入工作台需输入口令；口令以 PBKDF2 哈希保存，不存明文。</div>
      <div class="small" style="margin:8px 0">当前状态：<b>${sec.enabled ? "已开启" : "未开启"}</b></div>
      <div class="grid2">
        ${sec.enabled ? `<div><label class="f">当前口令</label><input type="password" id="secCur" placeholder="修改或关闭时填写"></div>` : ""}
        <div><label class="f">新口令（4~32 位）</label><input type="password" id="secPin" placeholder="设置新口令"></div>
      </div>
      <div class="row" style="margin-top:12px">
        <button class="btn" onclick="savePin()">${sec.enabled ? "修改口令" : "开启访问口令"}</button>
        ${sec.enabled ? `<button class="btn ghost" onclick="disablePin()">关闭口令</button>
        <button class="btn ghost" onclick="logout()">退出登录</button>` : ""}
      </div>
    </div>
    <div class="card"><h3>主密钥轮换</h3>
      <div class="sub">生成新的主密钥并用它重新加密全部已保存的 API 密钥（密钥明文不变）。当前版本 ${esc(version || "")}。</div>
      <div class="row" style="margin-top:10px"><button class="btn ghost" onclick="rotateMaster()">轮换主密钥</button></div>
    </div>
    <div class="card"><h3>版本与更新</h3>
      <div class="sub">配置一个返回 {"version":"x.y.z"} 的更新地址即可检查新版本；留空则关闭检查。</div>
      <div class="row" style="margin-top:8px"><div class="grow"><label class="f">更新检查地址</label><input type="text" id="updUrl" value="${esc((upd||{}).url||"")}" placeholder="https://example.com/workbench/latest.json"></div></div>
      <div class="row" style="margin-top:10px"><button class="btn" onclick="saveUpdate()">保存地址</button><button class="btn ghost" onclick="checkUpdate()">检查更新</button><span class="small muted" id="updResult"></span></div>
    </div>`;
}
async function saveGates(){
  const g = {};
  document.querySelectorAll("[data-gate]").forEach(el => {
    const k = el.dataset.gate;
    const t = document.querySelector(`[data-gate-timeout="${k}"]`);
    const a = document.querySelector(`[data-gate-action="${k}"]`);
    g[k] = {enabled: el.checked, timeout_minutes: Math.max(0, Number(t ? t.value : 0) || 0), timeout_action: a ? a.value : "wait"};
  });
  try{ await api("POST","/api/settings/approval-template",{gates:g}); toast("已保存"); }catch(e){ toast(e.message); }
}
async function savePricing(){
  try{ await api("POST","/api/settings/pricing",{est_tokens_in:Number($("#pIn").value), est_tokens_out:Number($("#pOut").value),
    price_in_per_1k:Number($("#pPriceIn").value), price_out_per_1k:Number($("#pPriceOut").value),
    budget_limit_per_task:Math.max(0, Number($("#pBudget").value) || 0)}); toast("已保存"); }catch(e){ toast(e.message); }
}
async function saveExecution(){
  try{ await api("POST","/api/settings/execution",{concurrency:Number($("#exConcurrency").value),
    max_attempts:Number($("#exAttempts").value), max_calls_per_task:Number($("#exCalls").value)});
    toast("已保存，下一次执行生效"); }catch(e){ toast(e.message); }
}
async function savePin(){
  try{
    const body = {pin: $("#secPin").value};
    const cur = $("#secCur");
    if(cur) body.current_pin = cur.value;
    await api("POST","/api/settings/security", body);
    toast("访问口令已保存"); renderSettings();
  }catch(e){ toast(e.message); }
}
async function disablePin(){
  if(!confirm("关闭后本机访问不再需要口令，确定关闭？")) return;
  try{ await api("POST","/api/settings/security", {action:"disable", current_pin: $("#secCur").value}); toast("访问口令已关闭"); renderSettings(); }
  catch(e){ toast(e.message); }
}
async function rotateMaster(){
  if(!confirm("轮换主密钥会重新加密全部已保存的 API 密钥，确定继续？")) return;
  try{ const d = await api("POST","/api/security/rotate-master", {}); toast(`主密钥已轮换，重新加密 ${d.rotated} 条密钥`); }
  catch(e){ toast(e.message); }
}
async function saveUpdate(){
  try{ await api("POST","/api/settings/update", {url: $("#updUrl").value.trim()}); toast("已保存"); }
  catch(e){ toast(e.message); }
}
async function checkUpdate(){
  try{
    const d = await api("GET","/api/version/check");
    const el = $("#updResult");
    if(d.has_update) el.innerHTML = `发现新版本 <b>${esc(d.latest)}</b>（当前 ${esc(d.current)}）`;
    else if(d.error) el.textContent = d.error;
    else if(d.latest) el.textContent = `已是最新版本（${d.current}）`;
    else el.textContent = d.note || "未配置更新检查地址";
  }catch(e){ toast(e.message); }
}
function exportBackup(){
  const a = document.createElement("a");
  a.href = "/api/backup/export";
  a.download = "";
  document.body.appendChild(a); a.click(); a.remove();
}
async function importBackup(input){
  const file = input.files && input.files[0];
  if(!file) return;
  if(!confirm("导入备份会覆盖当前全部数据（API 密钥需重新录入），确定继续？")){ input.value = ""; return; }
  try{
    const buf = await file.arrayBuffer();
    const res = await fetch("/api/backup/import", {method:"POST", headers:{"Content-Type":"application/zip"}, body: buf});
    const data = await res.json();
    if(!res.ok || !data.ok) throw new Error(data.error || "恢复失败");
    toast("恢复成功，正在刷新…");
    setTimeout(() => location.reload(), 800);
  }catch(e){ toast(e.message); }
  finally { input.value = ""; }
}

/* ============ 视图：审计日志 ============ */
async function renderAudit(){
  const {audit} = await api("GET","/api/audit?limit=200");
  const actionLabel = {submit:"提交需求", "approval:approve":"审批通过", "approval:reject":"审批驳回", "approval:supplement":"补充信息",
    "approval:intervene":"人工介入", "approval:resume":"恢复执行", "approval:auto_approve":"自动通过", "approval:cancel":"取消任务",
    intake_done:"意图理解完成", plan_done:"方案生成完成", exec_plan_done:"执行计划完成", executing_done:"执行完成", completed:"交付完成",
    add_key:"添加密钥", add_provider:"添加提供方", delete_key:"删除密钥", delete_provider:"删除提供方", create_team:"创建团队",
    "intervene:pause":"暂停任务", "intervene:resume":"恢复任务", cancel:"取消任务", resume_task:"继续执行",
    recover_resume:"启动自动续跑", recover_resume_error:"启动续跑失败", recover_error:"启动恢复异常",
    "settings:execution":"保存执行策略", "settings:eda":"保存 EDA 配置", stage_error:"环节出错"};
  $("#main").innerHTML = `<h1>审计日志</h1>
    <div class="sub">追加式记录、不可修改删除：谁提的需求、何时审批、调用哪个模型，全程可溯。</div>
    <div class="row" style="margin-bottom:10px"><a class="btn ghost" href="/api/audit/export" download>导出 CSV</a></div>
    <div class="card">
      <table><thead><tr><th>时间</th><th>操作人</th><th>动作</th><th>对象</th><th>说明</th></tr></thead><tbody>
      ${audit.map(a => `<tr><td class="mono">${fmtTime(a.ts)}</td><td>${esc(a.actor)}</td>
        <td>${esc(actionLabel[a.action]||a.action)}</td><td>${esc(a.entity_type)} ${esc(a.entity_id||"")}</td>
        <td class="small muted" style="max-width:360px">${esc(a.detail_json||"")}</td></tr>`).join("")}
      </tbody></table>
    </div>`;
}

/* ============ 视图：用量与费用 ============ */
async function renderUsage(){
  const u = state.usage;
  const qs = new URLSearchParams();
  qs.set("group_by", u.group_by || "task");
  if(u.start) qs.set("start", u.start);
  if(u.end) qs.set("end", u.end);
  if(u.task_id) qs.set("task_id", u.task_id);
  const data = await api("GET", "/api/usage?" + qs.toString());
  const t = data.totals || {};
  const labels = {task:"按任务", provider:"按提供方", key:"按密钥", day:"按天"};
  const items = data.items || [];
  $("#main").innerHTML = `<h1>用量与费用</h1>
    <div class="sub">按任务 / 提供方 / 密钥 / 天汇总执行调用量与费用（元）；单价优先取提供方配置，未配置时用全局预算单价。</div>
    <div class="card">
      <div class="row" style="gap:10px;flex-wrap:wrap;align-items:flex-end">
        <div><label class="f">分组维度</label><select id="uGroup">
          ${Object.keys(labels).map(k => `<option value="${k}" ${k === (u.group_by || "task") ? "selected" : ""}>${labels[k]}</option>`).join("")}
        </select></div>
        <div><label class="f">开始日期</label><input type="date" id="uStart" value="${esc(u.start)}"></div>
        <div><label class="f">结束日期</label><input type="date" id="uEnd" value="${esc(u.end)}"></div>
        <div><label class="f">任务 ID</label><input id="uTask" value="${esc(u.task_id)}" placeholder="可选"></div>
        <div><button class="btn" onclick="applyUsage()">查询</button></div>
        <div><a class="btn ghost" style="text-decoration:none;display:inline-block" href="/api/usage/export?${qs.toString()}" download>导出 CSV</a></div>
      </div>
    </div>
    <div class="card"><h3>合计</h3>
      <div class="usage">
        <div>调用次数 <b>${t.attempts ?? 0}</b>（成功 ${t.successes ?? 0} / 失败 ${t.failures ?? 0}）</div>
        <div>输入 tokens <b>${t.tokens_in ?? 0}</b></div>
        <div>输出 tokens <b>${t.tokens_out ?? 0}</b></div>
        <div>费用 <b>${Number(t.cost ?? 0).toFixed(6)} ${esc(data.currency || "元")}</b></div>
      </div>
    </div>
    <div class="card"><h3>明细</h3>
      ${items.length ? `<table><thead><tr><th>分组</th><th>名称</th><th>调用</th><th>成功</th><th>失败</th><th>输入 tokens</th><th>输出 tokens</th><th>费用（元）</th></tr></thead><tbody>
      ${items.map(i => `<tr><td class="mono">${esc(i.key)}</td><td>${esc(i.label)}</td><td>${i.attempts}</td><td>${i.successes}</td><td>${i.failures}</td><td>${i.tokens_in}</td><td>${i.tokens_out}</td><td>${Number(i.cost).toFixed(6)}</td></tr>`).join("")}
      </tbody></table>` : '<div class="sub">暂无符合条件的执行记录。</div>'}
    </div>`;
}
function applyUsage(){
  state.usage = {group_by: $("#uGroup").value, start: $("#uStart").value, end: $("#uEnd").value, task_id: $("#uTask").value.trim()};
  renderUsage().catch(e => toast(e.message));
}

/* ============ 团队模板文件夹 ============ */
async function exportTeamFolder(id){
  try{
    const data = await api("POST", `/api/teams/${id}/export`, {});
    toast(`已导出到：${data.path}`);
  }catch(e){ toast(e.message); }
}
async function importTeamFolder(){
  try{
    const data = await api("GET", "/api/team-folders");
    const folders = data.folders || [];
    const options = folders.length ? folders.map(f => `<option value="${esc(f.folder)}">${esc(f.folder)} — ${esc(f.name)}（${f.roles} 个角色${f.is_builtin ? "，内置" : ""}）</option>`).join("")
      : '<option value="">（teams 目录下没有可导入的文件夹）</option>';
    $("#modalRoot").innerHTML = `<div class="mask" onclick="if(event.target===this)closeGenericModal()"><div class="modal">
      <h3>从文件夹导入团队</h3>
      <div class="sub">来源：${esc(data.dir || "")}。导入会新建一个自定义团队（同名时自动加「（导入N）」后缀），不会覆盖已有团队。</div>
      <label class="f">选择文件夹</label><select id="tfFolder">${options}</select>
      <label class="f">新团队名称（留空沿用 team.json 里的名称）</label><input type="text" id="tfName" placeholder="可选">
      <div class="row" style="justify-content:flex-end;margin-top:12px"><button class="btn ghost" onclick="closeGenericModal()">取消</button><button class="btn" onclick="doImportTeamFolder()">导入</button></div>
    </div></div>`;
  }catch(e){ toast(e.message); }
}
async function doImportTeamFolder(){
  const folder = $("#tfFolder") ? $("#tfFolder").value : "";
  if(!folder){ toast("请先选择文件夹"); return; }
  try{
    const data = await api("POST", "/api/teams/import", {folder, name: $("#tfName").value.trim() || undefined});
    closeGenericModal(); toast(`已导入团队：${data.team.name}`); renderTeams();
  }catch(e){ toast(e.message); }
}

/* ============ 视图：技能与插件（预留扩展） ============ */
async function renderSkills(){
  const [{skills, dir}, pluginsData] = await Promise.all([api("GET", "/api/skills"), api("GET", "/api/plugins")]);
  const plugins = pluginsData.plugins || [];
  $("#main").innerHTML = `<h1>技能与插件</h1>
    <div class="sub">技能与插件目录已按规划预留，目前仅做目录规范与增删，尚未接入执行链路。</div>
    <div class="card">
      <div class="row" style="justify-content:space-between"><h3>技能（${skills.length}）</h3><button class="btn sm" onclick="newSkill()">＋ 新建技能</button></div>
      <div class="sub">目录：<span class="mono">${esc(dir || "")}</span>；每个技能是 <span class="mono">&lt;name&gt;/SKILL.md + scripts/ references/ assets/</span>。</div>
      ${skills.length ? `<table><thead><tr><th>名称</th><th>说明</th><th>结构</th><th>状态</th><th>操作</th></tr></thead><tbody>
      ${skills.map(s => `<tr>
        <td class="mono">${esc(s.name)}</td>
        <td class="small muted">${esc(s.description || "—")}</td>
        <td class="small">${[s.has_scripts?"scripts":"", s.has_references?"references":"", s.has_assets?"assets":""].filter(Boolean).join(" / ") || "—"}</td>
        <td>${s.valid ? '<span class="pill ok">有效</span>' : '<span class="pill bad">缺少 SKILL.md</span>'}</td>
        <td><button class="btn ghost sm" onclick="viewSkill('${esc(s.name)}')">查看</button> <button class="btn ghost sm" onclick="delSkill('${esc(s.name)}')">删除</button></td>
      </tr>`).join("")}</tbody></table>` : '<div class="sub">还没有技能，点「新建技能」创建第一个。</div>'}
    </div>
    <div class="card">
      <h3>插件（${plugins.length}）</h3>
      <div class="sub">插件目录 <span class="mono">${esc(pluginsData.dir || "")}</span>：installed.json 为已安装清单；插件市场与启用机制暂未实现（规划中）。</div>
      ${plugins.length ? `<table><thead><tr><th>名称</th><th>版本</th><th>状态</th></tr></thead><tbody>${plugins.map(p => `<tr><td class="mono">${esc(p.name || "")}</td><td>${esc(p.version || "")}</td><td>${p.enabled === false ? "停用" : "启用"}</td></tr>`).join("")}</tbody></table>` : '<div class="sub">暂无已安装插件。</div>'}
    </div>`;
}
function newSkill(){
  $("#modalRoot").innerHTML = `<div class="mask" onclick="if(event.target===this)closeGenericModal()"><div class="modal">
    <h3>新建技能</h3>
    <label class="f">技能名（小写字母/数字/-/_，2~40 位）</label><input type="text" id="skName" placeholder="如 pcb-review">
    <label class="f">一句话说明</label><input type="text" id="skDesc" placeholder="这个技能解决什么问题">
    <div class="row" style="justify-content:flex-end;margin-top:12px"><button class="btn ghost" onclick="closeGenericModal()">取消</button><button class="btn" onclick="doNewSkill()">创建</button></div>
  </div></div>`;
}
async function doNewSkill(){
  try{
    await api("POST", "/api/skills", {name: $("#skName").value.trim(), description: $("#skDesc").value.trim()});
    closeGenericModal(); toast("技能已创建"); renderSkills();
  }catch(e){ toast(e.message); }
}
async function viewSkill(name){
  try{
    const {skill} = await api("GET", `/api/skills/${encodeURIComponent(name)}`);
    $("#modalRoot").innerHTML = `<div class="mask" onclick="if(event.target===this)closeGenericModal()"><div class="modal">
      <h3>${esc(skill.name)}</h3><div class="sub">${esc(skill.description || "")}</div>
      <pre class="mono small" style="white-space:pre-wrap;max-height:50vh;overflow:auto">${esc(skill.body || "")}</pre>
      <div class="row" style="justify-content:flex-end;margin-top:12px"><button class="btn" onclick="closeGenericModal()">关闭</button></div>
    </div></div>`;
  }catch(e){ toast(e.message); }
}
async function delSkill(name){
  if(!confirm(`确定删除技能 ${name} 吗？`)) return;
  try{ await api("DELETE", `/api/skills/${encodeURIComponent(name)}`); toast("已删除"); renderSkills(); }catch(e){ toast(e.message); }
}

/* ============ 视图：通知中心 ============ */
async function renderNotifications(){
  const data = await api("GET", "/api/notifications?limit=100");
  setTitleUnread(data.unread || 0);
  const list = data.notifications || [];
  const kinds = {approval:"需要你处理", completed:"环节完成", error:"出现问题", timeout:"审批超时"};
  $("#main").innerHTML = `<h1>通知中心</h1>
    <div class="sub">历史通知列表；未读 ${data.unread || 0} 条。点击「查看任务」可打开对应任务。</div>
    <div class="card"><div class="row" style="justify-content:space-between"><span class="small muted">共 ${list.length} 条</span>
      <button class="btn ghost" onclick="ackAllNotifications()">全部已读</button></div></div>
    <div class="card">
      ${list.length ? `<table><thead><tr><th>时间</th><th>类型</th><th>标题</th><th>内容</th><th>状态</th><th>操作</th></tr></thead><tbody>
      ${list.map(n => `<tr>
        <td class="mono">${fmtTime(n.ts)}</td>
        <td><span class="pill ${n.kind === "completed" ? "ok" : n.kind === "error" ? "bad" : "wait"}">${esc(kinds[n.kind] || n.kind)}</span></td>
        <td>${esc(n.title)}</td>
        <td class="small muted" style="max-width:320px">${esc(n.message)}</td>
        <td>${n.read_at ? '<span class="pill ok">已读</span>' : '<span class="pill wait">未读</span>'}</td>
        <td>${n.read_at ? "" : `<button class="btn ghost" onclick="ackOneNotification(${n.id})">已读</button>`}${n.task_id ? ` <button class="btn ghost" onclick="openTask('${esc(n.task_id)}')">查看任务</button>` : ""}</td>
      </tr>`).join("")}
      </tbody></table>` : '<div class="sub">暂无通知。</div>'}
    </div>`;
}
async function ackOneNotification(id){
  try{
    const data = await api("POST", "/api/notifications/ack", {ids:[id]});
    setTitleUnread(data.unread || 0);
    if(state.view === "notifications") await renderNotifications();
  }catch(e){ toast(e.message); }
}
async function ackAllNotifications(){
  try{
    const data = await api("POST", "/api/notifications/ack", {all:true});
    setTitleUnread(data.unread || 0);
    if(state.view === "notifications") await renderNotifications();
  }catch(e){ toast(e.message); }
}

async function quitApp(){
  if(!confirm("确定要退出 AI 任务工作台吗？退出后服务会关闭，正在填写的表单内容会丢失。")) return;
  try { await fetch("/api/shutdown", { method: "POST" }); } catch(e) {}
  document.body.innerHTML = '<div style="display:flex;height:100vh;align-items:center;justify-content:center;font-size:16px;color:#6b7484">工作台已退出，可以关闭此页面了。</div>';
}

/* ============ 主动通知：AI 完成环节 / 需要审批 / 出现问题 时主动弹窗 ============ */
let notifCursor = null, notifBusy = false, notifShowing = false;
const notifQueue = [];
function notifBeep(){
  try{
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if(!Ctx) return;
    const ctx = new Ctx(), o = ctx.createOscillator(), g = ctx.createGain();
    o.type = "sine"; o.frequency.value = 880; g.gain.value = 0.08;
    o.connect(g); g.connect(ctx.destination);
    o.start(); o.stop(ctx.currentTime + 0.18);
    setTimeout(() => { try{ ctx.close(); }catch(e){} }, 500);
  }catch(e){}
}
async function presencePing(){
  try{
    await fetch("/api/ui/presence", {method:"POST", headers:{"Content-Type":"application/json"},
      body: JSON.stringify({focused: document.hasFocus(), visible: !document.hidden})});
  }catch(e){}
}
function setTitleUnread(n){
  document.title = n > 0 ? `(${n}) AI 任务工作台` : "AI 任务工作台";
  const b = $("#navUnread");
  if(b){ if(n > 0){ b.textContent = n > 99 ? "99+" : String(n); b.classList.remove("hidden"); } else { b.classList.add("hidden"); } }
  const tb = $("#topUnread");
  if(tb){ if(n > 0){ tb.textContent = n > 99 ? "99+" : String(n); tb.classList.remove("hidden"); } else { tb.classList.add("hidden"); } }
}
async function pollNotifications(){
  if(notifBusy) return; notifBusy = true;
  try{
    const first = notifCursor === null;
    const qs = first ? "?unread=1&limit=20" : `?after_id=${notifCursor}&limit=20`;
    const data = await api("GET", "/api/notifications" + qs);
    const list = data.notifications || [];
    if(first){
      notifCursor = data.latest_id || 0;
      list.forEach(n => notifQueue.push(n));
    }else{
      list.forEach(n => { if(n.id > notifCursor) notifCursor = n.id; notifQueue.push(n); });
    }
    setTitleUnread(data.unread || 0);
    showNextNotification();
  }catch(e){} finally{ notifBusy = false; }
}
function showNextNotification(){
  if(notifShowing) return;
  const n = notifQueue.shift();
  if(!n) return;
  notifShowing = true; notifBeep();
  const icon = n.kind === "error" ? "⚠️" : n.kind === "completed" ? "✅" : "📋";
  const kind = n.kind === "error" ? "出现问题" : n.kind === "completed" ? "环节完成" : "需要你处理";
  const btnText = n.kind === "approval" ? "去审批" : n.kind === "error" ? "去处理" : "查看结果";
  $("#notifRoot").innerHTML = `<div class="notif-mask"><div class="notif ${esc(n.kind)}">
    <div class="icon">${icon}</div>
    <div class="kind">${kind}</div>
    <h3>${esc(n.title)}</h3>
    <div class="body">${esc(n.message)}</div>
    <div class="ops">
      <button class="btn ghost" onclick="notifDismiss(${n.id})">知道了</button>
      ${n.task_id ? `<button class="btn" onclick="notifGo(${n.id}, '${esc(n.task_id)}')">${btnText}</button>` : ""}
    </div></div></div>`;
}
async function notifAck(id){
  try{
    const data = await api("POST", "/api/notifications/ack", {ids:[id]});
    setTitleUnread(data.unread || 0);
  }catch(e){}
}
function notifClose(){
  $("#notifRoot").innerHTML = "";
  notifShowing = false;
  showNextNotification();
}
function notifDismiss(id){ notifAck(id); notifClose(); }
function notifGo(id, taskId){ notifAck(id); notifClose(); openTask(taskId); }
presencePing();
setInterval(presencePing, 2000);
document.addEventListener("visibilitychange", presencePing);
window.addEventListener("focus", presencePing);
window.addEventListener("blur", presencePing);
pollNotifications();
setInterval(pollNotifications, 3000);

/* ============ 访问口令 ============ */
function showLogin(msg){
  if($("#loginRoot").innerHTML) return;
  $("#loginRoot").innerHTML = `<div class="mask" style="z-index:9999"><div class="modal" style="max-width:360px">
    <h2>请输入访问口令</h2>
    <div class="sub">${esc(msg || "本工作台已开启访问口令保护。")}</div>
    <label class="f">访问口令</label>
    <input type="password" id="loginPin" autofocus onkeydown="if(event.key==='Enter')doLogin()">
    <div class="row" style="margin-top:14px"><button class="btn" onclick="doLogin()">进入工作台</button></div>
  </div></div>`;
}
async function doLogin(){
  try{
    const data = await api("POST","/api/auth/login",{pin: $("#loginPin").value});
    if(data.authenticated){ $("#loginRoot").innerHTML = ""; views.board(); }
  }catch(e){ toast(e.message); }
}
async function logout(){
  try{ await api("POST","/api/auth/logout",{}); }catch(e){}
  showLogin("已退出登录。");
}

/* ============ 桌面壳层：工作区 / 主题 / 命令面板 ============ */
function applyTheme(theme){
  state.theme = theme === "dark" ? "dark" : "light";
  document.documentElement.dataset.theme = state.theme;
}
async function toggleTheme(){
  applyTheme(state.theme === "dark" ? "light" : "dark");
  try{ await api("POST","/api/ui-state",{theme: state.theme}); }catch(e){}
}
function renderWorkspaceSelect(){
  const sel = $("#wsSelect"); if(!sel) return;
  sel.innerHTML = state.workspaces.map(w =>
    `<option value="${esc(w.id)}" ${w.id === state.workspace ? "selected" : ""}>${esc(w.name)}</option>`).join("");
}
async function switchWorkspace(id){
  state.workspace = id; state.board.offset = 0;
  try{ await api("POST","/api/workspaces/select",{id}); }catch(e){ toast(e.message); }
  if(state.view === "board") renderBoard();
}
async function newWorkspace(){
  const name = prompt("新工作区名称（例如：EDA 设计 / 文档写作）");
  if(!name || !name.trim()) return;
  try{
    const {workspace} = await api("POST","/api/workspaces",{name: name.trim()});
    const data = await api("GET","/api/workspaces");
    state.workspaces = data.workspaces || [];
    renderWorkspaceSelect();
    await switchWorkspace(workspace.id);
    toast(`已创建并切换到工作区：${workspace.name}`);
  }catch(e){ toast(e.message); }
}
function paletteItems(){
  const pages = [
    ["任务看板","board"],["审批中心","approvals"],["通知中心","notifications"],
    ["团队编制","teams"],["技能与插件","skills"],["模型与密钥","providers"],["运行环境","env"],
    ["用量与费用","usage"],["审计日志","audit"],["审批与设置","settings"],
  ];
  return pages.map(([label, view]) => ({label, hint:"页面", run: () => showView(view)}));
}
function openPalette(){
  const root = $("#paletteRoot"); if(!root) return;
  root.innerHTML = `<div class="mask palette-mask" onclick="if(event.target===this)closePalette()">
    <div class="modal palette">
      <input type="text" id="paletteInput" placeholder="输入关键字搜索任务，或选择页面 / 操作…" oninput="filterPalette()" onkeydown="if(event.key==='Escape')closePalette();if(event.key==='Enter')paletteEnter()">
      <div class="palette-list" id="paletteList"></div>
      <div class="palette-foot small muted">Enter 执行 · Esc 关闭</div>
    </div></div>`;
  state.palette = { index: 0, items: paletteItems() };
  renderPaletteItems();
  const inp = $("#paletteInput"); if(inp) inp.focus();
}
function closePalette(){ const root = $("#paletteRoot"); if(root) root.innerHTML = ""; }
function renderPaletteItems(){
  const list = $("#paletteList"); if(!list || !state.palette) return;
  const items = state.palette.items || [];
  list.innerHTML = items.length ? items.map((it, i) =>
    `<div class="palette-item ${i === state.palette.index ? "on" : ""}" onmouseenter="paletteHover(${i})" onclick="palettePick(${i})">
      <span>${esc(it.label)}</span><span class="small muted">${esc(it.hint || "")}</span></div>`).join("")
    : `<div class="palette-empty muted small">没有匹配项</div>`;
}
async function filterPalette(){
  const q = ($("#paletteInput") ? $("#paletteInput").value : "").trim();
  let items = paletteItems().filter(it => it.label.toLowerCase().includes(q.toLowerCase()));
  if(q.length >= 2){
    try{
      const qs = new URLSearchParams({q, limit: "8"});
      if(state.workspace) qs.set("workspace", state.workspace);
      const data = await api("GET","/api/tasks?" + qs.toString());
      const tasks = (data.tasks || []).map(t => ({label: t.title, hint: "任务 · " + (t.stage_label || t.status_label || ""), run: () => openTask(t.id)}));
      items = [...tasks, ...items];
    }catch(e){}
  }
  state.palette.items = items; state.palette.index = 0; renderPaletteItems();
}
function paletteHover(i){ if(!state.palette) return; state.palette.index = i; renderPaletteItems(); }
function palettePick(i){ const it = state.palette && state.palette.items[i]; if(!it) return; closePalette(); it.run(); }
function paletteEnter(){ if(!state.palette) return; palettePick(state.palette.index || 0); }
function loadUiState(ui){
  state.ui = ui || {};
  if(ui && ui.theme) applyTheme(ui.theme);
  else applyTheme(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  if(ui && ui.active_workspace) state.workspace = ui.active_workspace;
}
async function loadWorkspaces(){
  try{
    const data = await api("GET","/api/workspaces");
    state.workspaces = data.workspaces || [];
    if(data.active) state.workspace = data.active;
  }catch(e){ state.workspaces = [{id:"default", name:"默认工作区"}]; }
  renderWorkspaceSelect();
}
async function initShell(){
  try{ const data = await api("GET","/api/ui-state"); loadUiState(data.state || {}); }catch(e){ loadUiState({}); }
  await loadWorkspaces();
  try{ const h = await api("GET","/api/health"); if(h.version){ const v = $("#appVersion"); if(v) v.textContent = h.version; } }catch(e){}
}
document.addEventListener("keydown", e => {
  if((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k"){ e.preventDefault(); openPalette(); return; }
  if(e.key === "Escape"){ closePalette(); }
});

/* ============ 路由 ============ */
const views = { board: renderBoard, approvals: renderApprovals, providers: renderProviders, env: renderEnv, teams: renderTeams, skills: renderSkills, settings: renderSettings, audit: renderAudit, usage: renderUsage, notifications: renderNotifications };
document.querySelectorAll(".nav").forEach(n => n.onclick = () => {
  document.querySelectorAll(".nav").forEach(x => x.classList.remove("on"));
  n.classList.add("on"); state.view = n.dataset.view; views[state.view]();
});
(async () => {
  try{
    const st = await api("GET","/api/auth/status");
    if(st.enabled && !st.authenticated){ showLogin(); return; }
  }catch(e){}
  await initShell();
  views.board();
})();

/* ============ 供内联 onclick 调用的全局函数 ============ */
Object.assign(window, {
  $, esc, toast, api, showLogin, doLogin, logout, showView, renderBoard, renderEnv,
  ackAllNotifications, ackOneNotification, addKey, addKnowledge, addProvider, addRole, addSubtask,
  applyTemplate, applyUsage, checkUpdate, closeGenericModal, closeModal, copyTeam, createTeam,
  deleteRole, deleteSubtask, deleteTemplate, delKey, delKnowledge, delProvider, disablePin,
  doApprove, doCancel, doIntervene, doReject, doSupplement, editTeamInfo, enableKey, exportBackup,
  importBackup, notifDismiss, notifGo, openProviderEdit, openTask, pageTasks, quitApp,
  resetTaskSearch, resumeTask, retrySubtask, rotateKey, rotateMaster, saveAsTemplate,
  saveEdaSettings, saveExecution, saveGates, savePin, savePricing, saveProvider, saveRole,
  saveSubtask, saveUpdate, searchTasks, toggleProvider, toggleRoleEdit,
  switchWorkspace, newWorkspace, toggleTheme, openPalette, closePalette, filterPalette,
  paletteHover, palettePick, paletteEnter, renderSkills, exportTeamFolder, importTeamFolder, doImportTeamFolder,
  newSkill, doNewSkill, viewSkill, delSkill
});
