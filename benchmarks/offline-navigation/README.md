# 三站点离线导航比较

这组负载面向 Ladybird 与鸿蒙系统浏览器的同机文档阅读场景。三个入口分别覆盖教程、带语法产生式的长规范和带大量页内锚点的长手册。它们测量本地 HTML 解析、样式处理及页面加载，不覆盖线上站点的搜索、广告、应用脚本、网络延迟或交互性能。

| 本地入口 | 上游与版本 | 再分发许可及本地修改 |
| --- | --- | --- |
| `python.html` | docs.python.org，Python 3.13.3 教程第 5 章 Data Structures | Copyright 2001–2025, Python Software Foundation。PSF License v2，示例另可用 0BSD。保留全部正文章节和代码块，移除 Sphinx 导航。 |
| `go.html` | go.dev/ref/spec，取自 Go 源码标签 go1.23.0 的 `doc/go_spec.html` | The Go Authors，BSD-3-Clause。保留规范正文、产生式与示例，补入标题。 |
| `lua.html` | www.lua.org/manual/5.4/，Lua 5.4.7 发行包的 `doc/manual.html` | Lua.org、PUC-Rio，MIT。保留正文和发行包的 `doc/manual.css`，从同包 `doc/readme.html` 提取完整许可。 |

各站完整许可随正文存于 `snapshots/*-LICENSE.txt`。三个入口均保留页内链接，去除跨页链接目标、图片、外部字体、原站脚本及联网提示。共用的 `reader.css` 和 `timing.js` 随库提供。Lua 另加载一份本地样式。运行只需 Python 3 标准库和浏览器。

## 启动与配对

在本目录执行，结果目录必须是新路径。

```sh
shasum -a 256 -c SHA256SUMS
python3 serve.py --results /tmp/ladybird-navigation-01
```

服务打印随机分配的 `http://127.0.0.1:端口`，只监听回环地址。需要指定空闲端口时可加 `--port`。后续真机实验需要两款浏览器能经同一条回环路径访问该服务。脚本本身只提供本机服务。静态文件经过哈希校验，响应启用 CSP 和 `Cache-Control: no-store`。

1. 在同一设备固定两浏览器版本、视口、缩放、电源和进程冷热条件。每个样本从空白页发起一次顶层导航。
2. 在服务地址后分别接 `/python.html?browser=ladybird&pair=1` 和 `/python.html?browser=system&pair=1`。浏览器名及轮次仅标记结果，两者收到的 HTML、样式和脚本逐字节相同。另两个入口分别换成 `/go.html` 和 `/lua.html`。
3. 每页按轮次交替先开 Ladybird 和先开系统浏览器，例如每页各做 6 对。等页面标题显示“已记录”再离开。每个入口、浏览器及轮次组合只写一次。失败或无效需重做整对并使用新轮次号。结束时在启动服务的终端按 Ctrl-C。

每次回传生成一个 `站点-轮次-浏览器.json`。两端在 `load` 回调之后的下一个任务读取同一套 Navigation Timing 字段，以导航起点为零，单位为毫秒。优先读取 L2 导航条目，缺失时使用 L1，写出 `api`、导航类型、原始 UA、CSS 像素视口及有效性。缺字段记为 `null`。回传发生在测量之后。比较前按页和轮次配对，核对 UA 与浏览器标签，保留双方 `valid=true`、API 层级相同且视口一致的样本。分别报告首字节 `responseStart`、DOM 就绪 `domContentLoadedEventEnd` 和加载完成 `loadEventEnd` 的配对差值与样本数。

## 复核来源与重建

`sources.json` 记录原始输入的下载地址及 SHA-256，Lua 哈希覆盖含手册、样式和许可的完整发行包。`SHA256SUMS` 覆盖来源清单、转换后的 HTML、许可证和全部运行时依赖。日常运行直接使用提交的快照。要重建，可在联网准备阶段将五个来源按清单键名保存到同一目录，然后离线执行以下命令。目标目录须尚未创建。

```sh
python3 prepare.py /path/to/upstream-files /tmp/rebuilt-navigation-pages
diff -qr snapshots /tmp/rebuilt-navigation-pages
```
