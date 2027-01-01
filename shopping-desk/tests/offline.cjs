'use strict';
// Local, disposable Edge extension smoke test. Never use an existing browser or storage.
// Usage: node shopping-desk/tests/offline.cjs [path/to/unpacked/extension]
const { chromium } = require('playwright');
const path = require('node:path');
const fs = require('node:fs');
const assert = require('node:assert/strict');
const ext = path.resolve(process.argv[2] || path.join(__dirname,'..'));
assert(fs.existsSync(path.join(ext,'manifest.json')), 'Expected unpacked extension directory');
assert(!ext.includes(','), 'Commas in the extension path are unsafe for --load-extension.');
const A='999999999999999991', B='999999999999999992', C='999999999999999993', OTHER='999999999999999999';
const allowed=new Set([A,B,C]);
const skus=[A,B,C];
let scenario='base', counts={}, events=[], opens=[], rejects=[], cartOpens=0, errors=[];
const testStarted=Date.now(), writeTimes=[];
function pass(label){ console.log('PASS +'+Math.round((Date.now()-testStarted)/1000)+'s '+label); }
function cartDOM(){
  if(scenario==='partial')return '<div class="item-item" data-sku="'+OTHER+'"><input class="itxt" value="4"></div><div class="item-item" data-sku="'+A+'">模拟数量暂缺</div>';
  if(scenario==='split')return ('<div class="item-item" data-sku="'+A+'"><input class="itxt" value="1"></div>').repeat(2);
  if(scenario==='login') return '<p>您好，请登录</p>';
  if(scenario==='captcha-cart') return '<p>安全验证</p>';
  if(scenario==='unknown')return '<p>购物车数据尚未加载</p>';
  return Object.entries(counts).map(([id,n])=>'<div class="item-item" data-sku="'+id+'">模拟商品<input type="number" class="itxt" value="'+n+'"></div>').join('')||'<p>购物车空空</p>';
}
function itemDOM(id){
  const mode=scenario;
  const selected=mode==='changed'?OTHER:id;
  const warning=mode==='verify'?'<p>安全验证</p>':mode==='account'?'<p>请先登录</p>':'';
  const fieldChange=mode==='changed-late'?'document.querySelector(".selected").dataset.sku="'+OTHER+'"':mode==='limit'?'this.value="1"':'';
  return warning+'<div class="item">商品编号：'+id+'</div>'
    +'<div id="choose-attrs"><span class="selected" data-sku="'+selected+'">规格</span></div>'
    +'<div id="choose-btns"><input type="text" id="buy-num" value="1" onchange=\''+fieldChange+'\'>'
    +'<button id="InitCartUrl" onclick="window.__mockAdd(\''+id+'\',document.getElementById(\'buy-num\').value)">加入购物车</button></div>'
    +'<button onclick="window.__notAllowed()">立即购买</button>';
}
(async()=>{
  const ctx=await chromium.launchPersistentContext('',{
    channel:'msedge',headless:true,ignoreDefaultArgs:['--disable-extensions'],
    args:['--load-extension='+ext,'--disable-extensions-except='+ext,'--disable-background-networking',
          '--host-resolver-rules=MAP * ~NOTFOUND','--disable-background-timer-throttling',
          '--disable-renderer-backgrounding','--disable-backgrounding-occluded-windows'],
    offline:true
  });
  let p;
  try{
    // There is no live network fallback. Every HTTP(S) request is fulfilled in memory or aborted.
    await ctx.route(/^https?:\/\//i, async route=>{
      const req=route.request(), u=new URL(req.url());
      const send=body=>route.fulfill({status:200,contentType:'text/html; charset=utf-8',headers:{'cache-control':'no-store'},body:'<!doctype html><meta charset="utf-8"><body>'+body+'</body>'});
      if(req.method()==='GET' && req.resourceType()==='document' && u.href==='https://cart.jd.com/cart_index'){
        cartOpens++;
        return send(cartDOM());
      }
      const id=u.pathname.match(/^\/(\d+)\.html$/)?.[1];
      if(req.method()==='GET' && req.resourceType()==='document' && u.origin==='https://item.jd.com' && allowed.has(id) && !u.search){
        opens.push(id);
        return send(itemDOM(id));
      }
      if(u.pathname!=='/favicon.ico') rejects.push([u.hostname,req.resourceType(),req.method()]);
      return route.abort('blockedbyclient');
    });
    if (process.env.VERBOSE) {
      ctx.on("request", r=>console.log("requested",r.url().replace(/[?].*/,'')));
      ctx.on("requestfailed", r=>console.log("failed",r.url().replace(/[?].*/,''),r.failure()?.errorText));
      ctx.on("page", q=>{
        console.log("created",q.url().replace(/[?].*/,''));
        q.on('framenavigated',f=>console.log('navigated',f.url().replace(/[?].*/,'')));
        q.on('pageerror',e=>console.log('generated error',e.message));
      });
    }
    await ctx.exposeBinding('__mockAdd',({page},id,value)=>{
      if(!allowed.has(id)||page.url()!=='https://item.jd.com/'+id+'.html'||!/^[1-9]\d?$/.test(value)){errors.push('Unexpected mock write');return}
      const q=Number(value);events.push([id,q]);writeTimes.push(Date.now());
      if(scenario!=='lost')counts[id]=(counts[id]||0)+q;
    });
    await ctx.exposeBinding('__notAllowed',()=>errors.push('Checkout clicked'));
    const extensionPage=x=>/^chrome-extension:\/\/[a-p]{32}\/index\.html$/.test(x.url());
    const end=Date.now()+10000;
    while(!(p=ctx.pages().find(extensionPage))&&Date.now()<end){
      const worker=ctx.serviceWorkers().find(w=>/^chrome-extension:\/\/[a-p]{32}\/start\.js$/.test(w.url()));
      if(worker&&Date.now()>end-6000){p=await ctx.newPage();await p.goto(worker.url().replace('/start.js','/index.html'));break}
      await new Promise(resolve=>setTimeout(resolve,100));
    }
    assert(p,'Edge did not load shopping-desk');
    p.setDefaultTimeout(6000);
    p.on('pageerror',e=>errors.push(e.message));
    const el=id=>p.locator('#'+id);
    await el('mode').waitFor();
    assert.match(await el('mode').textContent(),/扩展版/);
    if(await p.locator('#rows .row').count()){
      // A private package, if tested, never contributes any live SKUs.
      await p.evaluate(()=>localStorage.setItem('desk.list.v1','[]')); await p.reload();
      await el('mode').waitFor();
    }
    assert.equal(await p.locator('#rows .row').count(),0);
    if (process.env.VERBOSE) {
      p.on('console', m=>console.log("extension-log",m.text()));
    }
    const guard=async()=>{
      assert.deepEqual(rejects,[],'Unexpected requests were blocked');
      assert.deepEqual(errors,[]);
    };
    const importTxt=async text=>{
      if(!await el('modal').isVisible())await el('paste').click();
      await el('data').fill(text); await el('accept').click();
    };
    const invalid=[
      A+'\t0\t1\t甲', A+'\t100\t1\t甲', A+'\t1.5\t1\t甲',
      A+'\t1\t-1\t甲', A+'\t1\t0\t甲', A+'\t1\t1.001\t甲',
      A+'\t1\tNaN\t甲', A+'\t1\t1e2\t甲',A+'\t1\t1\t=2+2',
      '1234\t1\t1\t甲',A+'0\t1\t1\t甲',A+'\t1\t1\t甲\n'+A+'\t2\t2\t乙'
    ];
    for(const bad of invalid){
      await importTxt(bad);
      assert(await el('modal').isVisible());assert(await el('err').innerText());
      assert.equal(await p.locator('#rows .row').count(),0);
    }
    pass('invalid quantity / price / SKU / duplicate / formula rejected ('+invalid.length+')');
    const input=A+'\t3\t10.23\t模拟甲\n'+B+'\t2\t\t模拟乙\n'+C+'\t1\t0.10\t模拟丙';
    await importTxt(input);
    assert(!await el('modal').isVisible());assert.equal(await el('total').textContent(),'¥30.79 + 待核价');
    assert.equal(await el('count').innerText(),'3 款 / 6 件');
    await importTxt(input);
    assert(await el('modal').isVisible());assert(await el('err').innerText());
    await p.locator('#modal button[value="cancel"]').click(); await p.reload();await el('mode').waitFor();
    assert.equal(await p.locator('#rows .row').count(),3);
    await el('buy').click();assert(await el('check').isVisible());
    await p.evaluate(()=>document.querySelector('#yes').click());assert(await el('check').isVisible());
    await el('no').click();assert.equal(cartOpens,0);assert.equal(events.length,0);await guard();
    pass('known subtotal + unknown, re-import, reload, untrusted click and cancel');
    // A tab opened with its final URL by the extension may start navigation before
    // Playwright attaches interception. Attach to a blank tab first, then navigate
    // via the real tabs.update. Keep offline mode and the DNS kill switch active.
    await p.evaluate(()=>{
      const create=chrome.tabs.create.bind(chrome.tabs);
      chrome.tabs.create=async props=>{
        if(!/^https:\/\/(cart|item)\.jd\.com\//.test(props.url))throw Error('Unexpected destination blocked');
        const fresh=await create({...props,url:'about:blank'});
        await new Promise(resolve=>setTimeout(resolve,240));
        return chrome.tabs.update(fresh.id,{url:props.url});
      };
    });
    const run=async (mode,initial,expected,pause=false)=>{
      // Scenarios are isolated. A throttled account must not block a different fixture.
      await p.evaluate(()=>localStorage.removeItem('desk.nextWrite.v1'));
      scenario=mode;counts={...initial};events=[];opens=[];cartOpens=0;
      await p.bringToFront();await el('buy').click();await el('yes').click();
      if(pause)await el('stop').click();
      await p.waitForFunction(()=>!document.querySelector('#buy').disabled,null,{timeout:50000});
      const message=await el('progress').textContent();
      if(!expected.test(message))throw new Error(mode+': '+message+'; mock events='+JSON.stringify(events)+'; cart opens='+cartOpens+'; rejected='+JSON.stringify(rejects));
      await guard();return message;
    };
    await run('base',{[A]:1,[B]:2,[OTHER]:8},/已核对清单/);
    assert.deepEqual(events,[[A,2],[C,1]]);assert.deepEqual(opens,[A,C]);
    assert(writeTimes[1]-writeTimes[0]>=3950);pass('write spacing '+(writeTimes[1]-writeTimes[0])+'ms');
    assert.deepEqual(counts,{[A]:3,[B]:2,[C]:1,[OTHER]:8});
    assert.equal(await p.locator('#rows em.good').count(),3);
    pass('supplement 2 + 1, skip satisfied SKU, unrelated cart line intact, real extension injection');
    await run('satisfied',{...counts},/已核对清单/);
    assert.deepEqual(events,[]);assert.deepEqual(opens,[]);
    await run('repeat',{...counts,[B]:5},/有出入/);
    assert.deepEqual(events,[]);assert.deepEqual(opens,[]);assert.equal(counts[B],5);
    pass('repeat operation and excess quantity do not add or remove');
    await run('pause',{},/已暂停/,true);assert.deepEqual(events,[]);
    pass('pause prevents remaining items');
    await run('partial',{},/部分商品编号或数量/);
    assert.deepEqual(events,[]);assert.deepEqual(opens,[]);
    await run('split',{},/同款分成多行/);
    assert.deepEqual(events,[]);assert.deepEqual(opens,[]);
    pass('partial rows and split SKUs stop before item page');
    for(const [mode,re] of [['login',/登录/],['account',/登录/],['captcha-cart',/验证/],['verify',/验证/],['changed',/编号|规格/],['changed-late',/编号|规格/],['limit',/数量/],['unknown',/未识别|核对购物车/]]){
      const msg=await run(mode,{},re);assert.match(msg,/暂停/);assert.deepEqual(events,[]);
      if(mode==='verify'){
        const n=cartOpens;
        await p.bringToFront();await el('buy').click();await el('yes').click();
        await p.waitForFunction(()=>document.querySelector('#progress').textContent.includes('冷却中'));
        assert.equal(cartOpens,n);pass('cooldown stops another request');
      }
      assert.deepEqual(opens,['login','unknown','captcha-cart'].includes(mode)?[]:[A]);pass(mode+' interrupted, no click, no subsequent product');
    }
    await run('lost',{},/未核实|核对购物车/);
    assert.deepEqual(events,[[A,3]]);assert.deepEqual(opens,[A]);
    assert.match(await p.locator('#rows em').first().textContent(),/待核对/);
    pass('unconfirmed add interrupts with no blind retry');
    console.log('PASS all, offline Edge mock only, no live account, no live JD traffic.');
  }catch(e){
    console.error('scenario=',scenario,'progress=',await p?.locator('#progress').textContent({timeout:1200}).catch(()=>''),'errors=',errors,'blocked=',rejects);
    throw e;
  }finally{await ctx.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
