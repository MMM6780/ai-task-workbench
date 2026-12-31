'use strict';
// A separate, optional Playwright host. Chromium's private debugging pipe is
// inherited only by the launching process. No TCP listener or attach endpoint.
const fs = require('node:fs');
const path = require('node:path');
const {once} = require('node:events');

function profilePath() {
  const local = process.env.LOCALAPPDATA;
  if (process.platform !== 'win32' || !local || !path.isAbsolute(local)) {
    throw Error('常规启动需要 Windows 和本机 LOCALAPPDATA 目录。');
  }
  return path.join(local, 'ShoppingDesk', 'Edge');
}

async function start(test) {
  if (__dirname.includes(',') || !['manifest.json','index.html','start.js','app.js'].every(f=>fs.existsSync(path.join(__dirname,f)))) {
    throw Error('请完整解压合单采购台，确保所在目录不含英文逗号。');
  }
  let chromium;
  try { ({chromium} = require('playwright')); }
  catch { throw Error('缺少 Playwright，请按 CDP.md 安装或让 Node.js 使用现有依赖。'); }
  const profile = test ? '' : profilePath();
  const args = ['--load-extension='+__dirname, '--disable-extensions-except='+__dirname,
    '--enable-automation','--no-first-run', '--no-default-browser-check', '--disable-background-networking'];
  if (test) args.push('--host-resolver-rules=MAP * ~NOTFOUND');
  let ctx;
  try {
    // Empty userDataDir creates a temporary profile managed by Playwright.
    // Keep the new window offline until the bundled desk is ready.
    ctx = await chromium.launchPersistentContext(profile, {
      channel:'msedge', headless:test, offline:true, viewport:null,
      chromiumSandbox:true, ignoreDefaultArgs:['--disable-extensions'], args, timeout:20000
    });
  } catch {
    throw Error(test ? '无法启动离线测试，请检查 Edge 和 Playwright。' :
      '采购专窗可能已占用。请先保存工作并自行关闭采购专窗，再重试。若仍失败，请检查 Edge 和 Playwright。');
  }

  try {
    const session = await ctx.browser().newBrowserCDPSession();
    const flags = (await session.send('Browser.getBrowserCommandLine')).arguments;
    await session.detach();
    if (!flags.includes('--remote-debugging-pipe') || flags.some(s=>s.startsWith('--remote-debugging-port'))) {
      throw Error('未使用独立调试管道。');
    }
    const isWorker = w=>/^chrome-extension:\/\/[a-p]{32}\/start\.js$/.test(w.url());
    const worker = ctx.serviceWorkers().find(isWorker) ||
      await ctx.waitForEvent('serviceworker',{predicate:isWorker,timeout:12000});
    const manifest = require('./manifest.json');
    if (!await worker.evaluate(({name,version})=>{
      const loaded = chrome.runtime.getManifest();
      return loaded.name===name && loaded.version===version;
    }, {name:manifest.name,version:manifest.version})) throw Error('扩展不匹配。');

    const home = worker.url().replace(/start\.js$/, 'index.html');
    const isDesk = p=>p.url()===home;
    // On installation the extension opens its own page. On later launches
    // reuse that page or open the exact extension URL ourselves.
    let page = ctx.pages().find(isDesk) ||
      await ctx.waitForEvent('page',{predicate:isDesk,timeout:1500}).catch(()=>null);
    if (!page) page = ctx.pages().find(isDesk);
    if (!page) {
      page = await ctx.newPage();
      await page.goto(home,{timeout:10000});
    }
    // Narrow layouts hide the mode caption, but keep the import button visible.
    await page.locator('#mode').filter({hasText:'扩展版'}).waitFor({state:'attached', timeout:8000});
    await page.locator('#paste').waitFor({state:'visible',timeout:3000});
    if (ctx.pages().some(p=>/^https?:/.test(p.url()))) throw Error('出现非本地页面。');
    await page.bringToFront();
    if (!test) await ctx.setOffline(false);
    return {ctx,page};
  } catch {
    // Only the fresh context owned by this invocation can be closed here.
    await ctx.close().catch(()=>{});
    throw Error('未能安全打开本地采购台。请确认已完整解压，Edge 允许加载该扩展，专窗没有恢复其他站点。');
  }
}

async function launchDesk() {
  return start(false);
}
module.exports = {launchDesk};

async function main() {
  const args = process.argv.slice(2);
  if (args.length===1 && args[0]==='--self-test') {
    const {ctx} = await start(true);
    await ctx.close();
    console.log('PASS · 独立管道、临时配置、离线扩展首页，未访问购物网站。');
    return;
  }
  if (args.length) throw Error('用法为 node cdp.cjs 或 node cdp.cjs --self-test');
  const {ctx} = await launchDesk();
  console.log('采购专窗已打开。请保持本窗口运行，用完后正常关闭采购专窗。');
  await once(ctx,'close');
}
if (require.main===module) main().catch(e=>{console.error(e.message);process.exitCode=1;});
