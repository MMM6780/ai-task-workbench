'use strict';
// node shopping-desk/tests/mixed.cjs [path/to/unpacked/extension]
// Real extension UI in a fresh offline Edge profile. No product page is opened.
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');
const { chromium } = require('playwright');

const ext = path.resolve(process.argv[2] || path.join(__dirname, '..'));
const jd = '999999999999999991';
const tb = 'https://item.taobao.com/item.htm?id=99999999999999999991&skuId=99999999999999999992';
const tm = 'https://detail.tmall.com/item.htm?id=99999999999999999992&skuId=9';
const pdd = 'https://mobile.yangkeduo.com/goods.html?goods_id=99999999999999999993&sku_id=99999999999999999994';
const fish = 'https://www.goofish.com/item?id=99999999999999999995';
const manual = 'https://item.taobao.com/item.htm?id=99999999999999999996';
const csv = (...rows) => rows.map(row=>row.join('\t')).join('\n');
const list = csv(
  [jd, 2, '10.20', '模拟京东'], [tb, 3, '4.11', '模拟淘宝'], [tm, 1, '8.15', '模拟天猫'],
  [pdd, 4, '2.00', '模拟拼多多'], [fish, 1, '5.00', '模拟闲鱼'], [manual, 1, '', '手选规格']
);

async function test(){
  assert(fs.existsSync(path.join(ext,'manifest.json')) && !ext.includes(','), 'Invalid extension directory');
  const ctx = await chromium.launchPersistentContext('', {
    channel:'msedge', headless:true, offline:true, ignoreDefaultArgs:['--disable-extensions'],
    args:['--load-extension='+ext,'--disable-extensions-except='+ext,
      '--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND']
  });
  let blocked=0, errors=0;
  try {
    await ctx.route(/^https?:\/\//i, route=>{blocked++; return route.abort('blockedbyclient')});
    const isWorker=w=>/^chrome-extension:\/\/[a-p]{32}\/start\.js$/.test(w.url());
    const worker=ctx.serviceWorkers().find(isWorker) ||
      await ctx.waitForEvent('serviceworker',{predicate:isWorker,timeout:10000});
    const home=worker.url().replace('start.js','index.html');
    const page=ctx.pages().find(p=>p.url()===home) || await ctx.newPage();
    page.on('pageerror',()=>errors++);
    page.setDefaultTimeout(5000);
    const el=id=>page.locator('#'+id);
    const text=id=>el(id).textContent();
    const row=name=>page.locator('#rows .row').filter({hasText:name});
    const rows=page.locator('#rows .row');
    const checkWidth=async()=>{
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'Page exceeds viewport');
      assert(await page.locator('dialog[open],section,.summary').evaluateAll(nodes=>
        nodes.every(n=>n.scrollWidth<=n.clientWidth+1)),'Visible content clipped horizontally');
    };
    if(page.url()!==home)await page.goto(home);
    // Exercise only synthetic data, even if a locally personalized build is supplied.
    await page.evaluate(()=>localStorage.setItem('desk.list.v1','[]'));
    await page.reload();
    await el('begin').waitFor();
    assert.match(await text('mode'),/扩展版/);
    const importText=async value=>{
      if(!await el('modal').isVisible())await el('paste').click();
      await el('data').fill(value);
      await el('accept').click();
    };
    const badRefs=[
      tb.replace('https:','http:'),tb.replace('taobao.com','taobao.com.example.invalid'),
      tb.replace('item.taobao.com','user@item.taobao.com'),tb+'&skuId=1',
      tm+'#fragment',fish+'&tracking=1',pdd.replace('sku_id','skuId'),
      'javascript:alert(1)',manual+'0','https://www.goofish.com/item?id=9999'
    ];
    const invalid=badRefs.map(u=>csv([u,1,1,'无效链接']));
    invalid.push(csv([fish,2,1,'数量超限']),
      csv([tb,1,1,'重复甲'],[tb.replace('item.taobao.com','detail.tmall.com'),1,1,'重复乙']));
    for(const bad of invalid){
      await importText(csv([jd,1,1,'不应导入'])+'\n'+bad);
      assert(await el('modal').isVisible());
      assert(await text('err'));
      assert.equal(await rows.count(),0,'Invalid batch partially imported');
    }
    await importText(list);
    assert(!await el('modal').isVisible());
    assert.equal(await rows.count(),6);
    assert.equal(await text('count'),'6 款 / 12 件');
    assert.equal(await text('total'),'¥53.88 + 待核价');
    assert.match(await text('subtotal'),/分开结算/);
    assert.deepEqual(await page.locator('#groups .pair').allTextContents(),
      ['京东¥20.40','淘宝与天猫¥20.48 + 待核价','拼多多¥8.00','闲鱼¥5.00']);
    assert.equal(await row('模拟闲鱼').locator('.qty :disabled').count(),3);
    await importText(list);
    assert(await el('modal').isVisible());
    await page.locator('#modal button[value="cancel"]').click();
    assert.equal(await rows.count(),6);
    console.log('PASS five platforms, four budget groups, single-item and URL validation');

    await row('模拟京东').locator('.qty button').last().click();
    await row('模拟天猫').locator('input[type=checkbox]').uncheck();
    await page.reload();
    await rows.first().waitFor();
    assert.equal(await row('模拟京东').locator('.qty input').inputValue(),'3');
    assert(!await row('模拟天猫').locator('input[type=checkbox]').isChecked());
    assert.equal(await row('模拟淘宝').locator('a').getAttribute('href'),tb);
    assert.equal(await text('total'),'¥55.93 + 待核价');
    await row('模拟天猫').locator('input[type=checkbox]').check();
    await row('模拟京东').locator('.qty button').first().click();

    // Replace both account-facing adapters before confirming a batch.
    // The test checks dispatch only. The site controls have their own offline suites.
    await page.evaluate(()=>{
      window.mockCalls=[];
      batch=async items=>window.mockCalls.push(['jd',...items.map(r=>r.sku)]);
      taoBatch=async items=>window.mockCalls.push(['tao',...items.map(r=>r.sku)]);
    });
    const calls=()=>page.evaluate(()=>window.mockCalls);
    const review=async (button,summary,items,confirm)=>{
      await el(button).click();
      assert(await el('check').isVisible());
      assert.match(await text('confirmText'),summary);
      assert.deepEqual(await page.locator('#checkRows li').allTextContents(),items);
      await checkWidth();
      await el(confirm?'yes':'no').click();
      await el('check').waitFor({state:'hidden'});
      await page.waitForFunction(()=>!document.querySelector('#buy').disabled);
    };
    const jdReview=confirm=>review('buy',/京东 1 款、共 2 件.*¥20\.40/,['模拟京东 × 2'],confirm);
    const taoReview=confirm=>review('tao',/淘宝与天猫 2 款、共 4 件.*¥20\.48/,['模拟淘宝 × 3','模拟天猫 × 1'],confirm);
    await jdReview(false);
    await taoReview(false);
    assert.deepEqual(await calls(),[]);
    await jdReview(true);
    assert.deepEqual(await calls(),[['jd',jd]]);
    await page.setViewportSize({width:360,height:720});
    await checkWidth();
    await taoReview(true);
    assert.deepEqual(await calls(),[['jd',jd],['tao',tb,tm]]);
    console.log('PASS persistence, per-cart review, cancellation and synthetic dispatch');

    const scans=new Set();
    const checkCode=async (url,name,pos)=>{
      assert.equal(await el('go').getAttribute('href'),url);
      assert.equal(await text('scanName'),name);
      assert.equal(await text('position'),pos);
      assert(await el('qr').isVisible());
      const code=await el('qr').evaluate(canvas=>{
        const pixels=canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height).data;
        if(!pixels.some((v,i)=>i%4===0&&v===0)||!pixels.some((v,i)=>i%4===0&&v===255))return '';
        return canvas.toDataURL();
      });
      assert(code,'QR canvas is blank');
      scans.add(code);
      await checkWidth();
    };
    await el('manual').click();
    assert(await el('prev').isDisabled());
    await checkCode(pdd,'模拟拼多多','1 / 3');
    await el('next').click();
    await checkCode(fish,'模拟闲鱼','2 / 3');
    await el('next').click();
    await checkCode(manual,'手选规格','3 / 3');
    assert.match(await text('scanQty'),/需手选规格/);
    assert(await el('next').isDisabled());
    await el('prev').click();
    await checkCode(fish,'模拟闲鱼','2 / 3');
    await page.locator('#scan button[value=close]').click();
    await row('模拟淘宝').locator('.mini').click();
    await checkCode(tb,'模拟淘宝','1 / 1');
    assert.equal(scans.size,4);
    await page.keyboard.press('Escape');
    await el('all').uncheck();
    await row('模拟闲鱼').locator('input[type=checkbox]').check();
    assert(!await el('buy').isVisible() && !await el('tao').isVisible());
    await el('manual').click();
    await checkCode(fish,'模拟闲鱼','1 / 1');
    assert.equal(blocked,0,'Unexpected internet access was blocked');
    assert.equal(errors,0,'Page errors');
    assert(!ctx.pages().some(p=>/^https?:/.test(p.url())));
    console.log('PASS manual QR queue, item links, selection and narrow viewport. Offline only.');
  }finally{await ctx.close()}
}
test().catch(error=>{
  console.error(error.name,String(error.message).split('\n')[0].replace(/[a-z]:[\\/].*/i,'[path]'));
  process.exitCode=1;
});
