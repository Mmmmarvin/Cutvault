'use strict';

const { app, BrowserWindow, clipboard, dialog, ipcMain, Menu, nativeTheme, screen, session, shell } = require('electron');
const { spawn } = require('child_process');
const crypto = require('crypto');
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');

nativeTheme.themeSource = 'dark';

const singleLock = app.requestSingleInstanceLock();
if (!singleLock) {
  app.quit();
  process.exit(0);
}

let mainWindow = null;
let backendProc = null;
let backendBaseURL = '';
let backendToken = crypto.randomBytes(24).toString('hex');
let isQuitting = false;
let busyState = { activeDownloads: 0, activeConverts: 0, cleaning: false };

const PLATFORM_DOMAINS = {
  '抖音': ['douyin.com', 'iesdouyin.com'],
  '小红书': ['xiaohongshu.com', 'xhslink.com', 'xhslink.cn'],
  'YouTube': ['youtube.com', 'youtu.be', 'youtube-nocookie.com'],
  'X': ['x.com', 'twitter.com', 't.co'],
  'Facebook': ['facebook.com', 'fb.watch', 'fb.com'],
  '淘宝/天猫': ['taobao.com', 'tmall.com', 'tb.cn'],
  '京东': ['jd.com', '3.cn', 'jd.hk'],
  '亚马逊': ['amazon.com', 'amazon.cn', 'amazon.co.jp', 'amazon.co.uk', 'amazon.de', 'amazon.fr', 'amazon.it', 'amazon.es', 'amazon.ca', 'amazon.com.au', 'amazon.in', 'amzn.to']
};

function matchesPlatformDomain(rawUrl, platform) {
  try {
    const u = new URL(rawUrl);
    if (u.protocol !== 'https:') return false;
    const host = u.hostname.toLowerCase();
    const list = PLATFORM_DOMAINS[platform] || [];
    return list.some(d => host === d || host.endsWith('.' + d));
  } catch {
    return false;
  }
}

function isTrustedSender(event) {
  if (!backendBaseURL) return false;
  try {
    const rawUrl = event?.senderFrame?.url || event?.sender?.getURL?.() || '';
    if (!rawUrl) return false;
    const senderUrl = new URL(rawUrl);
    const base = new URL(backendBaseURL);
    return senderUrl.hostname === '127.0.0.1' && senderUrl.port === base.port;
  } catch {
    return false;
  }
}

const MEDIA_EXT_RE = /\.(mp4|mkv|webm|mov|m4v|flv|ts|avi|mp3|wav|flac|m4a|aac|ogg)$/i;

function canonicalPath(p) {
  const abs = path.resolve(String(p));
  try {
    return fs.realpathSync.native ? fs.realpathSync.native(abs) : fs.realpathSync(abs);
  } catch {
    return abs;
  }
}

function findMediaInDirectory(dirPath) {
  try {
    const dir = canonicalPath(dirPath);
    if (!fs.existsSync(dir) || !fs.statSync(dir).isDirectory()) return [];
    const entries = fs.readdirSync(dir)
      .map(name => path.join(dir, name))
      .filter(full => {
        try {
          return fs.statSync(full).isFile() && MEDIA_EXT_RE.test(full);
        } catch {
          return false;
        }
      });
    entries.sort((a, b) => {
      try {
        return fs.statSync(b).mtimeMs - fs.statSync(a).mtimeMs;
      } catch {
        return 0;
      }
    });
    return entries.map(canonicalPath);
  } catch {
    return [];
  }
}

function resolveExistingMediaPath(rawPath, fallbackDir) {
  const candidates = [];
  if (typeof rawPath === 'string' && rawPath.trim()) {
    const normalized = path.resolve(rawPath.trim());
    if (fs.existsSync(normalized)) {
      const real = canonicalPath(normalized);
      const isDir = fs.statSync(real).isDirectory();
      return { file: isDir ? null : real, dir: isDir ? real : path.dirname(real) };
    }
    candidates.push(path.dirname(normalized));
  }
  if (typeof fallbackDir === 'string' && fallbackDir.trim()) {
    candidates.unshift(path.resolve(fallbackDir.trim()));
  }
  for (const dir of candidates) {
    if (!dir) continue;
    try {
      if (fs.existsSync(dir) && fs.statSync(dir).isDirectory()) {
        const media = findMediaInDirectory(dir);
        if (media.length) return { file: media[0], dir: canonicalPath(dir), recovered: true };
        return { file: null, dir: canonicalPath(dir), recovered: false };
      }
    } catch {}
  }
  return { file: null, dir: null, recovered: false };
}

function copyWindowsFilesPowerShell(paths) {
  return new Promise(resolve => {
    const b64 = Buffer.from(JSON.stringify(paths), 'utf8').toString('base64');
    const script = [
      'Add-Type -AssemblyName System.Windows.Forms;',
      `$json = [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String('${b64}'));`,
      '$items = ConvertFrom-Json $json;',
      '$col = New-Object System.Collections.Specialized.StringCollection;',
      'foreach ($p in @($items)) { [void]$col.Add([string]$p) };',
      '[System.Windows.Forms.Clipboard]::SetFileDropList($col)'
    ].join(' ');
    const proc = spawn('powershell.exe', ['-NoProfile', '-NonInteractive', '-STA', '-WindowStyle', 'Hidden', '-Command', script], {
      windowsHide: true,
      stdio: ['ignore', 'ignore', 'pipe']
    });
    let err = '';
    proc.stderr.on('data', d => { err += d.toString(); });
    proc.on('error', e => resolve({ ok: false, detail: String(e?.message || e) }));
    proc.on('exit', code => resolve(code === 0 ? { ok: true } : { ok: false, detail: err.trim() || `PowerShell exit ${code}` }));
  });
}

function resolveBackendCommand() {
  if (app.isPackaged) {
    const exe = process.platform === 'win32' ? 'cutvault-server.exe' : 'cutvault-server';
    const binPath = path.join(process.resourcesPath, 'backend', exe);
    return { cmd: binPath, args: [], cwd: path.dirname(binPath) };
  }
  const repoRoot = path.resolve(__dirname, '..');
  const backendDir = path.join(repoRoot, 'backend');
  const venvPy = process.platform === 'win32'
    ? path.join(backendDir, '.venv', 'Scripts', 'python.exe')
    : path.join(backendDir, '.venv', 'bin', 'python');
  const pythonBin = fs.existsSync(venvPy) ? venvPy : (process.platform === 'win32' ? 'python' : 'python3');
  return {
    cmd: pythonBin,
    args: ['-m', 'cutvault', '--renderer-dir', path.join(__dirname, 'renderer')],
    cwd: backendDir
  };
}

function startBackend() {
  return new Promise((resolve, reject) => {
    const { cmd, args, cwd } = resolveBackendCommand();
    const readyFile = path.join(os.tmpdir(), `cutvault-ready-${process.pid}-${Date.now()}.json`);
    const fullArgs = [
      ...args,
      '--ready-file', readyFile,
      '--parent-pid', String(process.pid)
    ];

    if (process.env.CUTVAULT_DATA_DIR) {
      fullArgs.push('--data-dir', process.env.CUTVAULT_DATA_DIR);
    }
    if (process.env.CUTVAULT_CUTDESK_DIR) {
      fullArgs.push('--cutdesk-dir', process.env.CUTVAULT_CUTDESK_DIR);
    }

    const env = {
      ...process.env,
      CUTVAULT_TOKEN: backendToken,
      MEDIALINK_TOKEN: backendToken,
      PYTHONUNBUFFERED: '1',
      PYTHONUTF8: '1',
      PYTHONIOENCODING: 'utf-8'
    };

    let stderrBuf = '';
    const proc = spawn(cmd, fullArgs, {
      cwd,
      env,
      stdio: ['ignore', 'pipe', 'pipe'],
      windowsHide: true
    });
    backendProc = proc;

    proc.stdout.on('data', chunk => { stderrBuf += chunk.toString(); });
    proc.stderr.on('data', chunk => { stderrBuf += chunk.toString(); });

    let settled = false;
    const startedAt = Date.now();

    const poll = setInterval(() => {
      if (fs.existsSync(readyFile)) {
        try {
          const info = JSON.parse(fs.readFileSync(readyFile, 'utf-8'));
          clearInterval(poll);
          try { fs.unlinkSync(readyFile); } catch {}
          if (!settled) {
            settled = true;
            const parsed = new URL(info.url);
            backendBaseURL = `http://127.0.0.1:${parsed.port}`;
            resolve(info.url);
          }
        } catch {
          // Wait for complete write
        }
      } else if (Date.now() - startedAt > 45000) {
        clearInterval(poll);
        if (!settled) {
          settled = true;
          reject(new Error('本地引擎启动超时（45秒）。\n' + stderrBuf.slice(-800)));
        }
      }
    }, 150);

    proc.on('exit', code => {
      clearInterval(poll);
      if (!settled) {
        settled = true;
        reject(new Error(`本地引擎启动失败（退出码 ${code}）。\n${stderrBuf.slice(-800)}`));
      } else if (!isQuitting && mainWindow && !mainWindow.isDestroyed()) {
        dialog.showErrorBox('本地引擎已停止', 'CutVault 本地服务意外退出，请重新打开应用。\n' + stderrBuf.slice(-400));
      }
    });
  });
}

function stopBackend() {
  if (!backendProc || backendProc.killed) return;
  try {
    if (process.platform === 'win32') {
      spawn('taskkill', ['/F', '/T', '/PID', String(backendProc.pid)], { windowsHide: true });
    } else {
      backendProc.kill('SIGTERM');
    }
  } catch {}
  backendProc = null;
}

function postBackendJSON(apiPath, payload) {
  return new Promise((resolve, reject) => {
    const target = new URL(apiPath, backendBaseURL);
    const body = JSON.stringify(payload);
    const req = http.request({
      hostname: target.hostname,
      port: target.port,
      path: target.pathname,
      method: 'POST',
      headers: {
        'Authorization': 'Bearer ' + backendToken,
        'Content-Type': 'application/json',
        'Content-Length': Buffer.byteLength(body)
      }
    }, res => {
      let raw = '';
      res.on('data', d => { raw += d; });
      res.on('end', () => {
        try {
          resolve({ status: res.statusCode, data: JSON.parse(raw) });
        } catch {
          resolve({ status: res.statusCode, data: { detail: raw } });
        }
      });
    });
    req.on('error', reject);
    req.write(body);
    req.end();
  });
}

function createMainWindow() {
  const isMac = process.platform === 'darwin';
  const workArea = screen.getPrimaryDisplay()?.workAreaSize || { width: 1440, height: 900 };
  const winWidth = Math.min(1320, Math.max(960, workArea.width - 40));
  const winHeight = Math.min(860, Math.max(600, workArea.height - 40));
  const win = new BrowserWindow({
    width: winWidth,
    height: winHeight,
    minWidth: 960,
    minHeight: 600,
    title: '剪辑武器库 · CutVault',
    backgroundColor: '#09090b',
    icon: path.join(__dirname, 'assets', isMac ? 'icon.png' : 'icon.ico'),
    autoHideMenuBar: !isMac,
    titleBarStyle: isMac ? 'hiddenInset' : 'hidden',
    titleBarOverlay: isMac ? false : {
      color: '#09090b',
      symbolColor: '#f6f6f8',
      height: 36
    },
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false
    }
  });

  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  win.webContents.on('will-navigate', (event, targetUrl) => {
    if (!backendBaseURL) return;
    try {
      const u = new URL(targetUrl);
      const b = new URL(backendBaseURL);
      if (!(u.hostname === '127.0.0.1' && u.port === b.port)) {
        event.preventDefault();
      }
    } catch {
      event.preventDefault();
    }
  });

  win.on('close', event => {
    if (isQuitting) return;
    const total = (busyState.activeDownloads || 0) + (busyState.activeConverts || 0);
    if (busyState.cleaning) {
      event.preventDefault();
      dialog.showMessageBox(win, {
        type: 'warning',
        title: '缓存清理尚未完成',
        message: '请等待当前缓存清理操作完成后再退出剪辑武器库。',
        buttons: ['知道了']
      });
      return;
    }
    if (total > 0) {
      event.preventDefault();
      const choice = dialog.showMessageBoxSync(win, {
        type: 'question',
        title: '仍有任务正在运行',
        message: `当前有 ${total} 个下载或转换任务正在进行`,
        detail: '退出将安全中止后台任务（已下载片段和原文件会保留，重启后可重试）。确定退出吗？',
        buttons: ['继续留在后台', '仍然退出'],
        defaultId: 0,
        cancelId: 0
      });
      if (choice === 1) {
        isQuitting = true;
        stopBackend();
        app.quit();
      }
    }
  });

  mainWindow = win;
  return win;
}

function buildAppMenu() {
  const isMac = process.platform === 'darwin';
  const template = [
    ...(isMac ? [{
      label: '剪辑武器库',
      submenu: [
        { role: 'about', label: '关于 剪辑武器库 · CutVault' },
        { type: 'separator' },
        { role: 'hide', label: '隐藏' },
        { role: 'hideOthers', label: '隐藏其他' },
        { type: 'separator' },
        { role: 'quit', label: '退出 剪辑武器库' }
      ]
    }] : []),
    {
      label: '编辑',
      submenu: [
        { role: 'undo', label: '撤销' },
        { role: 'redo', label: '重做' },
        { type: 'separator' },
        { role: 'cut', label: '剪切' },
        { role: 'copy', label: '复制' },
        { role: 'paste', label: '粘贴' },
        { role: 'selectAll', label: '全选' }
      ]
    },
    {
      label: '视图',
      submenu: [
        { role: 'reload', label: '刷新界面' },
        { role: 'toggleDevTools', label: '开发者工具' },
        { type: 'separator' },
        { role: 'togglefullscreen', label: '全屏' }
      ]
    }
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

// ---------- Verification Popup (Douyin / Xiaohongshu / Commerce) ----------

const DOUYIN_EXTRACT_SCRIPT = `(() => {
  const videos = Array.from(document.querySelectorAll('video')).filter(v => { const r=v.getBoundingClientRect();return r.width>0&&r.height>0; });
  videos.sort((a,b)=>{const x=a.getBoundingClientRect(),y=b.getBoundingClientRect();return y.width*y.height-x.width*x.height;});
  const v=videos[0];if(!v)return null;
  const author=Array.from(document.querySelectorAll('a[href*="/user/"]')).find(a=>!a.href.includes('/user/self')&&a.innerText.trim());
  const id=location.pathname.match(/video\\/(\\d+)/)?.[1];
  const roots=[];
  for(const key of ['_ROUTER_DATA','_SSR_HYDRATED_DATA','__INITIAL_STATE__','__NEXT_DATA__','RENDER_DATA']){
    let value=window[key];if(typeof value==='string'){try{value=JSON.parse(decodeURIComponent(value));}catch{}}
    if(value&&typeof value==='object'&&!(value instanceof Node))roots.push(value);
  }
  for(const node of document.querySelectorAll('script[type="application/json"],script#RENDER_DATA')){
    try{roots.push(JSON.parse(decodeURIComponent(node.textContent)));}catch{}
  }
  const addressOf=(value,depth=0)=>{
    if(depth>4||!value)return '';
    if(typeof value==='string')return value.startsWith('https://')?value:'';
    if(Array.isArray(value)){for(const entry of value){const u=addressOf(entry,depth+1);if(u)return u;}return '';}
    if(typeof value==='object')return addressOf(value.url_list||value.urlList||value.src||value.url,depth+1);
    return '';
  };
  const playOf=item=>addressOf(item?.video?.play_addr||item?.video?.playAddr);
  const seen=new WeakSet();let detail=null,count=0;
  while(count<roots.length&&count<50000){
    const item=roots[count++];if(!item||typeof item!=='object'||item instanceof Node||seen.has(item))continue;seen.add(item);
    if(String(item.aweme_id||item.awemeId||item.id||'')===id&&playOf(item)){detail=item;break;}
    for(const child of Object.values(item))if(child&&typeof child==='object'&&!(child instanceof Node)&&roots.length<100000)roots.push(child);
  }
  const direct=(v.currentSrc||v.src).startsWith('https://');
  const resource=direct?(v.currentSrc||v.src):playOf(detail);
  let width=direct?v.videoWidth:(Number(detail?.video?.width)||v.videoWidth),height=direct?v.videoHeight:(Number(detail?.video?.height)||v.videoHeight);
  return {url:resource,page_url:location.href,title:detail?.desc||document.querySelector('h1')?.innerText||document.title,
    author:detail?.author?.nickname||detail?.authorInfo?.nickname||author?.innerText||'',thumbnail:addressOf(detail?.video?.cover)||v.poster||'',
    duration:Number.isFinite(v.duration)?v.duration:0,height,width,user_agent:navigator.userAgent};
})()`;

const XHS_EXTRACT_SCRIPT = `(() => {
  const id=location.pathname.match(/(?:explore|discovery\\/item)\\/([a-f0-9]{24})/i)?.[1];
  if(!id)return null;
  const note=window.__INITIAL_STATE__?.note?.noteDetailMap?.[id]?.note;
  const videos=Array.from(document.querySelectorAll('video')).filter(v=>{const r=v.getBoundingClientRect();return r.width>0&&r.height>0&&v.readyState>=2;});
  const playing=videos.filter(v=>!v.paused);
  const visible=playing.length?playing:videos;
  if(visible.length!==1)return null;
  const v=visible[0];if(v.mediaKeys)return null;
  const resources=[];
  for(const stream of Object.values(note?.video?.media?.stream||{})){
    for(const item of Array.isArray(stream)?stream:[]){
      for(const url of [item.masterUrl,...(item.backupUrls||[])]){
        if(typeof url==='string'&&url.startsWith('https://'))resources.push({url,width:item.width,height:item.height});
      }
    }
  }
  if(!resources.length){const url=v.currentSrc||v.src;if(url.startsWith('https://'))resources.push({url});}
  if(!resources.length)return null;
  return {resources:resources.slice(0,60),url:resources[0].url,page_url:location.href,title:note?.title||note?.desc||document.title,
    author:note?.user?.nickname||'',duration:Number.isFinite(v.duration)?v.duration:0,thumbnail:v.poster||'',user_agent:navigator.userAgent};
})()`;

const PRODUCT_EXTRACT_SCRIPT = `(() => {
  const visible=Array.from(document.querySelectorAll('video')).filter(v=>{const r=v.getBoundingClientRect();return r.width>0&&r.height>0&&v.readyState>=2;});
  const playing=visible.filter(v=>!v.paused);
  const list=playing.length?playing:visible;
  if(list.length!==1)return null;
  const v=list[0],url=v.currentSrc||v.src;
  if(!url.startsWith('https://'))return null;
  return {url,page_url:location.href,title:document.title,encrypted:!!v.mediaKeys,user_agent:navigator.userAgent};
})()`;

function openPlatformVerification({ jobId, platform, url }) {
  if (!matchesPlatformDomain(url, platform)) return;
  const partName = `temp:verify-${Date.now()}`;
  const ses = session.fromPartition(partName);

  const verifyWin = new BrowserWindow({
    width: 1120,
    height: 780,
    parent: mainWindow || undefined,
    title: `网页视频验证 · ${platform}（完成后请点击菜单「使用当前视频并重试」）`,
    backgroundColor: '#09090b',
    webPreferences: {
      session: ses,
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  });

  verifyWin.webContents.on('will-navigate', (event, navUrl) => {
    if (!matchesPlatformDomain(navUrl, platform)) event.preventDefault();
  });

  const submitCurrentVideo = async () => {
    try {
      const script = platform === '抖音' ? DOUYIN_EXTRACT_SCRIPT : (platform === '小红书' ? XHS_EXTRACT_SCRIPT : PRODUCT_EXTRACT_SCRIPT);
      const media = await verifyWin.webContents.executeJavaScript(script);
      if (!media || !media.url || !String(media.url).startsWith('https://')) {
        dialog.showMessageBox(verifyWin, {
          type: 'warning',
          title: '暂未找到视频流',
          message: '请先确认原视频已在当前窗口正常播放，然后再点击「使用当前视频并重试」。'
        });
        return;
      }
      const allCookies = await ses.cookies.get({});
      const allowed = PLATFORM_DOMAINS[platform] || [];
      const selectedCookies = allCookies
        .filter(c => {
          const dom = (c.domain || '').replace(/^\./, '').toLowerCase();
          return allowed.some(d => dom === d || dom.endsWith('.' + d));
        })
        .map(c => ({ name: c.name, value: c.value, domain: c.domain, path: c.path || '/' }));

      const endpoint = platform === '抖音' ? '/api/douyin-session' : (platform === '小红书' ? '/api/xiaohongshu-session' : '/api/product-session');
      const res = await postBackendJSON(endpoint, { job_id: jobId, cookies: selectedCookies, media });
      if (res.status === 200) {
        verifyWin.close();
        if (mainWindow && !mainWindow.isDestroyed()) {
          mainWindow.focus();
          mainWindow.webContents.send('cutvault:verificationSubmitted', { jobId, platform });
        }
      } else {
        dialog.showMessageBox(verifyWin, {
          type: 'error',
          title: '会话提交失败',
          message: String(res.data?.detail || '请确认本地引擎仍在运行。')
        });
      }
    } catch (err) {
      dialog.showMessageBox(verifyWin, {
        type: 'error',
        title: '提取失败',
        message: String(err?.message || err)
      });
    }
  };

  // Dedicated window menu bar with big action button on both macOS and Windows
  const verifyMenu = Menu.buildFromTemplate([
    {
      label: '✓ 使用当前视频并重试',
      click: () => { submitCurrentVideo(); }
    },
    {
      label: '刷新页面',
      click: () => { verifyWin.webContents.reload(); }
    }
  ]);
  verifyWin.setMenu(verifyMenu);
  verifyWin.loadURL(url);
}

// ---------- IPC Handlers ----------

ipcMain.handle('cutvault:chooseDialog', async (event, options = {}) => {
  if (!isTrustedSender(event)) return [];
  const res = await dialog.showOpenDialog(mainWindow, {
    title: options.title || '选择文件或文件夹',
    buttonLabel: options.buttonLabel || '选择',
    properties: options.properties || ['openDirectory'],
    filters: options.filters || undefined
  });
  return res.canceled ? [] : res.filePaths;
});

ipcMain.handle('cutvault:revealInFolder', async (event, payload) => {
  if (!isTrustedSender(event) || !payload) return { ok: false, detail: '未授权或缺少文件路径' };
  const filePath = typeof payload === 'string' ? payload : payload.filePath;
  const fallbackDir = typeof payload === 'object' ? payload.fallbackDir : '';
  const resolved = resolveExistingMediaPath(filePath, fallbackDir);
  if (resolved.file) {
    shell.showItemInFolder(resolved.file);
    return { ok: true, path: resolved.file, openedDirOnly: false };
  }
  if (resolved.dir) {
    const openErr = await shell.openPath(resolved.dir);
    if (!openErr) return { ok: true, path: resolved.dir, openedDirOnly: true };
    return { ok: false, detail: openErr };
  }
  return { ok: false, detail: '文件及所在目录不存在，可能已被移动或删除' };
});

ipcMain.handle('cutvault:openExternal', async (event, rawUrl) => {
  if (!isTrustedSender(event) || !rawUrl) return { ok: false, detail: '未授权或链接为空' };
  try {
    const u = new URL(rawUrl);
    if (u.protocol === 'https:') {
      await shell.openExternal(u.toString());
      return { ok: true };
    }
    return { ok: false, detail: '仅允许打开 HTTPS 链接' };
  } catch (err) {
    return { ok: false, detail: String(err?.message || err) };
  }
});

ipcMain.handle('cutvault:readClipboard', async event => {
  if (!isTrustedSender(event)) return { text: '', html: '' };
  return {
    text: clipboard.readText() || '',
    html: clipboard.readHTML() || ''
  };
});

ipcMain.handle('cutvault:copyText', async (event, text) => {
  if (!isTrustedSender(event) || typeof text !== 'string') return false;
  clipboard.writeText(text);
  return true;
});

ipcMain.handle('cutvault:copyFilePaths', async (event, payload) => {
  if (!isTrustedSender(event) || !payload) return { ok: false, detail: '未授权或缺少文件路径' };
  const rawPaths = Array.isArray(payload) ? payload : (Array.isArray(payload.paths) ? payload.paths : []);
  const fallbackDir = (!Array.isArray(payload) && typeof payload === 'object') ? payload.fallbackDir : '';
  if (!rawPaths.length && !fallbackDir) return { ok: false, detail: '没有可复制的文件' };

  const existingSet = new Set();
  for (const p of rawPaths) {
    const resolved = resolveExistingMediaPath(p, fallbackDir);
    if (resolved.file) existingSet.add(resolved.file);
  }
  if (!existingSet.size && fallbackDir) {
    for (const f of findMediaInDirectory(fallbackDir)) existingSet.add(f);
  }
  const existing = Array.from(existingSet);
  if (!existing.length) {
    return { ok: false, detail: '文件不存在（可能已被移动、重命名或删除）' };
  }

  if (process.platform === 'darwin') {
    const esc = s => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&apos;');
    const plistItems = existing.map(p => `<string>${esc(p)}</string>`).join('');
    const plist = `<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd"><plist version="1.0"><array>${plistItems}</array></plist>`;
    clipboard.writeBuffer('NSFilenamesPboardType', Buffer.from(plist, 'utf-8'));
    return { ok: true, count: existing.length };
  }

  if (process.platform === 'win32') {
    try {
      const apiRes = await postBackendJSON('/api/cutvault/copy-files', { paths: existing });
      if (apiRes.status === 200 && apiRes.data?.ok) {
        return { ok: true, count: existing.length };
      }
    } catch {}
    const psRes = await copyWindowsFilesPowerShell(existing);
    if (psRes.ok) return { ok: true, count: existing.length };
    return { ok: false, detail: psRes.detail || '写入 Windows 文件剪贴板失败' };
  }

  clipboard.writeText(existing.join('\n'));
  return { ok: true, count: existing.length };
});

ipcMain.on('cutvault:startDrag', (event, filePath) => {
  if (!isTrustedSender(event) || typeof filePath !== 'string' || !fs.existsSync(filePath)) return;
  const iconPath = path.join(__dirname, 'assets', 'drag-icon.png');
  event.sender.startDrag({
    file: filePath,
    icon: iconPath
  });
});

ipcMain.handle('cutvault:importCookieFile', async (event, { jobId, platform }) => {
  if (!isTrustedSender(event)) return { ok: false, detail: '未授权请求' };
  const res = await dialog.showOpenDialog(mainWindow, {
    title: `导入 ${platform} Netscape cookies.txt`,
    buttonLabel: '导入并重试',
    properties: ['openFile'],
    filters: [{ name: 'Cookies 文件', extensions: ['txt'] }]
  });
  if (res.canceled || !res.filePaths.length) return { ok: false, canceled: true };
  const filePath = res.filePaths[0];
  const stat = fs.statSync(filePath);
  if (stat.size > 2_000_000) return { ok: false, detail: '会话文件超过 2 MB 上限。' };
  const text = fs.readFileSync(filePath, 'utf-8');
  const apiRes = await postBackendJSON('/api/session-import', { job_id: jobId, cookie_text: text });
  return { ok: apiRes.status === 200, detail: apiRes.data?.detail || '' };
});

ipcMain.handle('cutvault:openVerification', async (event, payload) => {
  if (!isTrustedSender(event)) return false;
  openPlatformVerification(payload);
  return true;
});

ipcMain.on('cutvault:busyState', (event, state) => {
  if (!isTrustedSender(event) || !state) return;
  busyState = state;
});

// ---------- App Lifecycle ----------

app.on('second-instance', () => {
  if (mainWindow) {
    if (mainWindow.isMinimized()) mainWindow.restore();
    mainWindow.focus();
  }
});

app.whenReady().then(async () => {
  buildAppMenu();
  const win = createMainWindow();
  try {
    const url = await startBackend();
    await win.loadURL(url);
  } catch (err) {
    dialog.showErrorBox('剪辑武器库启动失败', String(err?.message || err));
    isQuitting = true;
    stopBackend();
    app.quit();
  }
});

app.on('before-quit', () => {
  isQuitting = true;
  stopBackend();
});

app.on('window-all-closed', () => {
  isQuitting = true;
  stopBackend();
  app.quit();
});
