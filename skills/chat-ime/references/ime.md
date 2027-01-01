# 自有网页聊天框接入

在自有应用初始化时加载 scripts/chat-ime.js。每个会话组件绑定一次，换页时 dispose。使用浏览器 [CompositionEvent 和 InputEvent](https://www.w3.org/TR/uievents/) 接收系统输入法组词、上屏与文本变化。不要绑定全局键盘、记录用户按键、替换系统输入法或向第三方网页注入代码。用无自动提交的纯文本框，发送按钮类型用 button。组词期间不要触发提交。外部应用仍通过其可见聊天输入框操作。

```js
const bridge = bindChatIME(messageBox, {
  readPeer: () => currentConversation.id,
  deliver: async ({peer, text, requestId}) => {
    // 宿主自行实现这两个函数。必须把消息交给指定会话，不能使用可能变化的当前焦点。
    await sendToConversation(peer, text, requestId)
    return await matchNewOutgoingMessage(peer, text, requestId)
  }
})
// 写草稿或检查已经手输的完整正文，显示返回值供复核。
const preview = bridge.stage(targetPeer, approvedText)
// 分开执行，仅在明确授权后调用，指令标识由宿主为每次真实指令分配。
const receipt = await bridge.sendOnce(preview, {authorized: permissionForThisMessage, requestId})
```

- readPeer 必须返回当前会话唯一字符串。界面重建时先销毁旧绑定。中文选词上屏后重新核对草稿。组件不监听回车发送，避免与选词键冲突。原始换行用 LF。
- deliver 在调用时把目标绑定到 peer。接收方应用已有消息接口的适配器负责单次发送和查询新的本人发件，需返回 peer、text、requestId、outgoing、seenInHistory、failed。不要把输入框消失或请求成功当作历史记录。用户说“拟稿”时不能调用 sendOnce。
- recorded 表示核对到新发件，不能推断已读。unknown 表示待核验，应只查历史。抛错表示送出前条件不符。组件不代替宿主清空或覆盖草稿。
- 同一绑定内指令标识只可使用一次。关闭页面、切换会话或重新绑定后，宿主仍须通过原会话历史及其幂等记录核实，不因超时重发。模块不自带在线通道，不读取系统输入法候选词。
