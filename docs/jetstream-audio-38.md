# JetStream 2.2 音频命中归属与诊断子集（#38）

按 #37 的七式规则，默认 64 项中可选 49 项做诊断，15 项继续排除。冻结树中的 70 个位置有 65 个属于浏览器计划，5 个只在 CLI 文件或未选用的非压缩副本中。共享文件按物理位置计一次。逐条回执列出文件、行、从 1 起算的字节列、表达式、源码片段、语境和所有引用子项。[70 条 TSV](jetstream-audio-38-hits.tsv) · [原始搜索命令与全树计数](browserbench-audio-37.md)

### 子项归属

| 浏览器子项 | 浏览器资源命中数 | 源码语境与处理 |
|---|---:|---|
| mandreel | 48 | Octane/mandreel.js:33–45 的 setup 进入应用启动。7084 起的音频函数初值是空驱动，7137 起按资源与能力选择实际驱动。7804–7818 建立音源和增益、连接 destination 并调用 noteOn；8127–8128 是另一条输出连接；8747 创建 HTML 音频通道，8783 在通道可用时调用 sound.play()。变量名、条件检测和真正调用已分别登记。实际分支及输出未测，排除。 |
| gbemu | 8 | Octane/gbemu-part1.js:104–128 是本地替身，connect 与 noteOn 为空实现。620 主动抛错跳过通常的 Moz 初始化，630 调的是内部方法，644 的原生构造位于被跳过的方法。918 优先创建替身；异常时 922 仍可调用原生 AudioContext，该行同时命中两式。排除。 |
| octane-zlib | 2 | Octane/zlib.js:30–35 在初始化时调用 InitializeZlibBenchmark；Octane/zlib-data.js:65 把生成代码交给 zlibEval。859、861 均是生成代码内的音频元素构造，分别位于失败回调和预载解码路径。预载器按音频后缀分派。未证实压缩工作负载会进入回调，排除。 |
| float-mm.c | 2 | simple/float-mm.c.js:3953–3980 注册音频预载插件，受 noAudioDecoding 及文件后缀约束。3968 虽注释为 empty shim，表达式仍调用原生构造器；3978 创建元素并注册 canplaythrough。4658 起的计时入口调用 run()。加载插件定义不能证明这两处分支实际执行，排除。 |
| first-inspector-code-load、multi-inspector-code-load | 共 2 | JetStreamDriver.js:1302–1317 指定同一个压缩 preload。code-load/code-first-load.js 与 code-multi-load.js 的 prepareForNextIteration 将负载包入函数声明，runIteration 通过间接 eval 定义它，没有调用该函数。压缩文件第 43 行的两处分别是 webkitAudioContext 方法签名字典、UIString 的 Element is &lt;video&gt; 说明文本。按原规则保留两项排除。 |
| acorn-wtb、babylon-wtb、chai-wtb、coffeescript-wtb、espree-wtb、jshint-wtb、lebab-wtb、prepack-wtb、uglify-js-wtb | 共 3 | JetStreamDriver.js:1742–1757 为九项选择同一份浏览器包。web-tooling-benchmark/browser.js:199261 导出的全局名字表将 AudioContext、OfflineAudioContext、speechSynthesis 映射到 false。三个位置都是属性名，其中 OfflineAudioContext 包含规定的固定子串。按原规则保留九项排除。 |
| 未进入浏览器计划 | 5 | code-load/inspector-payload.js:4107、15054 是非压缩副本的同类字典和说明文本；web-tooling-benchmark/cli.js:199514 三处是命令行分支的名字表。它们进入全树统计，不重复归属给浏览器子项。 |

### 可选的 49 项

每行一个准确的驱动名称。json-parse-inspector 和 json-stringify-inspector 使用 SeaMonster 的 JSON 负载（JetStreamDriver.js:1558–1571），与两项 inspector 代码加载测试使用的压缩 JavaScript 不同。

~~~text
3d-cube-SP
3d-raytrace-SP
Air
Babylon
Basic
Box2D
FlightPlanner
HashSet-wasm
ML
OfflineAssembler
UniPoker
WSL
ai-astar
async-fs
base64-SP
bomb-workers
cdjs
crypto
crypto-aes-SP
crypto-md5-SP
crypto-sha1-SP
date-format-tofte-SP
date-format-xparb-SP
delta-blue
earley-boyer
gaussian-blur
gcc-loops-wasm
hash-map
json-parse-inspector
json-stringify-inspector
n-body-SP
navier-stokes
octane-code-load
pdfjs
quicksort-wasm
raytrace
regex-dna-SP
regexp
richards
richards-wasm
segmentation
splay
stanford-crypto-aes
stanford-crypto-pbkdf2
stanford-crypto-sha256
string-unpack-code-SP
tagcloud-SP
tsf-wasm
typescript
~~~

驱动以重复的 test 查询参数接收名称，例如 ?test=3d-cube-SP&test=3d-raytrace-SP 只选两个。复现 49 项选择时需为清单中的每一项各传一个参数。JetStreamDriver.js:47–51、1808–1825、1858–1863 解析名称及同名组；425–433 只为已登记的浏览器 benchmark 预取资源。在主机隔离 JS 上下文只求值该驱动的计划定义、组映射和 processTestList，使用只记录 addPlan 的 Driver 替身，以浏览器分支分别输入 64 项和 49 项。两次返回的计划名称、个数及顺序均与输入完全相符；49 项的 files 和 preload 均未选中八个命中文件。此检查未执行任何计时代码。

若以后测量此清单，结果须标为 **JetStream 2.2 自选 49/64 项（非官方汇总）**，保留子项分数及名单，不写入完整 JetStream 总分栏。现有正式校验 scripts/media-measure/quiet-browserbench.py:69 要求齐备 64 项。本轮未测量，无法给出子集分数或设备是否发声的结论。

### 离线证据范围

上游提交 5343d7f48f79aa104ab8cadd9b35c4b1dc060a0e，JetStream 树 632d159c8832b3c7c2996fe100ca9de243ef5d89；项目参考提交 72ae8e4f6c26d10b13a95f33fbe618d81868fdb8。重新逐式运行区分大小写的 rg -F，在冻结文件的原始字节列复核匹配内容，与 #37 登记的 70 个四元组（文件、行、列、表达式）逐条相等。WebAudio 和 AudioContext 可在同一变量名内产生重叠，因此 70 是匹配次数，不能按 70 次调用解读。全程使用本地文件，无设备或基准服务会话。
