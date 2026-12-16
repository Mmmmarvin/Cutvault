'use strict';

const token = new URLSearchParams(location.hash.slice(1)).get('token') || sessionStorage.getItem('cutvault_token') || '';
if (token) sessionStorage.setItem('cutvault_token', token);
if (location.hash) history.replaceState(null, '', location.pathname);

const bridge = window.cutvaultBridge || null;
const $ = id => document.getElementById(id);

function applyWindowsPlatformUI() {
  document.body.classList.add('is-windows');
  for (const k of document.querySelectorAll('.nav-key')) {
    k.textContent = (k.textContent || '').replace('⌘', 'Ctrl+');
  }
}

if (bridge?.platform === 'win32') {
  applyWindowsPlatformUI();
}

const state = {
  tab: 'cache',
  platform: 'macos',
  prefs: {},
  eagle: { connected: false, installed: false, folders: [], libraryName: '', version: '' },
  appleSoundRoot: null,

  // Cache cleaner
  cacheScan: null,
  cacheEditorFilter: 'all',

  // Sound FX library
  soundSnapshot: { total: 0, categories: ['全部分类'], folderTree: [], issues: [] },
  soundItems: [],
  selectedSoundId: null,
  soundFolder: '',
  soundIncludeSub: true,
  soundCategory: '全部分类',
  soundSource: '全部来源',
  soundFilter: '全部音效',
  soundSort: '名称',
  soundQuery: '',
  expandedFolders: new Set(),
  showFolderTree: true,
  waveformCache: new Map(),

  // MediaLink (Video Download + NCM + History)
  mlSnapshot: null,
  selectedQuality: {},
  dlPlatform: '全部平台',
  dlKind: 'all',
  dlSearch: '',
  dlGrouped: true,
  dlCollapsed: new Set(),
  histPlatform: '全部平台',
  histSearch: '',
  histGrouped: true,
  histCollapsed: new Set(),
  queueOpen: false,
  queueTab: 'active',
  baselineCompleted: new Set(),
  baselineInit: false,
  autoTriggered: new Set(),

  // BGM Organizer
  bgmTracks: [],
  bgmFocusedId: null,
  bgmBatchMode: false,

  // Audio player
  playingPath: '',
  playingTitle: '',
  playingSoundId: null
};

const PLATFORM_ORDER = ['YouTube', '抖音', '小红书', 'Bilibili', 'TikTok', 'Instagram', 'X', 'Facebook', '淘宝/天猫', '京东', '亚马逊', 'NCM → MP3'];
const JOB_LABELS = { queued: '等待中', running: '进行中', cancelling: '正在取消', cancelled: '已取消', completed: '已完成', failed: '失败', interrupted: '已中断' };
const BGM_SCENE_PRESETS = ['科技产品', '品牌TVC', '运动燃向', '赛事高光', 'Vlog日常', '开场Hook', '转场衔接', '片尾Outro', '访谈垫乐', '商业广告'];
const BGM_VIBE_PRESETS = ['高级质感', '赛博霓虹', '热血史诗', '潮流时尚', '轻松愉悦', '紧张悬疑', '温暖治愈', '复古胶片'];

const TAB_GUIDES = {
  cache: {
    title: '缓存清理 · 安全释放三大剪辑软件大缓存',
    steps: [
      '点击右上角「↻ 扫描工程与缓存」，自动发现 Final Cut Pro、Premiere Pro 与剪映专业版可清理缓存（也可手动添加外置盘工程目录）。',
      '若提示对应剪辑软件正在运行，请先完全退出剪辑软件以解除保护锁。',
      '点击「删除缓存…」建议优先选择「移入系统废纸篓」，仅清理渲染/预览缓存，绝不触碰原片素材与工程文件。'
    ]
  },
  sounds: {
    title: '中文音效 · 保留原文件夹层级，秒搜直拖进时间线',
    steps: [
      '点右上角「+ 添加音效文件夹」（Mac 也可一键添加「内置音效」），左侧自动完整保留你原本的多级子目录结构。',
      '顶部搜索框支持中文、英文、拼音和文件夹名（如 clicks / whoosh / 敲门）；右侧下拉可按智能识别的中文类别筛选。',
      '按空格键快速试听、点击右侧红金波形任意位置跳转进度；按住任意音效行可直接拖进 Final Cut / Premiere / 剪映时间线。'
    ]
  },
  download: {
    title: '视频下载 · 按平台自动归类 + 独立下载队列浮框',
    steps: [
      '点击「粘贴并解析」直接读取剪贴板中的分享文案或链接（支持 YouTube、抖音、小红书、Bilibili、TikTok、Instagram、X、Facebook 等，一次最多 50 条）。',
      '解析完成后选择画质并点「下载视频」；点击右上角「下载队列」可弹出独立进度窗口查看实时速度和取消/重试。',
      '下方视频库默认按平台分组展示，支持折叠和搜索；若抖音/小红书提示受限，点击卡片验证按钮在独立窗口播放即可重试。'
    ]
  },
  convert: {
    title: 'NCM 转 MP3 · 离线无损转换并自动入库 Eagle',
    steps: [
      '点击「选择 NCM 文件…」批量选中网易云音乐文件（原文件只读保留，不损坏原音频）。',
      '选择「自动（原 MP3 直接提取，FLAC 转 320 kbps）」后点「开始转换」。',
      '转换完成后可在卡片直接点「▶ 试听 BGM」或复制文件；开启 Eagle 后会自动写入歌曲信息并送入你的统一 BGM 文件夹。'
    ]
  },
  bgm: {
    title: 'BGM 整理台 · 专治散落 PremiumBeat 音乐的自动打标流',
    steps: [
      '直接把散落的文件夹、音频或未解压的 PremiumBeat .zip 压缩包拖进窗口，毫秒级读取内嵌 Mood/Genre/BPM/时长版本并转成中文或双语标签。',
      '勾选「跳至高潮试听 (30%)」后按空格键直接从副歌听起，2 秒判断合不合适。',
      '在右侧检查器点击高频场景标签（可开启「批量作用于已勾选」一次性打标），最后点「✦ 批量入库 Eagle」统一归档。'
    ]
  },
  history: {
    title: '文件历史 · 按平台快速找回所有已下载和转换的素材',
    steps: [
      '点击顶部平台胶囊（如 YouTube / 抖音 / 小红书）或输入标题/作者关键词快速筛选历史文件。',
      '每条记录都支持再次「✦ 发送到 Eagle」、快捷试听、复制文件或在 Finder / 资源管理器精准定位。'
    ]
  },
  settings: {
    title: '偏好与 Eagle · 10 秒打通正版 Eagle 4.0 素材库',
    steps: [
      '先启动正版 Eagle，点击「↻ 刷新连接与目录」自动同步当前资源库的全部树形文件夹。',
      '为 BGM 和视频参考各选定一个统一目标文件夹（或点「+ 新建」直接在 Eagle 中创建），填好默认标签并保存。',
      '下方可自定义视频与 NCM 输出保存位置，或一键清除本次运行导入的临时平台 Cookie。'
    ]
  }
};

// ---------- Helpers ----------

async function api(path, method = 'GET', data) {
  const res = await fetch('/api/' + path, {
    method,
    headers: { 'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json' },
    body: data === undefined ? undefined : JSON.stringify(data)
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail || '请求失败'));
  return body;
}

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function fmtBytes(n) {
  if (!n || n <= 0) return '0 KB';
  if (n >= 1073741824) return (n / 1073741824).toFixed(2) + ' GB';
  if (n >= 1048576) return (n / 1048576).toFixed(1) + ' MB';
  return Math.max(1, Math.round(n / 1024)) + ' KB';
}

function fmtDuration(sec) {
  if (sec == null || !Number.isFinite(Number(sec))) return '—';
  const s = Math.max(0, Number(sec));
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
}

function setStatus(text) {
  $('status-message').textContent = text;
}

function toast(title, subtitle = '', kind = 'info', ms = 3600) {
  const box = el('div', 'toast ' + kind);
  box.append(el('div', 'toast-title', title));
  if (subtitle) box.append(el('div', 'toast-sub', subtitle));
  $('toast-container').append(box);
  setTimeout(() => box.remove(), ms);
}

function openGenericModal(title, bodyBuilder, buttons) {
  $('generic-modal-title').textContent = title;
  const body = $('generic-modal-body');
  const foot = $('generic-modal-foot');
  body.replaceChildren();
  foot.replaceChildren();
  bodyBuilder(body);
  for (const cfg of buttons) {
    const b = el('button', cfg.cls || 'ghost small', cfg.label);
    b.type = 'button';
    b.onclick = () => cfg.onClick(() => { $('generic-backdrop').hidden = true; });
    foot.append(b);
  }
  $('generic-backdrop').hidden = false;
}

$('generic-modal-close').onclick = () => { $('generic-backdrop').hidden = true; };
$('generic-backdrop').addEventListener('click', e => {
  if (e.target === $('generic-backdrop')) $('generic-backdrop').hidden = true;
});

// ---------- Global HTML5 Audio Engine ----------

const audioEl = $('global-audio');
audioEl.volume = 0.55;

function playAudioFile(filePath, title, { startOffset = 0, soundId = null } = {}) {
  if (!filePath) return;
  if (state.playingPath === filePath && !audioEl.paused) {
    audioEl.pause();
    syncAudioUI();
    return;
  }
  if (state.playingPath === filePath && audioEl.paused && audioEl.src) {
    audioEl.play().catch(e => toast('试听失败', e.message, 'error'));
    syncAudioUI();
    return;
  }
  state.playingPath = filePath;
  state.playingTitle = title || filePath.split(/[\\/]/).pop();
  state.playingSoundId = soundId;
  audioEl.src = `/media/audio?path=${encodeURIComponent(filePath)}&t=${encodeURIComponent(token)}`;
  audioEl.onloadedmetadata = () => {
    if (startOffset > 0 && audioEl.duration && startOffset < audioEl.duration - 2) {
      audioEl.currentTime = startOffset;
    }
    audioEl.play().catch(e => toast('试听失败', e.message, 'error'));
    syncAudioUI();
  };
  if (soundId) {
    api('sounds/recent', 'POST', { sound_id: soundId }).catch(() => {});
  }
  syncAudioUI();
}

function stopAudio() {
  audioEl.pause();
  audioEl.removeAttribute('src');
  audioEl.load();
  state.playingPath = '';
  state.playingTitle = '';
  state.playingSoundId = null;
  syncAudioUI();
}

function syncAudioUI() {
  const active = Boolean(state.playingPath);
  const playing = active && !audioEl.paused;
  $('mini-player').hidden = !active;
  $('status-message').hidden = active;
  if (active) {
    $('mini-title').textContent = state.playingTitle;
    $('mini-time').textContent = `${fmtDuration(audioEl.currentTime)} / ${fmtDuration(audioEl.duration || 0)}`;
    $('mini-toggle').textContent = playing ? '⏸' : '▶';
  }
  $('tr-play').textContent = (playing && state.playingSoundId === state.selectedSoundId) ? '⏸' : '▶';
  if (state.playingSoundId && state.playingSoundId === state.selectedSoundId && audioEl.duration) {
    $('tr-cur').textContent = fmtDuration(audioEl.currentTime);
    $('tr-dur').textContent = fmtDuration(audioEl.duration);
    $('tr-seek').max = String(audioEl.duration);
    $('tr-seek').value = String(audioEl.currentTime);
    drawSoundWaveform(state.playingPath);
  }
  if (state.tab === 'bgm') renderBGMTracks();
  if (state.tab === 'convert' || state.tab === 'history') renderMediaViews();
}

audioEl.addEventListener('timeupdate', syncAudioUI);
audioEl.addEventListener('ended', syncAudioUI);
audioEl.addEventListener('pause', syncAudioUI);
audioEl.addEventListener('play', syncAudioUI);

$('mini-toggle').onclick = () => {
  if (audioEl.paused) audioEl.play().catch(() => {});
  else audioEl.pause();
};
$('mini-stop').onclick = stopAudio;
$('tr-loop').onchange = () => { audioEl.loop = $('tr-loop').checked; };
$('tr-vol').oninput = () => { audioEl.volume = Number($('tr-vol').value); };
$('tr-seek').oninput = () => {
  if (audioEl.duration) audioEl.currentTime = Number($('tr-seek').value);
};

// ---------- Onboarding Welcome & Per-Tab Guide ----------

function openWelcomeModal() {
  $('welcome-backdrop').hidden = false;
}

async function dismissWelcomeModal() {
  $('welcome-backdrop').hidden = true;
  if (!state.prefs.onboardingWelcomeSeen) {
    state.prefs.onboardingWelcomeSeen = true;
    try {
      const r = await api('cutvault/prefs', 'PUT', { patch: { onboardingWelcomeSeen: true } });
      state.prefs = r.prefs;
    } catch {}
  }
  maybeShowTabGuide(state.tab, false);
}

function maybeShowTabGuide(tab, force = false) {
  const guide = TAB_GUIDES[tab];
  const banner = $('tab-guide-banner');
  if (!guide) {
    banner.hidden = true;
    return;
  }
  // Don't show behind welcome modal on initial launch
  if (!force && !$('welcome-backdrop').hidden) {
    banner.hidden = true;
    return;
  }
  const seen = state.prefs.onboardingSeenTabs || [];
  if (!force && seen.includes(tab)) {
    banner.hidden = true;
    return;
  }
  $('tab-guide-title').textContent = guide.title;
  const stepsEl = $('tab-guide-steps');
  stepsEl.replaceChildren();
  for (const s of guide.steps) {
    stepsEl.append(el('li', '', s));
  }
  banner.hidden = false;
}

async function dismissCurrentTabGuide() {
  $('tab-guide-banner').hidden = true;
  const seen = Array.from(new Set([...(state.prefs.onboardingSeenTabs || []), state.tab]));
  state.prefs.onboardingSeenTabs = seen;
  try {
    const r = await api('cutvault/prefs', 'PUT', { patch: { onboardingSeenTabs: seen } });
    state.prefs = r.prefs;
  } catch {}
}

$('open-welcome-btn').onclick = () => openWelcomeModal();
$('welcome-start-btn').onclick = () => dismissWelcomeModal();
$('welcome-go-eagle').onclick = async () => {
  await dismissWelcomeModal();
  switchTab('settings');
};
$('welcome-reset-guides').onclick = async () => {
  try {
    const r = await api('cutvault/prefs', 'PUT', { patch: { onboardingWelcomeSeen: false, onboardingSeenTabs: [] } });
    state.prefs = r.prefs;
    toast('已重置全部新手提示', '点击每个侧边栏功能时将重新展示操作指引', 'success');
  } catch (e) {
    toast('重置失败', e.message, 'error');
  }
};
$('welcome-backdrop').addEventListener('click', e => {
  if (e.target === $('welcome-backdrop')) dismissWelcomeModal();
});
$('tab-guide-dismiss').onclick = () => dismissCurrentTabGuide();
$('reopen-tab-guide-btn').onclick = () => maybeShowTabGuide(state.tab, true);

// ---------- Navigation & Shortcuts ----------

function switchTab(tab) {
  state.tab = tab;
  for (const btn of document.querySelectorAll('.nav-item')) {
    btn.classList.toggle('selected', btn.dataset.tab === tab);
  }
  for (const sec of document.querySelectorAll('.tab-view')) {
    sec.hidden = sec.id !== 'view-' + tab;
  }
  maybeShowTabGuide(tab, false);
  if (tab === 'sounds' && !state.soundItems.length && (state.prefs.soundRoots || []).length) {
    indexAndLoadSounds();
  }
  if (tab === 'settings') {
    refreshEagleStatus();
    populateSettingsUI();
  }
  if (['download', 'convert', 'history'].includes(tab)) {
    renderMediaViews();
  }
}

for (const btn of document.querySelectorAll('.nav-item')) {
  btn.onclick = () => switchTab(btn.dataset.tab);
}

document.addEventListener('keydown', e => {
  if ((e.metaKey || e.ctrlKey) && !e.shiftKey && !e.altKey) {
    const map = { '1': 'cache', '2': 'sounds', '3': 'download', '4': 'convert', '5': 'bgm', '6': 'history', ',': 'settings' };
    if (map[e.key]) {
      e.preventDefault();
      switchTab(map[e.key]);
    }
  }
  if (e.key === 'Escape') {
    if (!$('welcome-backdrop').hidden) dismissWelcomeModal();
    if (state.queueOpen) setQueueModal(false);
    if (!$('generic-backdrop').hidden) $('generic-backdrop').hidden = true;
  }
  if (e.key === ' ' && !['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName)) {
    if (state.tab === 'sounds' && state.selectedSoundId) {
      e.preventDefault();
      const s = state.soundItems.find(x => x.id === state.selectedSoundId);
      if (s) playAudioFile(s.path, s.title, { soundId: s.id });
    } else if (state.tab === 'bgm' && state.bgmFocusedId) {
      e.preventDefault();
      const tr = state.bgmTracks.find(x => x.id === state.bgmFocusedId);
      if (tr) playBGMTrack(tr);
    }
  }
});

// ---------- 1. CACHE CLEANER ----------

async function scanCaches() {
  const btn = $('cache-scan-btn');
  btn.disabled = true;
  btn.textContent = '扫描中…';
  setStatus('正在扫描 Final Cut Pro / Premiere Pro / 剪映专业版可清理缓存…');
  try {
    state.cacheScan = await api('cache/scan', 'POST', { include_defaults: true });
    renderCacheView();
    setStatus(`扫描完成，发现 ${state.cacheScan.projects.length} 个工程/缓存位置。`);
  } catch (e) {
    toast('缓存扫描失败', e.message, 'error');
  } finally {
    btn.disabled = false;
    btn.textContent = '↻ 扫描工程与缓存';
  }
}

function renderCacheView() {
  const scan = state.cacheScan;
  const list = $('cache-list');
  list.replaceChildren();
  if (!scan) {
    list.append(el('div', 'empty-box', '点击右上角「扫描工程与缓存」自动检测 Final Cut Pro、Premiere Pro 与剪映专业版可安全清理的渲染缓存。'));
    return;
  }

  $('cache-total-bytes').textContent = fmtBytes(scan.totalCacheBytes);
  const runningNames = [];
  if (scan.runningEditors?.fcp) runningNames.push('Final Cut Pro');
  if (scan.runningEditors?.premiere) runningNames.push('Adobe Premiere Pro');
  if (scan.runningEditors?.jianying) runningNames.push('剪映专业版');
  if (runningNames.length) {
    $('cache-lock-notice').textContent = `🔒 检测到 ${runningNames.join(' / ')} 正在运行，请先退出对应软件后再清理其缓存。`;
    $('cache-lock-notice').hidden = false;
  } else {
    $('cache-lock-notice').hidden = true;
  }

  const projects = (scan.projects || []).filter(p => state.cacheEditorFilter === 'all' || p.editor === state.cacheEditorFilter);
  if (!projects.length) {
    list.append(el('div', 'empty-box', '当前筛选条件下未发现可清理缓存，也可点击「+ 添加工程位置」添加自定义工程目录。'));
    return;
  }

  for (const p of projects) {
    const row = el('div', 'cache-row');
    const top = el('div', 'cache-row-top');
    const info = el('div', 'cache-row-info');
    const title = el('div', 'cache-row-title');
    title.append(el('span', 'chip yellow', p.editorLabel), el('span', '', p.name));
    info.append(title, el('div', 'cache-row-path', `${p.kindLabel} · ${p.path}`));

    const right = el('div', 'btn-group');
    right.append(el('span', 'cache-size', fmtBytes(p.cacheBytes)));

    const isLocked = Boolean(scan.runningEditors?.[p.editor]);
    const cleanBtn = el('button', 'danger small', '删除缓存…');
    cleanBtn.type = 'button';
    cleanBtn.disabled = p.cacheBytes <= 0 || isLocked;
    cleanBtn.onclick = () => confirmCleanProject(p);
    right.append(cleanBtn);

    top.append(info, right);
    row.append(top);

    const track = el('div', 'cache-bar-track');
    const fill = el('div', 'cache-bar-fill');
    const pct = Math.min(100, Math.max(p.cacheBytes > 0 ? 3 : 0, Math.round((p.cacheFraction || 0) * 100)));
    fill.setAttribute('aria-label', `${pct}%`);
    // Use progress element for strict CSP compliance
    const prog = el('progress', 'neon-progress');
    prog.max = 100;
    prog.value = pct;
    row.append(prog);
    list.append(row);
  }
}

function confirmCleanProject(project) {
  openGenericModal(
    `清理「${project.name}」的缓存？`,
    body => {
      body.append(
        el('div', 'muted small', `剪辑软件：${project.editorLabel} · 共 ${project.candidates.length} 个安全缓存目录，可释放 ${fmtBytes(project.cacheBytes)}`),
        el('div', 'path-line', project.path),
        el('div', 'muted small', '仅清理渲染视频、缩略图、波形与临时媒体缓存；原始素材、工程数据库与剪映草稿绝不触碰。')
      );
    },
    [
      { label: '取消', cls: 'ghost small', onClick: close => close() },
      {
        label: '移入系统废纸篓（推荐）',
        cls: 'ghost small active-toggle',
        onClick: async close => {
          close();
          await executeClean(project, false);
        }
      },
      {
        label: '永久删除',
        cls: 'danger small',
        onClick: async close => {
          close();
          await executeClean(project, true);
        }
      }
    ]
  );
}

async function executeClean(project, permanently) {
  bridge?.reportBusyState({ cleaning: true });
  try {
    const paths = project.candidates.map(c => c.path);
    const res = await api('cache/clean', 'POST', { editor: project.editor, paths, permanently });
    toast(
      permanently ? '已永久删除缓存' : '已将缓存移入系统废纸篓',
      `共处理 ${res.removedCount} 项，释放 ${fmtBytes(res.removedBytes)}`,
      'success'
    );
    await scanCaches();
  } catch (e) {
    toast('清理未完成', e.message, 'error', 5000);
  } finally {
    bridge?.reportBusyState({ cleaning: false });
  }
}

$('cache-scan-btn').onclick = scanCaches;
$('cache-add-root').onclick = async () => {
  if (!bridge) return;
  const picked = await bridge.chooseDialog({ title: '添加工程或外置缓存目录', properties: ['openDirectory', 'multiSelections'] });
  if (!picked.length) return;
  const next = Array.from(new Set([...(state.prefs.libraryRoots || []), ...picked]));
  const res = await api('cutvault/prefs', 'PUT', { patch: { libraryRoots: next } });
  state.prefs = res.prefs;
  await scanCaches();
};
$('cache-history-btn').onclick = async () => {
  const data = await api('cache/history');
  openGenericModal(
    '缓存清理记录',
    body => {
      const records = data.records || [];
      if (!records.length) {
        body.append(el('div', 'empty-box', '尚无清理记录'));
        return;
      }
      for (const r of records.slice(0, 60)) {
        const card = el('div', 'cache-row');
        card.append(
          el('div', 'cache-row-title', `${r.state} · ${fmtBytes(r.bytes)}`),
          el('div', 'path-line', r.original)
        );
        body.append(card);
      }
    },
    [{ label: '完成', cls: 'primary small', onClick: close => close() }]
  );
};
for (const btn of document.querySelectorAll('#cache-editor-pills button')) {
  btn.onclick = () => {
    state.cacheEditorFilter = btn.dataset.editor;
    for (const b of document.querySelectorAll('#cache-editor-pills button')) b.classList.toggle('selected', b === btn);
    renderCacheView();
  };
}

// ---------- 2. SOUND FX LIBRARY (3-PANE WITH MULTI-LEVEL FOLDER TREE) ----------

async function indexAndLoadSounds() {
  setStatus('正在索引音效并构建多级文件夹目录树…');
  try {
    state.soundSnapshot = await api('sounds/index', 'POST', {});
    for (const root of state.soundSnapshot.folderTree || []) {
      state.expandedFolders.add(root.id);
    }
    populateSoundDropdowns();
    await querySounds();
    setStatus(`已建立 ${state.soundSnapshot.total} 条音效索引（保留完整文件夹层级）。`);
  } catch (e) {
    toast('音效索引失败', e.message, 'error');
  }
}

function populateSoundDropdowns() {
  const catSel = $('sound-category-select');
  catSel.replaceChildren();
  for (const c of state.soundSnapshot.categories || ['全部分类']) {
    catSel.add(new Option(c, c));
  }
  catSel.value = state.soundCategory;

  const srcSel = $('sound-source-select');
  srcSel.replaceChildren();
  srcSel.add(new Option('全部来源', '全部来源'));
  for (const r of state.prefs.soundRoots || []) {
    const label = r.split(/[\\/]/).pop() || r;
    srcSel.add(new Option(label, r));
  }
  srcSel.value = state.soundSource;
}

async function querySounds() {
  const params = new URLSearchParams({
    q: state.soundQuery,
    category: state.soundCategory,
    source: state.soundSource,
    folder: state.soundFolder,
    include_subfolders: String(state.soundIncludeSub),
    filter_mode: state.soundFilter,
    sort_by: state.soundSort
  });
  const res = await api('sounds/query?' + params.toString());
  state.soundItems = res.items || [];
  state.soundSnapshot = res.snapshot || state.soundSnapshot;
  $('sound-count-label').textContent = `${res.matched} / ${res.total} 条音效`;
  if (!state.soundItems.some(x => x.id === state.selectedSoundId)) {
    state.selectedSoundId = state.soundItems[0]?.id || null;
  }
  renderSoundFolderTree();
  renderSoundBreadcrumb();
  renderSoundList();
  renderSoundDetail();
}

function renderSoundFolderTree() {
  const container = $('sound-folder-tree');
  container.replaceChildren();
  const tree = state.soundSnapshot.folderTree || [];
  const pane = $('sound-folder-pane');
  pane.hidden = !state.showFolderTree || !tree.length;
  if (pane.hidden) return;

  const allRow = el('div', 'tree-node-row' + (!state.soundFolder ? ' selected' : ''));
  allRow.append(el('span', 'tree-chevron', '◈'), el('span', 'tree-name', '全部文件夹'), el('span', 'tree-count', String(state.soundSnapshot.total || 0)));
  allRow.onclick = () => { state.soundFolder = ''; querySounds(); };
  container.append(allRow);

  const visibleRoots = state.soundSource === '全部来源' ? tree : tree.filter(n => n.id === state.soundSource);

  function renderNode(node) {
    const wrap = el('div');
    const hasKids = (node.children || []).length > 0;
    const expanded = state.expandedFolders.has(node.id);
    const row = el('div', 'tree-node-row' + (state.soundFolder === node.id ? ' selected' : ''));
    const chev = el('span', 'tree-chevron', hasKids ? (expanded ? '▾' : '▸') : '·');
    chev.onclick = e => {
      e.stopPropagation();
      if (!hasKids) return;
      if (expanded) state.expandedFolders.delete(node.id);
      else state.expandedFolders.add(node.id);
      renderSoundFolderTree();
    };
    row.append(chev, el('span', 'tree-name', node.name), el('span', 'tree-count', String(node.count)));
    row.onclick = () => {
      state.soundFolder = node.id;
      if (hasKids) state.expandedFolders.add(node.id);
      querySounds();
    };
    wrap.append(row);
    if (hasKids && expanded) {
      const kidsWrap = el('div', 'tree-children');
      for (const child of node.children) kidsWrap.append(renderNode(child));
      wrap.append(kidsWrap);
    }
    return wrap;
  }

  for (const root of visibleRoots) container.append(renderNode(root));
}

function renderSoundBreadcrumb() {
  const bar = $('sound-breadcrumb');
  if (!state.soundFolder) {
    bar.hidden = true;
    return;
  }
  bar.hidden = false;
  const itemsEl = $('sound-breadcrumb-items');
  itemsEl.replaceChildren();

  const sep = state.soundFolder.includes('\\') ? '\\' : '/';
  const roots = (state.prefs.soundRoots || []).filter(r => state.soundFolder === r || state.soundFolder.startsWith(r + sep));
  const bestRoot = roots.sort((a, b) => b.length - a.length)[0];
  const crumbs = [];
  if (bestRoot) {
    crumbs.push({ name: bestRoot.split(/[\\/]/).pop() || bestRoot, path: bestRoot });
    if (state.soundFolder !== bestRoot) {
      const rel = state.soundFolder.slice(bestRoot.length + 1).split(/[\\/]/);
      let acc = bestRoot;
      for (const seg of rel) {
        acc += sep + seg;
        crumbs.push({ name: seg, path: acc });
      }
    }
  } else {
    crumbs.push({ name: state.soundFolder.split(/[\\/]/).pop(), path: state.soundFolder });
  }

  crumbs.forEach((c, idx) => {
    if (idx > 0) itemsEl.append(el('span', 'muted', '›'));
    const b = el('button', 'crumb-btn' + (idx === crumbs.length - 1 ? ' active' : ''), c.name);
    b.type = 'button';
    b.onclick = () => { state.soundFolder = c.path; querySounds(); };
    itemsEl.append(b);
  });
}

function renderSoundList() {
  const container = $('sound-list');
  container.replaceChildren();
  const favs = new Set(state.prefs.favorites || []);
  if (!state.soundItems.length) {
    container.append(el('div', 'empty-box', (state.prefs.soundRoots || []).length ? '当前目录或筛选条件下无匹配音效' : '点击右上角「+ 添加音效文件夹」导入你的音效库（将完整保留文件夹层级）。'));
    return;
  }
  for (const s of state.soundItems) {
    const isSel = s.id === state.selectedSoundId;
    const isPlaying = state.playingPath === s.path && !audioEl.paused;
    const row = el('div', 'sound-row' + (isSel ? ' selected' : ''));
    row.draggable = true;
    row.ondragstart = e => {
      e.preventDefault();
      bridge?.startDrag(s.path);
    };
    row.onclick = () => {
      state.selectedSoundId = s.id;
      renderSoundList();
      renderSoundDetail();
      if ($('sound-auto-preview').checked) playAudioFile(s.path, s.title, { soundId: s.id });
    };
    row.ondblclick = () => {
      state.selectedSoundId = s.id;
      playAudioFile(s.path, s.title, { soundId: s.id });
    };

    const playBtn = el('button', 'sound-play-mini' + (isPlaying ? ' playing' : ''), isPlaying ? '⏸' : '▶');
    playBtn.type = 'button';
    playBtn.onclick = e => {
      e.stopPropagation();
      state.selectedSoundId = s.id;
      playAudioFile(s.path, s.title, { soundId: s.id });
      renderSoundList();
      renderSoundDetail();
    };

    const main = el('div', 'sound-row-main');
    main.append(el('div', 'sound-row-title', s.title));
    const meta = el('div', 'sound-row-meta');
    if (s.title !== s.originalName) meta.append(el('span', '', s.originalName));
    if (s.immediateFolder) meta.append(el('span', 'folder-tag', s.immediateFolder));
    main.append(meta);

    const right = el('div', 'sound-row-right');
    right.append(el('div', '', fmtDuration(s.duration)), el('div', 'sound-row-cat', s.category));

    const star = el('button', 'star-btn' + (favs.has(s.id) ? ' active' : ''), favs.has(s.id) ? '★' : '☆');
    star.type = 'button';
    star.onclick = async e => {
      e.stopPropagation();
      const r = await api('sounds/favorite', 'POST', { sound_id: s.id });
      state.prefs.favorites = r.favorites;
      renderSoundList();
      renderSoundDetail();
    };

    row.append(playBtn, main, right, star);
    container.append(row);
  }
}

async function renderSoundDetail() {
  const pane = $('sound-detail-pane');
  pane.replaceChildren();
  const s = state.soundItems.find(x => x.id === state.selectedSoundId);
  $('tr-title').textContent = s ? s.title : '选择音效开始试听';
  if (!s) {
    pane.append(el('div', 'empty-box', '选择一个音效查看红金波形与详情'));
    return;
  }

  const head = el('div', 'panel-head');
  head.append(el('span', 'muted small', '音效详情'), el('span', 'chip', s.ext));
  pane.append(head);

  const waveBox = el('div', 'waveform-box');
  const canvas = el('canvas', 'waveform-canvas');
  canvas.id = 'sound-wave-canvas';
  canvas.width = 240;
  canvas.height = 64;
  canvas.onclick = e => {
    const rect = canvas.getBoundingClientRect();
    const ratio = Math.min(1, Math.max(0, (e.clientX - rect.left) / Math.max(1, rect.width)));
    if (state.playingPath === s.path && audioEl.duration) {
      audioEl.currentTime = audioEl.duration * ratio;
    } else {
      playAudioFile(s.path, s.title, { soundId: s.id, startOffset: (s.duration || 0) * ratio });
    }
  };
  waveBox.append(canvas, el('div', 'muted small', '红金渐变波形 · 点击定位试听'));
  pane.append(waveBox);

  pane.append(el('h3', 'job-title selectable', s.title));
  if (s.title !== s.originalName) pane.append(el('div', 'muted small selectable', s.originalName));

  const badges = el('div', 'tag-wrap');
  badges.append(el('span', 'chip lime', s.category));
  if (s.relativeFolder) badges.append(el('span', 'chip yellow', s.relativeFolder));
  pane.append(badges);

  const infoText = `${fmtDuration(s.duration)} · ${fmtBytes(s.bytes)}` + (s.sampleRate ? ` · ${(s.sampleRate / 1000).toFixed(1)} kHz` : '');
  pane.append(el('div', 'muted small', infoText));

  const actions = el('div', 'btn-group');
  const editBtn = el('button', 'ghost small', '✎ 编辑中文名/标签');
  editBtn.onclick = () => openSoundEditModal(s);
  const eagleBtn = el('button', 'eagle-btn small', '✦ 发送到 Eagle');
  eagleBtn.onclick = () => sendSingleItemToEagle({
    file_path: s.path,
    name: s.title,
    tags: ['音效', s.category, ...(s.tags || [])],
    folder_id: state.prefs.eagleBGMFolderId || '',
    annotation: `原文件名：${s.originalName}\n所在目录：${s.relativeFolder || '根目录'}\n由剪辑武器库音效库发送`,
    kind: 'sound'
  });
  const copyBtn = el('button', 'ghost small', '复制文件');
  copyBtn.onclick = async () => {
    const res = await bridge?.copyFilePaths([s.path]);
    if (res === true || res?.ok) toast('已复制音频文件', '可在 Finder / 资源管理器或剪辑软件直接 Ctrl+V / ⌘V 粘贴', 'success');
    else toast('复制文件失败', res?.detail || '音频文件不存在', 'error');
  };
  const revealBtn = el('button', 'ghost small', '定位文件');
  revealBtn.onclick = async () => {
    const res = await bridge?.revealInFolder(s.path);
    if (res && res !== true && !res.ok) toast('定位文件失败', res.detail || '文件不存在', 'warning');
  };
  actions.append(editBtn, eagleBtn, copyBtn, revealBtn);
  pane.append(actions, el('div', 'path-line selectable', s.path));

  if (!state.waveformCache.has(s.path)) {
    try {
      const wf = await api('sounds/waveform?path=' + encodeURIComponent(s.path));
      state.waveformCache.set(s.path, wf.peaks || []);
    } catch {
      state.waveformCache.set(s.path, []);
    }
  }
  drawSoundWaveform(s.path);
}

function drawSoundWaveform(filePath) {
  const canvas = $('sound-wave-canvas');
  if (!canvas) return;
  const peaks = state.waveformCache.get(filePath) || [];
  const ctx = canvas.getContext('2d');
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);
  if (!peaks.length) return;
  const isPlayingThis = state.playingPath === filePath && audioEl.duration > 0;
  const ratio = isPlayingThis ? (audioEl.currentTime / audioEl.duration) : 0;
  const barW = Math.max(1.5, w / peaks.length - 1);
  peaks.forEach((pk, i) => {
    const x = (i / peaks.length) * w;
    const bh = Math.max(3, pk * (h - 6));
    const y = (h - bh) / 2;
    const played = isPlayingThis && (i / peaks.length) <= ratio;
    ctx.fillStyle = played ? (i / peaks.length < 0.65 ? '#ff2a3c' : '#facc15') : 'rgba(255, 88, 100, 0.32)';
    ctx.fillRect(x, y, barW, bh);
  });
}

function openSoundEditModal(sound) {
  const existing = (state.prefs.overrides || {})[sound.id] || {};
  let titleInput;
  let tagsInput;
  openGenericModal(
    '编辑中文名称与关键词',
    body => {
      body.append(el('div', 'muted small', sound.originalName));
      titleInput = el('input', 'text-input');
      titleInput.placeholder = '中文名称';
      titleInput.value = existing.title || sound.title;
      tagsInput = el('input', 'text-input');
      tagsInput.placeholder = '关键词（逗号分隔）';
      tagsInput.value = existing.tags || (sound.tags || []).join('，');
      body.append(titleInput, tagsInput);
    },
    [
      {
        label: '恢复默认',
        cls: 'ghost small',
        onClick: async close => {
          const r = await api('sounds/override', 'POST', { sound_id: sound.id, reset: true });
          state.prefs.overrides = r.overrides;
          close();
          await querySounds();
        }
      },
      { label: '取消', cls: 'ghost small', onClick: close => close() },
      {
        label: '保存',
        cls: 'primary small',
        onClick: async close => {
          const r = await api('sounds/override', 'POST', { sound_id: sound.id, title: titleInput.value, tags: tagsInput.value });
          state.prefs.overrides = r.overrides;
          close();
          await querySounds();
        }
      }
    ]
  );
}

$('sound-toggle-tree').onclick = () => { state.showFolderTree = !state.showFolderTree; renderSoundFolderTree(); };
$('sound-expand-toggle').onclick = () => {
  if (state.expandedFolders.size) state.expandedFolders.clear();
  else for (const r of state.soundSnapshot.folderTree || []) state.expandedFolders.add(r.id);
  renderSoundFolderTree();
};
$('sound-add-folder').onclick = async () => {
  if (!bridge) return;
  const picked = await bridge.chooseDialog({ title: '选择本地音效文件夹', properties: ['openDirectory', 'multiSelections'] });
  if (!picked.length) return;
  const next = Array.from(new Set([...(state.prefs.soundRoots || []), ...picked]));
  const res = await api('cutvault/prefs', 'PUT', { patch: { soundRoots: next } });
  state.prefs = res.prefs;
  await indexAndLoadSounds();
};
$('sound-add-apple').onclick = async () => {
  if (!state.appleSoundRoot) return;
  const next = Array.from(new Set([...(state.prefs.soundRoots || []), state.appleSoundRoot]));
  const res = await api('cutvault/prefs', 'PUT', { patch: { soundRoots: next } });
  state.prefs = res.prefs;
  await indexAndLoadSounds();
};
$('sound-sources-btn').onclick = () => {
  openGenericModal(
    '已添加的音效来源',
    body => {
      const roots = state.prefs.soundRoots || [];
      if (!roots.length) { body.append(el('div', 'empty-box', '尚未添加来源')); return; }
      for (const r of roots) {
        const row = el('div', 'field-row');
        row.append(el('span', 'path-line', r));
        const del = el('button', 'danger small', '移除');
        del.onclick = async () => {
          const next = (state.prefs.soundRoots || []).filter(x => x !== r);
          const res = await api('cutvault/prefs', 'PUT', { patch: { soundRoots: next } });
          state.prefs = res.prefs;
          $('generic-backdrop').hidden = true;
          await indexAndLoadSounds();
        };
        row.append(del);
        body.append(row);
      }
    },
    [{ label: '完成', cls: 'primary small', onClick: close => close() }]
  );
};
$('sound-reindex-btn').onclick = indexAndLoadSounds;
$('sound-search').oninput = e => { state.soundQuery = e.target.value; querySounds(); };
$('sound-category-select').onchange = e => { state.soundCategory = e.target.value; querySounds(); };
$('sound-source-select').onchange = e => { state.soundSource = e.target.value; state.soundFolder = ''; querySounds(); };
$('sound-sort-select').onchange = e => { state.soundSort = e.target.value; querySounds(); };
$('sound-include-sub').onchange = e => { state.soundIncludeSub = e.target.checked; querySounds(); };
$('sound-clear-folder').onclick = () => { state.soundFolder = ''; querySounds(); };
$('sound-reset-btn').onclick = () => {
  state.soundQuery = ''; $('sound-search').value = '';
  state.soundCategory = '全部分类'; state.soundSource = '全部来源';
  state.soundFilter = '全部音效'; state.soundFolder = '';
  for (const b of document.querySelectorAll('#sound-filter-seg button')) b.classList.toggle('selected', b.dataset.filter === '全部音效');
  populateSoundDropdowns();
  querySounds();
};
for (const b of document.querySelectorAll('#sound-filter-seg button')) {
  b.onclick = () => {
    state.soundFilter = b.dataset.filter;
    for (const x of document.querySelectorAll('#sound-filter-seg button')) x.classList.toggle('selected', x === b);
    querySounds();
  };
}
$('tr-play').onclick = () => {
  const s = state.soundItems.find(x => x.id === state.selectedSoundId);
  if (s) playAudioFile(s.path, s.title, { soundId: s.id });
};
const stepSound = delta => {
  if (!state.soundItems.length) return;
  const idx = state.soundItems.findIndex(x => x.id === state.selectedSoundId);
  const nextIdx = Math.min(Math.max(0, (idx < 0 ? 0 : idx) + delta), state.soundItems.length - 1);
  const s = state.soundItems[nextIdx];
  state.selectedSoundId = s.id;
  playAudioFile(s.path, s.title, { soundId: s.id });
  renderSoundList();
  renderSoundDetail();
};
$('tr-prev').onclick = () => stepSound(-1);
$('tr-next').onclick = () => stepSound(1);

// ---------- 3 & 4 & 6. VIDEO DOWNLOADER, NCM CONVERTER, HISTORY & POPUP QUEUE ----------

function buildJobCard(j) {
  const m = j.metadata || {};
  const card = el('article', 'job-card');
  const isAudio = j.kind === 'convert';
  const thumb = m.thumbnail ? el('img', 'thumb') : el('div', 'thumb thumb-ph' + (isAudio ? ' audio' : ''), isAudio ? '♫' : '▷');
  if (m.thumbnail) { thumb.src = m.thumbnail; thumb.alt = '封面'; thumb.loading = 'lazy'; thumb.referrerPolicy = 'no-referrer'; }
  card.append(thumb);

  const body = el('div');
  const top = el('div', 'job-top');
  const kindLabel = { inspect: '解析', download: '下载', convert: 'BGM 转换' }[j.kind] || j.kind;
  top.append(el('span', 'job-platform', `${j.platform} · ${kindLabel}`), el('span', 'status-pill ' + j.status, JOB_LABELS[j.status] || j.status));
  body.append(top, el('h3', 'job-title selectable', m.title || j.url));
  const sub = m.title ? [m.author, fmtDuration(m.duration)].filter(Boolean).join(' · ') : (['failed', 'interrupted'].includes(j.status) ? '链接已识别，资源尚未取得' : '等待本地引擎返回信息');
  body.append(el('div', 'muted small', sub));

  if (j.status === 'running') {
    const p = j.progress || {};
    const bar = el('progress', 'neon-progress');
    if (p.total) { bar.max = p.total; bar.value = p.downloaded || 0; }
    body.append(bar, el('div', 'muted small', p.phase === 'processing' ? '正在合并音视频…' : `${fmtBytes(p.downloaded)} / ${fmtBytes(p.total)}`));
  }

  const actions = el('div', 'btn-group');
  actions.style?.setProperty?.('margin-top', '0'); // no-op safety

  if (['抖音', '小红书', '淘宝/天猫', '京东', '亚马逊'].includes(j.platform) && ['failed', 'interrupted'].includes(j.status) && bridge) {
    const b = el('button', 'primary small', j.platform === '抖音' ? '打开抖音并验证' : j.platform === '小红书' ? '打开小红书并验证' : '打开商品视频');
    b.onclick = () => bridge.openVerification({ jobId: j.id, platform: j.platform, url: j.url });
    actions.append(b);
  }
  if (['YouTube', 'X', 'Facebook'].includes(j.platform) && ['failed', 'interrupted'].includes(j.status) && bridge) {
    const openB = el('button', 'ghost small', '浏览器打开原视频');
    openB.onclick = () => bridge.openExternal(j.url);
    const impB = el('button', 'primary small', `导入 ${j.platform} Cookie 并重试`);
    impB.onclick = async () => {
      const r = await bridge.importCookieFile({ jobId: j.id, platform: j.platform });
      if (r.ok) { toast('已导入会话', '任务已重新排队', 'success'); pollMediaState(); }
      else if (!r.canceled) toast('导入失败', r.detail, 'error');
    };
    actions.append(openB, impB);
  }

  if (j.kind === 'inspect' && j.status === 'completed' && m.entries?.length) {
    const sel = el('select');
    for (const ent of m.entries) sel.add(new Option(`${ent.title} · ${fmtDuration(ent.duration)}`, ent.id));
    const b = el('button', 'primary small', '解析所选视频');
    b.onclick = async () => { await api('select', 'POST', { source_id: j.id, media_id: sel.value }); await pollMediaState(); };
    actions.append(sel, b);
  }

  if (j.kind === 'inspect' && j.status === 'completed' && !m.entries?.length) {
    const sel = el('select');
    sel.add(new Option('最佳可用画质', 'best'));
    for (const h of m.heights || []) sel.add(new Option(`最高 ${h}p`, String(h)));
    sel.value = state.selectedQuality[j.id] || 'best';
    sel.onchange = () => { state.selectedQuality[j.id] = sel.value; };
    const b = el('button', 'primary small', '下载视频');
    b.onclick = async () => {
      const r = await api('download', 'POST', { source_id: j.id, quality: state.selectedQuality[j.id] || 'best' });
      toast(r.reused ? '复用本地已有视频' : '已加入下载队列', '可点击右上角「下载队列」查看实时进度', 'success');
      await pollMediaState();
    };
    actions.append(sel, b);
  }

  if (['queued', 'running'].includes(j.status)) {
    const c = el('button', 'ghost small', '取消');
    c.onclick = async () => { await api(`jobs/${j.id}/cancel`, 'POST'); await pollMediaState(); };
    actions.append(c);
  }
  if (['failed', 'cancelled', 'interrupted'].includes(j.status)) {
    const r = el('button', 'ghost small', '重试');
    r.onclick = async () => { await api(`jobs/${j.id}/retry`, 'POST'); await pollMediaState(); };
    actions.append(r);
  }

  if (j.files?.length) {
    const first = j.files[0];
    if (/\.(mp3|wav|m4a|flac|aiff|ogg)$/i.test(first)) {
      const playingThis = state.playingPath === first && !audioEl.paused;
      const pBtn = el('button', 'play-btn small' + (playingThis ? ' playing' : ''), playingThis ? '⏸ 暂停试听' : '▶ 试听 BGM');
      pBtn.onclick = () => playAudioFile(first, m.title || first.split(/[\\/]/).pop());
      actions.append(pBtn);
    }
    const imported = (state.prefs.eagleImportedJobIDs || []).includes(j.id);
    const eBtn = el('button', 'eagle-btn small' + (imported ? ' imported' : ''), imported ? '✓ 已入库 Eagle' : '✦ 发送到 Eagle');
    eBtn.onclick = () => sendJobToEagle(j, false);
    actions.append(eBtn);

    if (bridge) {
      const cp = el('button', 'ghost small', '复制文件');
      cp.onclick = async () => {
        const res = await bridge.copyFilePaths(j.files, j.directory);
        if (res === true || res?.ok) toast('已复制文件', '可直接粘贴到资源管理器、Premiere Pro 或剪映', 'success');
        else toast('复制文件失败', res?.detail || '未找到对应本地文件', 'error');
      };
      const rev = el('button', 'ghost small', '定位文件');
      rev.onclick = async () => {
        const res = await bridge.revealInFolder(first, j.directory);
        if (res && res !== true && !res.ok) toast('定位文件失败', res.detail || '文件或目录不存在', 'warning');
        else if (res?.openedDirOnly) toast('已打开所在文件夹', '原文件名已变更，已定位到任务保存目录', 'info');
      };
      actions.append(cp, rev);
    }
  }

  body.append(el('div', 'path-line selectable', (isAudio ? '源文件：' : '链接：') + j.url));
  if (actions.childNodes.length) {
    const actWrap = el('div', 'toolbar-row');
    actWrap.append(actions);
    body.append(actWrap);
  }
  if (j.error) body.append(el('div', 'err-box', j.error));
  if (j.warning) {
    const d = el('details', 'warn-details');
    d.append(el('summary', '', '解析器提示（点击展开）'), el('p', '', j.warning));
    body.append(d);
  }
  for (const fp of j.files || []) body.append(el('div', 'path-line selectable', fp));

  card.append(body);
  return card;
}

function renderGroupedJobList(container, pillsEl, baseJobs, { platform, search, grouped, collapsedSet, onSelectPlatform }) {
  // Build platform pills
  const counts = new Map();
  for (const j of baseJobs) {
    const p = j.platform || '其他平台';
    counts.set(p, (counts.get(p) || 0) + 1);
  }
  const ordered = Array.from(counts.keys()).sort((a, b) => {
    const ia = PLATFORM_ORDER.indexOf(a);
    const ib = PLATFORM_ORDER.indexOf(b);
    if (ia !== -1 && ib !== -1) return ia - ib;
    if (ia !== -1) return -1;
    if (ib !== -1) return 1;
    return a.localeCompare(b, 'zh-CN');
  });

  if (pillsEl) {
    pillsEl.replaceChildren();
    const mk = (lbl, cnt) => {
      const b = el('button', 'filter-pill' + (platform === lbl ? ' selected' : ''));
      b.type = 'button';
      b.append(el('span', '', lbl), el('span', 'p-count', String(cnt)));
      b.onclick = () => onSelectPlatform(lbl);
      return b;
    };
    pillsEl.append(mk('全部平台', baseJobs.length));
    for (const p of ordered) pillsEl.append(mk(p, counts.get(p)));
  }

  const q = (search || '').trim().toLowerCase();
  const filtered = baseJobs.filter(j => {
    if (platform !== '全部平台' && (j.platform || '其他平台') !== platform) return false;
    if (q) {
      const m = j.metadata || {};
      const hay = [m.title, m.author, j.platform, j.url, j.resolved_url].filter(Boolean).join(' ').toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  container.replaceChildren();
  if (!filtered.length) {
    container.append(el('div', 'empty-box', '当前条件下暂无记录'));
    return;
  }

  if (!grouped || platform !== '全部平台') {
    for (const j of filtered) container.append(buildJobCard(j));
    return;
  }

  const groups = new Map();
  for (const j of filtered) {
    const p = j.platform || '其他平台';
    if (!groups.has(p)) groups.set(p, []);
    groups.get(p).push(j);
  }
  for (const p of ordered) {
    const list = groups.get(p);
    if (!list || !list.length) continue;
    const isCollapsed = collapsedSet.has(p);
    const sec = el('div', 'platform-group');
    const head = el('button', 'platform-group-header');
    head.type = 'button';
    const left = el('div', 'platform-group-title');
    left.append(el('span', 'platform-dot'), el('span', '', p));
    const right = el('span', 'muted small', `${list.length} 条 · ${isCollapsed ? '▸ 展开' : '▾ 收起'}`);
    head.append(left, right);
    head.onclick = () => {
      if (isCollapsed) collapsedSet.delete(p);
      else collapsedSet.add(p);
      renderMediaViews();
    };
    sec.append(head);
    if (!isCollapsed) {
      const body = el('div', 'platform-group-body');
      for (const j of list) body.append(buildJobCard(j));
      sec.append(body);
    }
    container.append(sec);
  }
}

function renderMediaViews() {
  if (!state.mlSnapshot) return;
  const all = state.mlSnapshot.jobs || [];

  // Update badges
  const dlAll = all.filter(j => j.kind === 'download');
  const activeDl = dlAll.filter(j => ['queued', 'running'].includes(j.status)).length;
  const activeConv = all.filter(j => j.kind === 'convert' && ['queued', 'running'].includes(j.status)).length;

  const navDl = $('nav-dl-badge');
  navDl.textContent = String(activeDl);
  navDl.hidden = activeDl === 0;
  $('nav-ncm-badge').textContent = activeConv > 0 ? String(activeConv) : 'BGM';
  $('queue-count-badge').textContent = activeDl > 0 ? `${activeDl} 进行中` : String(dlAll.length);
  $('queue-count-badge').className = 'queue-badge' + (activeDl > 0 ? ' busy' : '');
  $('queue-dot').className = 'dot ' + (activeDl > 0 ? 'busy' : 'lime');
  bridge?.reportBusyState({ activeDownloads: activeDl, activeConverts: activeConv });

  $('ncm-dir-hint').textContent = state.mlSnapshot.directory ? `输出位置：${state.mlSnapshot.directory}/NCM转MP3` : '';

  // Render Video Downloader
  if (state.tab === 'download') {
    const base = all.filter(j => j.kind !== 'convert' && (state.dlKind === 'all' || j.kind === state.dlKind));
    renderGroupedJobList($('dl-jobs-list'), $('dl-platform-pills'), base, {
      platform: state.dlPlatform,
      search: state.dlSearch,
      grouped: state.dlGrouped,
      collapsedSet: state.dlCollapsed,
      onSelectPlatform: p => { state.dlPlatform = p; renderMediaViews(); }
    });
  }

  // Render NCM Converter
  if (state.tab === 'convert') {
    const convJobs = all.filter(j => j.kind === 'convert');
    const cList = $('ncm-jobs-list');
    cList.replaceChildren();
    if (!convJobs.length) cList.append(el('div', 'empty-box', '还没有 NCM 转换任务，选择本机 .ncm 文件即可批量转换为高品质 MP3 并自动送入 Eagle。'));
    else for (const j of convJobs) cList.append(buildJobCard(j));
  }

  // Render File History
  if (state.tab === 'history') {
    const completed = all.filter(j => ['download', 'convert'].includes(j.kind) && j.status === 'completed');
    renderGroupedJobList($('hist-jobs-list'), $('hist-platform-pills'), completed, {
      platform: state.histPlatform,
      search: state.histSearch,
      grouped: state.histGrouped,
      collapsedSet: state.histCollapsed,
      onSelectPlatform: p => { state.histPlatform = p; renderMediaViews(); }
    });
  }

  if (state.queueOpen) renderQueueModal();
}

function setQueueModal(open) {
  state.queueOpen = open;
  $('queue-backdrop').hidden = !open;
  if (open) renderQueueModal();
}

function renderQueueModal() {
  if (!state.mlSnapshot) return;
  const allDownloads = (state.mlSnapshot.jobs || []).filter(j => j.kind === 'download');
  const active = allDownloads.filter(j => ['queued', 'running', 'cancelling'].includes(j.status));
  const done = allDownloads.filter(j => j.status === 'completed').length;
  const failed = allDownloads.filter(j => ['failed', 'interrupted'].includes(j.status)).length;
  $('queue-summary').textContent = `当前进行中 / 排队 ${active.length} 个 · 已完成 ${done} 个 · 失败 / 中断 ${failed} 个`;

  const list = state.queueTab === 'active' ? active : allDownloads;
  const body = $('queue-body');
  body.replaceChildren();
  if (!list.length) {
    body.append(el('div', 'empty-box', state.queueTab === 'active' ? '当前没有正在下载的视频任务' : '暂无下载记录'));
    return;
  }
  for (const j of list) body.append(buildJobCard(j));
}

$('open-queue-btn').onclick = () => setQueueModal(true);
$('close-queue-btn').onclick = () => setQueueModal(false);
$('queue-backdrop').addEventListener('click', e => { if (e.target === $('queue-backdrop')) setQueueModal(false); });
for (const b of document.querySelectorAll('#queue-tab-seg button')) {
  b.onclick = () => {
    state.queueTab = b.dataset.qtab;
    for (const x of document.querySelectorAll('#queue-tab-seg button')) x.classList.toggle('selected', x === b);
    renderQueueModal();
  };
}

$('dl-parse-btn').onclick = async () => {
  const b = $('dl-parse-btn');
  b.disabled = true;
  try {
    const r = await api('inspect', 'POST', { text: $('dl-share-input').value });
    toast('已加入解析队列', `共 ${r.jobs.length} 个链接`, 'success');
    await pollMediaState();
  } catch (e) {
    toast('解析失败', e.message, 'error');
  } finally {
    b.disabled = false;
  }
};
$('dl-paste-btn').onclick = async () => {
  if (!bridge) return;
  const clip = await bridge.readClipboard();
  let text = clip.text || '';
  if (clip.html) {
    const doc = new DOMParser().parseFromString(clip.html, 'text/html');
    for (const a of doc.querySelectorAll('a[href]')) {
      const h = a.getAttribute('href');
      if (/^https?:\/\//i.test(h) && !text.includes(h)) text += '\n' + h;
    }
  }
  if (!text.trim()) { toast('剪贴板为空', '请先复制视频分享链接', 'warning'); return; }
  $('dl-share-input').value = text.trim();
  $('dl-parse-btn').click();
};
$('dl-all-btn').onclick = async () => {
  for (const j of state.mlSnapshot?.jobs || []) {
    if (j.kind === 'inspect' && j.status === 'completed' && !j.metadata?.entries?.length) {
      await api('download', 'POST', { source_id: j.id, quality: state.selectedQuality[j.id] || 'best' });
    }
  }
  toast('已提交全部下载', '可点击右上角「下载队列」查看进度', 'success');
  await pollMediaState();
};
$('dl-group-toggle').onclick = () => {
  state.dlGrouped = !state.dlGrouped;
  $('dl-group-toggle').classList.toggle('active-toggle', state.dlGrouped);
  $('dl-group-toggle').textContent = state.dlGrouped ? '按平台分组' : '时间线视图';
  renderMediaViews();
};
for (const b of document.querySelectorAll('#dl-kind-seg button')) {
  b.onclick = () => {
    state.dlKind = b.dataset.kind;
    for (const x of document.querySelectorAll('#dl-kind-seg button')) x.classList.toggle('selected', x === b);
    renderMediaViews();
  };
}
$('dl-search').oninput = e => { state.dlSearch = e.target.value; renderMediaViews(); };
$('hist-group-toggle').onclick = () => {
  state.histGrouped = !state.histGrouped;
  $('hist-group-toggle').classList.toggle('active-toggle', state.histGrouped);
  $('hist-group-toggle').textContent = state.histGrouped ? '按平台分组' : '时间线视图';
  renderMediaViews();
};
$('hist-search').oninput = e => { state.histSearch = e.target.value; renderMediaViews(); };

// NCM actions
$('ncm-choose-btn').onclick = async () => {
  if (!bridge) return;
  const picked = await bridge.chooseDialog({
    title: '选择 NCM 音频文件',
    properties: ['openFile', 'multiSelections'],
    filters: [{ name: '网易云 NCM 音频', extensions: ['ncm'] }]
  });
  if (!picked.length) return;
  const prev = $('ncm-paths-input').value.split('\n').map(s => s.trim()).filter(Boolean);
  $('ncm-paths-input').value = Array.from(new Set([...prev, ...picked])).slice(0, 50).join('\n');
};
$('ncm-start-btn').onclick = async () => {
  const paths = $('ncm-paths-input').value.split('\n').map(s => s.trim()).filter(Boolean);
  if (!paths.length) { toast('请先选择 NCM 文件', '', 'warning'); return; }
  try {
    const r = await api('convert-ncm', 'POST', { paths, quality: $('ncm-quality-select').value });
    toast('已加入转换队列', `共 ${r.jobs.length} 个 NCM 文件`, 'success');
    await pollMediaState();
  } catch (e) {
    toast('转换提交失败', e.message, 'error');
  }
};
$('ncm-open-settings').onclick = () => switchTab('settings');
$('ncm-launch-eagle').onclick = launchEagle;

// ---------- 5. BGM ORGANIZER (PREMIUMBEAT -> EAGLE) ----------

async function ingestBGMPaths(paths) {
  if (!paths || !paths.length) return;
  setStatus('正在解析 PremiumBeat 元数据（Mood / Genre / BPM / 版本）…');
  try {
    const res = await api('bgm/scan', 'POST', { paths, style: $('bgm-style-select').value });
    const existing = new Set(state.bgmTracks.map(x => x.id));
    const added = (res.tracks || []).filter(t => !existing.has(t.id));
    state.bgmTracks.push(...added);
    if (!state.bgmFocusedId && state.bgmTracks.length) state.bgmFocusedId = state.bgmTracks[0].id;
    renderBGMTracks();
    const pbCount = added.filter(t => t.sourceProvider === 'PremiumBeat').length;
    toast(`已解析 ${added.length} 首音频`, pbCount ? `识别到 ${pbCount} 首 PremiumBeat 并自动提取情绪与曲风标签` : '已提取基础元数据', 'success');
  } catch (e) {
    toast('BGM 解析失败', e.message, 'error');
  }
}

function bgmFilteredTracks() {
  const q = ($('bgm-search').value || '').trim().toLowerCase();
  const role = $('bgm-role-filter').value;
  const hideStems = $('bgm-hide-stems').checked;
  return state.bgmTracks.filter(t => {
    if (hideStems && role !== '分轨' && t.role === '分轨') return false;
    if (role !== '全部' && t.role !== role) return false;
    if (q) {
      const hay = [t.displayName, t.artist, t.fileName, t.sourceProvider, ...(t.tags || []), ...(t.rawMoods || []), ...(t.rawGenres || []), t.bpm ? `${t.bpm} bpm` : ''].join(' ').toLowerCase();
      return q.split(/\s+/).every(tok => hay.includes(tok));
    }
    return true;
  });
}

function playBGMTrack(track) {
  state.bgmFocusedId = track.id;
  const chorus = $('bgm-chorus-start').checked && track.duration > 18 ? track.duration * 0.30 : 0;
  playAudioFile(track.filePath, track.displayName, { startOffset: chorus });
}

function tagPillClass(tag) {
  if (tag === 'BGM' || tag === 'PremiumBeat') return 'tag-pill red';
  if (tag.endsWith('BPM') || tag.endsWith('节奏') || tag.endsWith('高能')) return 'tag-pill yellow';
  if (['15s', '30s', '60s', '完整版', '短版', '循环段', '分轨', 'MP3', 'WAV'].includes(tag)) return 'tag-pill gray';
  return 'tag-pill';
}

function renderBGMTracks() {
  const hasAny = state.bgmTracks.length > 0;
  $('bgm-empty-state').hidden = hasAny;
  $('bgm-split').hidden = !hasAny;

  const list = bgmFilteredTracks();
  const selectedCount = list.filter(x => x.selected).length;
  $('bgm-import-all-btn').disabled = selectedCount === 0;
  $('bgm-import-all-btn').textContent = `✦ 批量入库 Eagle (${selectedCount})`;
  if (!hasAny) return;

  const listEl = $('bgm-track-list');
  listEl.replaceChildren();
  for (const tr of list) {
    const row = el('div', 'bgm-row' + (tr.id === state.bgmFocusedId ? ' selected' : ''));
    row.onclick = () => { state.bgmFocusedId = tr.id; renderBGMTracks(); };

    const chk = el('input');
    chk.type = 'checkbox';
    chk.checked = Boolean(tr.selected);
    chk.onclick = e => { e.stopPropagation(); tr.selected = chk.checked; renderBGMTracks(); };

    const isPlaying = state.playingPath === tr.filePath && !audioEl.paused;
    const playBtn = el('button', 'sound-play-mini' + (isPlaying ? ' playing' : ''), isPlaying ? '⏸' : '▶');
    playBtn.onclick = e => { e.stopPropagation(); playBGMTrack(tr); renderBGMTracks(); };

    const body = el('div', 'bgm-row-body');
    const head = el('div', 'panel-head');
    const left = el('div', 'heading-left');
    left.append(el('strong', '', tr.displayName));
    if (tr.importedToEagle) left.append(el('span', 'chip lime', '✓ 已入库 Eagle'));
    head.append(left, el('span', 'mono-time', fmtDuration(tr.duration)));
    body.append(head);

    const sub = [tr.artist, tr.bpm ? `${tr.bpm} BPM` : '', tr.fileExtension, fmtBytes(tr.fileSize)].filter(Boolean).join(' · ');
    body.append(el('div', 'muted small', sub));

    const tagsEl = el('div', 'tag-wrap');
    for (const tg of (tr.tags || []).slice(0, 10)) tagsEl.append(el('span', tagPillClass(tg), tg));
    body.append(tagsEl);

    row.append(chk, playBtn, body);
    listEl.append(row);
  }
  renderBGMInspector();
}

function renderBGMInspector() {
  const pane = $('bgm-inspector');
  pane.replaceChildren();
  const tr = state.bgmTracks.find(x => x.id === state.bgmFocusedId);
  if (!tr) {
    pane.append(el('div', 'empty-box', '点击左侧曲目查看自动解析的元数据与快捷标签墙'));
    return;
  }

  const top = el('div', 'panel-head');
  top.append(el('strong', '', state.bgmBatchMode ? '批量打标模式' : '曲目详情与标签'));
  const batchLbl = el('label', 'check-label');
  const batchChk = el('input');
  batchChk.type = 'checkbox';
  batchChk.checked = state.bgmBatchMode;
  batchChk.onchange = () => { state.bgmBatchMode = batchChk.checked; renderBGMInspector(); };
  batchLbl.append(batchChk, '批量作用于已勾选');
  top.append(batchLbl);
  pane.append(top);

  const nameInput = el('input', 'text-input');
  nameInput.value = tr.displayName;
  nameInput.oninput = () => { tr.displayName = nameInput.value; };
  pane.append(el('div', 'muted small', '入库 Eagle 名称'), nameInput);

  const metaBox = el('div', 'settings-box');
  metaBox.append(el('div', 'muted small', `来源：${tr.sourceProvider} · 作者：${tr.artist || '未知'} · BPM：${tr.bpm || '—'}`));
  if (tr.rawMoods?.length) metaBox.append(el('div', 'muted small', `原始情绪：${tr.rawMoods.join(', ')}`));
  if (tr.rawGenres?.length) metaBox.append(el('div', 'muted small', `原始曲风：${tr.rawGenres.join(', ')}`));
  metaBox.append(el('div', 'path-line', tr.fileName));
  pane.append(metaBox);

  // Editable tags
  const tagBox = el('div', 'tag-wrap');
  for (const tg of tr.tags || []) {
    const pill = el('span', tagPillClass(tg));
    pill.append(el('span', '', tg));
    const rm = el('button', '', '×');
    rm.type = 'button';
    rm.onclick = () => {
      const targets = state.bgmBatchMode ? bgmFilteredTracks().filter(x => x.selected) : [tr];
      for (const item of targets) item.tags = item.tags.filter(x => x !== tg);
      renderBGMTracks();
    };
    pill.append(rm);
    tagBox.append(pill);
  }
  pane.append(el('div', 'muted small', `当前 Eagle 标签 (${(tr.tags || []).length})`), tagBox);

  const customRow = el('div', 'field-row');
  const customIn = el('input', 'text-input');
  customIn.placeholder = '输入自定义标签（逗号分隔，回车添加）';
  const addCustom = () => {
    const parts = customIn.value.split(/[,，、;]+/).map(s => s.trim()).filter(Boolean);
    if (!parts.length) return;
    const targets = state.bgmBatchMode ? bgmFilteredTracks().filter(x => x.selected) : [tr];
    for (const item of targets) {
      for (const p of parts) if (!item.tags.includes(p)) item.tags.push(p);
    }
    customIn.value = '';
    renderBGMTracks();
  };
  customIn.onkeydown = e => { if (e.key === 'Enter') addCustom(); };
  const addBtn = el('button', 'ghost small', '添加');
  addBtn.onclick = addCustom;
  customRow.append(customIn, addBtn);
  pane.append(customRow);

  const mkPresets = (label, list) => {
    pane.append(el('div', 'muted small', label));
    const wrap = el('div', 'tag-wrap');
    for (const tg of list) {
      const active = (tr.tags || []).includes(tg);
      const b = el('button', 'preset-btn' + (active ? ' active' : ''), active ? `✓ ${tg}` : `+ ${tg}`);
      b.type = 'button';
      b.onclick = () => {
        const targets = state.bgmBatchMode ? bgmFilteredTracks().filter(x => x.selected) : [tr];
        const allHave = targets.every(item => item.tags.includes(tg));
        for (const item of targets) {
          if (allHave) item.tags = item.tags.filter(x => x !== tg);
          else if (!item.tags.includes(tg)) item.tags.push(tg);
        }
        renderBGMTracks();
      };
      wrap.append(b);
    }
    pane.append(wrap);
  };
  mkPresets('高频剪辑场景（一键点选）', BGM_SCENE_PRESETS);
  mkPresets('补充情绪 / 质感', BGM_VIBE_PRESETS);

  const sendBtn = el('button', 'primary', tr.importedToEagle ? '再次发送到 Eagle' : '✦ 发送此曲到 Eagle');
  sendBtn.onclick = () => importBGMListToEagle([tr]);
  pane.append(sendBtn);
}

async function importBGMListToEagle(items) {
  if (!items.length) return;
  let okCount = 0;
  for (const tr of items) {
    try {
      const res = await api('eagle/import', 'POST', {
        file_path: tr.filePath,
        name: tr.displayName,
        website: tr.website || '',
        tags: tr.tags || [],
        folder_id: state.prefs.eagleBGMFolderId || '',
        annotation: tr.annotation || '',
        kind: 'bgm'
      });
      state.prefs.eagleImportedAudioPaths = res.importedAudioPaths;
      tr.importedToEagle = true;
      tr.selected = false;
      okCount++;
    } catch (e) {
      toast('Eagle 入库中断', e.message, 'warning', 5000);
      break;
    }
  }
  renderBGMTracks();
  if (okCount > 0) {
    toast(`已成功入库 ${okCount} 首 BGM 到 Eagle`, `统一目标文件夹：${state.prefs.eagleBGMFolderName || '默认根目录'}`, 'success');
  }
}

const chooseBGMInputs = async () => {
  if (!bridge) return;
  const picked = await bridge.chooseDialog({
    title: '选择散落的 BGM 文件夹、音频或 PremiumBeat ZIP 包',
    properties: ['openFile', 'openDirectory', 'multiSelections']
  });
  await ingestBGMPaths(picked);
};
$('bgm-add-btn').onclick = chooseBGMInputs;
$('bgm-empty-add').onclick = chooseBGMInputs;
$('bgm-empty-settings').onclick = () => switchTab('settings');
$('bgm-import-all-btn').onclick = () => importBGMListToEagle(bgmFilteredTracks().filter(x => x.selected));
$('bgm-search').oninput = renderBGMTracks;
$('bgm-role-filter').onchange = renderBGMTracks;
$('bgm-hide-stems').onchange = renderBGMTracks;
$('bgm-select-unimported').onclick = () => {
  for (const t of bgmFilteredTracks()) t.selected = !t.importedToEagle;
  renderBGMTracks();
};
$('bgm-clear-btn').onclick = () => { state.bgmTracks = []; state.bgmFocusedId = null; renderBGMTracks(); };
$('bgm-style-select').onchange = async () => {
  const style = $('bgm-style-select').value;
  await api('cutvault/prefs', 'PUT', { patch: { bgmTagStyle: style } });
  if (!state.bgmTracks.length) return;
  const r = await api('bgm/retag', 'POST', { items: state.bgmTracks, style });
  const map = new Map((r.items || []).map(x => [x.id, x.tags]));
  for (const tr of state.bgmTracks) if (map.has(tr.id)) tr.tags = map.get(tr.id);
  renderBGMTracks();
};

const dropArea = $('bgm-drop-area');
dropArea.addEventListener('dragover', e => { e.preventDefault(); dropArea.classList.add('drag-over'); });
dropArea.addEventListener('dragleave', () => dropArea.classList.remove('drag-over'));
dropArea.addEventListener('drop', async e => {
  e.preventDefault();
  dropArea.classList.remove('drag-over');
  const paths = [];
  for (const f of e.dataTransfer?.files || []) {
    const p = bridge?.getPathForFile(f) || f.path;
    if (p) paths.push(p);
  }
  await ingestBGMPaths(paths);
});

// ---------- 7. EAGLE & SETTINGS ----------

async function refreshEagleStatus() {
  try {
    state.eagle = await api('eagle/status');
    updateEagleTelemetryUI();
    populateSettingsUI();
  } catch {}
}

function updateEagleTelemetryUI() {
  const e = state.eagle;
  $('side-eagle-dot').className = 'dot ' + (e.connected ? 'lime' : 'offline');
  $('side-eagle-text').textContent = e.connected ? `Eagle 已连接${e.libraryName ? ' · ' + e.libraryName : ''}` : 'Eagle 未运行';
  $('ncm-launch-eagle').hidden = e.connected || !e.installed;
  $('ncm-eagle-status').textContent = e.connected
    ? (state.prefs.eagleAutoImportNCM ? `转换后自动入库至「${state.prefs.eagleBGMFolderName || '默认根目录'}」` : `手动入库模式 · 目标「${state.prefs.eagleBGMFolderName || '默认根目录'}」`)
    : '启动正版 Eagle 后即可自动/一键入库 BGM';
}

async function launchEagle() {
  try {
    await api('eagle/launch', 'POST', {});
    toast('正在启动正版 Eagle', '约 3 秒后自动刷新连接', 'info');
    setTimeout(refreshEagleStatus, 3200);
  } catch (e) {
    toast('启动 Eagle 失败', e.message, 'warning');
  }
}

async function sendSingleItemToEagle(payload) {
  try {
    await api('eagle/import', 'POST', payload);
    toast('已发送到 Eagle', payload.name, 'success');
  } catch (e) {
    toast('发送 Eagle 失败', e.message, 'warning', 4800);
  }
}

async function sendJobToEagle(job, automatic) {
  const m = job.metadata || {};
  const isBGM = job.kind === 'convert';
  const folderId = isBGM ? (state.prefs.eagleBGMFolderId || '') : (state.prefs.eagleVideoFolderId || '');
  const rawTags = isBGM ? (state.prefs.eagleBGMTags || 'BGM, NCM') : (state.prefs.eagleVideoTags || '视频素材, 参考');
  const tags = rawTags.split(/[,，、;]+/).map(s => s.trim()).filter(Boolean);
  if (!isBGM && job.platform && !tags.includes(job.platform)) tags.push(job.platform);
  if (isBGM && m.author && !tags.includes(m.author)) tags.push(m.author);

  try {
    for (const fp of job.files || []) {
      const r = await api('eagle/import', 'POST', {
        file_path: fp,
        name: m.title || '',
        website: isBGM ? '' : (job.resolved_url || job.url || ''),
        tags,
        folder_id: folderId,
        annotation: isBGM ? `由剪辑武器库 NCM 转 MP3 入库\n作者：${m.author || ''}` : `由剪辑武器库下载入库（${job.platform}）`,
        job_id: job.id,
        kind: isBGM ? 'bgm' : 'video'
      });
      state.prefs.eagleImportedJobIDs = r.importedJobIDs;
    }
    toast(automatic ? '已自动入库 Eagle' : '已发送到 Eagle', m.title || job.files[0].split(/[\\/]/).pop(), 'success');
    renderMediaViews();
  } catch (e) {
    toast(automatic ? '转换完成，但 Eagle 未运行' : '发送到 Eagle 失败', e.message, 'warning', 4800);
  }
}

function populateSettingsUI() {
  const e = state.eagle;
  const p = state.prefs;
  $('set-eagle-dot').className = 'dot ' + (e.connected ? 'lime' : 'offline');
  $('set-eagle-launch').hidden = e.connected || !e.installed;
  $('set-eagle-desc').textContent = e.connected
    ? `Eagle ${e.version} · 当前资源库：${e.libraryName || '默认库'} · 共 ${(e.folders || []).length} 个文件夹`
    : (e.error || '请先启动正版 Eagle');

  const fillFolders = (sel, currentId, currentName) => {
    sel.replaceChildren();
    sel.add(new Option('默认根目录（未指定文件夹）', ''));
    const list = e.folders || [];
    if (currentId && !list.some(f => f.id === currentId)) {
      sel.add(new Option(`${currentName || currentId}（已记住）`, currentId));
    }
    for (const f of list) sel.add(new Option(f.pathLabel, f.id));
    sel.value = currentId || '';
  };
  fillFolders($('set-bgm-folder'), p.eagleBGMFolderId, p.eagleBGMFolderName);
  fillFolders($('set-video-folder'), p.eagleVideoFolderId, p.eagleVideoFolderName);

  $('set-auto-ncm').checked = p.eagleAutoImportNCM !== false;
  $('set-auto-video').checked = Boolean(p.eagleAutoImportVideo);
  $('set-bgm-tags').value = p.eagleBGMTags || 'BGM, NCM';
  $('set-video-tags').value = p.eagleVideoTags || '视频素材, 参考';
  $('set-eagle-token').value = p.eagleAPIToken || '';

  if (state.mlSnapshot) {
    if (document.activeElement !== $('set-dl-dir')) $('set-dl-dir').value = state.mlSnapshot.directory || '';
    $('set-disk-info').textContent = state.mlSnapshot.free_bytes != null
      ? `所在磁盘剩余可用空间 ${(state.mlSnapshot.free_bytes / 1073741824).toFixed(1)} GB`
      : '';
    $('set-engine-ver').textContent = `Engine ${state.mlSnapshot.version} · yt-dlp ${state.mlSnapshot.extractor_version}`;
    const sess = state.mlSnapshot.sessions || [];
    $('set-sessions-info').textContent = sess.length ? `内存中已加载会话：${sess.join('、')}` : '当前无已导入的临时平台会话（退出即焚）';
  }
}

$('set-eagle-launch').onclick = launchEagle;
$('set-eagle-refresh').onclick = refreshEagleStatus;
$('set-save-eagle').onclick = async () => {
  const bgmId = $('set-bgm-folder').value;
  const vidId = $('set-video-folder').value;
  const folders = state.eagle.folders || [];
  const patch = {
    eagleAutoImportNCM: $('set-auto-ncm').checked,
    eagleAutoImportVideo: $('set-auto-video').checked,
    eagleBGMFolderId: bgmId,
    eagleBGMFolderName: folders.find(f => f.id === bgmId)?.pathLabel || '默认根目录',
    eagleVideoFolderId: vidId,
    eagleVideoFolderName: folders.find(f => f.id === vidId)?.pathLabel || '默认根目录',
    eagleBGMTags: $('set-bgm-tags').value,
    eagleVideoTags: $('set-video-tags').value,
    eagleAPIToken: $('set-eagle-token').value
  };
  const r = await api('cutvault/prefs', 'PUT', { patch });
  state.prefs = r.prefs;
  updateEagleTelemetryUI();
  toast('Eagle 配置已保存', '', 'success');
};

const promptNewEagleFolder = target => {
  let inp;
  openGenericModal(
    '在正版 Eagle 中新建文件夹',
    body => {
      inp = el('input', 'text-input');
      inp.value = target === 'bgm' ? 'BGM' : '视频参考';
      body.append(el('div', 'muted small', '将在当前打开的 Eagle 资源库创建并自动设为目标夹。'), inp);
    },
    [
      { label: '取消', cls: 'ghost small', onClick: close => close() },
      {
        label: '创建并选用',
        cls: 'primary small',
        onClick: async close => {
          try {
            const r = await api('eagle/folder', 'POST', { folder_name: inp.value });
            state.eagle = r.status;
            const patch = target === 'bgm'
              ? { eagleBGMFolderId: r.folder.id, eagleBGMFolderName: r.folder.pathLabel }
              : { eagleVideoFolderId: r.folder.id, eagleVideoFolderName: r.folder.pathLabel };
            const pr = await api('cutvault/prefs', 'PUT', { patch });
            state.prefs = pr.prefs;
            close();
            updateEagleTelemetryUI();
            populateSettingsUI();
            toast('已创建 Eagle 文件夹', r.folder.pathLabel, 'success');
          } catch (e) {
            toast('创建失败', e.message, 'error');
          }
        }
      }
    ]
  );
};
$('set-create-bgm-folder').onclick = () => promptNewEagleFolder('bgm');
$('set-create-video-folder').onclick = () => promptNewEagleFolder('video');

$('set-choose-dir').onclick = async () => {
  if (!bridge) return;
  const picked = await bridge.chooseDialog({ title: '选择下载与 NCM 转换保存目录', properties: ['openDirectory'] });
  if (picked[0]) $('set-dl-dir').value = picked[0];
};
$('set-save-dir').onclick = async () => {
  try {
    await api('settings', 'PUT', { directory: $('set-dl-dir').value });
    toast('保存目录已更新', $('set-dl-dir').value, 'success');
    await pollMediaState();
  } catch (e) {
    toast('保存目录失败', e.message, 'error');
  }
};
$('set-clear-sessions').onclick = async () => {
  try {
    await api('sessions/clear', 'POST', {});
    toast('临时会话已清空', '', 'success');
    await pollMediaState();
  } catch (e) {
    toast('清除失败', e.message, 'error');
  }
};

// ---------- Polling & Bootstrap ----------

async function pollMediaState() {
  try {
    state.mlSnapshot = await api('state');
    $('side-engine-dot').className = 'dot lime';
    $('side-engine-text').textContent = '本地引擎在线';

    const jobs = state.mlSnapshot.jobs || [];
    if (!state.baselineInit) {
      state.baselineInit = true;
      for (const j of jobs) if (j.status === 'completed') state.baselineCompleted.add(j.id);
    } else {
      for (const j of jobs) {
        if (j.status !== 'completed' || !j.files?.length) continue;
        if (state.baselineCompleted.has(j.id) || state.autoTriggered.has(j.id)) continue;
        state.baselineCompleted.add(j.id);
        const shouldAuto = (j.kind === 'convert' && state.prefs.eagleAutoImportNCM !== false) ||
          (j.kind === 'download' && Boolean(state.prefs.eagleAutoImportVideo));
        if (shouldAuto) {
          state.autoTriggered.add(j.id);
          sendJobToEagle(j, true);
        }
      }
    }
    renderMediaViews();
    if (state.tab === 'settings') populateSettingsUI();
  } catch {
    $('side-engine-dot').className = 'dot offline';
    $('side-engine-text').textContent = '引擎重连中…';
  }
}

bridge?.onVerificationSubmitted?.(info => {
  toast('平台验证已应用', `${info.platform} 任务已重新排队`, 'success');
  pollMediaState();
});

async function bootstrap() {
  try {
    const boot = await api('cutvault/bootstrap');
    state.platform = boot.platform || 'macos';
    if (state.platform === 'windows' || bridge?.platform === 'win32') {
      applyWindowsPlatformUI();
    }
    state.prefs = boot.prefs || {};
    state.eagle = boot.eagle || state.eagle;
    state.appleSoundRoot = boot.appleSoundRoot || null;
    $('sound-add-apple').hidden = !state.appleSoundRoot;
    $('side-platform-meta').textContent = `CUTVAULT ${boot.version} · ${state.platform.toUpperCase()}`;
    const verEl = document.querySelector('.status-ver');
    if (verEl) verEl.textContent = `CUTVAULT ${boot.version} · CROSS-PLATFORM`;
    $('bgm-style-select').value = state.prefs.bgmTagStyle || '中文简洁';
    $('tr-vol').value = String(state.prefs.previewVolume ?? 0.55);
    audioEl.volume = Number($('tr-vol').value);
    updateEagleTelemetryUI();
    renderCacheView();
    if (!state.prefs.onboardingWelcomeSeen) {
      openWelcomeModal();
    } else {
      maybeShowTabGuide(state.tab, false);
    }
    await pollMediaState();
    setInterval(pollMediaState, 1600);
  } catch (e) {
    toast('初始化失败', e.message, 'error', 6000);
  }
}

bootstrap();
