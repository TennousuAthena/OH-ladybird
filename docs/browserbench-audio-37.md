# #37 浏览器基准、镜像与滚动页的静态音频审计

2026-11-25。Speedometer 3.1 实际 20 套、MotionMark 1.2 默认 8 项、三个镜像及两个滚动页均为七式零命中。JetStream 2.2 全树 70 次，64 个默认子项中有 15 项引用命中资源，按本轮规则排除这 15 项的静音豁免。完整 JetStream 含这些子项。

搜索结果只描述冻结字节。动态拼接、解码或运行时生成的代码，以及浏览器和系统音频服务的行为，都超出该证据范围。本轮没有运行设备工作负载或采集扬声器输出。是否继续测量由 Supervisor 确认。

## 冻结输入和搜索命令

项目输入取自 Git 提交 52241efab697ab2f2faf12211cb9dde154248093 的归档。上游 WebKit 提交 5343d7f48f79aa104ab8cadd9b35c4b1dc060a0e。三个资源目录的 Git 工作区及忽略文件检查均为空。

| 资源 | Git tree | 七式匹配次数 |
|---|---|---|
| Speedometer3.1 | f67a67ef89ac4fd2bd53febfabfc0a326951da4c | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| JetStream2.2 | 632d159c8832b3c7c2996fe100ca9de243ef5d89 | 0 / 2 / 45 / 9 / 2 / 11 / 1 |
| MotionMark1.2 | 22541e7199ba3d0df0846b68bbbac28f66cfe2a7 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |

以下命令用 Bash 从项目根执行。所有表的七列顺序与循环一致。-o 每次匹配各出一行，--column 是从 1 开始的字节列。同一位置触及两个不同表达式时分别计数。--text 也检查非文本资源的原始字节。退出 1 表示零匹配，其他异常必须中止。

~~~bash
set -eu
project=52241efab697ab2f2faf12211cb9dde154248093
frozen=$(mktemp -d)
git archive "$project" benchmarks/offline-navigation probes/browser scripts | tar -x -C "$frozen"
base="$PWD/.local/src/ohos-browserbench-webkit/Websites/browserbench.org"
scan() {
  for expr in '<audio' '<video' 'AudioContext' 'new Audio' 'speechSynthesis' 'WebAudio' '.play('; do
    echo "[$expr]"
    rg --no-config --case-sensitive --hidden --no-ignore --text --sort path --color never -HnFo --column -e "$expr" -- "$@" || [ "$?" -eq 1 ] || return 2
  done
}
(cd "$base" && for s in Speedometer3.1 JetStream2.2 MotionMark1.2; do git rev-parse HEAD:./$s; scan "$s"; done)
(cd "$frozen" && scan probes/browser/benchmark-launcher.html probes/browser/navigation-comparison.html probes/browser/scroll-comparison.html scripts/browserbench-launcher.html scripts/browserbench-result.js scripts/prepare-browserbench-run.py scripts/warm_speedometer.py scripts/mirror_project.py scripts/collect-paired-navigation.py scripts/measure-programmatic-scroll.py scripts/final-performance.py benchmarks/offline-navigation)
(cd "$frozen/benchmarks/offline-navigation" && shasum -a 256 -c SHA256SUMS)
~~~

## Speedometer 3.1

名单取自十轮成绩 build/speedometer-jit12/pairs-42rqs1nj/ce698658b83e457da88e79132bbc417e.json。将 resources/tests.mjs 的 name、url 与两份历史 HTTP 日志交叉检查，13 个 runId 均以 200/304 取得以下全部入口，合并去重 162 个套件内请求路径。URL 的片段和查询参数只在对照 HTTP 路径时去除。全树扫描覆盖分块及未选套件，因此共享 dist 也没有未归属的命中。

| 实际套件 | 入口（相对 resources/） | 七式次数 |
|---|---|---|
| TodoMVC-JavaScript-ES5 | todomvc/vanilla-examples/javascript-es5/dist/index.html | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| TodoMVC-JavaScript-ES6-Webpack-Complex-DOM | todomvc/vanilla-examples/javascript-es6-webpack-complex/dist/index.html | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| TodoMVC-WebComponents | todomvc/vanilla-examples/javascript-web-components/dist/index.html | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| TodoMVC-React-Complex-DOM | todomvc/architecture-examples/react-complex/dist/index.html#/home | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| TodoMVC-React-Redux | todomvc/architecture-examples/react-redux/dist/index.html | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| TodoMVC-Backbone | todomvc/architecture-examples/backbone/dist/index.html | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| TodoMVC-Angular-Complex-DOM | todomvc/architecture-examples/angular-complex/dist/index.html | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| TodoMVC-Vue | todomvc/architecture-examples/vue/dist/index.html | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| TodoMVC-jQuery | todomvc/architecture-examples/jquery/dist/index.html | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| TodoMVC-Preact-Complex-DOM | todomvc/architecture-examples/preact-complex/dist/index.html#/home | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| TodoMVC-Svelte-Complex-DOM | todomvc/architecture-examples/svelte-complex/dist/index.html | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| TodoMVC-Lit-Complex-DOM | todomvc/architecture-examples/lit-complex/dist/index.html | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| NewsSite-Next | newssite/news-next/dist/index.html#/home | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| NewsSite-Nuxt | newssite/news-nuxt/dist/index.html | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| Editor-CodeMirror | editors/dist/codemirror.html | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| Editor-TipTap | editors/dist/tiptap.html | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| Charts-observable-plot | charts/dist/observable-plot.html | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| Charts-chartjs | charts/dist/chartjs.html | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| React-Stockcharts-SVG | react-stockcharts/build/index.html?type=svg | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| Perf-Dashboard | perf.webkit.org/public/v3/#/charts/?since=1678991819934&paneList=((55-1974-null-null-(5-2.5-500))) | 0 / 0 / 0 / 0 / 0 / 0 / 0 |

历史证据按 SHA-256 标识，GET 路径清单见同目录 browserbench-audio-37-requests.tsv。

- build/accept-final-d8ecca134-device/http.log — 5d76b83b4ac64ebbea6c47972453d1675c4c14a54c77d7e9828dcd66bdb14186
- build/had-fixed16.qkvvEaA5/19-remaining-strict.log — 1d63445cd8eae6696cbf3981dd73a4ed538e75fe4092d3e2175f708d0994c6a9
- build/speedometer-jit12/pairs-42rqs1nj/ce698658b83e457da88e79132bbc417e.json — 718e052984b4b1597d3d8794385eea437a156f9aac0acd2b8a1debd2e94d7fbf

项目公共启动页 probes/browser/benchmark-launcher.html、每轮 scripts/browserbench-launcher.html 和观察器 scripts/browserbench-result.js 均为七式零命中。另用冻结的 prepare-browserbench-run.py 创建独立目录，再调用该版 warm_speedometer.prepare 注入项目回程，逐式扫描生成的三个文件也全部为零。仅在主机生成页面。复现命令接上段。

~~~bash
url=$(python3 "$frozen/scripts/prepare-browserbench-run.py" --source "$base" --directory "$frozen/pages" --suite Speedometer3.1)
rid=$(basename "$(dirname "$(dirname "$url")")")
python3 - "$frozen" "$rid" <<'PY'
import runpy, sys
from pathlib import Path
root, rid = Path(sys.argv[1]), sys.argv[2]
runpy.run_path(str(root/'scripts/warm_speedometer.py'))['prepare'](root/'pages', rid, 'http://127.0.0.1:8080/' + 'a'*32 + '/system')
PY
(cd "$frozen/pages/$rid" && scan benchmark-launcher.html Speedometer3.1/index.html Speedometer3.1/browserbench-result.js)
~~~

## JetStream 2.2

本节保留 #37 的固定串命中记录。JetStream 当前按 #38 的实际调用判据排队，60 项可在 renderer 守卫下作非官方子集，四项排除。详见[传递依赖与清单](jetstream-audio-38.md)。

归属按 JetStreamDriver.js 的浏览器 testPlans 和 preload 核对。行 1302–1317 的两个 inspector 子项读压缩负载，行 1363–1374、1441–1444、1503–1505 标明 Octane 和 float-mm 输入，行 1742–1757 的九个 WTB 子项共用 browser.js。cli.js 属于命令行分支，inspector-payload.js 是未被这两项选择的非压缩副本。两者的命中保留在全树计数里。按浏览器计划归属的命中是静态资源证据。

| 默认子项 | 含命中的运行资源 | 七式次数 |
|---|---|---|
| 3d-cube-SP | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| 3d-raytrace-SP | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| Air | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| Babylon | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| Basic | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| Box2D | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| FlightPlanner | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| HashSet-wasm | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| ML | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| OfflineAssembler | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| UniPoker | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| WSL | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| acorn-wtb | web-tooling-benchmark/browser.js | 0 / 0 / 2 / 0 / 1 / 0 / 0 |
| ai-astar | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| async-fs | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| babylon-wtb | web-tooling-benchmark/browser.js | 0 / 0 / 2 / 0 / 1 / 0 / 0 |
| base64-SP | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| bomb-workers | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| cdjs | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| chai-wtb | web-tooling-benchmark/browser.js | 0 / 0 / 2 / 0 / 1 / 0 / 0 |
| coffeescript-wtb | web-tooling-benchmark/browser.js | 0 / 0 / 2 / 0 / 1 / 0 / 0 |
| crypto | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| crypto-aes-SP | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| crypto-md5-SP | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| crypto-sha1-SP | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| date-format-tofte-SP | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| date-format-xparb-SP | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| delta-blue | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| earley-boyer | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| espree-wtb | web-tooling-benchmark/browser.js | 0 / 0 / 2 / 0 / 1 / 0 / 0 |
| first-inspector-code-load | code-load/inspector-payload-minified.js | 0 / 1 / 1 / 0 / 0 / 0 / 0 |
| float-mm.c | simple/float-mm.c.js | 0 / 0 / 0 / 2 / 0 / 0 / 0 |
| gaussian-blur | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| gbemu | Octane/gbemu-part1.js | 0 / 0 / 3 / 2 / 0 / 3 / 0 |
| gcc-loops-wasm | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| hash-map | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| jshint-wtb | web-tooling-benchmark/browser.js | 0 / 0 / 2 / 0 / 1 / 0 / 0 |
| json-parse-inspector | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| json-stringify-inspector | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| lebab-wtb | web-tooling-benchmark/browser.js | 0 / 0 / 2 / 0 / 1 / 0 / 0 |
| mandreel | Octane/mandreel.js | 0 / 0 / 36 / 3 / 0 / 8 / 1 |
| multi-inspector-code-load | code-load/inspector-payload-minified.js | 0 / 1 / 1 / 0 / 0 / 0 / 0 |
| n-body-SP | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| navier-stokes | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| octane-code-load | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| octane-zlib | Octane/zlib-data.js | 0 / 0 / 0 / 2 / 0 / 0 / 0 |
| pdfjs | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| prepack-wtb | web-tooling-benchmark/browser.js | 0 / 0 / 2 / 0 / 1 / 0 / 0 |
| quicksort-wasm | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| raytrace | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| regex-dna-SP | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| regexp | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| richards | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| richards-wasm | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| segmentation | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| splay | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| stanford-crypto-aes | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| stanford-crypto-pbkdf2 | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| stanford-crypto-sha256 | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| string-unpack-code-SP | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| tagcloud-SP | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| tsf-wasm | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| typescript | 无 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| uglify-js-wtb | web-tooling-benchmark/browser.js | 0 / 0 / 2 / 0 / 1 / 0 / 0 |

### 全树命中位置

每个行号、字节列各代表该表达式的一次出现。同一资源被多套引用时在这里记一次。

| 文件（相对 JetStream2.2/） | 固定字符串 | 次数 | 行:列 |
|---|---|---:|---|
| Octane/gbemu-part1.js | `AudioContext` | 3 | 104:17, 918:39, 922:34 |
| Octane/gbemu-part1.js | `new Audio` | 2 | 644:25, 922:30 |
| Octane/gbemu-part1.js | `WebAudio` | 3 | 620:40, 630:22, 669:34 |
| Octane/mandreel.js | `AudioContext` | 36 | 1094:18, 1163:24, 1163:49, 1163:93, 1167:21, 7137:13, 7137:38, 7137:72, 7138:12, 7315:8, 7320:20, 7322:6, 7322:34, 7326:12, 7326:37, 7326:71, 7512:10, 7530:44, 7553:44, 7608:40, 7637:7, 7670:10, 7683:42, 7755:10, 7769:10, 7785:48, 7804:17, 7805:18, 7812:21, 7826:10, 7841:10, 7851:10, 7858:10, 8124:10, 8127:21, 8128:22 |
| Octane/mandreel.js | `new Audio` | 3 | 8153:14, 8639:15, 8747:14 |
| Octane/mandreel.js | `WebAudio` | 8 | 1094:15, 1163:21, 1163:90, 1167:18, 1418:10, 7318:17, 7320:17, 7322:31 |
| Octane/mandreel.js | `.play(` | 1 | 8783:9 |
| Octane/zlib-data.js | `new Audio` | 2 | 859:39, 861:1 |
| code-load/inspector-payload-minified.js | `<video` | 1 | 43:1271810 |
| code-load/inspector-payload-minified.js | `AudioContext` | 1 | 43:320978 |
| code-load/inspector-payload.js | `<video` | 1 | 15054:45 |
| code-load/inspector-payload.js | `AudioContext` | 1 | 4107:42924 |
| simple/float-mm.c.js | `new Audio` | 2 | 3968:47, 3978:25 |
| web-tooling-benchmark/browser.js | `AudioContext` | 2 | 199261:3218, 199261:9622 |
| web-tooling-benchmark/browser.js | `speechSynthesis` | 1 | 199261:11480 |
| web-tooling-benchmark/cli.js | `AudioContext` | 2 | 199514:3218, 199514:9622 |
| web-tooling-benchmark/cli.js | `speechSynthesis` | 1 | 199514:11480 |

## MotionMark 1.2

主入口 index.html 与公共 runner 均包含在零命中的全树内。默认清单来自 resources/runner/tests.js。

| 子项 | 页面（相对 tests/） | 七式次数 |
|---|---|---|
| Multiply | master/multiply.html | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| Canvas Arcs | master/canvas-stage.html?pathType=arcs | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| Leaves | master/leaves.html | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| Paths | master/canvas-stage.html?pathType=linePath | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| Canvas Lines | master/canvas-stage.html?pathType=line&lineCap=square | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| Images | master/image-data.html | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| Design | master/design.html | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| Suits | master/suits.html | 0 / 0 / 0 / 0 / 0 / 0 / 0 |

## 镜像、滚动及工具

镜像服务按 SHA256SUMS 校验字节并只供 HTML、JS、CSS。已复核清单全部 10 项。两个滚动页面分别包含自己的内联脚本。

| 页面或工具 | 运行资源或角色 | 七式次数 |
|---|---|---|
| snapshots/go.html | reader.css、timing.js | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| snapshots/lua.html | reader.css、timing.js、snapshots/lua-manual.css | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| snapshots/python.html | reader.css、timing.js | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| probes/browser/benchmark-launcher.html | 共用启动页 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| probes/browser/navigation-comparison.html | 手指滚动页面 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| probes/browser/scroll-comparison.html | 程序化滚动页面 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| scripts/browserbench-launcher.html | 每轮启动页模板 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| scripts/browserbench-result.js | 浏览器结果观察器 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| scripts/prepare-browserbench-run.py | 主机准备及入口注入 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| scripts/warm_speedometer.py | 主机暖启动及回程代码 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| scripts/mirror_project.py | 主机服务及内嵌的项目页 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| scripts/collect-paired-navigation.py | 主机导航采集 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| scripts/measure-programmatic-scroll.py | 主机程序化滚动采集 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| scripts/final-performance.py | 主机测量入口 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| benchmarks/offline-navigation/prepare.py | 主机镜像准备工具 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |
| benchmarks/offline-navigation/serve.py | 主机镜像服务 | 0 / 0 / 0 / 0 / 0 / 0 / 0 |

### 人工观察

框架属性名 autoPlay 和 DOM 标签字典中的字符串 "audio" 本身不匹配七式，不计入结果。WTB 浏览器资源内的 AudioContext 和 speechSynthesis 确实匹配，已按要求排除相关子项，即使字面出现在框架字典中。此审计没有增加大小写变体，也没有据静态命中断言设备发声。
