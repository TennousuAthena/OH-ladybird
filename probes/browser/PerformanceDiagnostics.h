// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <qpa/qplatformbackingstore.h>
#include <QElapsedTimer>
#include <QBackingStore>
#include <QImage>
#include <QFocusEvent>
#include <QInputMethodEvent>
#include <QKeyEvent>
#include <algorithm>
#include <vector>

static QString s_performance_mode;
static QString s_performance_workload;
static unsigned s_page_gpu_fault = 0;
static bool s_frame_timeline = false;
static int s_performance_measure_ms = 30000;
static bool s_diagnostic_snapshots = false;
static std::vector<qint64> s_observation_us;
static std::vector<qint64> s_snapshot_us;
static bool s_measurement_active = false;

static QJsonObject qt_paint_metric_totals()
{
    QJsonObject totals;
    int views = 0;
    for (auto* widget : QApplication::allWidgets()) {
        if (QByteArray(widget->metaObject()->className()) != "Ladybird::WebContentView") continue;
        auto values = widget->property("ohosPaintMetrics").toMap();
        if (!values.value(QStringLiteral("enabled")).toBool()) continue;
        ++views;
        for (auto key : {"acceptedFrames", "fullUpdateRequests", "partialUpdateRequests", "paintEvents",
                 "paintRegionLogicalPixels", "paintFullLogicalPixels", "paintCpuTotalNs"})
            totals[key] = totals[key].toDouble() + values.value(QString::fromUtf8(key)).toDouble();
    }
    totals["views"] = views;
    return totals;
}

static QJsonObject qt_paint_metric_delta(QJsonObject const& before, QJsonObject const& after)
{
    QJsonObject result;
    bool counters_monotonic = true;
    for (auto key : {"acceptedFrames", "fullUpdateRequests", "partialUpdateRequests", "paintEvents",
             "paintRegionLogicalPixels", "paintFullLogicalPixels", "paintCpuTotalNs"}) {
        auto delta = after[key].toDouble() - before[key].toDouble();
        counters_monotonic = counters_monotonic && delta >= 0;
        result[key] = delta;
    }
    result["viewsBefore"] = before["views"];
    result["viewsAfter"] = after["views"];
    result["countersMonotonic"] = counters_monotonic;
    result["partialRepaintEnabled"] = s_active_performance_options["partialRepaint"];
    if (result["paintEvents"].toDouble() > 0)
        result["meanPaintCpuUs"] = result["paintCpuTotalNs"].toDouble() / result["paintEvents"].toDouble() / 1000;
    if (result["paintFullLogicalPixels"].toDouble() > 0)
        result["paintRegionFraction"] = result["paintRegionLogicalPixels"].toDouble() / result["paintFullLogicalPixels"].toDouble();
    result["scope"] = "Measured-interval QWidget painting CPU time and logical clip area; not displayed FPS or GPU time";
    return result;
}

static bool periodic_snapshots_enabled()
{
    if (!s_performance_mode.isEmpty()) return s_performance_mode == QStringLiteral("baseline");
    if (s_diagnostic_snapshots) return true;
#if defined(OH_LADYBIRD_BROWSER_SMOKE) || defined(OH_LADYBIRD_WEBGL_SMOKE) || defined(OH_LADYBIRD_WEBGL_CONSENT_SMOKE)
    return true;
#else
    return false;
#endif
}

static QJsonObject duration_summary(std::vector<qint64> values)
{
    if (values.empty()) return { {"samples", 0} };
    std::sort(values.begin(), values.end());
    qint64 sum = 0;
    for (auto value : values) sum += value;
    return { {"samples", static_cast<int>(values.size())}, {"meanUs", static_cast<double>(sum) / values.size()},
        {"p50Us", values[(values.size() - 1) / 2]}, {"p95Us", values[((values.size() - 1) * 95) / 100]}, {"maxUs", values.back()} };
}

static void begin_performance_workload()
{
    if (s_performance_workload.isEmpty()) return;
    QTimer::singleShot(7000, [] {
        QByteArray html = R"HTML(<!doctype html><meta charset="utf-8"><title>OH-PERF loading</title>
<style>body{margin:12px;font:20px sans-serif;background:#eef2f7}canvas{width:1024px;height:768px}p{margin:12px}#rows{width:900px}</style>
<h1>OH Ladybird 固定性能页面</h1><canvas id="c" width="1024" height="768"></canvas><div id="rows"></div>
<script>
const mode='__MODE__',canvas=document.getElementById('c');let frames=0,errors=0,lastTitle=0;const start=performance.now();
let draw;
try{
 if(mode==='webgl2'){
  const gl=canvas.getContext('webgl2',{antialias:false,preserveDrawingBuffer:true});if(!gl)throw Error('WebGL2 unavailable');
  function shader(type,source){const s=gl.createShader(type);gl.shaderSource(s,source);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s));return s;}
  const p=gl.createProgram();gl.attachShader(p,shader(gl.VERTEX_SHADER,'#version 300 es\nin vec2 p;void main(){gl_Position=vec4(p,0,1);}'));
  gl.attachShader(p,shader(gl.FRAGMENT_SHADER,'#version 300 es\nprecision mediump float;uniform float t;out vec4 c;void main(){c=vec4(fract(gl_FragCoord.x/1024.0+t),gl_FragCoord.y/768.0,0.6,1.0);}'));
  gl.linkProgram(p);if(!gl.getProgramParameter(p,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(p));gl.useProgram(p);
  const b=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,b);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);
  const pos=gl.getAttribLocation(p,'p');gl.enableVertexAttribArray(pos);gl.vertexAttribPointer(pos,2,gl.FLOAT,false,0,0);const time=gl.getUniformLocation(p,'t');
  draw=elapsed=>{gl.viewport(0,0,1024,768);gl.uniform1f(time,elapsed/4000);gl.drawArrays(gl.TRIANGLES,0,3);if(gl.getError()!==gl.NO_ERROR)errors++;};
 }else if(mode==='canvas2d'){
  const ctx=canvas.getContext('2d');draw=elapsed=>{ctx.fillStyle='#fff';ctx.fillRect(0,0,1024,768);for(let i=0;i<150;i++){ctx.fillStyle='hsl('+((i*17+elapsed/30)%360)+',70%,55%)';ctx.fillRect((i*47+elapsed/12)%980,i*31%720,44,44);}ctx.fillStyle='#111';for(let i=0;i<20;i++)ctx.fillText('中文绘制 HarmonyOS '+i,30,40+i*35);};
 }else if(mode==='gpurecovery'){
  canvas.width=300;canvas.height=220;canvas.style.cssText='position:absolute;left:20px;top:125px;width:300px;height:220px';
  document.querySelector('h1').style.cssText='font-size:24px;margin:8px';
  const entry=document.createElement('input');entry.style.cssText='position:absolute;left:20px;top:65px;width:600px;height:38px;font:22px sans-serif';
  entry.placeholder='真实键盘及中文输入，恢复后应保留';document.body.appendChild(entry);entry.focus();
  let inputEvents=0,cLost=0,cRest=0,gLost=0,gRest=0;entry.addEventListener('input',()=>inputEvents++);
  const token=Math.random().toString(36).slice(2),ctx=canvas.getContext('2d');
  canvas.addEventListener('contextlost',()=>cLost++);canvas.addEventListener('contextrestored',()=>cRest++);
  let gl=null,p=null,time=null,glReady=true;
  if(__WEBGL__){
   const gc=document.createElement('canvas');gc.width=300;gc.height=220;gc.style.cssText='position:absolute;left:350px;top:125px;width:300px;height:220px';document.body.appendChild(gc);
   gl=gc.getContext('webgl2',{antialias:false,preserveDrawingBuffer:true});if(!gl)throw Error('WebGL2 unavailable');
   const initialize=()=>{
    function shader(type,src){const s=gl.createShader(type);gl.shaderSource(s,src);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error('shader');return s;}
    p=gl.createProgram();gl.attachShader(p,shader(gl.VERTEX_SHADER,'#version 300 es\nin vec2 p;void main(){gl_Position=vec4(p,0,1);}'));
    gl.attachShader(p,shader(gl.FRAGMENT_SHADER,'#version 300 es\nprecision mediump float;uniform float t;out vec4 c;void main(){c=vec4(0.2,0.4,0.8,1.0);}'));
    gl.linkProgram(p);if(!gl.getProgramParameter(p,gl.LINK_STATUS))throw Error('link');gl.useProgram(p);
    const b=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,b);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);
    const pos=gl.getAttribLocation(p,'p');gl.enableVertexAttribArray(pos);gl.vertexAttribPointer(pos,2,gl.FLOAT,false,0,0);time=gl.getUniformLocation(p,'t');
   };
   initialize();gc.addEventListener('webglcontextlost',event=>{gLost++;glReady=false;event.preventDefault();});
   gc.addEventListener('webglcontextrestored',()=>{gRest++;try{initialize();glReady=true;}catch(error){errors++;}});
  }
  draw=elapsed=>{
   if(!ctx.isContextLost()){
    ctx.fillStyle='#fff';ctx.fillRect(0,0,300,220);ctx.fillStyle='#f00';ctx.fillRect(20,20,100,80);
    ctx.fillStyle='#0f0';ctx.fillRect(140,20,100,80);ctx.fillStyle='#111';ctx.font='22px sans-serif';ctx.fillText('恢复后中文 English',10,150);
    ctx.fillStyle='#ff0';ctx.fillRect(10+Math.floor(elapsed/200)%8*30,180,24,24);
   }
   if(gl&&glReady&&!gl.isContextLost()){
    gl.viewport(0,0,300,220);gl.drawArrays(gl.TRIANGLES,0,3);const error=gl.getError();
    if(error!==gl.NO_ERROR&&!(error===gl.CONTEXT_LOST_WEBGL&&gl.isContextLost()))errors++;
   }
   const input=entry.value==='English 中文继续'?2:entry.value==='English 中文'?1:entry.value==='English '?3:0;
   document.title='OH-GPU-RECOVERY token='+token+' frames='+frames+' elapsed='+Math.round(elapsed)+' errors='+errors+' cLost='+cLost+' cRest='+cRest+' gLost='+gLost+' gRest='+gRest+' input='+input+' inputEvents='+inputEvents;
  };
 }else if(mode==='gpu2d'){
  canvas.width=640;canvas.height=320;canvas.style.cssText='position:absolute;left:20px;top:100px;width:640px;height:320px';
  document.querySelector('h1').style.fontSize='26px';
  const note=document.createElement('p');note.style.cssText='position:absolute;left:20px;top:420px';note.textContent='图片、裁剪、透明混合、旋转、中文与 Canvas 2D';document.body.appendChild(note);
  const image=new Image();image.src='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAABAAAAAICAYAAADwdn+XAAAAFUlEQVR4nGP4z8DwnxLMMGrAcDAAAA01/wGXrQmDAAAAAElFTkSuQmCC';
  const ctx=canvas.getContext('2d');let checked=false;
  draw=elapsed=>{
   ctx.fillStyle='#fff';ctx.fillRect(0,0,640,320);
   ctx.fillStyle='#f00';ctx.fillRect(20,20,80,80);
   ctx.save();ctx.beginPath();ctx.rect(120,20,60,60);ctx.clip();ctx.fillStyle='#0f0';ctx.fillRect(100,0,120,120);ctx.restore();
   ctx.fillStyle='#00f';ctx.fillRect(220,20,80,80);ctx.fillStyle='rgba(255,0,0,0.5)';ctx.fillRect(240,40,40,40);
   ctx.save();ctx.translate(360,60);ctx.rotate(Math.PI/4);ctx.fillStyle='#ff0';ctx.fillRect(-20,-20,40,40);ctx.restore();
   if(image.complete&&image.naturalWidth)ctx.drawImage(image,420,30,64,32);
   ctx.fillStyle='#111';ctx.font='26px sans-serif';ctx.fillText('中文绘制 HarmonyOS GPU / CPU',20,160);
   ctx.fillStyle='rgb('+Math.floor(elapsed/10)%256+',100,220)';ctx.fillRect(20+Math.floor(elapsed/200)%8*30,240,32,32);
   if(!checked&&image.complete&&image.naturalWidth){
    const expected=[[60,60,255,0,0],[140,40,0,255,0],[110,30,255,255,255],[260,60,128,0,127],[360,60,255,255,0],[450,45,255,0,0]];
    for(const [x,y,r,g,b] of expected){const p=ctx.getImageData(x,y,1,1).data;if(Math.abs(p[0]-r)>1||Math.abs(p[1]-g)>1||Math.abs(p[2]-b)>1||p[3]!==255)errors++;}checked=true;
   }
  };
 }else if(mode==='smallregion'){
  canvas.remove();document.body.style.background='#eef2f7';const tile=document.createElement('div');tile.id='tile';
  tile.style.cssText='position:absolute;left:40px;top:130px;width:64px;height:64px;background:#08f';document.body.appendChild(tile);
  const note=document.createElement('p');note.textContent='局部更新：移动色块，背景与文字应保持完整。';document.body.appendChild(note);
  draw=elapsed=>{tile.style.left=(40+Math.floor(elapsed/200)%8*30)+'px';tile.style.backgroundColor='rgb('+Math.floor(elapsed/10)%256+',100,220)';};
 }else{
  canvas.remove();const rows=document.getElementById('rows');for(let i=0;i<160;i++){const p=document.createElement('p');p.textContent='固定滚动页面 '+i+' 中文与 English，页面绘制和输入响应对照。';rows.appendChild(p);}draw=elapsed=>window.scrollTo(0,(Math.sin(elapsed/2500)+1)*1500);
 }
 function tick(now){const elapsed=now-start;draw(elapsed);frames++;if(mode!=='gpurecovery'&&elapsed-lastTitle>=1000){document.title='OH-PERF '+mode+' frames='+frames+' elapsed='+Math.round(elapsed)+' errors='+errors;lastTitle=elapsed;}if(elapsed<240000)requestAnimationFrame(tick);}
 requestAnimationFrame(tick);
}catch(error){document.title='OH-PERF FAILED '+String(error);document.body.append(String(error));}
</script>)HTML";
        html.replace("__MODE__", s_performance_workload.toUtf8());
        html.replace("__WEBGL__", s_report["experimentalWebGLActive"].toBool() ? "true" : "false");
        for (auto* window : QApplication::topLevelWidgets()) {
            if (!window->isVisible() || QByteArray(window->metaObject()->className()) != "Ladybird::BrowserWindow") continue;
            for (auto* edit : window->findChildren<QLineEdit*>()) {
                if (!edit->isVisible() || QByteArray(edit->metaObject()->className()) != "Ladybird::LocationEdit") continue;
                edit->setFocus();
                QFocusEvent focus(QEvent::FocusIn, Qt::OtherFocusReason);
                QApplication::sendEvent(edit, &focus);
                edit->selectAll();
                auto url = QStringLiteral("data:text/html;charset=utf-8,") + QString::fromLatin1(QUrl::toPercentEncoding(QString::fromUtf8(html)));
                QInputMethodEvent input;
                input.setCommitString(url);
                QApplication::sendEvent(edit, &input);
                s_report["performanceAddressCommitMatches"] = edit->text() == url;
                QKeyEvent enter(QEvent::KeyPress, Qt::Key_Return, Qt::NoModifier);
                QApplication::sendEvent(edit, &enter);
                s_report["performanceNavigationSent"] = true;
                return;
            }
        }
    });
    if (s_performance_workload == QStringLiteral("gpurecovery")) {
        auto send_input = [](bool after_recovery) {
            for (auto* window : QApplication::topLevelWidgets()) {
                if (!window->isVisible() || QByteArray(window->metaObject()->className()) != "Ladybird::BrowserWindow") continue;
                for (auto* view : window->findChildren<QWidget*>()) {
                    if (!view->isVisible() || QByteArray(view->metaObject()->className()) != "Ladybird::WebContentView") continue;
                    view->setFocus();
                    QFocusEvent focus(QEvent::FocusIn, Qt::OtherFocusReason);
                    QApplication::sendEvent(view, &focus);
                    if (!after_recovery) {
                        for (auto character : QStringLiteral("English ")) {
                            QKeyEvent press(QEvent::KeyPress, character.toUpper().unicode(), Qt::NoModifier, QString(character));
                            QKeyEvent release(QEvent::KeyRelease, character.toUpper().unicode(), Qt::NoModifier, QString(character));
                            QApplication::sendEvent(view, &press);
                            QApplication::sendEvent(view, &release);
                        }
                    }
                    // Key handling updates the WebContent IME selection over
                    // IPC. Deliver the commit after that round trip, as in the
                    // existing keyboard/IME window diagnostic.
                    auto* input_timer = new QTimer(view);
                    input_timer->setInterval(50);
                    QObject::connect(input_timer, &QTimer::timeout, [input_timer, view, window, after_recovery, attempts = 0]() mutable {
                        if (++attempts > 40) { input_timer->stop(); input_timer->deleteLater(); return; }
                        if (!after_recovery && !window->windowTitle().contains(QStringLiteral(" input=3 "))) return;
                        QInputMethodEvent commit;
                        commit.setCommitString(after_recovery ? QStringLiteral("继续") : QStringLiteral("中文"));
                        QApplication::sendEvent(view, &commit);
                        s_report[after_recovery ? "pageGpuRecoveryInputPostSent" : "pageGpuRecoveryInputPreSent"] = true;
                        input_timer->stop();
                        input_timer->deleteLater();
                    });
                    input_timer->start();
                    return;
                }
            }
        };
        QTimer::singleShot(12000, [send_input] { send_input(false); });
        QTimer::singleShot(28000, [send_input] { send_input(true); });
        QTimer::singleShot(16000, [] {
            for (auto* window : QApplication::topLevelWidgets()) {
                if (!window->isVisible() || QByteArray(window->metaObject()->className()) != "Ladybird::BrowserWindow") continue;
                auto* store = window->backingStore();
                auto* device = store ? store->paintDevice() : nullptr;
                if (!device) continue;
                QImage captured;
                if (device->devType() == QInternal::Image) captured = *static_cast<QImage const*>(device);
                else if (store->handle()) captured = store->handle()->toImage();
                if (captured.isNull()) continue;
                captured.setDevicePixelRatio(device->devicePixelRatioF());
                auto const* image = &captured;
                QSaveFile file(QStringLiteral("/data/storage/el2/base/files/browser-gpu-recovery-before.png"));
                bool saved = file.open(QIODevice::WriteOnly);
                if (saved) {
                    file.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner);
                    saved = image->save(&file, "PNG") && file.commit();
                }
                s_report["pageGpuRecoveryBefore"] = QJsonObject { {"saved", saved}, {"pid", static_cast<int>(getpid())},
                    {"title", window->windowTitle()}, {"pixelWidth", image->width()}, {"pixelHeight", image->height()}, {"dpr", image->devicePixelRatio()} };
                save_report();
                return;
            }
        });
        QTimer::singleShot(20000, [] {
            QApplication::instance()->setProperty("ohosGpuImageSharingFaultReady", true);
        });
    }
}

static void begin_performance_measurement()
{
    if (s_performance_mode.isEmpty()) return;
    begin_performance_workload();
    // Loading and capability discovery are excluded from the measured interval.
    QTimer::singleShot(15000, Qt::PreciseTimer, [] {
        s_observation_us.clear();
        s_snapshot_us.clear();
        auto paint_metrics_before = std::make_shared<QJsonObject>(qt_paint_metric_totals());
        s_measurement_active = true;
        auto* timer = new QTimer(QApplication::instance());
        auto clock = std::make_shared<QElapsedTimer>();
        clock->start();
        auto delays = std::make_shared<std::vector<qint64>>();
        auto previous_us = std::make_shared<qint64>(0);
        timer->setTimerType(Qt::PreciseTimer);
        timer->setInterval(20);
        QObject::connect(timer, &QTimer::timeout, [clock, delays, previous_us] {
            auto now = clock->nsecsElapsed() / 1000;
            if (delays->size() < 10000) delays->push_back(std::max<qint64>(0, now - *previous_us - 20000));
            *previous_us = now;
        });
        timer->start();
        QTimer::singleShot(s_performance_measure_ms, Qt::PreciseTimer, [timer, clock, delays, previous_us, paint_metrics_before] {
            timer->stop();
            timer->deleteLater();
            auto duration_us = clock->nsecsElapsed() / 1000;
            auto final_delay = std::max<qint64>(0, duration_us - *previous_us - 20000);
            if (final_delay > 0 && delays->size() < 10000) delays->push_back(final_delay);
            s_measurement_active = false;
            QJsonArray windows;
            for (auto* window : QApplication::topLevelWidgets()) {
                if (!window->isVisible() || QByteArray(window->metaObject()->className()) != "Ladybird::BrowserWindow") continue;
                QJsonObject item { {"title", window->windowTitle()}, {"width", window->width()}, {"height", window->height()} };
                if (auto* handle = window->windowHandle()) {
                    auto policy = handle->property("ohosSoftwareFlushVsyncEnabled");
                    if (policy.isValid()) item["nativeWindowVsyncEnabled"] = policy.toBool();
                    if (handle->property("ohosEarlyVsyncActive").isValid()) item["earlyVsyncActive"] = handle->property("ohosEarlyVsyncActive").toBool();
                    item["nativeWindowSubmitFallback"] = handle->property("ohosImmediateFlushFallback").toBool();
                    item["nativeWindowSubmitFaultConsumed"] = handle->property("ohosWindowSubmitFaultConsumed").toBool();
                    item["nativeWindowGpuImageSharingBackend"] = handle->property("ohosGpuImageSharingGlBackingStore").toBool();
                    item["frameSchedulingEffective"] = !item["nativeWindowGpuImageSharingBackend"].toBool()
                        && s_active_performance_options["frameScheduling"].toBool()
                        && !item["nativeWindowSubmitFallback"].toBool();
                    if (item["nativeWindowGpuImageSharingBackend"].toBool())
                        item["frameSchedulingInactiveReason"] = "Software-window optimization does not apply to the GL backend";
                }
                windows.append(item);
            }
            QJsonObject report { {"schemaVersion", 1}, {"pid", static_cast<int>(getpid())},
                {"capturedAt", QDateTime::currentDateTimeUtc().toString(Qt::ISODate)}, {"mode", s_performance_mode},
                {"workload", s_performance_workload}, {"durationUs", duration_us}, {"warmupMs", 15000},
                {"heartbeatIntervalMs", 20}, {"uiHeartbeatLateness", duration_summary(*delays)},
                {"windowObservation", duration_summary(s_observation_us)}, {"periodicSnapshot", duration_summary(s_snapshot_us)},
                {"windows", windows}, {"complete", true},
                {"qtPainting", qt_paint_metric_delta(*paint_metrics_before, qt_paint_metric_totals())},
                {"performanceOptionsActive", s_active_performance_options},
                {"scope", "Qt event-loop delay and synchronous observer cost; heartbeat and JS callbacks are not screen FPS"} };
            if (s_frame_timeline) {
                auto* library = dlopen("libohos_native_process.so", RTLD_NOW | RTLD_LOCAL);
                auto dump = library ? reinterpret_cast<char const* (*)()>(dlsym(library, "LadybirdFrameTimelineDump")) : nullptr;
                auto bytes = dump ? dump() : nullptr;
                QSaveFile timeline(QStringLiteral("/data/storage/el2/base/files/browser-frame-timeline.json"));
                bool saved = bytes && timeline.open(QIODevice::WriteOnly);
                if (saved) {
                    timeline.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner);
                    auto text = QByteArray(bytes);
                    saved = timeline.write(text) == text.size() && timeline.commit();
                }
                report["frameTimelineSaved"] = saved;
                report["frameTimelinePid"] = static_cast<int>(getpid());
                if (library) dlclose(library);
            }
            report["gpuImageSharingDisplayMetricsBeforeEvidence"] = QJsonObject::fromVariantMap(QApplication::instance()->property("ohosGpuImageSharingMetrics").toMap());
            // One evidence image after the measured interval, including quiet
            // runs. Its PID prevents a collector accepting an older PNG.
            for (auto* window : QApplication::topLevelWidgets()) {
                if (!window->isVisible() || QByteArray(window->metaObject()->className()) != "Ladybird::BrowserWindow") continue;
                // QWidget::grab() renders again and could hide a stale partial
                // repaint. Preserve the actual raster backing image first.
                auto* store = window->backingStore();
                auto* device = store ? store->paintDevice() : nullptr;
                QImage captured_backing;
                if (device && device->devType() == QInternal::Image)
                    captured_backing = *static_cast<QImage const*>(device);
                else if (device && store->handle() && s_active_performance_options["gpuImageSharing"].toBool())
                    captured_backing = store->handle()->toImage();
                if (!captured_backing.isNull()) {
                    captured_backing.setDevicePixelRatio(device->devicePixelRatioF());
                    auto const* image = &captured_backing;
                    QSaveFile backing(QStringLiteral("/data/storage/el2/base/files/browser-performance-backing-store.png"));
                    auto opened = backing.open(QIODevice::WriteOnly);
                    if (opened) backing.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner);
                    report["backingStoreEvidenceSaved"] = opened && image->save(&backing, "PNG") && backing.commit();
                    report["backingStoreEvidencePid"] = static_cast<int>(getpid());
                    report["backingStoreEvidenceScope"] = device->devType() == QInternal::Image
                        ? "Actual Qt raster image used by OHOS flush, captured without rendering QWidget again; not a screen-FPS measurement"
                        : "Actual Qt GL window framebuffer read on request before QWidget re-render; not a physical-screen capture or FPS measurement";
                    report["backingStoreEvidenceBackend"] = device->devType() == QInternal::Image ? "raster" : "OpenGL";
                    report["backingStorePixelRatio"] = image->devicePixelRatio();
                    QJsonArray views;
                    for (auto* view : window->findChildren<QWidget*>()) {
                        if (!view->isVisible() || QByteArray(view->metaObject()->className()) != "Ladybird::WebContentView") continue;
                        auto position = view->mapTo(window, QPoint(0, 0));
                        views.append(QJsonObject { {"x", position.x()}, {"y", position.y()}, {"width", view->width()}, {"height", view->height()} });
                    }
                    report["backingStoreViews"] = views;
                }
                QSaveFile snapshot(QStringLiteral("/data/storage/el2/base/files/browser-performance-window.png"));
                auto opened = snapshot.open(QIODevice::WriteOnly);
                if (opened) snapshot.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner);
                report["evidenceSnapshotSaved"] = opened && window->grab().save(&snapshot, "PNG") && snapshot.commit();
                report["evidenceSnapshotPid"] = static_cast<int>(getpid());
                break;
            }
            report["gpuImageSharingDisplayMetricsAfterEvidence"] = QJsonObject::fromVariantMap(QApplication::instance()->property("ohosGpuImageSharingMetrics").toMap());
            QSaveFile file(QStringLiteral("/data/storage/el2/base/files/browser-performance-report.json"));
            if (file.open(QIODevice::WriteOnly)) {
                file.setPermissions(QFileDevice::ReadOwner | QFileDevice::WriteOwner);
                file.write(QJsonDocument(report).toJson(QJsonDocument::Indented));
                file.commit();
            }
            s_report["performanceMeasurementComplete"] = true;
            save_report();
        });
    });
}
