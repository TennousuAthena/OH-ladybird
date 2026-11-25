# HAD-W32 外观和标题栏交接

本轮实际设备为 API 26 自有 2in1 模拟器 Ladybird_2in1_26，HDC 目标 127.0.0.1:15285。HAD-W32 由主代理串行运行。以下目录均相对于仓库根目录。

## 深浅色

主代理正常退出 Ladybird，保留会话，将系统设置置于前台。建议从“显示与亮度 → 深色模式”详情开始。浏览器需使用跟随系统的界面与网站主题，英文设置页和顶部横排标签须可见。工具只采集，保留这些偏好。SDK 默认路径见平板脚本，主机需要 Pillow 和 macOS Vision OCR。

    xcrun swiftc scripts/read-device-screenshot.swift -o build/read-device-screenshot
    python3 scripts/tablet-appearance/had.py --had "$DEVICE" --output build/had-color-01

采集器核对型号、2in1 类型、系统设置焦点窗口及 PID，读定时与全天开关。定时已开、系统状态不明或浏览器已有进程时在改色前停止。从本机回环服务冷启动测试页面。三个阶段各留工具栏、展开菜单、实际 about:settings 侧栏截图、OCR 区域、RGB 中位数、窗口和系统回读。网页须在同一 documentId 内回传初值、第一次和第二次 change，且截图色块解出的计数和查询值一致。关键输入前和截图前后均校验焦点。报告末尾的四个 Passed、finalMode 和 finalFocus 应一起核对。

| 模拟器系统回读 | 工具栏 RGB | 菜单 RGB | 设置侧栏 RGB | 网页 change |
|---|---|---|---|---:|
| 浅色原值 | 234/234/234 | 251/251/251 | 255/255/255 | 0 |
| 深色 | 62/62/64 | 51/51/53 | 28/28/30 | 1 |
| 恢复浅色 | 234/234/234 | 251/251/251 | 255/255/255 | 2 |

测试包为普通批量 HAP，SHA-256 为 25344c0a0b17890cdbc6ef4f4b0251ef4374278ad35da8d78c0bfdb9b0c645f0。三阶段结束后系统设置仍为 PID 3016、窗口 73、矩形 [76,76,1596,1467]。恢复逻辑在改变主题之前把原值写入 result.json，遇到异常、Ctrl-C 或 SIGTERM 会先恢复主题并从设置页复核，再关闭本轮启动且 PID 匹配的浏览器、回读原前台。断电或连接中断后，重新连接同一设备，在原目录执行恢复命令。若原窗口已经换 PID 或窗口号，报告会保留实际终态并返回失败。

    python3 scripts/tablet-appearance/had.py --had "$DEVICE" --output build/had-color-01 --recover

另一次运行在深色菜单已显示后向采集器发送 SIGTERM，脚本非零退出，记录 KeyboardInterrupt；系统回读恢复浅色，定时与全天开关均回到 false，原前台 PID、窗口和矩形完全一致。随后另用 --recover 在同一模拟器复核成功。

[三阶段截图及回执](evidence/had-2in1/appearance/) · [中断试验](evidence/had-2in1/interrupted/)

## MotionMark 自动亮度

自有 2in1 显示页的亮度组为 Setting.Display.brightness_group，含 brightnessView_title、brightnessView_start_image、brightnessView_slider、brightnessView_end_image。滑块为 Slider，读值 102.815247。树中没有自动亮度开关。通过 DisplayPowerManagerService 独立读到 Support Ambient Light: TRUE、Auto Adjust Brightness: OFF、DeviceBrightness=50。滑块与服务的数值没有在本轮建立换算关系。68→36 是亮度数值变化，单凭两个数值无法判定开关是否变过。

主代理可在正式机显示设置页取当前窗口树，同时存服务快照。若出现对应开关，先保存唯一节点 ID、类型、checked、enabled、bounds，核对服务的 ON/OFF；测试期间仅在该设置窗口仍聚焦且节点唯一时切换。退出时按开关原值恢复并重新读服务和 UI。原为自动时，环境光可能使恢复后的瞬时亮度与起点不同。模拟器没有提供能演练这一开关往返的 UI；HAD-W32 的节点 ID 和写入恢复仍待正式机确认。本采集器不写亮度。

    "$HDC" -t "$DEVICE" shell hidumper -s DisplayPowerManagerService
    "$HDC" -t "$DEVICE" shell hidumper -s WindowManagerService -a -a
    "$HDC" -t "$DEVICE" shell uitest dumpLayout -w "$SETTINGS_WINDOW" -p /data/local/tmp/motionmark-light-ui.json
    "$HDC" -t "$DEVICE" file recv /data/local/tmp/motionmark-light-ui.json "$RUN/light-ui.json"
    "$HDC" -t "$DEVICE" shell rm -f /data/local/tmp/motionmark-light-ui.json

[模拟器节点与服务读数](evidence/had-2in1/brightness/)

## 标题栏 75 px 对照

原真机记录的最大化、还原、最小化均成功，最小化时同一窗口顶边仍为 0。持机者记录的 75 px 出现在随后 aa start 唤回时。原截图采集器在严格终态检查失败后没有保存偏移截图。旧模拟器回归中人为引入的 75 px 只用于验证纠偏。新采集器会在任何纠偏操作之前保存 reactivated.jpeg 和完整窗口表，可分别运行普通唤回与指定原矩形唤回。

三份模拟器对照包来自同一普通批量工程副本，使用相同构建模式、签名和目录。264 个 HAP 条目逐项比较，唯一不同的是 libs/arm64-v8a/libqohos.so。A（with）插件与正式批量包插件逐字节相同，构建清单含 0001–0005 及 0050。B（without）来自原 Qt 前缀，只有 0001–0004。C（only）来自移动适配前缀，只有 0001–0005。因此 B/C 可单独考察 0005；A/B 同时变动 0050。三个前缀的 Qt revision 相同，构建清单随证据保存。正式 HAP 和 Qt 前缀均保留。

| 模拟器窗口 | 最小化前矩形 [x,y,w,h] | 普通唤回 y | 指定原矩形唤回 y |
|---|---|---:|---:|
| A，有 0005，PID 21985 / 窗口 101 | [0,0,2280,1710] | 0 | 0 |
| B，无 0005，PID 19944 / 窗口 100 | [0,0,2280,1710] | 0 | 0 |
| C，仅增加 0005，PID 10513 / 窗口 75 | [0,0,2280,1710] | 0 | 0 |
| 系统设置，PID 3016 / 窗口 73 | [76,76,1596,1467] | 76 | 未测 |
| 同一系统设置窗口，先拖到顶边 | [76,0,1596,1467] | 0 | 未测 |

A/B/C 六个完整轮次的最大化矩形均为 [0,0,3120,1955]，还原按钮均直接回到初始矩形。系统设置通过本窗口唯一的 EnhanceMinimizeBtn 操作。原生对照后另将其拖回 [76,76,1596,1467] 并回读。模拟器上 0005 没有改变唤回位置；在已测条件下，0005 自身不足以造成 75 px 偏移。B 在第二次开机后补跑时另遇过空白窗口，标题按钮无法辨认，未计入完整轮次。B 的两个有效样本来自首次开机，C 来自第二次开机。原真机窗口表含高 75 px 的 SCBStatusBar，最小化快照中其 Z 为 −1；模拟器窗口表无同名状态栏。高度相同不足以证明系统栏参与了真机的位置计算。真机同条件 B/C、正式插件及原生窗口的 reactivated 快照是进一步归因所需证据。

[A/B 哈希及各轮截图](evidence/had-2in1/titlebar/) · [既有 75 px 纠偏截图](evidence/2in1-cold-start-titlebar/titlebar/offset.jpeg)

### 主代理真机命令

先保留当前正式包的可信本地副本及哈希。三份包均为普通版，位于 build/titlebar-no0005/。在主机上设置 DEVICE、RUN（新目录）和 ORIGINAL_HAP；当前正式机安装包须与该回装副本对应。使用同签名覆盖安装，等待 Ladybird 的初始布局稳定，将自由窗口放在 [0,0,2280,1710]，保持设备朝向、桌面布局和系统栏设置一致。每次对照使用新证据目录。已有不可中断的正式机工作完成后再运行。

    HDC=/Applications/DevEco-Studio.app/Contents/sdk/default/openharmony/toolchains/hdc
    shasum -a 256 build/titlebar-no0005/{with,without,only}-0005.hap "$ORIGINAL_HAP"
    (set -eu
     test "$("$HDC" -t "$DEVICE" shell param get const.product.model | xargs)" = HAD-W32
     test -r "$ORIGINAL_HAP"
     mkdir -p "$RUN"
     install_checked() {
       reply=$("$HDC" -t "$DEVICE" install -r "$1") || return 1
       printf '%s\n' "$reply"
       case "$reply" in *'install bundle successfully'*) return 0 ;; *) return 1 ;; esac
     }
     trap 'install_checked "$ORIGINAL_HAP" > "$RUN/reinstall.txt" || { cat "$RUN/reinstall.txt"; exit 1; }' EXIT
     for variant in without only with; do
       install_checked "build/titlebar-no0005/$variant-0005.hap" > "$RUN/install-$variant.txt"
       "$HDC" -t "$DEVICE" shell aa start -b moe.kiwi.ladybird -a QAbility --wl 0 --wt 0 --ww 2280 --wh 1710
       sleep 10
       for wake in plain positioned; do
         python3 scripts/window-acceptance/titlebar.py --device "$DEVICE" --wake "$wake" --output-dir "$RUN/$variant-$wake"
       done
     done)

核对每轮 baseline 确为目标矩形，install -r 输出含 install bundle successfully。系统设置对照使用本机原生自由窗口，开始前记录其位置。有条件时从同一顶边 y=0 开始，结束后复核原位。

    "$HDC" -t "$DEVICE" shell aa start -b com.huawei.hmos.settings -a com.huawei.hmos.settings.MainAbility
    python3 scripts/window-acceptance/titlebar.py --system-settings --device "$DEVICE" --wake plain --output-dir "$RUN/system-plain"

比较每轮 restored、minimized、reactivated、final 的 PID、窗口号、焦点和完整矩形。只有 reactivated 发生偏移而 final 恢复表示唤回阶段发生移动且采集器已纠正；只比较 final 会掩盖差异。
