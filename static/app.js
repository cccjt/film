/* ===== 迷你后台共享脚本：请求封装 / Toast / 确认框 / 格式化 ===== */

/** 统一请求：带 cookie，校验 {code,message,data} 协议；401 回登录页。 */
async function api(url, options = {}) {
  const init = { credentials: 'include', headers: {} };
  if (options.body !== undefined) init.headers['Content-Type'] = 'application/json';
  init.method = options.method || 'GET';
  if (options.body !== undefined) init.body = JSON.stringify(options.body);
  const res = await fetch(url, init);
  let body = null;
  try { body = await res.json(); } catch (e) { /* 非 JSON 响应 */ }
  if (res.status === 401) {
    // 登录页上的 401 是「密码错误」，交给调用方按 code/data 处理；
    // 其余页面（后台页）的 401 视为会话过期，跳登录页
    if (!location.pathname.endsWith('login.html')) {
      location.href = 'login.html';
      throw new Error('登录已过期');
    }
  }
  if (res.status === 403) {
    // 普通用户访问后台接口：没有管理员权限，回电影站
    location.href = '../site/index.html';
    throw new Error((body && body.message) || '需要管理员权限');
  }
  if (!body || body.code !== 200) {
    const err = new Error((body && body.message) || '请求失败（HTTP ' + res.status + '）');
    err.code = body ? body.code : res.status;
    err.data = body ? body.data : null;
    throw err;
  }
  return body.data;
}

/** 轻提示。 */
function toast(message, type = 'info', duration = 2600) {
  let wrap = document.getElementById('toast-wrap');
  if (!wrap) {
    wrap = document.createElement('div');
    wrap.id = 'toast-wrap';
    document.body.appendChild(wrap);
  }
  const el = document.createElement('div');
  el.className = 'toast' + (type && type !== 'info' ? ' ' + type : '');
  el.textContent = message;
  wrap.appendChild(el);
  setTimeout(() => el.remove(), duration);
}

/** 确认框：Promise<boolean>。 */
function confirmDialog(message, title = '确认操作') {
  return new Promise((resolve) => {
    const mask = document.createElement('div');
    mask.className = 'mask';
    mask.innerHTML = `
      <div class="dialog" style="max-width:420px">
        <div class="dialog-head"><span>${escapeHtml(title)}</span></div>
        <div class="dialog-body" style="color:var(--text-2)">${escapeHtml(message)}</div>
        <div class="dialog-foot">
          <button class="btn" data-act="cancel">取消</button>
          <button class="btn primary" data-act="ok">确定</button>
        </div>
      </div>`;
    document.body.appendChild(mask);
    mask.addEventListener('click', (e) => {
      const act = e.target.closest('[data-act]') ? e.target.closest('[data-act]').dataset.act : null;
      if (act === 'cancel' || e.target === mask) { mask.remove(); resolve(false); }
      if (act === 'ok') { mask.remove(); resolve(true); }
    });
  });
}

/** HTML 转义。 */
function escapeHtml(value) {
  return String(value == null ? '' : value)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

/** ISO 时间 -> 'YYYY-MM-DD HH:mm'（空值返回 -）。 */
function fmtTime(iso) {
  if (!iso) return '-';
  const d = new Date(iso);
  if (isNaN(d.getTime())) return '-';
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** 数组 -> ' / ' 连接。 */
function fmtList(arr) {
  return Array.isArray(arr) && arr.length ? arr.join(' / ') : '-';
}

/** 数字千分位。 */
function fmtNum(n) {
  return Number(n || 0).toLocaleString('zh-CN');
}

/** 当前页导航高亮。 */
function markNav(key) {
  document.querySelectorAll('.nav a[data-key]').forEach((a) => {
    a.classList.toggle('active', a.dataset.key === key);
  });
}

/** 退出登录。 */
async function logout() {
  if (!(await confirmDialog('确定退出登录？', '退出登录'))) return;
  try { await api('../api/admin/auth/logout', { method: 'POST', body: {} }); } catch (e) { /* 忽略 */ }
  location.href = 'login.html';
}

/** 侧边栏骨架（各页面复用）。 */
function renderLayout(key, title, desc, contentHtml) {
  document.body.innerHTML = `
    <div class="layout">
      <aside class="sidebar">
        <div class="brand"><span class="dot">影</span>电影后台</div>
        <nav class="nav">
          <a href="index.html" data-key="dashboard">仪表盘</a>
          <a href="videos.html" data-key="videos">影片管理</a>
          <a href="categories.html" data-key="categories">分类管理</a>
          <a href="collectors.html" data-key="collectors">采集站管理</a>
        </nav>
        <div class="footer">
          <a class="to-site" href="../site/index.html">← 返回电影站</a>
          <button id="btn-logout">退出登录</button>
        </div>
      </aside>
      <main class="main">
        <div class="page-title">${escapeHtml(title)}</div>
        <div class="page-desc">${escapeHtml(desc)}</div>
        ${contentHtml}
      </main>
    </div>`;
  markNav(key);
  document.getElementById('btn-logout').addEventListener('click', logout);
}
