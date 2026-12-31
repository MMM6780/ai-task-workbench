'use strict';

// Experimental. Both stores use the same cart. No action when a page cannot
// establish the selected variant independently of the link we opened.
async function taoControls(mode, target) {
  const page = new URL(location.href);
  const visible = el => el.getClientRects().length > 0 &&
    getComputedStyle(el).visibility === 'visible' &&
    !el.closest('[hidden],[inert],[aria-hidden="true"]');
  const all = (root, selector) => [...root.querySelectorAll(selector)].filter(visible);
  const fail = issue => ({issue});
  const skuOf = el => el.getAttribute('data-sku-id') || el.getAttribute('data-skuid');
  const detail = u => /^(item\.taobao\.com|detail\.tmall\.com)$/.test(u.host) &&
    u.protocol === 'https:' && u.pathname === '/item.htm' && !u.username && !u.password;
  const single = (u, key) => u.searchParams.getAll(key).length === 1 ? u.searchParams.get(key) : null;
  const qtySelector = 'input[type=number],input[role=spinbutton],input[aria-label*="数量"],' +
    'input[name="quantity"],input.J_ItemAmount,input#J_IptAmount,[class*="quantity" i] input,' +
    '[class*="amount" i] input,[class*="count" i] input,[class*="numberPicker" i] input';
  const warning = () => {
    const txt = document.body.innerText;
    if (/安全验证|滑动验证|请完成验证|操作频繁|访问受限|访问过于频繁|系统繁忙|请拖动滑块/.test(txt) ||
        all(document,'iframe[src*="captcha"],iframe[src*="punish"]').length) return '请先在淘宝或天猫完成验证';
    if (/请先?登[录陆]|登录后查看|扫码登录|立即登录|账号登录/.test(txt) ||
        all(document,'iframe[src*="login.taobao.com"],iframe[src*="login.tmall.com"]').length) return '请先登录淘宝或天猫';
    return '';
  };
  const problem = warning();
  if (problem) return fail(problem);

  if (mode === 'cart') {
    if (page.origin !== 'https://cart.taobao.com' || page.pathname !== '/cart.htm') return fail('购物车地址已改变');
    const txt = document.body.innerText;
    if (/加载更多商品|加载中|加载失败|仅显示部分|失效宝贝|失效商品\s*[（(]?[1-9]/.test(txt)) return fail('购物车显示不全，请手工核对');
    const counts = {};
    const fields = all(document, qtySelector);
    const totals = [...txt.matchAll(/(?:购物车|全部宝贝|全部商品)\s*[（(]?\s*(\d{1,4})(?!\d)/g)].map(m=>Number(m[1]));
    if (!fields.length && /购物车(?:里|中|内)?(?:空空|还是空的|是空的|暂时?没有宝贝|还没有商品)|购物车竟然是空的/.test(txt) &&
        totals.every(n=>n===0)) return {counts};
    if (!fields.length || !totals.length || totals.some(n=>n!==fields.length)) {
      return fail('淘宝购物车总数与可见商品无法核对，请检查完整清单');
    }
    for (const input of fields) {
      if (!/^[1-9]\d{0,4}$/.test(input.value)) return fail('购物车数量不可读');
      // Associate the quantity with its smallest ancestor containing a product
      // link. A group or bundle with several identities is never a single SKU.
      let line = input.parentElement, links = [];
      while (line && line !== document.body) {
        if (all(line, qtySelector).length !== 1) break;
        links = all(line,'a[href]').map(el=>new URL(el.href)).filter(detail);
        if (links.length) break;
        line = line.parentElement;
      }
      if (!links.length) return fail('购物车行缺少明确的商品链接');
      const id = single(links[0],'id');
      if (!/^[1-9]\d*$/.test(id) || links.some(u=>single(u,'id')!==id || u.searchParams.getAll('skuId').length>1)) {
        return fail('购物车内有无法核对的商品或套装');
      }
      const variants = new Set(links.map(u=>single(u,'skuId')).filter(Boolean));
      for (const el of [line,...all(line,'[data-sku-id],[data-skuid]')]) {
        if (skuOf(el)) variants.add(skuOf(el));
      }
      const [sku] = variants;
      if (variants.size!==1 || !/^[1-9]\d*$/.test(sku)) return fail('购物车规格编号不明确，请手工核对');
      const key = id+'-'+sku;
      if (counts[key]) return fail('同款在购物车中出现多次，请核对总数');
      counts[key] = Number(input.value);
    }
    // Return only the quantities belonging to this user-selected batch.
    return {counts:Object.fromEntries(target.filter(k=>counts[k]).map(k=>[k,counts[k]]))};
  }

  if (mode !== 'add' || !Number.isInteger(target.amount) || target.amount<1 || target.amount>99) return fail('加购参数不正确');
  function verify() {
    const u = new URL(location.href);
    if (!detail(u) || u.host!==target.host || single(u,'id')!==target.id || single(u,'skuId')!==target.skuId) {
      return '商品地址或规格已改变';
    }
    const selected = all(document,'[data-sku-id],[data-skuid]').filter(el =>
      el.closest('[aria-selected=true],[aria-checked=true],.selected,.tb-selected,.is-selected,[class*="isSelected"],[class*="valueItemSelected"]') ||
      el.matches('input:checked') || all(el,'input:checked').length);
    if (!selected.length || selected.some(el=>skuOf(el)!==target.skuId ||
        (el.dataset.itemId && el.dataset.itemId!==target.id))) return '无法核实页面已选的规格编号，请在官方商品页手工核对';
    if (/已下架|商品不存在|该商品已售罄|库存不足|暂不支持配送|该地区不支持配送/.test(document.body.innerText)) return '请核对库存和配送';
    return warning();
  }
  let issue = verify();
  if (issue) return fail(issue);
  const fields = all(document,qtySelector);
  const field = fields[0];
  if (fields.length!==1 || field.disabled || field.readOnly || !['number','text','tel'].includes(field.type) ||
      !/^[1-9]\d*$/.test(field.value)) return fail('数量框无法核实，请手工检查');
  if (Number(field.value)!==target.amount) {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(field,String(target.amount));
    for (const type of ['input','change','blur']) field.dispatchEvent(new Event(type,{bubbles:true}));
    await new Promise(resolve=>setTimeout(resolve,450));
  }
  issue = verify();
  if (issue) return fail(issue);
  const current = all(document,qtySelector);
  if (current.length!==1 || current[0]!==field || field.value!==String(target.amount) || field.disabled ||
      field.readOnly || !field.validity.valid) return fail('商品数量与目标不符，请手工核对');
  const buttons = all(document,'button,a,[role=button],#J_LinkBasket,[class*="addToCart" i],[class*="addCart" i]')
    .filter(el=>el.innerText.replace(/\s/g,'')==='加入购物车' &&
      !el.closest('[disabled],[aria-disabled=true],.disabled,.tb-disabled') &&
      !el.matches('button[type=submit],button:not([type])[form]') &&
      !(el.tagName==='BUTTON' && el.type==='submit' && el.form) &&
      !(el.tagName==='A' && el.getAttribute('href') && !/^(?:#|javascript:void\(0\);?)$/i.test(el.getAttribute('href'))));
  if (buttons.length!==1) return fail('无法确认唯一的加入购物车按钮');
  buttons[0].click();
  return {clicked:true};
}

async function taoBatch(items, update, note, isStopped) {
  const cartUrl = 'https://cart.taobao.com/cart.htm';
  const key = row => row.id+'-'+row.skuId;
  const validId = n => typeof n==='string' && /^[1-9]\d{4,19}$/.test(n);
  const validSKU = n => typeof n==='string' && /^[1-9]\d{0,19}$/.test(n);
  const ids = new Set();
  if (!items.length || items.length>80) throw Error('请先核对淘宝或天猫清单');
  const queue = items.map(row=>{
    const host = row.platform==='淘宝' ? 'item.taobao.com' : row.platform==='天猫' ? 'detail.tmall.com' : '';
    if (!host || !validId(row.id) || !validSKU(row.skuId) || !Number.isInteger(row.qty) ||
        row.qty<1 || row.qty>99 || ids.has(key(row))) throw Error('请核对平台、商品编号、规格编号、数量和重复项');
    ids.add(key(row));
    let url;
    try { url = new URL(row.url); } catch { throw Error('无效的商品链接'); }
    if (url.origin!=='https://'+host || url.pathname!=='/item.htm' || url.username || url.password ||
        url.searchParams.get('id')!==row.id || url.searchParams.get('skuId')!==row.skuId ||
        url.searchParams.size!==2 || url.hash) throw Error('商品链接与所选平台、商品或规格不符');
    return {row,host,url:url.href};
  });
  const cart = await chrome.tabs.create({url:cartUrl,active:false});
  let product, pending;
  async function loaded(id, host) {
    try { await ready(id,host); }
    catch { throw Error('淘宝或天猫页面超时或已跳转，请检查登录和验证'); }
  }
  async function scan(refresh) {
    if (refresh) await chrome.tabs.update(cart.id,{url:cartUrl});
    await loaded(cart.id,'cart.taobao.com');
    const result = await execute(cart.id,taoControls,['cart',[...ids]]);
    if (result.issue || !result.counts) throw Error(result.issue || '未读到淘宝购物车');
    return result.counts;
  }
  try {
    note('正在核对淘宝与天猫购物车…');
    let counts = await scan(false);
    for (const {row,host,url} of queue) {
      if (isStopped()) break;
      const amount = row.qty-(counts[key(row)]||0);
      if (amount<=0) {
        update(row,amount<0?'已有数量更多，请核对':'购物车已有',amount<0?'':'good');
        continue;
      }
      note('核对商品与已选规格 · '+row.name);
      update(row,'还需 '+amount+' 件');
      product = await chrome.tabs.create({url,active:false});
      await loaded(product.id,host);
      if (!await beforeWrite(isStopped,note)) break;
      pending = row;
      const result = await execute(product.id,taoControls,['add',{host,id:row.id,skuId:row.skuId,amount}]);
      holdWrites(4000);
      if (result.issue) { pending=null; update(row,result.issue); throw Error(result.issue); }
      if (!result.clicked) throw Error('加购结果不明确');
      update(row,'已发起，正在核对');
      await wait(1800);
      counts = await scan(true);
      if (counts[key(row)]!==row.qty) throw Error('未核实购物车中对应规格的数量');
      pending = null;
      update(row,'购物车已核对','good');
      const tab = await chrome.tabs.get(product.id).catch(()=>null);
      if (tab?.url===url && !tab.active) await chrome.tabs.remove(product.id).catch(()=>{});
      product = null;
    }
    const mismatch = items.some(row=>counts[key(row)]!==row.qty);
    note(isStopped()?'已暂停，请核对购物车。':mismatch?'购物车与清单数量有出入，请先核对。':'已核对清单。请在淘宝购物车核对勾选项和金额。');
    await chrome.tabs.update(cart.id,{active:true});
  } catch (e) {
    if (pending) update(pending,'结果待核对，不要重复加购');
    const target = pending ? cart : product || cart;
    await chrome.tabs.update(target.id,{active:true}).catch(()=>{});
    throw e;
  }
}
