/* ===== 电影站共享脚本：登录态、请求封装、顶栏、格式化 ===== */

const SITE = { me: null };

/** 统一请求：带 cookie；401 直接回登录页，其余错误抛给调用方。 */
async function siteApi(url, options = {}) {
  const init = { credentials: 'include', headers: {}, method: options.method || 'GET' };
  if (options.body !== undefined) {
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(options.body);
  }
  let res;
  try {
    res = await fetch(url, init);
  } catch (e) {
    throw new Error('网络异常，请稍后重试');
  }
  let body = null;
  try { body = await res.json(); } catch (e) { /* 非 JSON */ }
  if (res.status === 401) {
    location.replace('../admin/login.html');
    throw new Error('请先登录');
  }
  if (!body || body.code !== 200) {
    const err = new Error((body && body.message) || '请求失败（HTTP ' + res.status + '）');
    err.code = body ? body.code : res.status;
    err.data = body ? body.data : null;
    throw err;
  }
  return body.data;
}

/** 取当前登录态；免登录预览（AUTH_DISABLED）时按游客处理，不跳登录页。 */
async function bootstrap() {
  let me;
  try {
    const conf = await siteApi('../api/config');
    if (conf && conf.authDisabled) {
      // 服务端已放开前台读接口：不走 /me（未登录会 401 跳转），直接按游客渲染
      me = { role: null, admin: false, guest: true };
    } else {
      me = await siteApi('../api/admin/auth/me');
    }
  } catch (e) {
    return null;
  }
  SITE.me = me;
  // 管理员才显示「后台管理」入口
  document.querySelectorAll('[data-admin-only]').forEach((el) => { el.hidden = !me.admin; });
  const out = document.getElementById('btn-logout');
  if (out) {
    if (me.guest) {
      // 游客没有会话，退出按钮无意义（截图时也让侧栏更干净）
      out.hidden = true;
      return me;
    }
    out.addEventListener('click', async () => {
      try { await siteApi('../api/admin/auth/logout', { method: 'POST', body: {} }); } catch (e) { /* 忽略 */ }
      location.replace('../admin/login.html');
    });
  }
  return me;
}

/** 顶栏搜索：回车带着 keyword 回列表页（保留其余筛选）。 */
function bindSearch() {
  const input = document.getElementById('q');
  if (!input) return;
  const params = new URLSearchParams(location.search);
  const keyword = params.get('keyword') || '';
  if (keyword) input.value = keyword;
  input.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter') return;
    const value = input.value.trim();
    const next = new URLSearchParams(location.search);
    if (value) next.set('keyword', value); else next.delete('keyword');
    next.delete('page');
    const query = next.toString();
    location.href = 'index.html' + (query ? '?' + query : '');
  });
}

/** HTML 转义。 */
function esc(value) {
  return String(value == null ? '' : value)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

/** 千分位数字。 */
function num(value) {
  return Number(value || 0).toLocaleString('zh-CN');
}

/** 评分：0 或缺失显示空。 */
function score(value) {
  const n = Number(value || 0);
  return n > 0 ? n.toFixed(1) : '';
}

/** 年份：采集源里混进了 20259、2914 这类脏值，超出合理区间一律不显示。 */
function yearOf(value) {
  const n = Number(value || 0);
  return n >= 1900 && n <= 2100 ? String(n) : '';
}

/** ISO 时间 -> YYYY-MM-DD。 */
function day(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  if (isNaN(d.getTime())) return '';
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** 海报图：加 no-referrer 绕过图源防盗链，失败时退化为占位块。 */
function poster(url) {
  if (!url) return '<div class="ph">暂无封面</div>';
  return `<img src="${esc(url)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="posterFail(this)" />`;
}

/** 图片加载失败：隐藏 img，补一个占位块。 */
function posterFail(img) {
  img.style.display = 'none';
  const box = img.parentNode;
  if (box && !box.querySelector('.ph')) {
    const ph = document.createElement('div');
    ph.className = 'ph';
    ph.textContent = '暂无封面';
    box.appendChild(ph);
  }
}
