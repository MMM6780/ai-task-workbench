# 已登录网页的单条代发

使用宿主提供的浏览器工具，遵循对应的浏览器及权限规则。以下代码片段只在宿主的 CUA 会话内使用。示例中的 tab 是已选中的聊天页，recipient 来自已确认的店名，body 是用户授权的完整消息。不要把示例值发给真实对象。

1. 拼多多从已核实的商品页记录店名、商品编号和款式。由“客服”进入对话。页面跳转后检查标签标题或聊天抬头、会话和输入框。若标题是通用名，另找能核实对方身份的界面证据。只有一个目标时才继续。检查聊天记录中是否已经存在本次的发件，包括刚才失败或超时的尝试。已找到本次同文发件时，在填框前就停止并返回原状态。未发送的不同草稿不得清空。没有必要发送商品卡片或点击拼单。
2. 浏览器有直接输入能力时，使用当前页返回的 Playwright 接口。以下示例仅用于已匹配的拼多多网页普通文本输入框，检查发现不同时先重新读页面。不要用终端执行这些片段。只读查看草稿和输入状态，不要把可执行逻辑塞进第三方页面。

```js
const field = tab.playwright.getByRole('textbox')
const peerOK = async () => (await tab.title())?.trim() === recipient
const box = async () => field.evaluate(e => ({
  plain: e.tagName === 'TEXTAREA' || (e.tagName === 'INPUT' && ['text','search'].includes(e.type)),
  value: e.value, busy: e.disabled || e.readOnly
}))
if (!body.trim() || !(await peerOK()) || await field.count() !== 1) throw Error('目标不唯一或正文为空')
const old = await box()
if (!old.plain || old.busy || (old.value && old.value !== body)) throw Error('输入框不可用或已有其他草稿')
if (!old.value) await field.fill(body)
nodeRepl.write([await tab.title(), await box(), (await tab.playwright.domSnapshot()).slice(-500)])
```

3. 阅读上一步界面，核实店名、正文、未选词、无意外附件，且无同次重复消息。只填草稿到此结束。获得用户明确发送授权后，单独一步执行下列动作。发送按钮以当前页面的文字和唯一性为准。发送后不要用回车补发。

```js
const send = tab.playwright.getByText('发送', {exact:true})
const now = await box()
if (!now.plain || now.busy || now.value !== body || !(await peerOK()) ||
    await send.count() !== 1 || !(await send.isVisible()) || !(await send.isEnabled())) throw Error('目标、正文或按钮异常')
await send.click({timeoutMs:5000})
nodeRepl.write((await tab.playwright.domSnapshot()).slice(-780))
```

4. 核对发件方向、正文、送达提示和错误标记。片段截断或有歧义时，只读补看对应消息及相邻状态或截图。仅框清空或接口返回成功不足以证明已发。缺少明确结果时先只读查原聊天记录，绝不因未读、登录页、页面异常或机器人提示再次点击。无法发送时告诉用户原因。遇到登录验证由用户接管。
