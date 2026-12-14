# 剪辑武器库 · CutVault v2.0（macOS + Windows 双端统一版）

面向视频创作者的跨平台个人工作站，一套代码同时构建 **macOS（Apple Silicon）** 与 **Windows（x64）** 客户端，采用碳黑 × Lexar 渐变红 + 浅绿/金黄高亮视觉体系。

## 六大核心模块

1. **多剪辑软件缓存清理**：
   - macOS：**Final Cut Pro**（`.fcpbundle` / `.fcpcache`）+ **Adobe Premiere Pro**（Media Cache / Peak Files / Video & Audio Previews）
   - Windows：**Adobe Premiere Pro** + **剪映专业版 / CapCut**（安全缓存白名单，绝不触碰草稿工程与原片）
   - 进程运行锁检测，支持移入系统废纸篓或永久删除并留存清理日志。
2. **中文音效库**：完整保留原始多级文件夹目录树 + 自定义音效智能中文分类 + 拼音秒搜 + 红金渐变可点击波形 + 系统级原生拖拽直入 FCP / Pr / 剪映。
3. **社媒视频下载**：支持 YouTube / 抖音 / 小红书 / TikTok / Instagram / Bilibili / X / Facebook / 商品视频；按平台分组/筛选 + 搜索 + 独立弹出式「下载队列」浮框 + 双端对等的独立无痕网页验证窗与 Cookie 导入。
4. **NCM 转 MP3**：本地离线无损提取/转码 + 快捷试听 + 自动入库正版 Eagle。
5. **BGM 整理台（PremiumBeat → Eagle）**：拖入散落文件夹 / 音频 / ZIP，自动读取 ID3 内嵌 `Mood` / `Genre` / `TBPM` / `Audio Type` 与 `15s/30s/60s/Full` 版本，支持 30% 高潮点试听与批量场景标签墙，一键送入唯一 Eagle BGM 文件夹靠标签筛选。
6. **正版 Eagle 4.0 直连**：连接 `127.0.0.1:41595`，树形文件夹下拉/一键新建 + 自动入库防重。

## 本地开发运行

```bash
# 1. 初始化 Python 后端环境
cd backend
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/pytest -v

# 2. 启动 Electron 桌面端（自动拉起本地 Python 引擎）
cd ../desktop
npm install
npm start
```

## GitHub Actions 双端自动构建（macOS + Windows）

仓库已内置 [build-release.yml](.github/workflows/build-release.yml)：
- 推送代码到 `main` 分支或在 GitHub Actions 页面点击 **Run workflow**，会自动并行构建：
  - `CutVault-macOS-arm64`（`.dmg` 与 `.zip`）
  - `CutVault-Windows-x64`（`Setup.exe` 安装包与便携 `.zip`）
- 推送版本标签（如 `git tag v2.0.0 && git push origin v2.0.0`）时，自动创建 GitHub Release 并附带双端安装包。
