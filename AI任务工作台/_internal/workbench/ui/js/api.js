// HTTP 请求封装：统一 JSON、错误处理与 401 登录回调
let _onUnauthorized = () => {};
export function setUnauthorizedHandler(fn){ _onUnauthorized = fn; }
export async function api(method, path, body){
  const opt = { method, headers: {} };
  if(body !== undefined){ opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
  const res = await fetch(path, opt);
  const data = await res.json().catch(() => ({ok:false, error:"响应不是 JSON"}));
  if(res.status === 401 && !path.startsWith("/api/auth/")){ _onUnauthorized(); }
  if(!res.ok || data.ok === false) throw new Error(data.error || `请求失败（${res.status}）`);
  return data;
}
