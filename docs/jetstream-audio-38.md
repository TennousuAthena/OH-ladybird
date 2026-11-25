# JetStream 2.2 音频命中归属与诊断子集（#38）

按 #38 的实际调用判据，默认 64 项中有 60 项可在 renderer 守卫下安排诊断，排在主线测量之后。其余四项含实际音频 API 调用代码，继续排除。冻结树中的 70 个位置有 65 个属于浏览器计划，5 个只在 CLI 文件或未选用的非压缩副本中。共享文件按物理位置计一次。逐条回执列出文件、行、从 1 起算的字节列、表达式、源码片段、语境和所有引用子项。[70 条 TSV](jetstream-audio-38-hits.tsv) · [原始搜索命令与全树计数](browserbench-audio-37.md)

### 子项归属

| 浏览器子项 | 浏览器资源命中数 | 源码语境与处理 |
|---|---:|---|
| mandreel | 48 | Octane/mandreel.js:33–45 的 setup 进入应用启动。7084 起的音频函数初值是空驱动，7137 起按资源与能力选择实际驱动。7804–7818 建立音源和增益、连接 destination 并调用 noteOn；8127–8128 是另一条输出连接；8747 创建 HTML 音频通道，8783 在通道可用时调用 sound.play()。变量名、条件检测和真正调用已分别登记。实际分支及输出未测，排除。 |
| gbemu | 8 | Octane/gbemu-part1.js:104–128 是本地替身，connect 与 noteOn 为空实现。620 主动抛错跳过通常的 Moz 初始化，630 调的是内部方法，644 的原生构造位于被跳过的方法。918 优先创建替身；异常时 922 仍可调用原生 AudioContext，该行同时命中两式。排除。 |
| octane-zlib | 2 | Octane/zlib.js:30–35 在初始化时调用 InitializeZlibBenchmark；Octane/zlib-data.js:65 把生成代码交给 zlibEval。859、861 均是生成代码内的音频元素构造，分别位于失败回调和预载解码路径。预载器按音频后缀分派。未证实压缩工作负载会进入回调，排除。 |
| float-mm.c | 2 | simple/float-mm.c.js:3953–3980 注册音频预载插件，受 noAudioDecoding 及文件后缀约束。3968 虽注释为 empty shim，表达式仍调用原生构造器；3978 创建元素并注册 canplaythrough。4658 起的计时入口调用 run()。加载插件定义不能证明这两处分支实际执行，排除。 |
| first-inspector-code-load、multi-inspector-code-load | 共 2 | JetStreamDriver.js:1302–1317 指定同一个压缩 preload。code-load/code-first-load.js 与 code-multi-load.js 的 prepareForNextIteration 将负载包入函数声明，runIteration 通过间接 eval 定义它，没有调用该函数。压缩文件第 43 行的两处分别是 webkitAudioContext 方法签名字典、UIString 的 Element is &lt;video&gt; 说明文本。两项均纳入守卫子集。 |
| acorn-wtb、babylon-wtb、chai-wtb、coffeescript-wtb、espree-wtb、jshint-wtb、lebab-wtb、prepack-wtb、uglify-js-wtb | 共 3 | JetStreamDriver.js:1742–1757 为九项选择同一份浏览器包。web-tooling-benchmark/browser.js:199261 导出的全局名字表将 AudioContext、OfflineAudioContext、speechSynthesis 映射到 false。三个位置都是属性名，其中 OfflineAudioContext 包含规定的固定子串。九项均纳入守卫子集。 |
| 未进入浏览器计划 | 5 | code-load/inspector-payload.js:4107、15054 是非压缩副本的同类字典和说明文本；web-tooling-benchmark/cli.js:199514 三处是命令行分支的名字表。它们进入全树统计，不重复归属给浏览器子项。 |

### 恢复纳入的 11 项：传递依赖回执

- **九个 WTB 入口**。每个独立脚本的 runIteration 只调用对应的全局套件 fn。browser.js:90–150 的 Webpack 加载器从内嵌模块表取工厂，76857–76861 注册套件，98095 起的模块 394 将九个名字逐一映射到模块 395、419、421、445、457、464、480、650、1188。文件、各自入口及模块内容均在冻结树搜索范围内。共享字典模块 884 经 883 导出；41552 引入，42590 从 builtin 表取键。音频名字出现在布尔键值表里。
- **计时函数与输入**。browser.js 的 98176、114171、128595、137868、147277、148595、159557、182687、254719 行依次对应 acorn、babylon、chai、coffeescript、espree、jshint、lebab、prepack、uglify-js。它们进行标记化或解析、运行 Chai 断言、编译、检查、变换、部分求值或压缩。Chai 的用例是可执行断言。其余工具读取的第三方输入由模块 38 写入包内虚拟文件系统（10057–10156），包括 Prepack 的 Preact 和 Redux 输入。在主机用 Acorn 将模块 397–417 的导出字面量逐个解码，得到 21 份、2,407,652 字节文本；解码后按七个固定串逐份搜索，各为零。九个入口脚本各为零，共享包全量仅有已定位的三个字典键。
- **两个 Inspector 入口**。两个 code-load 驱动各自的浏览器 XHR 读取同一份 inspectorPayloadBlob，来源为计划中锁定的压缩 preload。两份驱动自身七式各为零。按 prepareForNextIteration 的模板将完整负载放入函数体，用 Acorn 解析后，程序顶层恰有一个 FunctionDeclaration；runIteration 仅对声明执行间接 eval。两处命中分别是方法签名键和界面文案，均未形成实际音频调用。

四个排除项的疑义在于计时路径是否真的进入对应分支：mandreel 依赖选定的音频驱动或可用通道，gbemu 有替身构造异常回退，octane-zlib 和 float-mm.c 均含按资源分派的音频预载回调。源码足以识别这些调用位置，本轮无设备执行证据。其余 11 项的上述依赖链没有新增待排除项。renderer 守卫仍须覆盖实际运行全过程。

### 守卫下可选的 60 项

#40 对这 60 项同样生效。须先核实 SPEAKER 为最高优先输出，且满足 #36 的静音条件或由用户在场接管音频输出；运行期间继续使用 renderer 守卫。子集仍排在主线之后。[路由与电源活动复核](audio-route-power-40.md)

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
acorn-wtb
ai-astar
async-fs
babylon-wtb
base64-SP
bomb-workers
cdjs
chai-wtb
coffeescript-wtb
crypto
crypto-aes-SP
crypto-md5-SP
crypto-sha1-SP
date-format-tofte-SP
date-format-xparb-SP
delta-blue
earley-boyer
espree-wtb
first-inspector-code-load
gaussian-blur
gcc-loops-wasm
hash-map
jshint-wtb
json-parse-inspector
json-stringify-inspector
lebab-wtb
multi-inspector-code-load
n-body-SP
navier-stokes
octane-code-load
pdfjs
prepack-wtb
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
uglify-js-wtb
~~~

驱动以重复的 test 查询参数接收名称，例如 ?test=3d-cube-SP&test=3d-raytrace-SP 只选两个。复现 60 项选择时需为清单中的每一项各传一个参数。JetStreamDriver.js:47–51、1808–1825、1858–1863 解析名称及同名组；425–433 只为已登记的浏览器 benchmark 预取资源。在主机隔离 JS 上下文只求值该驱动的计划定义、组映射和 processTestList，使用只记录 addPlan 的 Driver 替身，在浏览器分支从完整 64 项清单移除四项后输入 60 个名称，返回的名称、个数及顺序均与输入相符。所选 files 与 preload 包含 WTB 共享包及 Inspector 压缩负载，未选择四个含实际音频调用的文件。此检查未执行任何计时代码。

若以后测量此清单，结果须标为 **JetStream 2.2 自选 60/64 项（非官方汇总）**，保留子项分数及名单，不写入完整 JetStream 总分栏。现有正式校验 scripts/media-measure/quiet-browserbench.py:69 要求齐备 64 项。本轮未测量，无法给出子集分数或设备是否发声的结论。

### 持机者执行一臂诊断

先在主机运行 `python3 scripts/test-jetstream-subset.py -v`。回放从生成的实际 URL 装载冻结驱动的浏览器分支，逐项比对本页清单，同时检查全设备静音、在场授权分支和子集成绩边界。

待主线测量结束，持机者在已建立的独立项目页会话中运行下列命令。`DEVICE`、`PROJECT` 指向本次绑定的设备和项目目录，`SIDE` 取 `ladybird` 或 `system`。系统侧须具备建项目窗前的 `before-system-windows.txt`。每次使用新的输出目录。

~~~sh
RUN=$(mktemp -d "$PWD/build/jetstream-subset-43.XXXXXXXX")
python3 scripts/run-input-guard.py --device "$DEVICE" --output "$RUN/input-guard" -- python3 scripts/run-jetstream-subset.py --device "$DEVICE" --project "$PROJECT" --browser "$SIDE" --output "$RUN/arm"
~~~

默认入口只读核验最高输出为 SPEAKER、MUSIC 有效静音，且每个可用输出对应的 MUSIC 行均为零。蓝牙为 5 即拒绝。用户本人在设备旁接管声音时，可在内层命令末尾加 `--user-present`，在交互终端输入本臂完整 runId。两种方式都保留严格 renderer 守卫、运行中路由和音量复读、原项目标签回程核验。持机者可用 Ctrl-C 中止；检查 `projectReturned` 后按当前项目会话的交还步骤收尾。脚本不调音量、不切换蓝牙、不关闭用户窗口。

只采用 `arm/subset.json` 中 `completed:true` 且 `projectReturned:true` 的诊断回执。其 `url`、`selected`、`subtestScores`、`subsetGeometricMean` 分别保存启动参数、准确清单、60 项成绩及其几何平均；`arm/results/<runId>.json` 保留网页原始回传。两份结果均标识 `JetStream2.2-subset-60-of-64`。失败臂或未确认回程的臂保留原件，正式 64 项入口与总分栏继续独立。

### 离线证据范围

上游提交 5343d7f48f79aa104ab8cadd9b35c4b1dc060a0e，JetStream 树 632d159c8832b3c7c2996fe100ca9de243ef5d89；项目参考提交 72ae8e4f6c26d10b13a95f33fbe618d81868fdb8。重新逐式运行区分大小写的 rg -F，在冻结文件的原始字节列复核匹配内容，与 #37 登记的 70 个四元组（文件、行、列、表达式）逐条相等。WebAudio 和 AudioContext 可在同一变量名内产生重叠，因此 70 是匹配次数，不能按 70 次调用解读。全程使用本地文件，无设备或基准服务会话。
