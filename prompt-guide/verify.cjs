// Optional developer check. Usage: node verify.cjs [--write-pdf] with Playwright and Edge.
const {chromium}=require('playwright'),assert=require('node:assert/strict'),path=require('node:path'),{pathToFileURL}=require('node:url');
(async()=>{
 const b=await chromium.launch({channel:'msedge',headless:true,args:['--disable-background-networking']});
 try{
 const p=await b.newPage({viewport:{width:1330,height:920},offline:true});
 const errors=[];p.on('pageerror',e=>errors.push(e.message));
 await p.goto(pathToFileURL(path.join(__dirname,'guide.html')).href);
 assert.deepEqual(errors,[]);const q=p.locator('#q'),cards=p.locator('.card');
 assert.equal(await cards.count(),12);
 for(const s of ['去验证','一劳永逸地搞定','去闲鱼找','双向联动','别重复','频率','验货宝','上下文','首次','超时','交接','验收','可复用成果','我买了','隐式调用']){
   await q.fill(s);assert((await cards.count())>0,s);
 }
 await q.fill('去验证');assert.equal(await p.locator('.card h3').first().textContent(),'去验证');
 await p.evaluate(()=>Object.defineProperty(navigator,'clipboard',{value:{writeText:async t=>window.lastCopy=t},configurable:true}));
 await cards.first().getByRole('button').click();assert.equal(await p.evaluate(()=>window.lastCopy),await cards.first().locator('.example').innerText());
 await p.evaluate(()=>Object.defineProperty(navigator,'clipboard',{value:null,configurable:true}));
 await cards.first().getByRole('button').click();assert(await p.locator('#fallback').isVisible());await p.keyboard.press('Escape');
 await p.locator('#clear').click();
 await p.getByRole('button',{name:'全部用词'}).click();assert.equal(await cards.count(),24);
 while(await p.locator('#foot button').first().innerText().then(s=>s.startsWith('再显示')))await p.locator('#foot button').first().click();
 assert.equal(await cards.count(),300);
 await p.locator('#scope').selectOption({label:'性能与稳定性'});assert.equal(await cards.count(),12);
 await p.setViewportSize({width:360,height:800});
 for(const name of ['四项 Skill','易混词','改写示范','怎么省字','常用短句']){
  await p.getByRole('button',{name}).click();
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),name);
 }
 await p.getByRole('button',{name:'拼一条指令'}).click();await p.getByRole('button',{name:'套用去重示例'}).click();assert.match(await p.locator('#resultText').textContent(),/保留原表/);
 await p.getByRole('button',{name:'清空输入'}).click();assert.equal(await p.locator('#resultText').textContent(),'');
 assert.deepEqual(errors,[]);
 console.log('Search, clipboard and manual fallback, 300 cards, filter and mobile checks passed');
 await p.emulateMedia({media:'print'});await p.evaluate(async()=>{await document.fonts.ready;fit()});
 const stats=await p.evaluate(()=>Array.from(document.querySelectorAll('.sheet'),(s,i)=>[i+1,Math.floor(s.querySelector('.folio').getBoundingClientRect().top-s.querySelector('.inside').getBoundingClientRect().bottom),s.className]));
 console.log('Page clearances',stats.map(s=>s[1]).join(', '));assert.equal(stats.length,31);
 assert(stats.every(s=>s[1]>=4));
 if(process.argv.includes('--write-pdf'))await p.pdf({path:path.join(__dirname,'guide.pdf'),format:'A4',printBackground:true,preferCSSPageSize:true,outline:true,tagged:true});
 }finally{await b.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
