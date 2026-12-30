// 基础 UI 工具：选择器、转义、提示、时间与阶段标签
const $ = (s, el=document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let toastTimer = null;
function toast(msg){
  document.querySelectorAll(".toast").forEach(n => n.remove());
  const n = document.createElement("div"); n.className = "toast"; n.textContent = msg; document.body.appendChild(n);
  clearTimeout(toastTimer); toastTimer = setTimeout(() => n.remove(), 2600);
}
function fmtTime(ts){ if(!ts) return ""; return String(ts).replace("T"," ").slice(0,19); }
function evTitle(ev){
  if(!ev) return "";
  const kinds = {eda_write_verify:"EDA 写入回读校验", eda_write:"EDA 写入动作", eda_action:"EDA 动作输出"};
  return kinds[ev.kind] || ev.kind || "原始证据";
}
function stageTag(t){
  if(t.stage === "completed") return '<span class="tag done">已完成</span>';
  if(t.stage === "cancelled") return '<span class="tag bad">已取消</span>';
  if(t.status === "awaiting_approval") return `<span class="tag await">待审批 · ${esc(t.stage_label)}</span>`;
  if(t.status === "blocked") return '<span class="tag bad">执行受阻</span>';
  if(t.status === "paused") return '<span class="tag">已暂停</span>';
  return `<span class="tag brand">${esc(t.stage_label)}</span>`;
}

export { $, esc, toast, fmtTime, evTitle, stageTag };
