/* ===== 电影站主逻辑：列表页 + 播放层 =====
   对齐原 Nuxt 版 app/pages/member/video/index.vue 与 MoviePlayer.vue：
   - 首页无限滚动；带任何筛选/关键词时改用页码分页（pageSize 36）
   - 播放是覆盖层（?play=<id>），关闭后回到原列表位置
   - 播放进度存 localStorage（movie_progress_<id>），5 秒节流
   - 播放历史同样只存 localStorage（movie_history），不上报服务端 */

(function () {
  'use strict';

  const PAGE_SIZE = 36;
  const THEME_KEY = 'movie_theme_light';
  const HISTORY_KEY = 'movie_history';
  const HISTORY_MAX = 60;
  const FAV_KEY = 'movie_favorites';
  const FAV_MAX = 100;
  // 播放页左右两个拖动栏的宽度：只存浏览器本地，下次打开自动恢复
  const PANEL_WIDTH_KEY = 'movie_player_panel_width';
  const DETAIL_WIDTH_KEY = 'movie_player_detail_width';
  const PANEL_WIDTH_DEFAULT = 400;
  const DETAIL_WIDTH_DEFAULT = 300;
  const SITE_TITLE = '高分电影 - 海量影视资源免费在线观看';
  // 热搜兜底：接口拿不到数据时才用（正常按库内高分片名生成）
  const FALLBACK_HOT = ['庆余年2', '狂飙', '繁花', '三体', '漫长的季节', '墨雨云间', '与凤行', '玫瑰的故事'];

  const LANGUAGES = [
    { label: '全部', value: '' },
    { label: '国语', value: '国语' },
    { label: '英语', value: '英语' },
    { label: '粤语', value: '粤语' },
    { label: '闽南语', value: '闽南语' },
    { label: '韩语', value: '韩语' },
    { label: '日语', value: '日语' },
    { label: '其它', value: '其它' },
  ];

  const SORTS = [
    { label: '时间排序', value: '' },
    { label: '评分排序', value: 'rating' },
    { label: '更新时间', value: 'updateTime' },
  ];

  /** 侧边栏图标映射（同 MovieShell.categoryIconMap） */
  const CATEGORY_ICON = {
    电影: 'filmstrip',
    电视剧: 'television-classic',
    动漫: 'animation',
    综艺: 'microphone-variant',
    其他: 'dots-horizontal',
    短剧: 'video-vintage',
  };

  const $ = function (id) { return document.getElementById(id); };

  const el = {
    app: $('app'),
    content: $('content'),
    sidebar: $('sidebar-nav'),
    hot: $('hot-search'),
    input: $('q'),
    searchClear: $('btn-search-clear'),
    filters: $('filters'),
    stateBox: $('state-box'),
    grid: $('grid'),
    hint: $('list-hint'),
    pager: $('pager'),
    backTop: $('btn-top'),
    overlay: $('player-overlay'),
    nowTitle: $('now-title'),
    nowLine: $('now-line'),
    placeholder: $('play-placeholder'),
    loadingMask: $('play-loading'),
    progress: $('progress-fill'),
    epHead: $('ep-head'),
    tabsBar: $('ep-tabs-bar'),
    epTabs: $('ep-tabs'),
    epTabsPrev: $('ep-tabs-prev'),
    epTabsNext: $('ep-tabs-next'),
    epGrid: $('ep-grid'),
    detail: $('detail-box'),
    related: $('related'),
    relatedGrid: $('related-grid'),
    // 手机端分类抽屉
    navToggle: $('btn-nav'),
    navMask: $('nav-mask'),
    navClose: $('btn-nav-close'),
    // 顶栏播放历史/收藏（都只存本地）
    btnFav: $('btn-fav'),
    favPanel: $('fav-panel'),
    favList: $('fav-list'),
    favEmpty: $('fav-empty'),
    btnHistory: $('btn-history'),
    historyPanel: $('history-panel'),
    historyList: $('history-list'),
    historyEmpty: $('history-empty'),
    btnHistoryClear: $('btn-history-clear'),
    // 播放页：左侧详情栏、播放地址行
    playRow: $('play-row'),
    stageRow: $('stage-row'),
    episodes: $('episodes'),
    detailCol: $('detail-col'),
    detailGrip: $('detail-grip'),
    playUrl: $('play-url'),
    playUrlText: $('play-url-text'),
    btnCopyUrl: $('btn-copy-url'),
    btnOpenUrl: $('btn-open-url'),
  };

  /** 管理员判定：SITE.me 由 site.js#bootstrap 写入（登录后才有） */
  function isAdmin() {
    return Boolean(typeof SITE !== 'undefined' && SITE && SITE.me && SITE.me.admin);
  }

  /** 手机端分类抽屉开合：只切 .app 上的类名，样式与动画全交给 CSS。 */
  function setNav(open) {
    el.app.classList.toggle('nav-open', Boolean(open));
  }

  function navOpen() {
    return el.app.classList.contains('nav-open');
  }

  const state = {
    categories: [],
    videos: [],
    loading: false,
    loadError: '',
    page: 1,
    total: 0,
    hasMore: true,
    requestId: 0,
    listKey: '',
    statsCategory: null,
    scrollTop: 0,
    // 播放层
    playId: '',
    detailId: 0,
    video: null,
    sources: [],
    currentSource: '',
    episodes: [],
    currentEpisode: '',
    currentEpisodeName: '',
    pendingSeek: 0,
    seconds: 0,
    duration: 0,
    lastSave: 0,
    // 删除中标记：防止连点重复发请求
    removing: false,
    // 影片已失效时置位：关闭播放页写进度时别再把它写回历史
    skipHistoryOnce: false,
    // 播放器脚本按需加载中
    playerLoading: false,
    currentUrl: '',
    listWindow: null,
    detailSide: false,     // 详情是否在左侧栏
    detailWidth: 300,
  };

  let dp = null;
  let hls = null;
  let playerLoadId = 0;
  let lineWatcher = null; // 观察 DPlayer 控件栏显隐，驱动底部细进度条
  // 搜索前的列表快照：点搜索框的清除按钮时原样还原（URL、列表、滚动位置）
  let searchReturn = null;
  // 本地历史/收藏的 id -> 条目映射，供卡片进度条与收藏角标快速查询
  let historyMap = {};
  let favMap = {};
  // 播放页两栏记住的宽度（0 表示详情栏收起）
  let panelWidthPref = PANEL_WIDTH_DEFAULT;
  let detailWidthPref = DETAIL_WIDTH_DEFAULT;

  function readSize(key, fallback) {
    try {
      const raw = localStorage.getItem(key);
      if (raw === null || raw === '') return fallback;
      const value = Number(raw);
      return Number.isFinite(value) && value >= 0 ? value : fallback;
    } catch (e) { return fallback; }
  }

  function saveSize(key, value) {
    try { localStorage.setItem(key, String(Math.round(value))); } catch (e) { /* 隐私模式忽略 */ }
  }

  function loadPlaySizePrefs() {
    panelWidthPref = readSize(PANEL_WIDTH_KEY, PANEL_WIDTH_DEFAULT);
    detailWidthPref = readSize(DETAIL_WIDTH_KEY, DETAIL_WIDTH_DEFAULT);
  }

  // ===== URL / 路由 =====
  function qp() { return new URLSearchParams(location.search); }
  function param(key) { return qp().get(key) || ''; }

  function currentCategory() { return param('category'); }

  /** 是否使用页码分页（首页走无限滚动，其余筛选结果走分页） */
  function isPaginated() {
    return Boolean(param('category') || param('typeName') || param('language') || param('sort') || param('keyword'));
  }

  function requestedPage() {
    const page = Number(param('page'));
    return isPaginated() && Number.isSafeInteger(page) && page > 0 ? page : 1;
  }

  /** 改动查询参数并重渲染；传空字符串/undefined 表示删除该参数 */
  function go(patch) {
    const next = qp();
    Object.keys(patch).forEach(function (key) {
      const value = patch[key];
      if (value === undefined || value === null || value === '') next.delete(key);
      else next.set(key, String(value));
    });
    const search = next.toString();
    history.pushState(null, '', location.pathname + (search ? '?' + search : ''));
    render();
  }

  /** 打开播放页：从列表进入压一条记录；播放中换片只替换当前记录。 */
  function openPlay(id) {
    const next = qp();
    const replacing = Boolean(next.get('play'));
    next.set('play', String(id));
    const search = next.toString();
    const url = location.pathname + (search ? '?' + search : '');
    // 打上 play 标记，关闭时据此判断能否直接回退，避免在历史里多压一条空记录。
    // 播放中换片只替换当前记录，并保留原来的 state（直接带 ?play 打开的页面回不到上一条）
    if (replacing) history.replaceState(history.state, '', url);
    else history.pushState({ play: String(id) }, '', url);
    render();
  }

  /** 关闭播放页：从列表点进来的回退掉那条记录；直接带 ?play 打开的则就地去掉参数。 */
  function closePlay() {
    if (history.state && history.state.play) {
      history.back();
      return;
    }
    const next = qp();
    next.delete('play');
    const search = next.toString();
    history.replaceState(null, '', location.pathname + (search ? '?' + search : ''));
    render();
  }

  /** 筛选条件变化（清页码；切分类时清子分类） */
  function updateFilter(key, value) {
    const patch = { page: '' };
    patch[key] = value || '';
    if (key === 'category') patch.typeName = '';
    go(patch);
  }

  function childrenOf(category) {
    if (!category) return [];
    const parent = state.categories.find(function (item) { return item.type_name === category; });
    return (parent && parent.children) || [];
  }

  // ===== 渲染：侧边栏 / 搜索栏 =====
  function renderSidebar() {
    const active = currentCategory();
    const items = [{ name: '', label: '首页', icon: 'home' }].concat(
      state.categories
        // 后台同步了但库里一部片都没有的分类不占位置（count 缺省时照旧显示）
        .filter(function (item) { return item.count === undefined || item.count === null || Number(item.count) > 0; })
        .map(function (item) {
          return { name: item.type_name, label: item.type_name, icon: CATEGORY_ICON[item.type_name] || 'movie-open' };
        }),
    );
    el.sidebar.innerHTML = items
      .map(function (item) {
        const cls = 'sidebar-item' + ((item.name || '') === (active || '') ? ' active' : '');
        return (
          '<button type="button" class="' + cls + '" data-category="' + esc(item.name) + '">' +
          icon(item.icon, 18) + '<span>' + esc(item.label) + '</span></button>'
        );
      })
      .join('');
  }

  function renderHotSearch(titles) {
    const list = (titles && titles.length ? titles : FALLBACK_HOT).slice(0, 4);
    el.hot.innerHTML = '<span class="hot-label">热搜:</span>' +
      list
        .map(function (tag) {
          return '<button type="button" class="hot-tag" data-tag="' + esc(tag) + '" title="' + esc(tag) + '">' + esc(tag) + '</button>';
        })
        .join('');
  }

  /** 热搜改成库内真实片名（按评分取前几部），避免点进去是空结果 */
  async function fetchHotSearch() {
    let titles = [];
    try {
      const data = await siteApi('../api/videos?sort=rating&pageSize=8');
      titles = ((data && data.list) || []).map(function (item) { return item.title; }).filter(Boolean);
    } catch (e) {
      titles = [];
    }
    renderHotSearch(titles);
  }

  /** 搜索框清除按钮：输入框有内容（手动输入或 URL 带 keyword）时显示。 */
  function syncSearchClear() {
    if (!el.searchClear) return;
    el.searchClear.hidden = el.input.value.length === 0;
  }

  function syncSearchInput() {
    const keyword = param('keyword');
    if (document.activeElement !== el.input) el.input.value = keyword;
    syncSearchClear();
  }

  /** 搜索前记下当前列表与滚动位置：清除搜索时按这份快照还原。 */
  function rememberSearchOrigin() {
    // 已在搜索结果里再次搜索时，保留最初搜索前的快照；从非搜索页开始搜索则覆盖旧快照
    if (param('keyword')) return;
    searchReturn = {
      search: location.search,
      videos: state.videos.slice(),
      total: state.total,
      hasMore: state.hasMore,
      page: state.page,
      listKey: state.listKey,
      scrollTop: el.content.scrollTop,
    };
  }

  function doSearch(keyword) {
    const value = String(keyword || '').trim();
    if (!value) return;
    el.input.value = value;
    syncSearchClear();
    rememberSearchOrigin();
    go({ keyword: value, page: '', play: '' });
  }

  /** 清除搜索：回到搜索前的列表（含 URL、已加载数据和滚动位置）。 */
  function clearSearch() {
    const hadKeyword = Boolean(param('keyword'));
    el.input.value = '';
    syncSearchClear();
    if (!hadKeyword) return;
    const snapshot = searchReturn;
    searchReturn = null;
    if (!snapshot) {
      // 刷新过页面或直接带 keyword 打开：没有快照，只能退回无关键词的第一页
      go({ keyword: '', page: '' });
      return;
    }
    // 丢弃仍在路上的搜索请求，避免它回来后又把快照列表覆盖掉
    state.requestId += 1;
    history.replaceState(null, '', location.pathname + snapshot.search);
    state.videos = snapshot.videos;
    state.total = snapshot.total;
    state.hasMore = snapshot.hasMore;
    state.page = snapshot.page;
    // 快照里没有数据（搜索时首屏还在加载）就强制重新拉一次
    state.listKey = snapshot.videos.length > 0 ? snapshot.listKey : '';
    syncSearchInput();
    render();
    state.scrollTop = snapshot.scrollTop;
    el.content.scrollTop = snapshot.scrollTop;
    el.backTop.hidden = snapshot.scrollTop <= 400;
  }

  // ===== 渲染：筛选区 =====
  function chip(label, value, active, filterKey) {
    const cls = 'chip' + (active ? ' active' : '');
    return '<button type="button" class="' + cls + '" data-filter="' + filterKey + '" data-value="' + esc(value) + '">' + esc(label) + '</button>';
  }

  /** 折叠条上的当前筛选摘要（无筛选时显示「全部」）。 */
  function filterSummaryText() {
    const labels = [];
    const typeName = param('typeName');
    const language = param('language');
    const sort = param('sort');
    if (typeName) labels.push(typeName);
    if (language) labels.push(language);
    if (sort) {
      const item = SORTS.find(function (s) { return s.value === sort; });
      if (item) labels.push(item.label);
    }
    return labels.length ? labels.join(' · ') : '全部';
  }

  function renderFilters() {
    const category = currentCategory();
    const typeName = param('typeName');
    const language = param('language');
    const sort = param('sort');
    const children = childrenOf(category);
    const parts = [];

    if (category && children.length > 0) {
      parts.push(
        '<div class="filter-row"><span class="filter-label">类型</span><div class="chip-group">' +
          chip('全部', '', typeName === '', 'typeName') +
          children.map(function (child) { return chip(child.type_name, child.type_name, typeName === child.type_name, 'typeName'); }).join('') +
        '</div></div>',
      );
    }

    parts.push(
      '<div class="filter-row"><span class="filter-label">语言</span><div class="chip-group">' +
        LANGUAGES.map(function (item) { return chip(item.label, item.value, language === item.value, 'language'); }).join('') +
      '</div></div>',
    );

    parts.push(
      '<div class="filter-row sort-row"><span class="filter-label">排序</span><div class="sort-group">' +
        SORTS.map(function (item) {
          const cls = 'sort-btn' + (sort === item.value ? ' active' : '');
          return '<button type="button" class="' + cls + '" data-filter="sort" data-value="' + esc(item.value) + '">' + esc(item.label) + '</button>';
        }).join('') +
      '</div></div>',
    );

    // 手机端：整块筛选默认收起，只留一条可点开的「筛选」折叠条；
    // 展开状态挂在 #filters 上（重渲染只换 innerHTML，class 不丢，选择筛选后仍保持展开）。
    // 桌面端该折叠条由 CSS 隐藏、panel 始终展开，视觉与改动前一致。
    const open = el.filters.classList.contains('open');
    el.filters.innerHTML =
      '<button type="button" class="filter-toggle" aria-expanded="' + (open ? 'true' : 'false') + '">' +
        '<span class="ft-title">筛选</span>' +
        '<span class="ft-summary">' + esc(filterSummaryText()) + '</span>' +
        '<span class="ft-arrow">' + icon('chevron-up', 16) + '</span>' +
      '</button>' +
      '<div class="filter-panel">' + parts.join('') + '</div>';
  }

  // ===== 渲染：统计 =====
  async function syncStats() {
    const category = currentCategory();
    if (state.statsCategory === category) return;
    state.statsCategory = category;
    try {
      const params = new URLSearchParams();
      if (category) params.set('category', category);
      const data = await siteApi('../api/video-stats' + (params.toString() ? '?' + params.toString() : ''));
      $('stat-total').textContent = num((data && data.total) || 0);
      $('stat-today').textContent = num((data && data.todayUpdate) || 0);
    } catch (e) {
      $('stat-total').textContent = '0';
      $('stat-today').textContent = '0';
    }
  }

  async function fetchCategories() {
    try {
      const data = await siteApi('../api/video-categories/front');
      state.categories = (data && data.list) || [];
    } catch (e) {
      state.categories = [];
    }
    renderSidebar();
    renderFilters();
    // 卡片上的具体类型（如「剧情片」）依赖分类树，分类到达后补渲染一次列表
    state.listWindow = null;
    renderList();
    // 播放页可能先于分类树打开（如 ?play= 直达）：拿到子分类后补渲染类型并刷新推荐
    if (state.video && !el.overlay.hidden) {
      renderPlayerHead();
      renderDetail(state.video);
      state.detailId += 1;
      fetchRelated(state.video, state.playId || state.video.id, state.detailId);
    }
  }
  // ===== 渲染：列表 =====
  function cardHtml(item) {
    const year = yearOf(item.year);
    const fallback = '<div class="card-fallback">' + icon('movie-open-outline', 30) + '</div>';
    // 封面放在兜底图标上层：图挂了就移除自己，露出下面的占位
    const cover = item.coverImage
      ? fallback + '<img src="' + esc(item.coverImage) + '" alt="' + esc(item.title) + '" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()" />'
      : fallback;
    const meta = [];
    if (item.category) meta.push('<span class="card-cat">' + esc(item.category) + '</span>');
    // 一级分类后面跟地区/年份/具体类型，如「大陆/2026/剧情片」
    // 部分影片的 tags 里带一级分类名（如「电影」），这类标签不能再重复显示
    const type = currentTypeOf(item);
    const dims = [item.region, year, type !== item.category ? type : ''].filter(Boolean).join(' / ');
    if (dims) meta.push('<span class="card-dim">' + esc(dims) + '</span>');

    // 管理员才在封面右上角放删除角标。用 <span role="button"> 而不是嵌套 <button>：
    // 整张卡片本身就是一个 <button>，按钮里套按钮是非法结构，浏览器会自行拆分 DOM。
    const del = isAdmin()
      ? '<span class="card-del" role="button" tabindex="-1" data-del="' + esc(item.id) + '" title="删除该影片" aria-label="删除">' +
        icon('delete-outline', 16) + '</span>'
      : '';

    // 收藏角标（本地）：左上角，和右上角的删除角标分开
    const id = String(item.id);
    const faved = Boolean(favMap[id]);
    const fav = '<span class="card-fav' + (faved ? ' on' : '') + '" role="button" tabindex="-1" data-fav="' + esc(id) +
      '" data-fav-title="' + esc(item.title) + '" data-fav-cover="' + esc(item.coverImage || '') +
      '" data-fav-category="' + esc(item.category || '') + '" data-fav-year="' + esc(item.year || '') +
      '" title="' + (faved ? '取消收藏' : '收藏') + '" aria-label="收藏">' +
      icon(faved ? 'bookmark' : 'bookmark-outline', 16) + '</span>';

    // 看过一部分的影片在封面底部显示进度条
    const watched = historyMap[id];
    const watchedPercent = watched ? Math.min(100, Math.max(0, Number(watched.percent) || 0)) : 0;
    const progress = watchedPercent > 0 && watchedPercent < 100
      ? '<div class="card-watch-progress"><div style="width:' + watchedPercent + '%"></div></div>'
      : '';

    return (
      '<button type="button" class="movie-card" data-play="' + esc(item.id) + '" title="' + esc(item.title) + '">' +
        '<div class="card-media">' + cover + fav + del + progress +
          '<div class="card-shade"></div>' +
          '<div class="card-info"><p class="card-title">' + esc(item.title) + '</p>' +
            '<div class="card-meta">' + meta.join('') + '</div>' +
          '</div>' +
        '</div>' +
      '</button>'
    );
  }

  function renderStateBox() {
    if (state.loading && state.videos.length === 0) {
      el.stateBox.hidden = false;
      el.stateBox.className = 'state-box loading';
      el.stateBox.innerHTML = '<span class="spin" style="color:var(--accent);font-size:36px;display:block">' + icon('loading', 36) + '</span>' +
        '<p class="state-text">正在努力为您加载...</p>';
      return;
    }
    if (state.loadError && state.videos.length === 0) {
      el.stateBox.hidden = false;
      el.stateBox.className = 'state-box';
      el.stateBox.innerHTML = '<div class="state-text">' + esc(state.loadError) + '</div>' +
        '<button type="button" class="state-retry" id="btn-retry">重新加载</button>';
      const retry = $('btn-retry');
      if (retry) retry.addEventListener('click', function () { fetchVideos(false); });
      return;
    }
    if (!state.loading && state.videos.length === 0) {
      const keyword = param('keyword');
      el.stateBox.hidden = false;
      el.stateBox.className = 'state-box';
      if (keyword) {
        el.stateBox.innerHTML = '<div class="state-text">没有找到与「' + esc(keyword) + '」相关的内容</div>' +
          '<button type="button" class="state-retry" id="btn-clear-search">清除搜索</button>';
        const clear = $('btn-clear-search');
        if (clear) clear.addEventListener('click', clearSearch);
      } else {
        el.stateBox.innerHTML = '<div class="state-text">暂无视频数据</div>';
      }
      return;
    }
    el.stateBox.hidden = true;
    el.stateBox.innerHTML = '';
  }

  function renderPager() {
    if (!isPaginated() || state.total <= 0) {
      el.pager.innerHTML = '';
      return;
    }
    const pages = Math.max(1, Math.ceil(state.total / PAGE_SIZE));
    const current = Math.min(requestedPage(), pages);
    const buttons = [];
    buttons.push('<button type="button" class="pager-btn" data-page="' + (current - 1) + '"' + (current <= 1 ? ' disabled' : '') + '>‹</button>');
    pagerList(current, pages).forEach(function (item) {
      if (item === '...') { buttons.push('<span class="pager-ellipsis">...</span>'); return; }
      buttons.push('<button type="button" class="pager-btn' + (item === current ? ' active' : '') + '" data-page="' + item + '">' + item + '</button>');
    });
    buttons.push('<button type="button" class="pager-btn" data-page="' + (current + 1) + '"' + (current >= pages ? ' disabled' : '') + '>›</button>');
    el.pager.innerHTML = '<div class="pager-inner"><span class="pager-total">共 ' + num(state.total) + ' 条</span>' + buttons.join('') + '</div>';
  }

  /** 分页页码：当前页居中最多 5 个，两端补首尾与省略号 */
  function pagerList(current, pages) {
    const count = 5;
    if (pages <= count + 2) {
      const all = [];
      for (let i = 1; i <= pages; i++) all.push(i);
      return all;
    }
    let start = current - Math.floor(count / 2);
    let end = start + count - 1;
    if (start < 1) { start = 1; end = count; }
    if (end > pages) { end = pages; start = pages - count + 1; }
    const out = [];
    if (start > 1) { out.push(1); if (start > 2) out.push('...'); }
    for (let i = start; i <= end; i++) out.push(i);
    if (end < pages) { if (end < pages - 1) out.push('...'); out.push(pages); }
    return out;
  }

  // ===== 影片列表：同样只渲染视口附近的行（首页无限滚动会累计到上百条） =====
  const LIST_BUFFER_ROWS = 3;
  let listWindowRaf = 0;

  /**
   * 网格列数与行高：卡片宽高比固定 3:4，行高 = 卡片高度 + 行间距。
   * 还没有渲染出卡片时（首次加载）按列宽反推，避免拿不到行高。
   */
  function gridMetrics(grid) {
    const style = window.getComputedStyle(grid);
    const template = (style.gridTemplateColumns || '').trim();
    const cols = Math.max(1, template ? template.split(/\s+/).length : 1);
    const gap = parseFloat(style.rowGap) || 0;
    const card = grid.querySelector('.movie-card');
    if (card) {
      const rect = card.getBoundingClientRect();
      if (rect.height > 0) return { cols: cols, rowH: rect.height + gap };
    }
    const width = grid.clientWidth || el.content.clientWidth || window.innerWidth;
    const cardW = Math.max(1, (width - gap * (cols - 1)) / cols);
    return { cols: cols, rowH: (cardW * 4) / 3 + gap };
  }

  /**
   * 算出要渲染的区间：列数×行高（卡片固定 3:4）、当前滚动位置、上下缓冲。
   * 返回的 startRow/endRow 同时用来设置 padding，把没渲染的行占位撑住。
   */
  function windowedRange(grid, total, bufferRows) {
    const metrics = gridMetrics(grid);
    const rows = Math.max(1, Math.ceil(total / metrics.cols));
    const boxRect = el.content.getBoundingClientRect();
    const gridRect = grid.getBoundingClientRect();
    // gridTop 取的是 grid 的 border-box 顶部，padding 只是给未渲染的行占位，
    // 虚拟的第 0 行始终从 gridTop 起算，所以这里不能减 paddingTop。
    const gridTop = gridRect.top - boxRect.top + el.content.scrollTop;
    const viewTop = el.content.scrollTop - gridTop;
    const viewBottom = viewTop + el.content.clientHeight;
    let startRow = Math.floor(viewTop / metrics.rowH) - bufferRows;
    let endRow = Math.ceil(viewBottom / metrics.rowH) + bufferRows;
    startRow = Math.max(0, Math.min(startRow, rows - 1));
    endRow = Math.max(startRow + 1, Math.min(endRow, rows));
    return {
      cols: metrics.cols,
      rowH: metrics.rowH,
      rows: rows,
      startRow: startRow,
      endRow: endRow,
      from: startRow * metrics.cols,
      to: Math.min(total, endRow * metrics.cols),
    };
  }

  function renderListWindow() {
    const grid = el.grid;
    if (!grid) return;
    const items = state.videos;
    if (!items.length) {
      grid.innerHTML = '';
      grid.style.paddingTop = '';
      grid.style.paddingBottom = '';
      state.listWindow = null;
      return;
    }
    const range = windowedRange(grid, items.length, LIST_BUFFER_ROWS);
    // 翻页时条数可能一样（每页都是 36），所以缓存键里带上首尾 id，避免沿用上一页的 DOM
    const sig = items.length + '|' + (items[0] && items[0].id) + '|' + (items[items.length - 1] && items[items.length - 1].id);
    const prev = state.listWindow;
    if (prev && prev.from === range.from && prev.to === range.to
      && prev.cols === range.cols && prev.sig === sig) return;
    state.listWindow = { from: range.from, to: range.to, cols: range.cols, sig: sig };
    grid.style.paddingTop = range.startRow * range.rowH + 'px';
    grid.style.paddingBottom = Math.max(0, (range.rows - range.endRow) * range.rowH) + 'px';
    grid.innerHTML = items.slice(range.from, range.to).map(function (item) { return cardHtml(item); }).join('');
  }

  function queueListWindow() {
    if (listWindowRaf) return;
    listWindowRaf = window.requestAnimationFrame(function () {
      listWindowRaf = 0;
      renderListWindow();
    });
  }

  function renderList() {
    renderStateBox();
    renderListWindow();
    if (!isPaginated() && state.videos.length > 0) {
      if (state.loading) el.hint.innerHTML = '<div class="list-hint loading">加载中...</div>';
      else if (!state.hasMore) el.hint.innerHTML = '<div class="list-hint muted">没有更多数据了</div>';
      else el.hint.innerHTML = '';
    } else {
      el.hint.innerHTML = '';
    }
    renderPager();
  }

  async function fetchVideos(isLoadMore) {
    if (isLoadMore && (state.loading || isPaginated())) return;
    const requestId = ++state.requestId;
    state.loading = true;
    state.loadError = '';
    if (isLoadMore) {
      renderStateBox();
    } else {
      // 刷新先把旧列表、分页和滚动窗口清掉，loading 出现时不留旧卡片，避免新旧列表交替时跳动
      state.videos = [];
      state.total = 0;
      state.listWindow = null;
      renderList();
    }

    const params = new URLSearchParams();
    params.set('page', String(isLoadMore ? state.page + 1 : requestedPage()));
    params.set('pageSize', String(PAGE_SIZE));
    ['category', 'typeName', 'language', 'sort', 'keyword'].forEach(function (key) {
      const value = param(key);
      if (value) params.set(key, value);
    });

    try {
      const data = await siteApi('../api/videos?' + params.toString());
      if (requestId !== state.requestId) return;
      const list = (data && data.list) || [];
      const total = (data && data.total) || 0;
      if (isLoadMore) {
        state.videos = state.videos.concat(list);
        state.page += 1;
      } else {
        state.videos = list;
        state.page = Number(params.get('page'));
      }
      state.total = total;
      state.hasMore = state.videos.length < total;
    } catch (e) {
      if (requestId !== state.requestId) return;
      state.loadError = '视频加载失败，请稍后重试';
    } finally {
      if (requestId === state.requestId) {
        state.loading = false;
        renderList();
      }
    }
  }

  /** 无限滚动：距底 120px 内触发加载更多 */
  function maybeLoadMore() {
    if (isPaginated() || !state.hasMore || state.loading) return;
    const box = el.content;
    if (box.scrollHeight - box.scrollTop - box.clientHeight < 120) fetchVideos(true);
  }
  // ===== 播放页：左侧详情栏 + 播放地址 =====
  /** 只有宽屏才放得下三栏（左详情 / 播放器 / 右选集）；窄屏仍回到原布局。 */
  function canSide() {
    return window.matchMedia('(min-width: 1024px)').matches;
  }

  /** 只搬详情卡的位置：放到左栏，或放回播放器下方（最初的布局）。 */
  function placeDetail(inSide) {
    if (!el.detail || !el.detailCol) return;
    if (inSide) {
      if (el.detail.parentNode !== el.detailCol) el.detailCol.appendChild(el.detail);
      return;
    }
    // 放回播放器下面：接在 .stage（整块播放器+选集）之后，就是原来的位置
    const stage = el.overlay.querySelector('.stage');
    if (stage && el.detail.previousElementSibling !== stage) {
      stage.insertAdjacentElement('afterend', el.detail);
    }
  }

  /** 左侧详情栏开合：开=把 #detail-box 搬进左栏；关=搬回播放器下方（原来的位置）。 */
  function setDetailSide(on) {
    if (!el.detailCol || !el.detailGrip || !el.playUrl) return;
    const want = Boolean(on) && canSide();
    state.detailSide = want;
    if (want) {
      // 宽度为 0（已收起）时详情卡放回播放器下方，和最初版一致；
      // 左栏和把手仍然保留，方便再从最左边拖出来。
      el.detailCol.hidden = false;
      el.detailGrip.hidden = false;
      // 按本地记住的宽度还原左右两栏（窗口不够时临时收窄）
      restorePlaySizes();
    } else {
      placeDetail(false);
      el.detailCol.hidden = true;
      el.detailGrip.hidden = true;
    }
  }

  /** 播放地址：随选集切换更新，用来人工核对地址是否有效。 */
  function renderPlayUrl() {
    if (!el.playUrl) return;
    const url = state.currentUrl || '';
    el.playUrl.hidden = !url;
    el.playUrlText.textContent = url;
    el.playUrlText.title = url;
  }

  function copyText(text) {
    const fallback = function () {
      const box = document.createElement('textarea');
      box.value = text;
      box.style.position = 'fixed';
      box.style.opacity = '0';
      document.body.appendChild(box);
      box.select();
      try { document.execCommand('copy'); notice('地址已复制'); } catch (e) { notice('复制失败，请手动选中'); }
      document.body.removeChild(box);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () { notice('地址已复制'); }, fallback);
      return;
    }
    fallback();
  }

  // ===== 播放层：打开 / 关闭 =====
  function syncPlayer() {
    const playId = param('play');
    if (!playId) { closePlayer(); return; }
    openPlayer(playId);
  }

  function openPlayer(id) {
    if (state.playId === id) return;
    if (state.playId) {
      saveProgressNow();
      destroyPlayer();
    }
    state.playId = id;
    el.overlay.hidden = false;
    el.overlay.scrollTop = 0;
    el.app.classList.add('is-playing');
    setDetailSide(true);
    renderPlayUrl();
    state.video = null;
    state.sources = [];
    state.episodes = [];
    state.currentSource = '';
    state.currentEpisode = '';
    state.currentEpisodeName = '';
    state.pendingSeek = 0;
    state.seconds = 0;
    state.duration = 0;
    el.nowTitle.textContent = '';
    el.nowLine.textContent = '';
    document.title = '正在播放 - 高分电影';
    el.epHead.innerHTML = '';
    el.epTabs.innerHTML = '';
    el.epGrid.innerHTML = '';
    el.detail.hidden = true;
    el.related.hidden = true;
    el.relatedGrid.innerHTML = '';
    updateProgress();
    updateMasks();
    fetchDetail(id);
  }

  function closePlayer() {
    if (!state.playId) return;
    saveProgressNow();
    playerLoadId += 1;
    state.detailId += 1;
    destroyPlayer();
    state.playId = '';
    el.overlay.hidden = true;
    el.app.classList.remove('is-playing');
    setDetailSide(false);
    state.currentUrl = '';
    renderPlayUrl();
    state.video = null;
    state.sources = [];
    state.episodes = [];
    state.currentSource = '';
    state.currentEpisode = '';
    state.seconds = 0;
    state.duration = 0;
    document.title = '高分电影 - 海量影视资源免费在线观看';
    el.nowTitle.textContent = '';
    el.nowLine.textContent = '';
    state.playerLoading = false;
    updateProgress();
    // 关闭播放层时进度刚写盘：刷新卡片进度条
    refreshHistoryMap();
    renderList();
  }

  function updateMasks() {
    const loading = Boolean(state.detailLoading || state.playerLoading);
    const hasUrl = Boolean(state.currentEpisode);
    el.loadingMask.hidden = !loading;
    el.placeholder.hidden = loading || hasUrl;
  }

  function updateProgress() {
    const percent = state.duration > 0 ? (state.seconds / state.duration) * 100 : 0;
    el.progress.style.width = percent + '%';
  }

  // ===== 播放层：详情 / 线路 / 选集 =====
  async function fetchDetail(id) {
    const requestId = ++state.detailId;
    state.detailLoading = true;
    updateMasks();
    try {
      const data = await siteApi('../api/videos/' + encodeURIComponent(id));
      if (requestId !== state.detailId) return;
      state.video = data;
      buildSources(data);
      renderPlayerHead();
      renderDetail(data);
      fetchRelated(data, id, requestId);
    } catch (e) {
      if (requestId !== state.detailId) return;
      state.video = null;
      if (e && e.code === 404) {
        // 影片已被删除：清掉本地历史/收藏/进度，并退回列表（关闭时不要再写回历史）
        state.skipHistoryOnce = true;
        removeHistory(state.playId);
        removeFavorite(state.playId);
        try { localStorage.removeItem(progressKey()); } catch (err) { /* 忽略 */ }
        notice('该影片已不存在，已从本地记录中移除');
        closePlay();
        return;
      }
      el.epGrid.innerHTML = '<div class="ep-empty" style="grid-column:1/-1">视频加载失败，请返回重试</div>';
    } finally {
      if (requestId === state.detailId) {
        state.detailLoading = false;
        updateMasks();
      }
    }
  }

  /** 组装线路：首集是 .m3u8/.mp4/.webm 直链的线路排前面（同原实现） */
  function buildSources(video) {
    const raw = (video && video.playSources) || [];
    const toSource = function (item) {
      return {
        name: item.vod_play_from || '线路',
        urls: (item.vod_play_url || []).map(function (ep) {
          return { label: ep.name, url: ep.play_url };
        }),
      };
    };
    const direct = function (source) {
      return /\.(m3u8|mp4|webm)(?:[?#]|$)/i.test((source.urls[0] || {}).url || '') ? 0 : 1;
    };

    if (raw.length > 0) {
      state.sources = raw.map(toSource).sort(function (a, b) { return direct(a) - direct(b); });
    } else if (video && video.playUrl) {
      state.sources = [{ name: '默认源', urls: [{ label: '正片', url: video.playUrl }] }];
    } else {
      state.sources = [];
    }

    const saved = loadProgress();
    if (saved && saved.source && state.sources.some(function (s) { return s.name === saved.source; })) {
      switchSource(saved.source);
      if (saved.episodeId) {
        const ep = state.episodes.find(function (item) { return item.id === saved.episodeId; });
        if (ep) {
          switchEpisode(ep);
          state.pendingSeek = Number(saved.currentTime) || 0;
        }
      }
    } else if (state.sources[0]) {
      switchSource(state.sources[0].name);
    }
  }

  function switchSource(name) {
    state.episodes = [];
    state.currentSource = name;
    const source = state.sources.find(function (item) { return item.name === name; });
    if (source && source.urls.length) {
      state.episodes = source.urls.map(function (url, index) {
        return { id: 'ep-' + index, name: url.label, url: url.url };
      });
      switchEpisode(state.episodes[0]);
    } else {
      state.currentEpisode = '';
      state.currentEpisodeName = '';
      state.currentUrl = '';
      renderPlayUrl();
      renderEpisodes();
      updateMasks();
    }
  }

  function switchEpisode(ep) {
    state.pendingSeek = 0;
    state.seconds = 0;
    state.duration = 0;
    state.currentEpisode = ep.id;
    state.currentEpisodeName = ep.name;
    state.currentUrl = ep.url || '';
    renderPlayUrl();
    renderPlayerHead();
    updateProgress();
    updateMasks();
    initPlayer(ep.url);
  }

  function renderPlayerHead() {
    const video = state.video;
    el.nowTitle.textContent = video ? '《' + video.title + '》' + (state.currentEpisodeName || '') : '';
    el.nowLine.textContent = state.currentSource ? '- ' + state.currentSource : '';
    if (!video) {
      document.title = '高分电影 - 海量影视资源免费在线观看';
      el.epHead.innerHTML = '';
      el.epTabs.innerHTML = '';
      el.tabsBar.hidden = true;
      el.epGrid.innerHTML = '';
      return;
    }
    document.title = '《' + video.title + '》' + (state.currentEpisodeName ? ' ' + state.currentEpisodeName : '') + ' - 高分电影';
    const year = yearOf(video.year);
    const language = (video.language || []).join(' / ') || '语言未知';
    const type = displayTypeOf(video);
    const tags = [];
    if (video.category) tags.push('<span class="ep-tag">' + esc(video.category) + '</span>');
    if (type && type !== video.category) tags.push('<span class="ep-tag">' + esc(type) + '</span>');
    if (year) tags.push('<span class="ep-tag">' + esc(year) + '</span>');
    if (video.region) tags.push('<span class="ep-tag">' + esc(video.region) + '</span>');
    tags.push('<span class="ep-tag">' + esc(language) + '</span>');
    el.epHead.innerHTML = '<div class="ep-title">' + esc(video.title) + '</div><div class="ep-tags">' + tags.join('') + '</div>';
    renderTabs();
    renderEpisodes();
  }

  function renderTabs() {
    el.tabsBar.hidden = state.sources.length === 0;
    el.epTabs.innerHTML = state.sources
      .map(function (source) {
        const active = source.name === state.currentSource;
        return (
          '<button type="button" class="ep-tab' + (active ? ' active' : '') + '" data-source="' + esc(source.name) + '">' +
          esc(source.name) +
          (active ? '<span class="ep-tab-line"></span>' : '') +
          '</button>'
        );
      })
      .join('');
    queueSyncTabArrows();
  }

  let tabArrowsFrame = 0;

  /** 资源标签溢出时显示左右箭头；滚到某一端后隐藏该侧箭头（用 disabled 保留占位，避免标签跳动）。 */
  function syncTabArrows() {
    if (!el.epTabsPrev || !el.epTabsNext) return;
    const list = el.epTabs;
    const max = list.scrollWidth - list.clientWidth;
    const overflow = max > 1;
    el.epTabsPrev.hidden = !overflow;
    el.epTabsNext.hidden = !overflow;
    if (!overflow) return;
    el.epTabsPrev.disabled = list.scrollLeft <= 1;
    el.epTabsNext.disabled = list.scrollLeft >= max - 1;
  }

  function queueSyncTabArrows() {
    if (tabArrowsFrame) return;
    tabArrowsFrame = requestAnimationFrame(function () {
      tabArrowsFrame = 0;
      syncTabArrows();
    });
  }

  /** 箭头点击：按可见宽度的一半平滑滚动。 */
  function scrollTabs(dir) {
    const step = Math.max(80, Math.round(el.epTabs.clientWidth / 2));
    el.epTabs.scrollBy({ left: dir * step, behavior: 'smooth' });
  }

  function renderEpisodes() {
    const list = state.episodes;
    if (!list.length) {
      el.epGrid.innerHTML = '<div class="ep-empty" style="grid-column:1/-1">暂无可播放集数</div>';
      return;
    }
    el.epGrid.innerHTML = list
      .map(function (ep) {
        const active = ep.id === state.currentEpisode;
        return (
          '<button type="button" class="ep-item' + (active ? ' active' : '') + '" data-episode="' + esc(ep.id) + '" title="' + esc(ep.name) + '">' +
          esc(ep.name) +
          (active ? '<span class="ep-item-line"></span>' : '') +
          '</button>'
        );
      })
      .join('');
  }

  // ===== 富文本消毒（剧情简介） =====
  // 采集源的 description 里带 <p>/<span style> 这类 HTML，直接 esc 会把标签当文字显示；
  // 直接 innerHTML 又会被 XSS。这里走 DOMParser 在惰性文档里解析（脚本不会执行、图片不会加载），
  // 再按白名单重建节点，属性只留极少数安全的。
  const RICH_TAGS = {
    P: 1, BR: 1, DIV: 1, SPAN: 1, STRONG: 1, B: 1, EM: 1, I: 1, U: 1, S: 1,
    SUB: 1, SUP: 1, UL: 1, OL: 1, LI: 1, BLOCKQUOTE: 1,
    H1: 1, H2: 1, H3: 1, H4: 1, A: 1, IMG: 1,
  };
  // 白名单之外的这些标签整块丢掉，连里面的文字也不要（否则脚本源码会显示在页面上）
  const RICH_DROP = { SCRIPT: 1, STYLE: 1, IFRAME: 1, OBJECT: 1, EMBED: 1, LINK: 1, META: 1, FORM: 1, INPUT: 1, SVG: 1, MATH: 1 };

  const SAFE_STYLE_NAME = /^(color|background-color|font-size|font-weight|font-style|text-decoration|text-align|line-height|margin|margin-top|margin-right|margin-bottom|margin-left|padding|padding-left|padding-right)$/;

  /** style 只留排版类声明：禁 url()（可发请求追踪）、expression（老 IE 可执行）、javascript。 */
  function safeStyle(text) {
    return String(text || '')
      .split(';')
      .map(function (item) {
        const idx = item.indexOf(':');
        if (idx < 0) return '';
        const name = item.slice(0, idx).trim().toLowerCase();
        const value = item.slice(idx + 1).trim();
        if (!SAFE_STYLE_NAME.test(name)) return '';
        if (!/^[#a-zA-Z0-9.,%\s()\-]+$/.test(value)) return '';
        if (/url\s*\(|expression|javascript/i.test(value)) return '';
        return name + ':' + value;
      })
      .filter(Boolean)
      .join(';');
  }

  function cleanRichChildren(source, target) {
    const kids = source.childNodes;
    for (let i = 0; i < kids.length; i++) {
      const node = kids[i];
      if (node.nodeType === 3) {
        target.appendChild(document.createTextNode(node.nodeValue));
        continue;
      }
      if (node.nodeType !== 1) continue; // 注释、CDATA 之类一律丢
      const tag = node.tagName;
      if (RICH_DROP[tag]) continue;
      if (!RICH_TAGS[tag]) {
        // 不在白名单：剥掉这层标签，内容继续往下走（比如 <font>、<section>）
        cleanRichChildren(node, target);
        continue;
      }
      const el = document.createElement(tag.toLowerCase());
      if (tag === 'A') {
        const href = String(node.getAttribute('href') || '').trim();
        // 非法协议（javascript:/data:）整层剥掉，只留文字——否则会得到一个带链接样式的假链接
        if (!/^(https?:\/\/|mailto:)/i.test(href)) { cleanRichChildren(node, target); continue; }
        el.setAttribute('href', href);
        el.setAttribute('target', '_blank');
        el.setAttribute('rel', 'noopener noreferrer');
      } else if (tag === 'IMG') {
        const src = String(node.getAttribute('src') || '').trim();
        if (!/^https?:\/\//i.test(src)) continue; // data:/javascript: 一律不要
        el.setAttribute('src', src);
        el.setAttribute('alt', '');
        el.setAttribute('loading', 'lazy');
        el.setAttribute('referrerpolicy', 'no-referrer');
      } else {
        const style = safeStyle(node.getAttribute('style'));
        if (style) el.setAttribute('style', style);
      }
      cleanRichChildren(node, el);
      target.appendChild(el);
    }
  }

  /** 把采集源里的 HTML 变成「只剩白名单标签」的安全 HTML 字符串。 */
  function sanitizeRichHtml(html) {
    const raw = String(html == null ? '' : html);
    if (!raw.trim()) return '';
    if (raw.indexOf('<') === -1) return esc(raw); // 纯文本，不用解析
    const doc = new DOMParser().parseFromString(raw, 'text/html');
    const out = document.createElement('div');
    cleanRichChildren(doc.body, out);
    return out.innerHTML;
  }

  function renderDetail(video) {
    if (!video) { el.detail.hidden = true; return; }
    const year = yearOf(video.year);
    const posterFallback = '<div class="detail-poster-fallback">' + icon('movie-open-outline', 36) + '</div>';
    const cover = video.coverImage
      ? posterFallback + '<img src="' + esc(video.coverImage) + '" alt="' + esc(video.title) + '" referrerpolicy="no-referrer" onerror="this.remove()" />'
      : posterFallback;
    const typeText = [displayTypeOf(video), video.region, year].filter(Boolean).join(' / ');
    const del = isAdmin()
      ? '<button type="button" class="detail-del" data-del-detail="' + esc(video.id) + '" title="删除该影片">' +
        icon('delete-outline', 14) + '<span>删除</span></button>'
      : '';
    el.detail.hidden = false;
    el.detail.innerHTML =
      '<div class="detail-card">' + del + '<div class="detail-row">' +
        '<div class="detail-poster"><div class="detail-poster-inner">' + cover + '</div></div>' +
        '<div class="detail-main">' +
          '<h1 class="detail-title">' + esc(video.title) + '</h1>' +
          '<div class="kv"><span class="kv-key">导演:</span><span class="kv-val">' + esc(video.director || '未知') + '</span></div>' +
          '<div class="kv"><span class="kv-key">主演:</span><span class="kv-val">' + esc(((video.actors || []).join(' / ')) || '未知') + '</span></div>' +
          '<div class="kv"><span class="kv-key">类型:</span><span class="kv-val">' + esc(typeText) + '</span></div>' +
          '<div class="synopsis"><div class="synopsis-title">剧情简介</div>' +
            '<div class="synopsis-text rich">' + (sanitizeRichHtml(video.description) || '暂无简介') + '</div></div>' +
        '</div>' +
      '</div></div>';
  }

  /** 影片自身的具体类型：取标签中属于当前父分类的类型名（合并规则已把类型名统一）。 */
  function currentTypeOf(video) {
    if (!video || !video.category) return '';
    const children = childrenOf(video.category);
    if (!children.length) return '';
    const tags = Array.isArray(video.tags) ? video.tags : [];
    for (let i = 0; i < tags.length; i += 1) {
      const name = String(tags[i] == null ? '' : tags[i]);
      if (name && children.some(function (child) { return child.type_name === name; })) return name;
    }
    return '';
  }

  /** 播放页展示的类型：优先分类树里的具体类型，匹配不到时回退父分类。 */
  function displayTypeOf(video) {
    return currentTypeOf(video) || (video && video.category) || '';
  }

  async function fetchRelated(video, videoId, requestId) {
    if (!video || !video.category) { el.related.hidden = true; return; }
    const category = video.category;
    const typeName = currentTypeOf(video);
    const base = '../api/videos?category=' + encodeURIComponent(category) + '&pageSize=16';
    try {
      const requests = [siteApi(base + (typeName ? '&typeName=' + encodeURIComponent(typeName) : ''))];
      // 同类型不足时用同父分类影片补齐，推荐区不会因为类型片少而空荡
      if (typeName) requests.push(siteApi(base));
      const results = await Promise.all(requests);
      if (requestId !== state.detailId) return;
      const seen = {};
      if (videoId) seen[String(videoId)] = true;
      const list = [];
      results.forEach(function (data) {
        ((data && data.list) || []).forEach(function (item) {
          if (!item) return;
          const key = String(item.id);
          if (!key || seen[key]) return;
          seen[key] = true;
          list.push(item);
        });
      });
      const shown = list.slice(0, 16);
      el.related.hidden = shown.length === 0;
      el.relatedGrid.innerHTML = shown.map(function (item) { return cardHtml(item, true); }).join('');
    } catch (e) {
      el.related.hidden = true;
    }
  }

  // ===== 播放器 =====
  function destroyPlayer() {
    if (lineWatcher) { lineWatcher.disconnect(); lineWatcher = null; }
    const bar = document.querySelector('.progress-line.is-on');
    if (bar) bar.classList.remove('is-on');
    if (hls) { try { hls.destroy(); } catch (e) { /* 忽略 */ } hls = null; }
    if (dp) { try { dp.destroy(); } catch (e) { /* 忽略 */ } dp = null; }
  }

  // 底部细进度条只在播放控件隐藏时显示：DPlayer 控件栏显隐只体现在根节点类名
  // dplayer-hide-controller 上（该版本没有 control_show/control_hide 事件），
  // 故用 MutationObserver 同步一个 is-on 类；CSS 另有 :has() 规则做无 JS 兜底。
  function bindProgressLine(container) {
    const col = container.closest('.video-col');
    if (!col) return;
    const bar = col.querySelector('.progress-line');
    if (!bar) return;
    // 🔴 DPlayer 把 .dplayer 类直接加在传入的 container 自身（#dplayer 就是这个根节点），
    // 不是往里面插个子元素，所以这里只能看 container.classList，querySelector('.dplayer') 永远是 null。
    function sync() {
      bar.classList.toggle('is-on', container.classList.contains('dplayer-hide-controller'));
    }
    sync();
    lineWatcher = new MutationObserver(sync);
    lineWatcher.observe(container, { attributes: true, attributeFilter: ['class'], subtree: true });
  }

  // 播放器两个库合计近 700KB：只有真正点播时才按需加载
  let playerLibs = null;

  function loadScript(src) {
    return new Promise(function (resolve, reject) {
      const script = document.createElement('script');
      script.src = src;
      script.onload = function () { resolve(); };
      script.onerror = function () { reject(new Error(src)); };
      document.head.appendChild(script);
    });
  }

  function ensurePlayerLibs() {
    if (!playerLibs) {
      playerLibs = loadScript('../static/hls.light.min.js')
        .then(function () { return loadScript('../static/DPlayer.min.js'); });
    }
    return playerLibs;
  }

  function fmtTime(value) {
    const total = Math.max(0, Math.floor(Number(value) || 0));
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    const seconds = total % 60;
    const mm = String(minutes).padStart(2, '0');
    const ss = String(seconds).padStart(2, '0');
    return hours > 0 ? hours + ':' + mm + ':' + ss : mm + ':' + ss;
  }

  /** 播完自动下一集；最后一集则把进度记为 100%，下次打开从头开始。 */
  function playNextEpisode() {
    const index = state.episodes.findIndex(function (item) { return item.id === state.currentEpisode; });
    if (index >= 0 && index < state.episodes.length - 1) {
      const next = state.episodes[index + 1];
      notice('即将播放：' + next.name);
      switchEpisode(next);
      return;
    }
    state.seconds = state.duration || state.seconds;
    updateProgress();
    saveProgressNow();
    notice('已经是最后一集了');
  }

  function initPlayer(url) {
    const container = $('dplayer');
    if (!container || !url) return;
    const loadId = ++playerLoadId;
    destroyPlayer();
    // 真正拉到播放地址才算「看过」：写入本地历史（同一影片只更新一条）
    touchHistory();
    state.playerLoading = true;
    updateMasks();
    ensurePlayerLibs().then(function () {
      if (loadId !== playerLoadId) return;
      startPlayer(container, url, loadId);
    }).catch(function () {
      if (loadId !== playerLoadId) return;
      playerLibs = null; // 允许下次重新尝试加载
      state.playerLoading = false;
      updateMasks();
      notice('播放器加载失败，请刷新后重试');
    });
  }

  function startPlayer(container, url, loadId) {
    state.playerLoading = false;
    updateMasks();

    dp = new DPlayer({
      container: container,
      autoplay: true,
      theme: '#f97316',
      lang: 'zh-cn',
      hotkey: true,
      preload: 'auto',
      volume: 0.7,
      video: { url: url, type: 'normal' },
    });

    bindProgressLine(container);

    if (/\.m3u8(?:[?#]|$)/i.test(url) && !dp.video.canPlayType('application/vnd.apple.mpegurl')) {
      if (Hls.isSupported()) {
        const player = new Hls();
        hls = player;
        player.loadSource(url);
        player.attachMedia(dp.video);
        player.on(Hls.Events.ERROR, function (_event, data) {
          if (data.fatal) dp.notice('当前线路播放失败，请切换其他线路', 5000, 0.8);
        });
      } else {
        dp.notice('当前浏览器不支持 HLS 播放，请更换浏览器', 5000, 0.8);
      }
    }

    dp.video.addEventListener('seeked', function () {
      if (loadId !== playerLoadId) return;
      state.seconds = dp ? dp.video.currentTime : 0;
      updateProgress();
    });
    dp.video.addEventListener('loadedmetadata', function () {
      if (loadId !== playerLoadId) return;
      state.duration = dp ? dp.video.duration || 0 : 0;
      // 上次看到 95% 以上视作看完：下次从头开始
      if (state.pendingSeek > 0 && state.duration > 0 && state.pendingSeek >= state.duration * 0.95) {
        state.pendingSeek = 0;
        try { localStorage.removeItem(progressKey()); } catch (e) { /* 忽略 */ }
      }
      updateProgress();
    });
    dp.video.addEventListener('canplay', function () {
      if (loadId !== playerLoadId) return;
      if (state.pendingSeek > 0) {
        const resumeAt = state.pendingSeek;
        state.pendingSeek = 0;
        if (dp) dp.seek(resumeAt);
        notice('已从上次观看的 ' + fmtTime(resumeAt) + ' 继续播放');
      }
    });
    dp.video.addEventListener('timeupdate', function () {
      if (loadId !== playerLoadId) return;
      state.seconds = dp ? dp.video.currentTime : 0;
      updateProgress();
      saveProgress();
    });
    dp.video.addEventListener('ended', function () {
      if (loadId !== playerLoadId) return;
      playNextEpisode();
    });
  }

  // ===== 播放进度存档 =====
  function progressKey() { return 'movie_progress_' + state.playId; }

  function saveProgress() {
    const now = Date.now();
    if (now - state.lastSave < 5000) return;
    state.lastSave = now;
    saveProgressNow();
  }

  function saveProgressNow() {
    if (!state.currentSource || !state.currentEpisode || !state.playId) return;
    const data = {
      source: state.currentSource,
      episodeId: state.currentEpisode,
      episodeName: state.currentEpisodeName,
      currentTime: state.seconds,
    };
    try { localStorage.setItem(progressKey(), JSON.stringify(data)); } catch (e) { /* 隐私模式忽略 */ }
    touchHistory();
  }

  function loadProgress() {
    try {
      const raw = localStorage.getItem(progressKey());
      return raw ? JSON.parse(raw) : null;
    } catch (e) {
      return null;
    }
  }

  // ===== 播放历史（只存浏览器 localStorage，不上报服务端） =====
  let clearArmed = false;
  let clearTimer = 0;

  function readHistory() {
    try {
      const raw = localStorage.getItem(HISTORY_KEY);
      const list = raw ? JSON.parse(raw) : [];
      if (!Array.isArray(list)) return [];
      return list.filter(function (item) { return item && item.id; });
    } catch (e) {
      return [];
    }
  }

  function writeHistory(list) {
    try { localStorage.setItem(HISTORY_KEY, JSON.stringify(list)); } catch (e) { /* 隐私模式忽略 */ }
  }

  /** 历史条目按 id 建索引，卡片进度条用它（不必每张卡片都读一次 localStorage）。 */
  function refreshHistoryMap() {
    historyMap = {};
    readHistory().forEach(function (item) { historyMap[String(item.id)] = item; });
  }

  /** 打开播放 / 切集 / 进度变化时写入：同一影片只保留一条，最近看的排最前。 */
  function touchHistory() {
    if (state.skipHistoryOnce) { state.skipHistoryOnce = false; return; }
    if (!state.playId || !state.video) return;
    const id = String(state.playId);
    const list = readHistory();
    const prev = list.find(function (item) { return String(item.id) === id; });
    // 刚打开时 duration 还没拿到：同一集沿用上次百分比，换集则从 0 开始
    const sameEpisode = Boolean(prev) && prev.episodeName === state.currentEpisodeName;
    const percent = state.duration > 0
      ? Math.round((state.seconds / state.duration) * 100)
      : (sameEpisode ? Number(prev.percent) || 0 : 0);
    const entry = {
      id: id,
      title: state.video.title || '',
      cover: state.video.coverImage || '',
      episodeName: state.currentEpisodeName || (prev && prev.episodeName) || '',
      percent: Math.max(0, Math.min(100, percent)),
      updatedAt: Date.now(),
    };
    writeHistory([entry].concat(list.filter(function (item) { return String(item.id) !== id; })).slice(0, HISTORY_MAX));
    refreshHistoryMap();
    if (historyOpen()) renderHistory();
  }

  function historyOpen() {
    return Boolean(el.historyPanel) && !el.historyPanel.hidden;
  }

  function setHistoryOpen(open) {
    if (!el.historyPanel || !el.btnHistory) return;
    el.historyPanel.hidden = !open;
    el.btnHistory.classList.toggle('active', open);
    el.btnHistory.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open) {
      setFavOpen(false);
      renderHistory();
    } else {
      resetClearButton();
    }
  }

  function historyTime(ts) {
    const time = Number(ts) || 0;
    if (!time) return '';
    const diff = Date.now() - time;
    if (diff < 60 * 1000) return '刚刚';
    if (diff < 60 * 60 * 1000) return Math.floor(diff / 60000) + ' 分钟前';
    if (diff < 24 * 60 * 60 * 1000) return Math.floor(diff / 3600000) + ' 小时前';
    if (diff < 7 * 24 * 60 * 60 * 1000) return Math.floor(diff / 86400000) + ' 天前';
    return day(new Date(time).toISOString());
  }

  function historyMeta(entry) {
    const parts = [];
    if (entry.episodeName) parts.push(entry.episodeName);
    const percent = Number(entry.percent) || 0;
    parts.push(percent > 0 ? '已看 ' + percent + '%' : '未开始');
    const ago = historyTime(entry.updatedAt);
    if (ago) parts.push(ago);
    return parts.join(' · ');
  }

  function renderHistory() {
    if (!el.historyList) return;
    const list = readHistory();
    el.historyEmpty.hidden = list.length > 0;
    el.btnHistoryClear.hidden = list.length === 0;
    el.historyList.innerHTML = list.map(function (entry) {
      const cover = icon('movie-open-outline', 20) +
        (entry.cover
          ? '<img src="' + esc(entry.cover) + '" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()" />'
          : '');
      const percent = Math.max(0, Math.min(100, Number(entry.percent) || 0));
      return (
        '<button type="button" class="history-item" data-history="' + esc(entry.id) + '" title="' + esc(entry.title) + '">' +
          '<div class="history-cover">' + cover + '</div>' +
          '<div class="history-main">' +
            '<div class="history-name">' + esc(entry.title || '未知影片') + '</div>' +
            '<div class="history-meta">' + esc(historyMeta(entry)) + '</div>' +
            '<div class="history-track"><div class="history-fill" style="width:' + percent + '%"></div></div>' +
          '</div>' +
          '<span class="history-del" role="button" data-history-del="' + esc(entry.id) + '" title="移除该记录">' + icon('close', 13) + '</span>' +
        '</button>'
      );
    }).join('');
  }

  function removeHistory(id) {
    const targetId = String(id);
    writeHistory(readHistory().filter(function (item) { return String(item.id) !== targetId; }));
    refreshHistoryMap();
    renderHistory();
  }

  function clearHistory() {
    writeHistory([]);
    refreshHistoryMap();
    renderHistory();
    notice('历史已清空');
  }

  /** 清空按钮两步确认：第一次点变成「再次点击清空」，3 秒后自动复位。 */
  function resetClearButton() {
    clearArmed = false;
    clearTimeout(clearTimer);
    if (!el.btnHistoryClear) return;
    el.btnHistoryClear.classList.remove('confirm');
    el.btnHistoryClear.textContent = '清空';
  }

  function bindHistory() {
    if (!el.btnHistory || !el.historyPanel) return;
    el.btnHistory.addEventListener('click', function () {
      setHistoryOpen(!historyOpen());
    });

    el.historyList.addEventListener('click', function (e) {
      const del = e.target.closest('[data-history-del]');
      if (del) {
        e.stopPropagation();
        removeHistory(del.getAttribute('data-history-del'));
        return;
      }
      const item = e.target.closest('[data-history]');
      if (!item) return;
      const id = item.getAttribute('data-history');
      // 点历史条目 = 打开该影片，进度由 movie_progress_<id> 自动恢复
      setHistoryOpen(false);
      openPlay(id);
    });

    el.btnHistoryClear.addEventListener('click', function () {
      if (clearArmed) {
        resetClearButton();
        clearHistory();
        return;
      }
      clearArmed = true;
      el.btnHistoryClear.classList.add('confirm');
      el.btnHistoryClear.textContent = '再次点击清空';
      clearTimeout(clearTimer);
      clearTimer = setTimeout(resetClearButton, 3000);
    });

    // 点面板外面收起；Escape 也收起（见 bindEvents 的 keydown）
    document.addEventListener('click', function (e) {
      if (!historyOpen()) return;
      if (e.target.closest('#btn-history, #history-panel')) return;
      setHistoryOpen(false);
    });
  }

  // ===== 本地收藏（只存 localStorage，不涉及服务端） =====
  function readFavorites() {
    try {
      const raw = localStorage.getItem(FAV_KEY);
      const list = raw ? JSON.parse(raw) : [];
      if (!Array.isArray(list)) return [];
      return list.filter(function (item) { return item && item.id; });
    } catch (e) {
      return [];
    }
  }

  function writeFavorites(list) {
    try { localStorage.setItem(FAV_KEY, JSON.stringify(list)); } catch (e) { /* 隐私模式忽略 */ }
  }

  function refreshFavMap() {
    favMap = {};
    readFavorites().forEach(function (item) { favMap[String(item.id)] = item; });
  }

  function favOpen() {
    return Boolean(el.favPanel) && !el.favPanel.hidden;
  }

  function setFavOpen(open) {
    if (!el.favPanel || !el.btnFav) return;
    el.favPanel.hidden = !open;
    el.btnFav.classList.toggle('active', open);
    el.btnFav.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open) {
      setHistoryOpen(false);
      renderFavorites();
    }
  }

  function renderFavorites() {
    if (!el.favList) return;
    const list = readFavorites();
    el.favEmpty.hidden = list.length > 0;
    el.favList.innerHTML = list.map(function (entry) {
      // 图标垫在封面下面：封面加载失败被移除时露出来
      const cover = '<div class="history-cover">' + icon('movie-open-outline', 20) +
        (entry.cover
          ? '<img src="' + esc(entry.cover) + '" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()" />'
          : '') +
        '</div>';
      const meta = [entry.category, yearOf(entry.year)].filter(Boolean).join(' · ');
      return (
        '<button type="button" class="history-item" data-fav-open="' + esc(entry.id) + '" title="' + esc(entry.title) + '">' +
          cover +
          '<div class="history-main">' +
            '<div class="history-name">' + esc(entry.title || '未知影片') + '</div>' +
            '<div class="history-meta">' + esc(meta || '本地收藏') + '</div>' +
          '</div>' +
          '<span class="history-del" role="button" data-fav-del="' + esc(entry.id) + '" title="取消收藏">' + icon('close', 13) + '</span>' +
        '</button>'
      );
    }).join('');
  }

  function syncFavBadges() {
    document.querySelectorAll('[data-fav]').forEach(function (badge) {
      const on = Boolean(favMap[badge.getAttribute('data-fav')]);
      badge.classList.toggle('on', on);
      badge.title = on ? '取消收藏' : '收藏';
      badge.innerHTML = icon(on ? 'bookmark' : 'bookmark-outline', 16);
    });
  }

  function removeFavorite(id) {
    const targetId = String(id);
    writeFavorites(readFavorites().filter(function (item) { return String(item.id) !== targetId; }));
    refreshFavMap();
    renderFavorites();
    syncFavBadges();
  }

  /** 卡片左上角的收藏角标：本地增删，不打断播放 */
  function toggleFavorite(id, metaEl) {
    if (!id) return;
    const targetId = String(id);
    const list = readFavorites();
    const exists = list.some(function (item) { return String(item.id) === targetId; });
    if (exists) {
      removeFavorite(targetId);
      notice('已取消收藏');
      return;
    }
    const record = {
      id: targetId,
      title: metaEl ? metaEl.getAttribute('data-fav-title') || '' : '',
      cover: metaEl ? metaEl.getAttribute('data-fav-cover') || '' : '',
      category: metaEl ? metaEl.getAttribute('data-fav-category') || '' : '',
      year: metaEl ? metaEl.getAttribute('data-fav-year') || '' : '',
      updatedAt: Date.now(),
    };
    writeFavorites([record].concat(list).slice(0, FAV_MAX));
    refreshFavMap();
    syncFavBadges();
    if (favOpen()) renderFavorites();
    notice('已收藏');
  }

  function bindFavorites() {
    if (!el.btnFav || !el.favPanel) return;
    el.btnFav.addEventListener('click', function () {
      setFavOpen(!favOpen());
    });
    el.favList.addEventListener('click', function (e) {
      const del = e.target.closest('[data-fav-del]');
      if (del) {
        e.stopPropagation();
        removeFavorite(del.getAttribute('data-fav-del'));
        return;
      }
      const item = e.target.closest('[data-fav-open]');
      if (!item) return;
      setFavOpen(false);
      openPlay(item.getAttribute('data-fav-open'));
    });
    document.addEventListener('click', function (e) {
      if (!favOpen()) return;
      if (e.target.closest('#btn-fav, #fav-panel')) return;
      setFavOpen(false);
    });
  }

  // ===== 轻提示（替代原 ElMessage.info） =====
  function notice(text) {
    let box = document.getElementById('site-toast');
    if (!box) {
      box = document.createElement('div');
      box.id = 'site-toast';
      box.className = 'site-toast';
      document.body.appendChild(box);
    }
    box.textContent = text;
    box.classList.add('show');
    clearTimeout(notice.timer);
    notice.timer = setTimeout(function () { box.classList.remove('show'); }, 2000);
  }

  // ===== 管理员：删除影片（软删除，服务端只把 status 置为 deleted） =====
  // 按要求不弹确认，点了就删：先从页面移除，再发请求，失败时回滚并提示。
  async function deleteVideo(id, sourceEl) {
    if (!id || state.removing) return;
    const targetId = String(id);
    state.removing = true;
    if (sourceEl) sourceEl.classList.add('is-busy');

    const index = state.videos.findIndex(function (item) { return String(item.id) === targetId; });
    const removed = index >= 0 ? state.videos[index] : null;
    const prevTotal = state.total;
    const relatedCard = sourceEl ? sourceEl.closest('#related-grid .movie-card') : null;
    const wasPlaying = state.playId === targetId;

    // 立即从页面移除：列表里的卡片走重渲染，相关推荐里的卡片直接摘掉
    if (removed) {
      state.videos.splice(index, 1);
      state.total = Math.max(0, prevTotal - 1);
      renderList();
    }
    if (relatedCard) relatedCard.remove();
    // 正在播的就是它：直接关掉播放层（关层会清播放器、恢复列表滚动位置）
    if (wasPlaying) closePlay();

    try {
      await siteApi('../api/admin/videos/' + encodeURIComponent(id), { method: 'DELETE' });
      notice('已删除');
      // 搜索前的快照里也摘掉，避免清除搜索后又看到已删除的卡片
      if (searchReturn) {
        const before = searchReturn.videos.length;
        searchReturn.videos = searchReturn.videos.filter(function (item) { return String(item.id) !== targetId; });
        if (searchReturn.videos.length < before) searchReturn.total = Math.max(0, searchReturn.total - 1);
      }
      // 顶栏总数/今日更新跟着变（服务端已主动失效统计缓存，这里只需重新拉一次）
      state.statsCategory = null;
      syncStats();
    } catch (e) {
      // 回滚：卡片放回原位置；相关推荐被摘掉的重新拉一次
      if (removed) {
        state.videos.splice(index, 0, removed);
        state.total = prevTotal;
        renderList();
      }
      if (relatedCard && state.video) fetchRelated(state.video, state.playId, state.detailId);
      notice((e && e.message) || '删除失败');
    } finally {
      state.removing = false;
      if (sourceEl) sourceEl.classList.remove('is-busy');
    }
  }

  // ===== 主题 =====
  function isLight() { return el.app.classList.contains('is-light'); }

  function applyTheme() {
    let light = false;
    try { light = localStorage.getItem(THEME_KEY) === '1'; } catch (e) { light = false; }
    el.app.classList.toggle('is-light', light);
    el.app.classList.toggle('is-dark', !light);
    $('ico-theme').innerHTML = icon(light ? 'weather-sunny' : 'weather-night', 18);
    $('btn-theme').title = light ? '切换暗色模式' : '切换亮色模式';
  }

  function toggleTheme() {
    const light = !isLight();
    try { localStorage.setItem(THEME_KEY, light ? '1' : '0'); } catch (e) { /* 忽略 */ }
    applyTheme();
  }

  // ===== 选集面板拖拽 =====
  // 规则：面板永远在播放器右侧，把手永远贴着播放器右缘。
  // 拖到最窄只到 PANEL_MIN（200px），不再像以前那样「窄于阈值就落到播放器下方」——
  // 那个行为会把把手变成播放器底下的一条横线，用户拖到最大时就会踩到。
  const PANEL_MIN = 200;   // 面板最小宽度，再窄选集按钮没法点
  const PLAYER_MIN = 320;  // 播放器至少留这么宽
  const HANDLE_W = 16;     // 把手 8px + 两侧各 4px margin
  const PANEL_NARROW = 300; // 面板窄于这个值时选集按钮改 2 列，3 列会挤成一团

  /** 右侧选集的最大宽度：左侧详情实际占用的宽度也算进去，保证播放器不被挤没。 */
  function maxPanelWidth() {
    const row = el.stageRow;
    const rowWidth = row ? row.clientWidth : window.innerWidth;
    const leftWidth = state.detailSide && el.detailCol ? el.detailCol.offsetWidth + HANDLE_W : 0;
    return Math.max(PANEL_MIN, Math.min(1600, rowWidth - PLAYER_MIN - HANDLE_W - leftWidth));
  }

  /** 详情变宽后，把选集同步收窄到合法区间，避免两侧一起把播放器挤成 0。 */
  function clampPanelWidth() {
    if (!el.episodes) return;
    const max = maxPanelWidth();
    if (el.episodes.offsetWidth > max) {
      el.episodes.style.width = max + 'px';
      el.episodes.classList.toggle('is-narrow', max < PANEL_NARROW);
    }
  }

  /**
   * 按本地记住的宽度还原左侧详情栏 + 右侧选集面板。
   * 窗口放不下时只临时收窄，不改写 localStorage 里的值，窗口变大后会恢复。
   */
  function restorePlaySizes() {
    if (!el.episodes || !el.detailCol || el.overlay.hidden || !canSide()) return;
    const rowWidth = el.playRow ? el.playRow.clientWidth : window.innerWidth;
    // 播放器至少 PLAYER_MIN，左右两个把手各占 HANDLE_W
    const available = rowWidth - PLAYER_MIN - HANDLE_W * 2;
    let panel = Math.min(1600, Math.max(PANEL_MIN, panelWidthPref));
    let detail = detailWidthPref > 0 ? Math.min(900, Math.max(DETAIL_MIN, detailWidthPref)) : 0;
    if (detail + panel > available) {
      // 空间不够先压缩选集面板，再压缩详情栏，保证播放器不被挤没
      panel = Math.max(PANEL_MIN, available - detail);
      detail = Math.max(0, Math.min(detail, available - panel));
      if (detail > 0 && detail < DETAIL_MIN) detail = 0;
    }
    state.detailWidth = detail;
    el.detailCol.style.width = detail + 'px';
    el.episodes.style.width = panel + 'px';
    el.episodes.classList.toggle('is-narrow', panel < PANEL_NARROW);
    if (state.detailSide) placeDetail(detail > 0);
    syncGripHeight();
  }

  function bindResize() {
    const handle = $('resize-handle');
    const panel = $('episodes');
    let drag = null;

    function applyWidth(width) {
      const next = Math.min(maxPanelWidth(), Math.max(PANEL_MIN, width));
      panel.style.width = next + 'px';
      panel.classList.toggle('is-narrow', next < PANEL_NARROW);
    }

    function endDrag() {
      if (!drag) return;
      drag = null;
      handle.classList.remove('dragging');
      document.body.style.cursor = '';
      document.body.style.userSelect = '';
      // 松手时把宽度记到本地，下次打开播放页恢复
      panelWidthPref = panel.offsetWidth;
      saveSize(PANEL_WIDTH_KEY, panelWidthPref);
    }

    handle.addEventListener('mousedown', function (e) {
      drag = { x: e.clientX, width: panel.offsetWidth };
      handle.classList.add('dragging');
      document.body.style.cursor = 'col-resize';
      document.body.style.userSelect = 'none';
      e.preventDefault();
    });

    document.addEventListener('mousemove', function (e) {
      if (!drag) return;
      applyWidth(drag.width + (drag.x - e.clientX)); // 向左为正 → 面板变宽
    });

    document.addEventListener('mouseup', endDrag);
    // 拖到窗口外松手时 mouseup 不会回来，用 blur 兜底，否则光标一直卡在 col-resize
    window.addEventListener('blur', endDrag);

    // 窗口变窄后按记住的宽度重新夹到合法区间（详情栏在左侧时由它的 resize 处理）
    window.addEventListener('resize', function () {
      if (el.overlay.hidden || !canSide() || state.detailSide) return;
      restorePlaySizes();
    });
  }

  // ===== 左侧详情栏拖拽 =====
  // 规则：只能向左拖（变窄）或向右拖（变宽），拖到头就停在 DETAIL_MIN，把手始终留在原位。
  const DETAIL_MIN = 200;

  /** 左侧把手高度跟随 .stage-row：和右侧选集把手一样高（都等于播放区高度）。 */
  function syncGripHeight() {
    if (!el.detailGrip || !el.stageRow) return;
    if (el.detailGrip.hidden) return;
    el.detailGrip.style.height = el.stageRow.offsetHeight + 'px';
  }

  function watchGripHeight() {
    if (!el.stageRow) return;
    // 播放器宽度变化会改 16:9 的高度，选集/地址行也会改行高：统一由 ResizeObserver 兜住
    if (typeof ResizeObserver === 'function') {
      new ResizeObserver(syncGripHeight).observe(el.stageRow);
    }
    syncGripHeight();
  }

  function bindDetailResize() {
    const grip = el.detailGrip;
    const col = el.detailCol;
    if (!grip || !col) return;
    let drag = null;

    function maxWidth() {
      const row = el.playRow;
      const rowWidth = row ? row.clientWidth : window.innerWidth;
      const panelWidth = el.episodes ? el.episodes.offsetWidth : PANEL_MIN;
      // 播放器至少 PLAYER_MIN、右侧选集按当前实际宽度、左右两个把手各 HANDLE_W
      return Math.max(DETAIL_MIN, Math.min(900, rowWidth - PLAYER_MIN - panelWidth - HANDLE_W * 2));
    }

    function endDrag() {
      if (!drag) return;
      drag = null;
      grip.classList.remove('dragging');
      document.body.style.cursor = '';
      document.body.style.userSelect = '';
      // 松手时把宽度记到本地（0 表示收起），下次打开播放页恢复
      detailWidthPref = state.detailWidth;
      saveSize(DETAIL_WIDTH_KEY, detailWidthPref);
    }

    grip.addEventListener('mousedown', function (e) {
      if (!state.detailSide) return;
      drag = { x: e.clientX, width: col.offsetWidth };
      grip.classList.add('dragging');
      document.body.style.cursor = 'col-resize';
      document.body.style.userSelect = 'none';
      e.preventDefault();
    });

    document.addEventListener('mousemove', function (e) {
      if (!drag) return;
      // 详情栏左边缘固定，把手往右拖 = 变宽；拖到 200 以下直接收起为 0，
      // 但把手始终留在最左边，继续往右拖可以重新拉出来。
      const next = drag.width + (e.clientX - drag.x);
      const width = next < DETAIL_MIN ? 0 : Math.min(maxWidth(), next);
      const wasCollapsed = state.detailWidth === 0;
      state.detailWidth = width;
      col.style.width = width + 'px';
      // 收起/展开切换时，详情卡在左栏与播放器下方之间搬一次（和最初版一致）
      if ((width === 0) !== wasCollapsed) placeDetail(width > 0);
      // 详情变宽后选集同步收窄，防止两侧一起把播放器挤没
      clampPanelWidth();
    });

    document.addEventListener('mouseup', endDrag);
    window.addEventListener('blur', endDrag);

    window.addEventListener('resize', function () {
      if (el.overlay.hidden) return;
      // 跨过 1024 时跟着切布局：变窄收起，变宽时自动恢复
      if (!canSide()) { if (state.detailSide) setDetailSide(false); return; }
      if (!state.detailSide) { setDetailSide(true); return; }
      // 按记住的宽度重新夹到合法区间；窗口变大后自动恢复原宽度
      restorePlaySizes();
    });
  }

  // ===== 事件绑定 =====
  function bindEvents() {
    el.sidebar.addEventListener('click', function (e) {
      const target = e.target.closest('[data-category]');
      if (!target) return;
      // 手机上选完分类就把抽屉收起来，否则遮罩还挡着列表
      setNav(false);
      updateFilter('category', target.getAttribute('data-category'));
    });

    el.btnCopyUrl.addEventListener('click', function () { if (state.currentUrl) copyText(state.currentUrl); });
    el.btnOpenUrl.addEventListener('click', function () {
      if (state.currentUrl) window.open(state.currentUrl, '_blank', 'noopener');
    });
    el.playUrlText.addEventListener('click', function () {
      if (state.currentUrl) window.open(state.currentUrl, '_blank', 'noopener');
    });

    el.navToggle.addEventListener('click', function () { setNav(!navOpen()); });
    el.navMask.addEventListener('click', function () { setNav(false); });
    if (el.navClose) el.navClose.addEventListener('click', function () { setNav(false); });
    // 拖窗口跨过 768px 后抽屉状态要清掉，否则再缩回手机端会直接展开
    window.addEventListener('resize', function () {
      if (window.innerWidth > 768 && navOpen()) setNav(false);
    });

    el.hot.addEventListener('click', function (e) {
      const target = e.target.closest('[data-tag]');
      if (!target) return;
      doSearch(target.getAttribute('data-tag'));
    });

    $('btn-search').addEventListener('click', function () { doSearch(el.input.value); });
    el.input.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { e.preventDefault(); doSearch(el.input.value); }
    });
    // 输入框有内容就露出清除按钮；点击清除后回到搜索前的列表
    el.input.addEventListener('input', syncSearchClear);
    if (el.searchClear) {
      el.searchClear.addEventListener('click', function () {
        clearSearch();
        el.input.focus();
      });
    }

    el.filters.addEventListener('click', function (e) {
      // 手机端折叠条：展开/收起整块筛选（状态挂在 #filters 上，重渲染后保留）
      if (e.target.closest('.filter-toggle')) {
        const open = el.filters.classList.toggle('open');
        const btn = el.filters.querySelector('.filter-toggle');
        if (btn) btn.setAttribute('aria-expanded', open ? 'true' : 'false');
        return;
      }
      const target = e.target.closest('[data-filter]');
      if (!target) return;
      updateFilter(target.getAttribute('data-filter'), target.getAttribute('data-value'));
    });

    el.grid.addEventListener('click', function (e) {
      // 收藏角标在卡片内部（卡片本身是 [data-play]），先判并阻止冒泡
      const fav = e.target.closest('[data-fav]');
      if (fav) {
        e.stopPropagation();
        toggleFavorite(fav.getAttribute('data-fav'), fav);
        return;
      }
      // 删除角标同理，必须先处理，否则点删除会连带把播放页打开。
      const del = e.target.closest('[data-del]');
      if (del) {
        e.stopPropagation();
        deleteVideo(del.getAttribute('data-del'), del);
        return;
      }
      const target = e.target.closest('[data-play]');
      if (target) openPlay(target.getAttribute('data-play'));
    });

    el.relatedGrid.addEventListener('click', function (e) {
      const fav = e.target.closest('[data-fav]');
      if (fav) {
        e.stopPropagation();
        toggleFavorite(fav.getAttribute('data-fav'), fav);
        return;
      }
      const del = e.target.closest('[data-del]');
      if (del) {
        e.stopPropagation();
        deleteVideo(del.getAttribute('data-del'), del);
        return;
      }
      const target = e.target.closest('[data-play]');
      if (target) openPlay(target.getAttribute('data-play'));
    });

    // 详情（播放层）的删除按钮
    el.detail.addEventListener('click', function (e) {
      const del = e.target.closest('[data-del-detail]');
      if (del) deleteVideo(del.getAttribute('data-del-detail'), del);
    });

    document.addEventListener('keydown', function (e) {
      if (e.key !== 'Escape') return;
      // 播放页盖在最上层：Esc 优先关播放页
      if (!el.overlay.hidden) { closePlay(); return; }
      if (navOpen()) setNav(false);
      if (historyOpen()) setHistoryOpen(false);
      if (favOpen()) setFavOpen(false);
    });

    el.pager.addEventListener('click', function (e) {
      const target = e.target.closest('[data-page]');
      if (!target || target.disabled) return;
      const page = Number(target.getAttribute('data-page'));
      if (!page || page === requestedPage()) return;
      go({ page: String(page) });
      el.content.scrollTop = 0;
    });

    el.backTop.addEventListener('click', function () { el.content.scrollTop = 0; });

    el.content.addEventListener('scroll', function () {
      state.scrollTop = el.content.scrollTop;
      el.backTop.hidden = state.scrollTop <= 400;
      maybeLoadMore();
      queueListWindow();
    });

    // 列数随断点变，行高跟着变：重算一次窗口（并清掉缓存强制重渲染）
    window.addEventListener('resize', function () {
      state.listWindow = null;
      queueListWindow();
    });

    $('btn-theme').addEventListener('click', toggleTheme);

    $('btn-back').addEventListener('click', closePlay);
    $('btn-close').addEventListener('click', closePlay);

    el.epTabs.addEventListener('click', function (e) {
      const target = e.target.closest('[data-source]');
      if (target) switchSource(target.getAttribute('data-source'));
    });
    el.epTabs.addEventListener('scroll', queueSyncTabArrows, { passive: true });
    el.epTabsPrev.addEventListener('click', function () { scrollTabs(-1); });
    el.epTabsNext.addEventListener('click', function () { scrollTabs(1); });
    // 选集面板可拖宽/拖窄，宽度变化后重新判断标签是否溢出
    if (typeof ResizeObserver === 'function') {
      new ResizeObserver(queueSyncTabArrows).observe(el.epTabs);
    }

    el.epGrid.addEventListener('click', function (e) {
      const target = e.target.closest('[data-episode]');
      if (!target) return;
      const ep = state.episodes.find(function (item) { return item.id === target.getAttribute('data-episode'); });
      if (ep) switchEpisode(ep);
    });

    bindResize();
    bindHistory();
    bindFavorites();
    window.addEventListener('popstate', function () {
      // 前进/后退（含关闭播放页的回退）只重渲染；搜索快照仍保留，
      // 下次从非搜索页发起新搜索时 rememberSearchOrigin 会自动覆盖它。
      render();
    });
  }

  // ===== 总渲染 =====
  function listKeyOf() {
    return [param('category'), param('typeName'), param('language'), param('sort'), param('keyword'), requestedPage()].join('|');
  }

  function render() {
    renderSidebar();
    syncStats();
    renderFilters();
    syncSearchInput();
    const key = listKeyOf();
    if (key !== state.listKey) {
      state.listKey = key;
      state.videos = [];
      state.hasMore = true;
      fetchVideos(false);
    } else {
      renderList();
    }
    syncPlayer();
  }

  // ===== 启动 =====
  function init() {
    [
      ['ico-admin', 'movie-cog', 18],
      ['ico-theme', 'weather-night', 18],
      ['ico-logout', 'logout', 16],
      ['ico-menu', 'menu', 20],
      ['ico-nav-close', 'close', 18],
      ['btn-copy-url', 'content-copy', 15],
      ['btn-open-url', 'open-in-new', 15],
      ['ico-top', 'chevron-up', 20],
      ['ico-back', 'keyboard-backspace', 18],
      ['ico-close', 'close', 18],
      ['ico-tabs-prev', 'chevron-left', 16],
      ['ico-tabs-next', 'chevron-right', 16],
      ['ico-play', 'play-circle-outline', 60],
      ['ico-loading', 'loading', 30],
      ['btn-search', 'magnify', 18],
      ['ico-search-clear', 'close', 15],
      ['ico-history', 'history', 18],
      ['ico-brand', 'movie-open', 24],
      ['ico-fav', 'bookmark-outline', 18],
    ].forEach(function (item) {
      const box = $(item[0]);
      if (box) box.innerHTML = icon(item[1], item[2]);
    });

    applyTheme();
    loadPlaySizePrefs();
    renderHotSearch();
    bindEvents();
    bindDetailResize();
    watchGripHeight();
    refreshHistoryMap();
    refreshFavMap();
    renderSidebar();
    renderFilters();
    syncSearchInput();
    syncStats();
    state.detailLoading = false;
    render();
    // 登录态是异步拿的：列表可能先渲染好（那时还不是 admin，删除角标缺失），
    // 拿到身份后补渲染一次。清掉窗口缓存，否则 renderListWindow 会认为区间没变而直接跳过。
    bootstrap().then(function () {
      if (!isAdmin()) return;
      state.listWindow = null;
      renderList();
    });
    fetchCategories();
    fetchHotSearch();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
