# Local Web Tool Starter

一个可复制的最小骨架：**Python 标准库回环服务 + 浏览器本地页面 + Chrome/Edge 应用窗口**。适合做本地媒体架、文件浏览器、笔记板这类"只在本机、自己用"的小工具，不需要 Node、框架或任何第三方包。

![Local Web Tool Starter preview](docs-preview.png)

## 快速开始

要求：Python 3.10+，以及已安装的 Chrome 或 Edge（用于独立应用窗口；也可以只用普通浏览器打开地址）。

```sh
python app.py --open          # 自动打开应用窗口；找不到浏览器时把打印的地址手动打开
python app.py --port 8765     # 只起服务，用任意浏览器访问 http://127.0.0.1:8765/
python app.py --root D:\media # 换成你自己的只读目录（.wav/.mp3/.flac/.ogg）
```

Windows 可双击 `start.cmd`。它默认调用 PATH 里的 `python`；若 Python 不在 PATH，设置环境变量 `LOCAL_WEB_TOOL_PYTHON` 指向解释器，或直接 `python app.py --open`。

首次运行会生成 `demo/warm-pad-*.wav`（合成正弦音，可放心删；下次再生成）和 `var/state.json`。`var/`、`demo/*.wav` 已在 `.gitignore`。

## 它演示了什么

- `app.py`：`ThreadingHTTPServer`，**只绑 `127.0.0.1`**，占用端口自动递增；`handle_error` 吞掉浏览器正常回收连接产生的断连。
- `GET /api/info`：JSON 元数据；`GET /api/state` / `POST /api/state`：一个本地 JSON 状态文件（示例是笔记自动保存 + 播放计数）。
- `GET /api/stream/<id>`：支持 `Range` → `206 Partial Content`、`Content-Range`、`Accept-Ranges`，分块写出，适合音频/大文件。
- `GET /api/art/<id>`：服务端生成的小预览（示例是 96×96 SVG 渐变图）；浏览器 `<img loading="lazy">` 按需取。做真实封面时建议服务端用 Pillow 一次生成 100–220px 缩略图/预糊小图并缓存，**不要把大图交给 CSS `filter: blur()` 或大面积 `backdrop-filter` 实时渲染**。
- 前端：原生 JS，无构建；本地 `<audio>`、进度条、状态保存。样式用静态渐变，无重模糊/无无限动画。
- `open_window()`：Chrome/Edge `--app=URL` + `--user-data-dir=var/browser-profile` 独立配置，不碰日常浏览器资料。
- `POST /api/shutdown`：示例给页面"退出"按钮预留；本演示页没放按钮，关控制台/Ctrl+C 即可停止。

## 文件地图

```
app.py              后端骨架（替换 DEMO_TONES / scan_items 接入自己的数据）
web/index.html      页面骨架
web/style.css       轻量样式
web/app.js          前端交互示例
start.cmd           Windows 启动器（可改成自己的入口名）
.gitignore          运行时产物不入库
```

## 改成你自己的工具

1. 改 `TITLE`、`/api/info` 返回的字段和前端文案。
2. 把 `scan_items()` 换成你的只读数据源；**源目录只读**，写入只放 `var/` 或明确的输出目录。
3. 需要新接口就加到 `_route`/`do_POST`，只绑回环、校验 query/body、按 id 映射到白名单文件，别把任意路径直接交给 `open()`。
4. 需要封面/图片缩略图：服务端生成小尺寸缓存并在响应加长缓存头；前端懒加载。
5. 发布前自查：删 `var/`、`demo/` 生成物和 `__pycache__`；搜一遍路径、用户名、令牌、私人数据；`.gitignore` 确认运行时文件不入库。

## 已验证范围（2026-12-26，Windows / Python 3.12 / Chrome 159）

- `app.py` 语法检查通过，启动后 `/api/info` 返回 6 个演示项。
- `/api/stream/<id>` Range 请求返回 206，字节偏移与总长度正确；整文件响应 200。
- `GET/POST /api/state` 落盘并回读；`/api/art/<id>` 返回 SVG；`web/app.js` Node 语法检查通过。
- 仅 Windows + Chrome 实测；Edge 回退、macOS/Linux 的浏览器路径、超大目录未在本仓验证。
