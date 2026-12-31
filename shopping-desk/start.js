// No persistent content scripts. Open the desk only from the toolbar or its dedicated launcher.
const home = chrome.runtime.getURL("index.html");
async function openDesk(){
  const [tab]=await chrome.tabs.query({url:home});
  if(tab){await chrome.tabs.update(tab.id,{active:true});await chrome.windows.update(tab.windowId,{focused:true})}
  else await chrome.tabs.create({url:home});
}
chrome.action.onClicked.addListener(openDesk);
chrome.runtime.onInstalled.addListener(e=>{if(e.reason==='install')openDesk()});
chrome.runtime.onStartup.addListener(async()=>{if((await fetch(chrome.runtime.getURL("launch.json")).then(r=>r.json()).catch(()=>({}))).autoOpen)openDesk()});
