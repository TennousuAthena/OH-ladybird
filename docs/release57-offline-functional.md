# 新签名双包的 JIT、内存、文件与 GPU 中文输入

2026-11-26，API 26 二合一模拟器，主机离线复核。原件根目录为 `build/verified-57-run/`。普通包 SHA-256 为 `e36939d127dd23db73bd73799432f9773c1b412960d1548e1bf529e60ae8c520`，GPU 包为 `96dad9bcebcf6538692e944eea371e2c8b7afa7f9a857ef54343f5cc3e014957`。各包 identity.json、2in1 下对应的 install.log 和 serial-commands.json 关联签名包、安装及采集入口。下表限于该模拟器首轮；后续补采及 HAD-W32 真机须分别归档。

| 项目 | 普通包首轮 | GPU 包首轮 |
|---|---|---|
| JIT | 默认关闭已证实；控件 OCR 未命中 | 默认关闭已证实；唯一控件命中，弹窗标题识别失败 |
| 内存 | 主 PID 6151 收到 level 0，触发 trim；回原窗 85，缺网页隐藏事件 | 主 PID 14055 收到 level 0，触发 trim；回原窗 115，同样缺隐藏事件 |
| 常规文件 | 两份下载、选择器取消、选中均通过 | 同项均通过 |
| 公共另存为 | loader 读取失败，未进入选择器 | 公共文件 22 字节正确，私有临时文件清理尚无完整回执 |
| 中文输入 | 本轮未排 | 三次中文组合提交、退格和重新切焦通过 |

## JIT 与内存重试对照

同一对签名 HAP 在同一二合一模拟器上重试。首轮两包的 JIT 和 Home 内存场景均退出 1；extra 下两包的 JIT 和最小化内存场景均退出 0。下表按独立 run 的进程、页面和系统回执复核。

| 重试项目 | 普通包 | GPU 包 |
|---|---|---|
| JIT 设置与重启 | WebContent PID 7623 默认关闭；确认并重启后 PID 8148 收到开启请求，回报 acl-denied，active=false | PID 17521 默认关闭；确认并重启后 PID 18014 同样回报 acl-denied，active=false |
| 最小化与唤回 | 主 PID 5607、窗口 92；通知后及返回后 PSS 相对基线为 −8449、−5848 KiB | 主 PID 15074、窗口 129；对应 PSS 变化为 −8604、−6045 KiB |

**JIT。** 首轮止于设置页 OCR；此次两包均有同轮风险确认、设置持久化及重启后新主进程和新 WebContent 的回执。分别核对 extra 下各包 jit 的 confirmed.json、on/browser-performance-options.json 及 off、on 两份 browser-loader-report.json。两包签名均未获相应权限；通过项是设置生效并按权限回退，两轮重启后的实际 JIT 均关闭。acceptance.json 的 restored 与 session.json 的 original 一致，两份设置文件均恢复为入场时的缺失状态。

**内存。** 首轮 Home 转移焦点后仅见 visible。重试的 awayAction 为 minimize，两包均收到 level 0 并新增本 PID 的 trim 日志。按 ready 的 runId 和同一 documentId 串联生命周期原件，均见 visible → hidden → visible；唤回后 PID、窗口、文档、滚动位置 120 保持，前后像素标记均匹配。最小化场景通过；首轮 Home 仍缺隐藏事件。两组 PSS 均为单轮观测。

[首轮与重试文本原件包](evidence/release57-jit-memory-text.tar.gz) 共 20,685 字节，含 84 份原件及逐文件 SHA-256 清单。包 SHA-256 为 `bd24581403bf770e4dc5ef55d56ae9771cc8d6f5feae4d711dc1ca774c988f2e`。包内目录保留原相对路径；根目录 codes.json 对应首轮，extra/codes.json 对应重试。在仓库根目录离线校验：

~~~bash
archive=docs/evidence/release57-jit-memory-text.tar.gz
echo "bd24581403bf770e4dc5ef55d56ae9771cc8d6f5feae4d711dc1ca774c988f2e  $archive" | shasum -a 256 -c - &&
  evidence=$(mktemp -d) && tar -xzf "$archive" -C "$evidence" &&
  (cd "$evidence" && shasum -a 256 -c SHA256SUMS)
~~~

## 首轮 JIT 设置与执行路径

两包 jit/off/browser-loader-report.json 的 WebContent PID 为 5448、13308，均为 requested=false、active=false、reason=disabled。签名回执的 declared、granted 均为 false。两包首轮都止于点击开关前，缺同意、重启及重启后执行状态回执。

普通包窗口 82 的末屏读作「Jsvescipt明时编淨（um）」，旧控件正则要求 Ja 开头。GPU 窗口 112 的「•Javascript即时编译（UT）」已唯一命中，但同屏标题识别成「図性能优化实验性）」，缺少精确标题门要求的左括号。可离线分别回放各包 jit/settings-off-attempt-*.json 八次 OCR 与同名截图；最终候选见 settings-off-focus.json，实际点击见 off-clicks.json。只校正标题及控件文字识别，保留同窗、当前 WebContent PID、关闭状态、唯一命中和独立风险确认检查。

## 首轮内存通知与返回

两包 memory/summary.json 均有系统接受 level 0、对应主 PID 新增的 dispatched cache trim 日志、返回原窗后的可信点击。前后为同一文档和矩形，滚动位置均为 120，两时点像素匹配。系统焦点确已转移，但网页的两份阶段回执均只有 visible；生命周期原件只有 document-start 和 pageshow。保留 Home 场景的 samePageRepaint=false。若需补齐可见性，可另做真实最小化、唤回原窗，单列窗口 Z 序、同文档 hidden → visible 与像素回执。

相对通知前，普通包归属进程 PSS 在通知后及返回后变化 −8479、−11177 KiB，GPU 包为 −8548、−6289 KiB。原表见各自 memory/pss-*。单轮快照无法量化缓存裁剪的净收益。

## 常规文件与公共另存为

常规文件 run 分别为普通 a1548dcab107、GPU 3fd7db492448。各包 files 下原名及带「(1)」的两份文件均为 22 字节，与该轮 payload SHA-256 匹配。两份 files/summary.json 都有 cancel=cancel、selected=match。选择器读回的是该轮单独写入公共目录的样本。

普通包另存为 run 9ab12479c70c 的 actions 为空，2in1/normal/save.log 在启动阶段读取应用文件时报 E005101。有限重试 loader 后，仍须验证 PID、完整 URL 和本轮标识；该原件无法判定产品保存行为。

GPU run b0f8dc2752e3 点了系统 Save。公共目标 SHA-256 为 `dd4dc435b84f0f60590a2b0b7681c13e340561dabf2301eec21a87572e5c482e`。gpu/save/pending-private.txt 有本轮 .download 路径，但递归枚举遇到 Permission denied，前后均缺 LBDONE。补采只枚举本轮可读的项目 temp 和公共目标目录，分别保存传输中与完成后的完整清单。原 verify-save 退出 1；公共目标的 22 字节可独立离线复核。

~~~bash
python3 scripts/verify-public-save.py build/verified-57-run/gpu/save
~~~

## GPU 中文输入

Run 502733973ea34bc5872615b2ca9e8eb3 的结果 POST 返回 201。gpu/ime/ime-results 下同名 JSON 的 result 与 screens/events.json 完全一致。三次 compositionstart、三次 compositionend，依次为第一框「我」、第二框「你好」、第一框「我」；第二框退格后，最终两框为「我我」「你」。候选、重新切焦截图与 summary.json 位于 gpu/ime/screens/。本场景无需重采。
