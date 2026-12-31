'use strict';
const $=id=>document.getElementById(id);
const money=n=>'¥'+(n/100).toFixed(2);
const promptText='请把本次已确定需要购买的京东商品整理成采购台导入文本。先核对对应规格的真实京东 SKU，扣掉已有和已购，不重复计数。每行只写四列，用三个真正的制表符分隔：5 到 18 位数字 SKU、1 到 99 的数量、参考单价（元，最多两位小数，未知留空）、商品名称及规格。不要表头。非京东或未确认的另列，不编造商品编号。只整理，不下单。';
function parseList(t){
  const ids=new Set();
  const lines=t.replace(/^\uFEFF/,'').split(/\r?\n/).filter(l=>l.trim());
  if(!lines.length||lines.length>80)throw Error('请粘贴 1–80 行商品');
  return lines.map((line,i)=>{
    const cols=line.split('\t').map(s=>s.trim());
    const [sku,q,p,name]=cols;
    if(cols.length!==4||!/^\d{5,18}$/.test(sku)||!/^[1-9]\d?$/.test(q)||
      (p!==''&&(!/^\d{1,8}(\.\d{1,2})?$/.test(p)||Number(p)<=0))||
      !name||name.length>140||/^[=+\-@]|[\x00-\x1F]/.test(name))throw Error('第 '+(i+1)+' 行请核对 SKU、数量、单价和名称，用 Tab 分隔。');
    if(ids.has(sku))throw Error('同一 SKU 出现多次，请先合并数量');
    ids.add(sku);
    return {sku,qty:Number(q),price:p===''?null:Math.round(Number(p)*100),name,on:true};
  });
}
const key='desk.list.v1';
let rows=structuredClone(initialList),busy=false,stopped=false,msgTimer;
try{const old=JSON.parse(localStorage.getItem(key));if(Array.isArray(old))rows=old}catch{}
const status=new Map();
const selected=()=>rows.filter(r=>r.on);
function notify(msg){$('toast').textContent=msg;$('toast').hidden=false;clearTimeout(msgTimer);msgTimer=setTimeout(()=>$('toast').hidden=true,3300)}
function note(msg){$('progress').textContent=msg}
function save(){try{localStorage.setItem(key,JSON.stringify(rows))}catch{notify('本机无法持久保存，建议复制清单备份')}}
function total(){
 const list=selected();return {n:list.reduce((a,b)=>a+b.qty,0),cost:list.reduce((a,b)=>a+(b.price||0)*b.qty,0),unknown:list.some(r=>r.price===null)};
}
function change(){status.clear();note('');save();draw()}
function update(row,msg,cls=''){status.set(row.sku,{msg,cls});draw()}
function draw(){
 $('mode').textContent=extension?'本机清单 · 扩展版':'本机清单 · 预览版';
 $('title').textContent=initialList.length?'工作站线材采购':'我的采购清单';
 $('rows').replaceChildren();
 const list=selected(), {n,cost,unknown}=total();
 $('count').textContent=list.length+' 款 / '+n+' 件';
 $('total').textContent=unknown&&cost===0?'待核价':money(cost)+(unknown?' + 待核价':'');
 $('subtotal').textContent=unknown?'已知金额 · 部分未核价':'商品参考小计';
 $('all').checked=!!list.length&&rows.length===list.length;
 $('all').indeterminate=!!list.length&&rows.length!==list.length;
 $('empty').hidden=!!rows.length;
 for(const id of ['paste','reset','all','copy'])$(id).disabled=busy;
 $('copy').disabled=busy||!list.length;
 $('buy').disabled=busy||!list.length;
 $('buy').textContent=busy?'正在核对…':extension?'批量加入京东购物车':'查看批量加购方法';
 $('stop').hidden=!busy;
 for(const row of rows){
   const el=document.createElement('div');el.className='row'+(row.on?'':' off');
   el.innerHTML='<input type="checkbox"><div class="desc"><a target="_blank" rel="noreferrer"></a><div class="info"></div><em></em></div><div class="qty"><button aria-label="减一">−</button><input inputmode="numeric" maxlength="2" aria-label="数量"><button aria-label="加一">＋</button></div><div class="cost"></div>';
   const check=el.firstChild,link=el.querySelector('a'),qty=el.querySelector('.qty input'),[less,more]=el.querySelectorAll('button');
   check.checked=row.on;check.setAttribute('aria-label','选择 '+row.name);check.onchange=()=>{row.on=check.checked;change()};
   link.href=productLink(row);link.textContent=row.name+' ↗';
   el.querySelector('.info').textContent='SKU '+row.sku+'　·　'+(row.price===null?'待核价':money(row.price)+' / 件');
   el.querySelector('.cost').textContent=row.price===null?'待核价':money(row.price*row.qty);
   const st=status.get(row.sku);if(st){el.querySelector('em').textContent=st.msg;el.querySelector('em').className=st.cls}
   qty.value=row.qty;
   const setQty=q=>{if(!busy&&Number.isInteger(q)&&q>=1&&q<=99){row.qty=q;row.on=true;change()}else qty.value=row.qty};
   less.onclick=()=>setQty(row.qty-1);more.onclick=()=>setQty(row.qty+1);qty.onchange=()=>setQty(Number(qty.value));
   less.disabled=busy||row.qty===1;more.disabled=busy||row.qty===99;qty.disabled=busy;check.disabled=busy;
   $('rows').append(el);
 }
}
async function copy(text){try{await navigator.clipboard.writeText(text);notify('已复制')}catch{window.prompt('请手动复制',text)}}
$('ask').onclick=$('prompt').onclick=()=>copy(promptText);
$('copy').onclick=()=>copy(selected().map(r=>[r.sku,r.qty,r.price===null?'':(r.price/100).toFixed(2),r.name].join('\t')).join('\n'));
$('all').onchange=()=>{for(const r of rows)r.on=$('all').checked;change()};
$('reset').onclick=()=>{if(confirm('重置本机清单？此操作不会修改京东购物车。')){rows=structuredClone(initialList);change()}};
$('begin').onclick=$('paste').onclick=()=>{$('err').textContent='';$('modal').showModal();$('data').focus()};
$('accept').onclick=()=>{
 try{
  const add=parseList($('data').value),fresh=add.filter(x=>!rows.some(y=>y.sku===x.sku));
  if(rows.length+fresh.length>80)throw Error("每份清单最多 80 款");
  if(!fresh.length)throw Error('这些 SKU 已在清单中，请直接调整数量。');
  rows.push(...fresh);$('modal').close();$('data').value='';change();notify('添加 '+fresh.length+' 款，略过 '+(add.length-fresh.length)+' 款重复商品');
 }catch(e){$('err').textContent=e.message}
};
$('no').onclick=()=>$('check').close();
$('stop').onclick=()=>{stopped=true;note('正在暂停。已发起的单项操作仍需核对。')};
$('buy').onclick=()=>{
 if(!extension){note('当前为预览版。Windows 请双击 Start-Windows.cmd，或在浏览器扩展管理页加载本目录后点击工具栏的合单采购台。');return}
 const {n,cost,unknown}=total();
 $('confirmText').textContent='将在当前京东账号中准备 '+selected().length+' 款、共 '+n+' 件。'+(unknown?'已知小计 '+money(cost)+'，另有商品待核价。':'参考价共 '+money(cost)+'。')+' 此金额不含运费和优惠。';
 $('check').showModal();
};
$('yes').onclick=async event=>{
 if(!event.isTrusted||!$('check').open||busy||!extension||!selected().length)return;
 $('check').close();
 busy=true;stopped=false;status.clear();draw();
 try{
   await navigator.locks.request("desk.jd.batch",{ifAvailable:true},async lock=>{
      if(!lock)throw Error('另一个采购台正在加购，不要重复运行');
      await batch(selected(),update,note,()=>stopped);
   });
 }catch(e){note((/[\u4e00-\u9fa5]/.test(e.message)?e.message:'京东页面无法读取或已关闭')+'。已暂停，请先在京东核对数量。')}
 finally{busy=false;draw()}
};
draw();
