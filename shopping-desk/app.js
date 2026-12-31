'use strict';
const $=id=>document.getElementById(id);
const money=n=>'¥'+(n/100).toFixed(2);
const promptText="请按我选好的商品和来源整理合单采购台清单。核对平台、商品、规格和包装，去重并扣除已购及确认附送的数量。每行四列，用三个真实制表符分隔，放入纯文本代码块，不加表头。\n第一列按平台填写。京东只填 5–18 位数字 SKU。其他平台按下面格式填 HTTPS 商品链接，用真实编号替换占位词，去除分享和跟踪参数。\n淘宝 https://item.taobao.com/item.htm?id=商品编号&skuId=规格编号\n天猫 https://detail.tmall.com/item.htm?id=商品编号&skuId=规格编号\n拼多多 https://mobile.yangkeduo.com/goods.html?goods_id=商品编号&sku_id=规格编号\n闲鱼 https://www.goofish.com/item?id=商品编号\n商品编号为 5–20 位数字。规格编号为 1–20 位数字，未知时省略整个规格参数并在代码块外标明手选。后三列依次填数量（1–99 的整数，闲鱼固定为 1）、参考单价（元，最多两位小数，未知时留空并保留两侧制表符）、名称和具体规格。\n不要编造编号或价格。代码块外列出各平台的已知小计、来源、待核实项和未知费用。只整理，不替我加购、下单或付款。";

const rules=[
  ['淘宝',/^https:\/\/item\.taobao\.com\/item\.htm\?id=(\d{5,20})(?:&skuId=(\d{1,20}))?$/],
  ['天猫',/^https:\/\/detail\.tmall\.com\/item\.htm\?id=(\d{5,20})(?:&skuId=(\d{1,20}))?$/],
  ['拼多多',/^https:\/\/mobile\.yangkeduo\.com\/goods\.html\?goods_id=(\d{5,20})(?:&sku_id=(\d{1,20}))?$/],
  ['闲鱼',/^https:\/\/www\.goofish\.com\/item\?id=(\d{5,20})$/]
];
function identity(ref){
  if(/^\d{5,18}$/.test(ref))return {sku:ref,platform:'京东',id:ref,skuId:''};
  for(const [platform,re] of rules){
    const m=ref.match(re);
    if(m)return {sku:ref,platform,id:m[1],skuId:m[2]||'',url:ref};
  }
  throw Error('请填京东数字 SKU 或五个平台中支持的标准商品链接。去掉短链、分享及跟踪参数。');
}
const group=r=>['淘宝','天猫'].includes(r.platform)?'淘宝与天猫':r.platform;
const canTao=r=>group(r)==='淘宝与天猫'&&/^[1-9]/.test(r.skuId)&&/^[1-9]/.test(r.id);
const manual=r=>r.platform!=='京东'&&!canTao(r);
const uniqueId=r=>[group(r),r.id,r.skuId].join('/');
function parseList(t){
 const ids=new Set();
 const lines=t.replace(/^\uFEFF/,'').split(/\r?\n/).filter(l=>l.trim());
 if(!lines.length||lines.length>80)throw Error('请粘贴 1–80 行商品');
 return lines.map((line,i)=>{
   const cols=line.split('\t').map(s=>s.trim());
   const [ref,q,p,name]=cols;
   const bad='第 '+(i+1)+' 行';
   if(cols.length!==4||!(/^[1-9]\d?$/).test(q)||
      (p!==''&&(!/^\d{1,8}(\.\d{1,2})?$/.test(p)||Number(p)<=0))||
      !name||name.length>140||/^[=+\-@]|[\x00-\x1F]/.test(name))throw Error(bad+'请核对数量、单价和名称，以 Tab 分隔四列。');
   let item;
   try{item=identity(ref)}catch(e){throw Error(bad+'，'+e.message)}
   if(item.platform==='闲鱼'&&q!=='1')throw Error(bad+'闲鱼单件商品数量请填 1');
   const id=uniqueId(item);
   if(ids.has(id))throw Error('同款同规格出现多次，请先合并数量');
   ids.add(id);
   return {...item,qty:Number(q),price:p===''?null:Math.round(Number(p)*100),name,on:true};
 });
}
const key='desk.list.v1';
function cleanRows(data){
  if(!Array.isArray(data)||data.length>80)throw Error('清单格式错误');
  if(!data.length)return [];
  return parseList(data.map(r=>{
    if(typeof r.sku!=='string'||typeof r.name!=='string'||/[\t\r\n]/.test(r.name+r.sku)||
      !Number.isInteger(r.qty)||!(r.price===null||Number.isSafeInteger(r.price)))throw Error('无效的本机记录');
    return [r.sku,r.qty,r.price===null?'':(r.price/100).toFixed(2),r.name].join('\t');
  }).join('\n')).map((r,i)=>{
     const saved=initialList.find(old=>old.sku===r.sku);
     return {...r,on:data[i].on===true,alias:saved?.alias};
  });
}
let rows=cleanRows(initialList),busy=false,stopped=false,msgTimer,task,scanList,scanIndex;
try{const old=JSON.parse(localStorage.getItem(key));if(old!==null)rows=cleanRows(old)}
catch{rows=[];$('progress').textContent='上次清单格式异常，已暂停加载。请核对备份后重新导入。'}
const status=new Map();
const selected=()=>rows.filter(r=>r.on);
function notify(msg){$('toast').textContent=msg;$('toast').hidden=false;clearTimeout(msgTimer);msgTimer=setTimeout(()=>$('toast').hidden=true,3300)}
function note(msg){$('progress').textContent=msg}
function save(){try{localStorage.setItem(key,JSON.stringify(rows))}catch{notify('本机无法持久保存，建议复制清单备份')}}

function total(list=selected()){
 return {n:list.reduce((a,b)=>a+b.qty,0),cost:list.reduce((a,b)=>a+(b.price||0)*b.qty,0),unknown:list.some(r=>r.price===null)};
}
function amount(list){
 const {cost,unknown}=total(list);
 return unknown&&cost===0?'待核价':money(cost)+(unknown?' + 待核价':'');
}
function change(){status.clear();note('');save();draw()}
function update(row,msg,cls=''){status.set(row.sku,{msg,cls});draw()}
function draw(){
 $('mode').textContent=extension?'本机清单 · 扩展版':'本机清单 · 预览版';
 $('title').textContent=initialList.length&&!rows.some(r=>r.url)?'工作站线材采购':'我的采购清单';
 $('rows').replaceChildren();$('groups').replaceChildren();
 const list=selected(),{n,unknown}=total(list);
 const groups=[...new Set(list.map(group))];
 const jd=list.filter(r=>r.platform==='京东'),tao=list.filter(canTao),single=list.filter(manual);
 $('count').textContent=list.length+' 款 / '+n+' 件';
 $('total').textContent=amount(list);
 $('subtotal').textContent=groups.length>1?'跨平台参考预算 · 分开结算':unknown?'已知金额 · 部分未核价':'商品参考小计';
 if(groups.length>1)for(const g of groups){
   const el=document.createElement('p');el.className='pair';
   const label=document.createElement('span'),price=document.createElement('b');
   label.textContent=g;price.textContent=amount(list.filter(r=>group(r)===g));
   el.append(label,price);$('groups').append(el);
 }
 $('all').checked=!!list.length&&rows.length===list.length;
 $('all').indeterminate=!!list.length&&rows.length!==list.length;
 $('empty').hidden=!!rows.length;
 for(const id of ['paste','reset','all','manual'])$(id).disabled=busy;
 $('copy').disabled=busy||!list.length;
 $('buy').disabled=busy||!jd.length;
 $('buy').hidden=!!list.length&&!jd.length;
 $('buy').textContent=busy&&task==='京东'?'正在核对…':extension?'批量加入京东购物车':'查看批量加购方法';
 $('tao').disabled=busy||!tao.length;$('tao').hidden=!tao.length;
 $('tao').textContent=busy&&task!=='京东'?'正在核对…':extension?'淘宝与天猫加购 · 实验性':'查看淘宝与天猫加购方法';
 $('manual').hidden=$('manualText').hidden=!single.length;
 $('manual').textContent='逐件核对 · '+single.length+' 款';
 $('manualText').textContent='拼多多、闲鱼和待核实规格请在官方页面购买。二维码仅用于打开商品。';
 $('stop').hidden=!busy;
 for(const row of [...rows].sort((a,b)=>['京东','淘宝与天猫','拼多多','闲鱼'].indexOf(group(a))-['京东','淘宝与天猫','拼多多','闲鱼'].indexOf(group(b)))){
   const el=document.createElement('div');el.className='row'+(row.on?'':' off');
   el.innerHTML='<input type="checkbox"><div class="desc"><a target="_blank" rel="noreferrer"></a><div class="info"></div><em></em></div><div class="qty"><button aria-label="减一">−</button><input inputmode="numeric" maxlength="2" aria-label="数量"><button aria-label="加一">＋</button></div><div class="cost"></div>';
   const check=el.firstChild,link=el.querySelector('a'),qty=el.querySelector('.qty input'),[less,more]=el.querySelectorAll('button');
   check.checked=row.on;check.setAttribute('aria-label','选择 '+row.name);check.onchange=()=>{row.on=check.checked;change()};

   link.href=row.url||productLink(row);link.textContent=row.name+' ↗';
   if(rows.some(r=>r.url)){
     const tag=document.createElement('span');tag.className='tag';tag.textContent=row.platform;
     link.before(tag);
   }
   const info=el.querySelector('.info');
   const spec=row.platform==='京东'?'SKU '+row.sku:row.platform==='闲鱼'?'单件商品':row.skuId?'规格 '+row.skuId:'需手选规格';
   info.textContent=spec+'　·　'+(row.price===null?'待核价':money(row.price)+' / 件');
   if(row.url){
     const scan=document.createElement('button');scan.textContent='扫码';scan.className='mini';
     scan.onclick=()=>openScan([row]);info.append(scan);
   }
   el.querySelector('.cost').textContent=row.price===null?'待核价':money(row.price*row.qty);
   const st=status.get(row.sku);if(st){el.querySelector('em').textContent=st.msg;el.querySelector('em').className=st.cls}
   qty.value=row.qty;
   const setQty=q=>{if(!busy&&Number.isInteger(q)&&q>=1&&q<=99){row.qty=q;row.on=true;change()}else qty.value=row.qty};
   less.onclick=()=>setQty(row.qty-1);more.onclick=()=>setQty(row.qty+1);qty.onchange=()=>setQty(Number(qty.value));
   less.disabled=busy||row.qty===1;more.disabled=busy||row.qty===99;qty.disabled=busy;check.disabled=busy;
   if(row.platform==='闲鱼')less.disabled=more.disabled=qty.disabled=true;
   $('rows').append(el);
 }
}
async function copy(text){try{await navigator.clipboard.writeText(text);notify('已复制')}catch{window.prompt('请手动复制',text)}}
$('ask').onclick=$('prompt').onclick=()=>copy(promptText);
$('copy').onclick=()=>copy(selected().map(r=>[r.sku,r.qty,r.price===null?'':(r.price/100).toFixed(2),r.name].join('\t')).join('\n'));
$('all').onchange=()=>{for(const r of rows)r.on=$('all').checked;change()};

$('reset').onclick=()=>{if(confirm('重置本机清单？此操作不会修改各平台的购物车。')){rows=cleanRows(initialList);change()}};
$('begin').onclick=$('paste').onclick=()=>{$('err').textContent='';$('modal').showModal();$('data').focus()};
$('accept').onclick=()=>{
 try{
  const add=parseList($('data').value),fresh=add.filter(x=>!rows.some(y=>uniqueId(y)===uniqueId(x)));
  if(rows.length+fresh.length>80)throw Error('每份清单最多 80 款');
  if(!fresh.length)throw Error('这些商品已在清单中，请直接调整数量。');
  rows.push(...fresh);$('modal').close();$('data').value='';change();notify('添加 '+fresh.length+' 款，略过 '+(add.length-fresh.length)+' 款重复商品');
 }catch(e){$('err').textContent=e.message}
};
function showScan(){
 const r=scanList[scanIndex];
 $('scanName').textContent=r.name;$('scanPlatform').textContent=r.platform;
 $('scanQty').textContent='所需 '+r.qty+' 件 · '+amount([r])+(r.skuId?' · 规格 '+r.skuId:r.platform==='闲鱼'?'':' · 需手选规格');
 $('position').textContent=(scanIndex+1)+' / '+scanList.length;
 $('prev').disabled=scanIndex===0;$('next').disabled=scanIndex===scanList.length-1;
 $('go').href=r.url;$('qr').hidden=!drawProductQR($('qr'),r.url);
}
function openScan(list){if(!list.length)return;scanList=list;scanIndex=0;showScan();$('scan').showModal()}
$('manual').onclick=()=>openScan(selected().filter(manual));
$('prev').onclick=()=>{if(scanIndex>0){scanIndex--;showScan()}};
$('next').onclick=()=>{if(scanIndex<scanList.length-1){scanIndex++;showScan()}};
$('no').onclick=()=>$('check').close();
$('stop').onclick=()=>{stopped=true;note('正在暂停。已发起的单项操作仍需核对。')};
const targetRows=()=>selected().filter(r=>task==='京东'?r.platform==='京东':canTao(r));
function review(channel){
 if(!extension){note('当前为预览版。Windows 请双击 Start-Windows.cmd，或在浏览器扩展管理页加载本目录后点击工具栏的合单采购台。');return}
 if(busy)return;
 task=channel;
 const list=targetRows();
 if(!list.length)return;
 $('confirmText').textContent='仅准备'+task+' '+list.length+' 款、共 '+total(list).n+' 件。参考小计 '+amount(list)+'，未计运费和优惠。'+(task==='京东'?'':'实验性加购仅处理可核实规格。');
 $('checkRows').replaceChildren();
 for(const r of list){const li=document.createElement('li');li.textContent=r.name+' × '+r.qty;$('checkRows').append(li)}
 $('check').showModal();
}
$('buy').onclick=()=>review('京东');
$('tao').onclick=()=>review('淘宝与天猫');
$('yes').onclick=async event=>{
 if(!event.isTrusted||!$('check').open||busy||!extension||!targetRows().length)return;
 $('check').close();busy=true;stopped=false;status.clear();draw();
 try{
   await navigator.locks.request("desk.jd.batch",{ifAvailable:true},async lock=>{
      if(!lock)throw Error('另一个采购台正在加购，不要重复运行');
      const delay=Number(localStorage.getItem(nextKey))-Date.now();
      if(delay>5000)throw Error('冷却中，请在 '+Math.ceil(delay/1000)+' 秒后手动核对再试');
      await (task==='京东'?batch:taoBatch)(targetRows(),update,note,()=>stopped);
   });
 }catch(e){
   if(/验证|频繁|访问受限/.test(e.message))holdWrites(60000);
   note((/[\u4e00-\u9fa5]/.test(e.message)?e.message:'平台页面无法读取或已关闭')+'。已暂停，请先在'+task+'核对数量。');
 }
 finally{busy=false;draw()}
};
draw();
