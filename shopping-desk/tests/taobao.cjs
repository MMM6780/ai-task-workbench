'use strict';
// node shopping-desk/tests/taobao.cjs [path/to/unpacked/extension]
// Real DOM in a temporary offline browser. Stub extension tabs and timing only.
// No credentials, real requests, purchases or changes to a browser profile.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {chromium} = require('playwright');
const source = fs.readFileSync(path.resolve(process.argv[2]||path.join(__dirname,'..'),'taobao.js'),'utf8');
function row(platform,id,skuId,qty) {
  const host=platform==='淘宝'?'item.taobao.com':'detail.tmall.com';
  return {platform,id,skuId,qty,name:'模拟商品',url:'https://'+host+'/item.htm?id='+id+'&skuId='+skuId};
}
const a=row('淘宝','999999999999999991','999999999999999901',3);
const b=row('天猫','999999999999999992','999999999999999902',1);
const sameItem=row('淘宝',a.id,'999999999999999903',1);
const key=r=>r.id+'-'+r.skuId;
const stores=[a,b,sameItem];
const cartUrl='https://cart.taobao.com/cart.htm';
let mode,counts,clicks,opened,errors=[],messages,stopped;
function cartDOM() {
  if (mode==='login') return '<p>亲，请登录</p>';
  if (mode==='unknown') return '购物车';
  const lines=stores.filter(x=>counts[key(x)]);
  if (mode==='split') lines.push(a);
  if (!lines.length) return '购物车还是空的';
  return '<h1>购物车（'+(lines.length+(mode==='partial'?1:0))+'）</h1>'+lines.map(x=>
    '<div><a href="'+(mode==='noSku'?x.url.split('&')[0]:x.url)+'">模拟商品</a>'+
    '<input aria-label="数量" type="number" value="'+counts[key(x)]+'"></div>').join('');
}
function detailDOM(x) {
  const change=mode==='late'?'document.querySelector(".selected").dataset.skuId="888888"':mode==='limit'?'this.value=1':'';
  return (mode==='verify'?'安全验证':'')+
    '<div class="selected" '+(mode==='hidden'?'hidden':'')+' data-sku-id="'+(mode==='wrong'?'888888':x.skuId)+'" data-item-id="'+x.id+'">模拟规格</div>'+
    '<input id="q" type="number" value="1" onchange=\''+change+'\'>'+
    '<button onclick="window.mockAdd(document.querySelector(\'#q\').value)">加入购物车</button>'+
    (mode==='two'?'<button onclick="window.forbidden()">加入购物车</button>':'')+
    '<button onclick="window.forbidden()">立即购买</button>';
}
(async()=>{
  const browser=await chromium.launch({channel:'msedge',headless:true,
    args:['--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND']});
  try {
    const ctx=await browser.newContext({offline:true,serviceWorkers:'block'});
    await ctx.route('**/*',route=>{
      const req=route.request(), url=req.url(), x=stores.find(item=>item.url===url);
      if (req.method()!=='GET'||req.resourceType()!=='document'||(!x&&url!==cartUrl)) {
        if (!url.endsWith('favicon.ico')) errors.push('blocked request');
        return route.abort();
      }
      return route.fulfill({contentType:'text/html; charset=utf-8',body:'<!DOCTYPE html><body>'+(x?detailDOM(x):cartDOM())+'</body>'});
    });
    await ctx.exposeBinding('mockAdd',({page},n)=>{
      const x=stores.find(item=>item.url===page.url());
      clicks.push([key(x),Number(n)]);
      if (mode!=='lost') counts[key(x)]=(counts[key(x)]||0)+Number(n);
    });
    await ctx.exposeBinding('forbidden',()=>errors.push('unexpected action'));
    const pages = new Map();
    let next=0;
    async function navigate(id,url) {
      const page=pages.get(id);
      await page.goto(url);
      await page.addScriptTag({content:source});
    }
    const tabs={
      async create({url}) {
        opened.push(url);
        const id=++next;
        pages.set(id,await ctx.newPage());
        await navigate(id,url);
        return {id};
      },
      async update(id,{url}){if(url)await navigate(id,url)},
      async get(id){return {url:pages.get(id).url(),active:false}},
      async remove(id){await pages.get(id).close();pages.delete(id)}
    };
    const dependencies={URL,chrome:{tabs},wait:async()=>{},beforeWrite:async stop=>!stop(),holdWrites:()=>{},
      async ready(id,host){assert.equal(new URL(pages.get(id).url()).host,host)},
      async execute(id,fn,args){
        assert.equal(fn.name,'taoControls');
        return pages.get(id).evaluate(params=>window.taoControls(...params),args);
      }
    };
    const run=vm.runInNewContext(source+'\ntaoBatch',dependencies);
    async function test(scenario,initial,list,issue) {
      mode=scenario;counts={...initial};clicks=[];opened=[];messages=[];stopped=mode==='pause';
      const batch=run(list,(_,msg)=>messages.push(msg),msg=>messages.push(msg),()=>stopped);
      if (issue) await assert.rejects(batch,issue);
      else await batch;
      await Promise.all([...pages.keys()].map(id=>tabs.remove(id)));
      assert.deepEqual(errors,[]);
      if (mode!=='normal'&&mode!=='lost') assert.deepEqual(clicks,[]);
    }
    const existing={[key(a)]:1,[key(sameItem)]:2};
    await test('normal',existing,[a,b]);
    assert.deepEqual(clicks,[[key(a),2],[key(b),1]]);
    assert.deepEqual(counts,{...existing,[key(a)]:3,[key(b)]:1});
    await test('repeat',counts,[a,b]);assert.deepEqual(opened,[cartUrl]);
    await test('excess',{[key(a)]:5},[a]);assert.match(messages.at(-1),/出入/);
    await test('pause',{},[a]);assert.deepEqual(opened,[cartUrl]);
    for (const [scenario,issue] of [['login',/登录/],['unknown',/总数/],['partial',/总数/],['split',/多次/],['noSku',/规格/]]) {
      await test(scenario,existing,[a,b],issue);
      assert.deepEqual(opened,[cartUrl]);
    }
    for (const [scenario,issue] of [['verify',/验证/],['late',/规格/],['wrong',/规格/],['hidden',/规格/],['two',/唯一/],['limit',/数量/],['lost',/未核实/]]) {
      await test(scenario,{},[a,b],issue);
      assert.deepEqual(opened,[cartUrl,a.url]);
    }
    assert.deepEqual(clicks,[[key(a),3]]);
    for (const list of [[a,a],[{...a,skuId:''}],[{...a,qty:0}],[{...a,qty:100}],[{...a,url:b.url}],
        [{...a,url:a.url+'&skuId=888888'}],[{...a,url:a.url.replace('taobao.com','taobao.com.example.org')}]]) {
      await test('invalid',{},list,/核对|链接/);
      assert.deepEqual(opened,[]);
    }
    console.log('PASS Taobao/Tmall offline DOM and batch. No live requests or account changes.');
  } finally {await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
