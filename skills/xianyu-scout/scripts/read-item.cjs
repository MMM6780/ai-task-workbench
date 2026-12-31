// node read-item.cjs <商品ID> ...   (Playwright + Edge or Chromium)
'use strict';

function inspectItem(id) {
  const unknown = reason => ({ status: '未知', priceCny: null, reason });
  const u = new URL(location.href);
  if (u.origin !== 'https://h5.m.goofish.com' || u.pathname !== '/item' ||
      u.searchParams.get('id') !== id) return unknown('跳转到其他页面');
  const root = document.querySelector('[class*="normal--descCollpaseContainer--"]');
  const gate = /安全验证|请完成验证|操作过于频繁|滑动验证|扫码登录|请先登录|登录后查看/;
  const body = document.body.innerText;
  if (gate.test(body) || (!root && /APP内打开/i.test(body)) ||
      document.querySelector('iframe[src*="captcha"],iframe[src*="passport.goofish"]'))
    return unknown('需登录、验证或使用 App');
  if (!root || !/闲鱼.*详情/.test(document.title)) return unknown('未识别商品详情');

  const text = root.innerText.split(/猜你喜欢|相关推荐|相似宝贝|为你推荐/)[0].replace(/\s+/g, ' ').trim().slice(0, 3000);
  const price = root.querySelector('[class*="priceMod--priceTextWrap--"]')?.innerText || '';
  const priceCny = price.replace(/[\s,]/g, '').match(/[¥￥](\d+(?:\.\d+)?)(?![\d.万千])/u)?.[1] || null;
  const bar = root.querySelector('[class*="actionBar--actionBarRight--"]');
  const actions = new Set();
  if (bar) for (const node of [bar, ...bar.querySelectorAll('*')]) {
    const label = node.innerText?.trim();
    if (!/^(已卖出|已售出|已拍下|已被拍下|交易中|已下架|已售罄|立即购买|马上抢|立即抢购)$/.test(label)) continue;
    if (!node.checkVisibility({opacityProperty: true, visibilityProperty: true})) continue;
    const r = node.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
    if (r.width && r.height && y > innerHeight / 2 && node.contains(document.elementFromPoint(x, y))) actions.add(label);
  }
  const action = actions.size === 1 ? [...actions][0] : null;
  const status = !action ? '未知' : /购买|抢/.test(action) ? '显示购买入口' : action;
  return { status, action, priceCny, text };
}

async function main(ids) {
  if (!ids.length || ids.some(id => !/^\d+$/.test(id))) throw Error('请传入一个或多个纯数字商品 ID，用空格分隔。');
  const { chromium } = require(require.resolve('playwright', { paths: [process.cwd(), __dirname] }));
  const browser = await chromium.launch({ headless: true, channel: 'msedge' })
    .catch(() => chromium.launch({ headless: true }));
  try {
    const page = await browser.newPage({ viewport: { width: 412, height: 840 }, isMobile: true, hasTouch: true, locale: 'zh-CN' });
    const cdp = await page.context().newCDPSession(page);
    await cdp.send('Network.enable');
    await cdp.send('Network.setCacheDisabled', { cacheDisabled: true });
    for (const id of new Set(ids)) {
      const url = 'https://h5.m.goofish.com/item?id=' + id;
      let result;
      try {
        const response = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 15000 });
        if (!response?.ok()) throw Error('HTTP');
        await page.waitForTimeout(3200);
        result = await page.evaluate(inspectItem, id);
      } catch {
        result = { status: '未知', priceCny: null, reason: '页面读取失败' };
      }
      console.log(JSON.stringify({ id, url, checkedAt: new Date().toISOString(), ...result }));
      if (result.reason) { process.exitCode = 2; break; }
    }
  } finally { await browser.close(); }
}

module.exports = inspectItem;
if (require.main === module) main(process.argv.slice(2)).catch(e => {
  console.error(e.message.split('\n')[0]);
  process.exitCode = 1;
});
