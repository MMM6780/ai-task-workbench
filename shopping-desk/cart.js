'use strict';
// Code executed on JD pages is intentionally self-contained and uses only the visible UI.
const cartUrl="https://cart.jd.com/cart_index";
const extension = location.protocol==="chrome-extension:" && !!globalThis.chrome?.scripting;
function productLink(r){
  return r.alias && /^[A-Za-z0-9_-]{10,80}$/.test(r.alias) ?
    "https://item.jd.com/product/"+r.alias+".html" : "https://item.jd.com/"+r.sku+".html";
}
async function inspectCart(wanted){
  if(location.origin!=='https://cart.jd.com')return {issue:'请先打开京东购物车并登录'};
  const txt=document.body.innerText;
  if(/安全验证|操作频繁|访问受限|请完成验证|暂时无法展示/.test(txt))return {issue:'请在京东页完成验证后再继续'};
  if(/你好，请登录|您好，请登录|登录后查看|请先登录|扫码登录|登录后.*购物车/.test(txt))return {issue:'请在京东登录并确认购物车'};
  const empty=/购物车空空|购物车内暂时没有商品|购物车还是空的|购物车暂无商品|购物车是空的|购物车空空如也/.test(txt);
  const visible=e=>e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden';
  const selectors='.cart-row,.item-item,.cart-item[data-sku],.item-form,[data-sku].item-single,[class*="goods-item"],[class*="goodsItem"],[class*="cartItem"]';
  const qtySelector='.good-count input,input.itxt,input[skuNum],input[class*="quantity"],.quantity-form input,input[type=number],input[class*="ount"],input[class*="num"]';
  const lines=[...document.querySelectorAll(selectors)].filter(visible);
  const seen=new Map();
  const result={};
  let found=0;
  for(const line of lines){
    if(line.matches('.cart-row')&&!line.innerText.trim()&&!line.querySelector('input'))return {issue:'购物车仍在加载商品，暂时无法核对数量'};
    const a=line.querySelector('a[href*="item.jd.com/"]');
    const id=line.getAttribute('data-sku')||line.getAttribute('data-sku-id')||line.querySelector('[data-sku]')?.getAttribute('data-sku')||line.getAttribute('skuid')||a?.href.match(/item\.jd\.com\/(\d+)\.html/)?.[1];
    const inputs=[...line.querySelectorAll(qtySelector)].filter(visible);
    if(inputs.length>1)continue; // Check individual child rows instead of a group.
    const num=inputs[0];
    if(!num&&!id&&!a)continue;
    if(num&&seen.has(num)){
      if(id&&id!==seen.get(num))return {issue:'同一行商品编号冲突，请先核对购物车'};
      continue;
    }
    if(!id||!/^\d+$/.test(id)||!num||!/^\d+$/.test(num.value)||Number(num.value)<1){
      const parent=line.parentElement?.closest(selectors);
      if(!num&&parent&&[...parent.querySelectorAll(qtySelector)].some(n=>seen.has(n)&&seen.get(n)===id))continue;
      if(line.closest('.item-item,[data-sku].item-single,.cart-item[data-sku]')!==line&&!num&&!wanted.includes(id))continue;
      return {issue:'部分商品编号或数量无法核实，请先检查购物车'};
    }
    seen.set(num,id);
    found++;
    if(wanted.includes(id)){
      if(id in result)return {issue:'同款分成多行，请先核对总数'};
      result[id]=Number(num.value);
    }
  }
  if(lines.some(el=>[...el.querySelectorAll(qtySelector)].some(n=>visible(n)&&!seen.has(n)))||
     (empty&&found)||/点击加载更多商品|购物车未加载完成/.test(txt))return {issue:'购物车显示不全，请先手动核对'};
  if(found||empty)return {counts:result};
  return {issue:'未识别到购物车商品数量，请手动核对'};
}
async function addItem(sku,amount){
  // Never call checkout, use private APIs, or read tokens / payment fields.
  const visible=e=>!!e&&e.getClientRects().length>0&&getComputedStyle(e).visibility!=='hidden';
  function guard(){
    if(location.origin!=="https://item.jd.com"|| !/^\/(?:\d+|product\/[\w-]+)\.html$/.test(location.pathname))return '页面已跳转，请核对商品';
    if(/暂时无法展示|系统繁忙|安全验证|滑动验证|请完成验证|访问频繁|操作频繁|访问受限/.test(document.body.innerText))return '京东要求验证或访问受限';
    if(visible(document.querySelector('#ttbar-login-2024 .link-login,#ttbar-login .link-login,iframe[src*="passport.jd.com"]'))||/你好，请登录|请先登录|登录后查看全部信息/.test(document.body.innerText))return '需要登录京东';
    const ids=[...document.querySelectorAll('.item,li[title],.parameter2 li,.Ptable-item dd')].filter(e=>e.textContent.trim().length<65).map(e=>e.textContent.replace(/\s/g,'').match(/^商品编号[：:]?(\d+)$/)?.[1]).filter(Boolean);
    const inUrl=location.pathname.match(/^\/(\d+)\.html$/)?.[1];
    const active=document.querySelector('#choose-attrs .selected[data-sku],#choose-attrs .selected[data-sku-id]');
    const chosen=active?.dataset.sku||active?.dataset.skuId;
    if(!ids.length&&!inUrl&&!chosen)return '页面缺少可核对的商品编号';
    if([inUrl,chosen,...ids].filter(Boolean).some(x=>x!==sku))return '商品编号或规格已改变';
    if([...document.querySelectorAll('#store-prompt,.stock-address,.stock-state,#choose-btns')].some(el=>visible(el)&&/无货|暂不支持配送|商品已下柜|该商品已下架|该商品暂时售完/.test(el.innerText)))return '请核实库存与配送';
    return '';
  }
  const err=guard();if(err)return {issue:err};
  const qty=()=>[...document.querySelectorAll('#buy-num,#choose-btns input[type="text"],.choose-amount input,.quantity-form input,.buy-num input,.choose-quantity input')].filter(visible);
  const inputs=qty();
  if(inputs.length!==1)return {issue:'数量框不可核实，请在京东页手动补足'};
  const field=inputs[0];
  if(field.disabled||field.readOnly)return {issue:'数量受限，请手动核实'};
  if(Number(field.value)!==amount){
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(field,String(amount));
    for(const type of ['input','change','blur'])field.dispatchEvent(new Event(type,{bubbles:true}));
    await new Promise(res=>setTimeout(res,420));
  }
  const changed=guard(); if(changed)return {issue:changed};
  if(qty().length!==1||Number(qty()[0].value)!==amount)return {issue:'京东数量未匹配，未点击'};
  const buttons=[...document.querySelectorAll('#InitCartUrl,#choose-btns .add-cart-btn,#choose-btns .btn-add-cart')].filter(e=>visible(e)&&e.innerText.replace(/\s/g,'')==='加入购物车'&&!e.closest('[disabled],[aria-disabled=true],.disabled,.btn-disabled'));
  if(buttons.length!==1)return {issue:'未识别唯一的加入购物车按钮'};
  buttons[0].click();
  return {clicked:true};
}
const wait=ms=>new Promise(r=>setTimeout(r,ms));
// One local lock surrounds the entire batch. Persist only deadlines, never account data.
const nextKey='desk.nextWrite.v1';
function holdWrites(ms){
  const until=Date.now()+ms;
  localStorage.setItem(nextKey,String(Math.max(until,Number(localStorage.getItem(nextKey))||0)));
}
async function beforeWrite(stopped,note){
  const until=Number(localStorage.getItem(nextKey))||0;
  if(until>Date.now()+5000)throw Error('平台要求验证或操作过于频繁，请稍后手动核对');
  if(until>Date.now())note('控制加购频率，正在等待下一件…');
  while(!stopped()&&until>Date.now())await wait(Math.min(200,until-Date.now()));
  if(stopped())return false;
  holdWrites(4000);
  return true;
}
async function ready(id,host){
  for(let i=0;i<90;i++){
    await wait(200);
    const t=await chrome.tabs.get(id);
    if(t.status==='complete'){
      if(!t.url||new URL(t.url).hostname!==host)throw Error("京东页面已跳转，请登录或验证后再试");
      if(host.endsWith('taobao.com')||host.endsWith('tmall.com'))await wait(850);
      return;
    }
  }
  throw Error("京东加载超时，请核对后再试");
}
async function execute(tab,func,args){
  const r=await chrome.scripting.executeScript({target:{tabId:tab},func,args});
  if(!r?.[0]?.result)throw Error("页面尚未就绪，请核对后再试");
  return r[0].result;
}
async function batch(items,update,note,isStopped){
  const ids=items.map(r=>r.sku);
  const cart=await chrome.tabs.create({url:cartUrl,active:false});
  let product;
  const scan=async(reload)=>{
    if(reload)await chrome.tabs.update(cart.id,{url:cartUrl});
    await ready(cart.id,'cart.jd.com');
    let prev,reason;
    for(let i=0;i<16;i++){
      const res=await execute(cart.id,inspectCart,[ids]);
      if(res.issue&&/验证|登录|访问受限|频繁/.test(res.issue))throw Error(res.issue);
      if(!res.issue&&JSON.stringify(res.counts)===prev)return res.counts;
      prev=res.issue?null:JSON.stringify(res.counts);
      reason=res.issue;
      if(isStopped()&&!pending)throw Error('已暂停');
      if(i===4)note('购物车已打开，等待商品数量加载。不会重复提交。');
      await wait(i<4?300:650);
    }
    throw Error(reason||'未能确认购物车数量稳定');
  };
  let pending=null;
  try{
    note("核对已有数量…");
    let counts=await scan(false);
    for(const [i,row] of items.entries()){
      if(isStopped())break;
      const n=row.qty-(counts[row.sku]||0);
      if(n<=0){update(row,n<0?'已有数量更多，请核对':'购物车已有','good');continue}
      note("正在处理 "+(i+1)+" / "+items.length+" · "+row.name);
      update(row,"还需 "+n+" 件");
      product=await chrome.tabs.create({url:productLink(row),active:false});
      await ready(product.id,"item.jd.com");
      for(let j=0;j<20&&!isStopped();j++){
        const ok=await execute(product.id,()=>({ready:!!document.querySelector('#InitCartUrl,#choose-btns .add-cart-btn,#choose-btns .btn-add-cart')||/安全验证|请先登录|操作频繁/.test(document.body.innerText)}),[]);
        if(ok.ready)break;
        await wait(300);
      }
      if(!await beforeWrite(isStopped,note))break;
      pending=row;
      const result=await execute(product.id,addItem,[row.sku,n]);
      holdWrites(4000);
      if(result.issue){pending=null;update(row,result.issue);throw Error(result.issue)}
      if(!result.clicked)throw Error('未确认加购结果');
      update(row,'已发起，正在核对');
      await wait(900);
      counts=await scan(true);
      if(counts[row.sku]!==row.qty)throw Error("数量未核实，请先检查购物车");
      update(row,'购物车已核对','good');pending=null;
      const p=await chrome.tabs.get(product.id).catch(()=>null);
      if(p?.url===productLink(row)&&!p.active)await chrome.tabs.remove(p.id).catch(()=>{});
      product=null;
    }
    const mismatch=items.some(row=>counts[row.sku]!==row.qty);
    note(isStopped()?"已暂停。请核对购物车中的数量。":mismatch?"购物车与清单数量有出入，请在京东逐项核对后再结算。":"已核对清单。请只勾选本次商品，在京东确认应付金额。");
    await chrome.tabs.update(cart.id,{active:true});
  }catch(e){
    if(pending)update(pending,'结果待核对，不要重复加购');
    const target=pending?cart:product||cart;
    await chrome.tabs.update(target.id,{active:true}).catch(()=>{});
    throw e;
  }
}
