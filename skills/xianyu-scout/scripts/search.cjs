// node search.cjs [--interactive] [--pages N] "关键词" ...
'use strict';

function options(args) {
  const queries = [];
  let interactive = false, pages = 1;
  for (let i=0; i<args.length; i++) {
    const a = args[i];
    if (a === '--interactive') interactive = true;
    else if (a === '--pages') pages = Number(args[++i]);
    else if (a.startsWith('--') || !a.trim()) throw Error('无法识别的参数');
    else queries.push(a.trim());
  }
  if (!queries.length || !Number.isSafeInteger(pages) || pages < 1)
    throw Error('用法 node search.cjs [--interactive] [--pages 正整数] "关键词" ...');
  return {queries:[...new Set(queries)], pages, interactive};
}

// Read the search page alone. Do not return personal navigation or account information.
function readSearch() {
  const url = new URL(location.href);
  if (url.origin !== 'https://www.goofish.com' || url.pathname !== '/search')
    return {state:'redirect'};
  const body = document.body.innerText;
  const visible = e => e.checkVisibility({opacityProperty:true, visibilityProperty:true})
    && e.getBoundingClientRect().width > 0 && e.getBoundingClientRect().height > 0;
  const frame = sel => [...document.querySelectorAll(sel)].some(visible);
  if (/非法访问|操作过于频繁|访问受限|访问频繁|请求过于频繁/.test(body)) return {state:'restricted'};
  if (/请完成验证|安全验证|滑动验证|拖动滑块/.test(body) || frame('iframe[src*="captcha"]'))
    return {state:'verify'};
  if (/验证码登录|手机扫码安全登录|扫码登录|登录后查看|请先登录/.test(body) ||
    frame('iframe[src*="login.taobao"],iframe[src*="passport.goofish"],iframe[src*="login.goofish"]'))
    return {state:'login'};
  const rows = [];
  for(const a of document.querySelectorAll('a[href*="/item?"]')){
    if(!visible(a)) continue;
    const u = new URL(a.href);
    if(u.origin!==url.origin || u.pathname!=='/item') continue;
    const id = u.searchParams.get('id');
    const card = a.innerText.replace(/\s+/g,' ').trim().slice(0,600);
    if(/^\d+$/.test(id || '') && card) rows.push({id,card});
  }
  if(rows.length) return {state:'results',rows};
  if(/没有找到相关|暂无相关宝贝|没有找到宝贝|没有搜索结果/.test(body)) return {state:'empty'};
  return {state:'unavailable'};
}

async function main({queries,pages,interactive}) {
  const {chromium} = require(require.resolve('playwright',{paths:[process.cwd(),__dirname]}));
  const browser = await chromium.launch({channel:'msedge',headless:!interactive})
    .catch(()=>chromium.launch({headless:!interactive}));
  const seen = new Set();
  let hits = 0;
  const report = x => console.error(JSON.stringify(x));
  try {
    const page = await browser.newPage({locale:'zh-CN',viewport:{width:1300,height:880}});
    const cd = await page.context().newCDPSession(page);
    await cd.send('Network.enable');
    await cd.send('Network.setCacheDisabled',{cacheDisabled:true});
    for(const q of queries) {
      const response = await page.goto('https://www.goofish.com/search?q='+encodeURIComponent(q),
        {waitUntil:'domcontentloaded',timeout:18000});
      if(!response?.ok()){report({state:'http',code:response?.status()});process.exitCode=2;break;}
      let last = '';
      for(let n=1; n<=pages; n++){
        if(n>1){
          const link=page.getByText(String(n),{exact:true});
          if(await link.count()!==1 || !await link.isVisible() ||
            !await link.evaluate(e=>!!e.closest('[class*="pagination" i],[class*="pager" i],nav,[role="navigation"]') && !e.closest('a[href*="item?"]'))){
            report({q,page:n,state:'page-control-unavailable'});break;
          }
          await link.click({timeout:3500});
        }
        await page.waitForTimeout(2400);
        let d=await page.evaluate(readSearch);
        if(d.state==='unavailable') {await page.waitForTimeout(1800);d=await page.evaluate(readSearch);}
        if(interactive && ['login','verify'].includes(d.state)){
          report({state:d.state,waitingForUser:true,seconds:180});
          const end=Date.now()+180000;
          while(Date.now()<end && ['login','verify','unavailable'].includes(d.state)){
            await page.waitForTimeout(1500); d=await page.evaluate(readSearch);
          }
        }
        if(d.state==='empty'){report({q,page:n,state:d.state});break;}
        if(d.state!=='results'){report({q,page:n,state:d.state});process.exitCode=2;return;}
        const signature=d.rows.map(r=>r.id).sort().join(',');
        if(last===signature){report({q,page:n,state:'repeated-page'});break;}
        last=signature;
        const checkedAt = new Date().toISOString();
        for(const {id,card} of d.rows){
          hits++;
          if(seen.has(id)) continue;
          seen.add(id);
          console.log(JSON.stringify({id,q,page:n,checkedAt,card,url:'https://h5.m.goofish.com/item?id='+id}));
        }
        report({q,page:n,hits,unique:seen.size});
      }
    }
  } finally { await browser.close(); }
}
module.exports={readSearch,options};
if(require.main===module) Promise.resolve().then(()=>main(options(process.argv.slice(2)))).catch(e=>{
  console.error(e.message.split('\n')[0]);process.exitCode=1;
});
