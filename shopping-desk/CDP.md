# 可选的 CDP 采购专窗

平时直接双击 `Start-Windows.cmd` 即可。需要在已授权的脚本中控制自己的采购台时，用 `Start-CDP.cmd` 打开 Edge。两个入口共用采购台独立配置，请先保存工作并关闭其他采购专窗，再切换入口。不会接管日常浏览器。

需要 Windows、Edge、Node.js 20 或更高版本和 Playwright。已能通过 Node.js 加载 Playwright 时，可直接启动。开发者也可在扩展目录外安装依赖。在 PowerShell 中执行以下命令。

```powershell
npm install --prefix "$env:LOCALAPPDATA\ShoppingDesk\Tools" playwright
```

启动脚本自动查找上述目录。遇到加载失败时请检查依赖、浏览器策略和专窗是否已占用。启动器不关闭已存在的用户窗口。

## 开发者用法

在本目录下运行 `node cdp.cjs --self-test` 会通过临时配置离线验证扩展首页，不使用采购账号。普通启动只打开本地采购台，不登录购物平台或加购。

```js
const {launchDesk} = require('./cdp.cjs');
async function openDesk() {
  const {ctx, page} = await launchDesk();
  console.log(await page.title());
  return {ctx, page};
}
```

控制程序通过 Playwright 使用 Chromium 的进程间管道。由发起启动的程序在同一进程中使用返回的上下文和页面，不开放网络调试端口。其他进程无法通过端口追加连接。将代码交给助手前确认它只操作获授权的采购页面，不导出登录资料，结算和支付仍由本人在官方页面完成。
