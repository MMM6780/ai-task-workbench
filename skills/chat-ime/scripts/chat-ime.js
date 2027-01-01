'use strict';
// For a host-owned input only. No global keyboard hooks, network, or storage.
(function (root, factory) {
  if (typeof module !== 'undefined' && module.exports) module.exports = factory;
  else root.bindChatIME = factory;
})(globalThis, function bindChatIME(field, {readPeer, deliver}) {
  if (!field || !(field.tagName === 'TEXTAREA' ||
      (field.tagName === 'INPUT' && field.type === 'text')) ||
      typeof readPeer !== 'function' || typeof deliver !== 'function')
    throw new TypeError('需要纯文本框、会话标识读取函数和发送适配器');
  const locks = new Set();
  const events = [];
  let composing = false, disposed = false, busy = false, version = 0, ticket = null;
  const invalidate = () => { version++; ticket = null; };
  function on(kind, f) {
    events.push([kind, f]);
    field.addEventListener(kind, f);
  }
  on('compositionstart', () => { composing = true; invalidate(); });
  on('compositionend', () => { composing = false; invalidate(); });
  on('input', e => { if (e.isComposing) composing = true; invalidate(); });
  on('keydown', e => { if (e.isComposing || e.keyCode === 229) invalidate(); });
  const fail = why => { throw new Error(why); };
  function ready(peer) {
    if (disposed || !field.isConnected || field.readOnly || field.disabled) fail('输入框已失效');
    if (busy || composing) fail('正在发送或组词');
    if (typeof peer !== 'string' || !peer.trim() || readPeer() !== peer) fail('收件人不匹配');
  }
  function stage(peer, text) {
    ready(peer);
    if (typeof text !== 'string' || !text.trim()) fail('正文为空');
    if (/\r/.test(text) || (field.tagName === 'INPUT' && /\n/.test(text))) fail('换行格式不适用');
    if (field.maxLength >= 0 && text.length > field.maxLength) fail('超出输入框限长');
    if (field.value && field.value !== text) fail('已有不同的草稿');
    if (field.value !== text) {
      field.setRangeText(text, 0, 0, 'end');
      const Input = field.ownerDocument.defaultView.InputEvent;
      field.dispatchEvent(new Input('input', {bubbles:true, inputType:'insertText', data:text}));
    }
    ready(peer);
    if (field.value !== text) fail('输入后正文已改变');
    ticket = Object.freeze({peer, text, version});
    return ticket;
  }
  async function sendOnce(preview, {authorized = false, requestId} = {}) {
    if (authorized !== true) fail('尚未授权发送');
    if (typeof requestId !== 'string' || !requestId.trim() || locks.has(requestId))
      fail('指令标识缺失或已使用');
    if (!ticket || ticket !== preview || version !== preview.version) fail('须重新核对草稿');
    ready(preview.peer);
    if (field.value !== preview.text) fail('正文不符');
    // Consume this user instruction BEFORE calling out, even if delivery times out.
    locks.add(requestId); busy = true; invalidate();
    try {
      const result = await deliver({peer:preview.peer, text:preview.text, requestId});
      const verified = !disposed && readPeer() === preview.peer &&
        result?.peer === preview.peer && result?.requestId === requestId &&
        result?.text === preview.text && result?.outgoing === true &&
        result?.failed !== true && result?.seenInHistory === true;
      return {state: verified ? 'recorded' : 'unknown'};
    } catch { return {state:'unknown'}; }
    finally { busy = false; }
  }
  function dispose() {
    disposed = true; invalidate();
    for (const [k, f] of events) field.removeEventListener(k, f);
  }
  return Object.freeze({stage, sendOnce, dispose, get composing(){return composing;}});
});
