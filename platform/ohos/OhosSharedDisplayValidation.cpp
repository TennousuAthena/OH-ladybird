// SPDX-License-Identifier: BSD-2-Clause
// Explicit, bounded checks in the real frontend. No ordinary-startup activity.
#include "ChildProcessManager.h"
#include "NativeCompositorIpc.h"
#include "ServicePolicy.h"
#include <UI/Qt/BrowserWindow.h>
#include <UI/Qt/WebContentView.h>
#include <LibURL/Parser.h>
#include <QAction>
#include <QApplication>
#include <QBackingStore>
#include <QElapsedTimer>
#include <QFile>
#include <QImage>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QKeyEvent>
#include <QMessageBox>
#include <QAbstractButton>
#include <QPointer>
#include <QSaveFile>
#include <QTimer>
#include <QUrl>
#include <QWindow>
#include <memory>
#include <unistd.h>

namespace Ladybird::OHOS {
extern "C" __attribute__((visibility("default"))) void LadybirdOhosStartSharedDisplayValidation();
namespace {
constexpr char current_path[] = "/data/storage/el2/base/files/browser-shared-lifecycle-current.png";
// Fractional DPI uses different integer rounding in CSS/backing-store and Qt
// widget allocation. The original CPU screenshot can be 1-2 pixels smaller.
constexpr int viewport_pixel_tolerance = 2;
QString image_path(QString const& name) { return QStringLiteral("/data/storage/el2/base/files/browser-shared-lifecycle-")+name+QStringLiteral(".png"); }
struct Validation {
    QPointer<BrowserWindow> window, temporary;
    QPointer<QTimer> timer;
    QElapsedTimer clock;
    qint64 next { 0 };
    unsigned phase { 0 }, cycle { 0 };
    bool sharing { LadybirdGpuImageSharingActive() };
    QJsonObject checks;
    QJsonArray captures, resources;
    QJsonObject baseline;
    QString screenshot_name;

    void save(bool complete)
    {
        bool passed = complete && checks.size() >= 20;
        for (auto it=checks.begin();it!=checks.end();++it) passed=passed && it.value().toBool();
        QJsonObject report {{"pid",static_cast<int>(getpid())},{"complete",complete},{"passed",passed},
            {"sharingEnabled",sharing},{"checks",checks},{"captures",captures},{"resources",resources},
            {"mainDisplayMetrics",window?QJsonObject::fromVariantMap(window->view().property("ohosGpuImageSharingMetrics").toMap()):QJsonObject{}},
            {"cycles",static_cast<int>(cycle)},{"phase",static_cast<int>(phase)},{"durationMs",clock.elapsed()},
            {"scope","Actual context-menu screenshot actions, viewport/full-page PNG, scroll, preview, private-window/tab/resize destruction and own imported-window/EGL handle counts; not physical GPU memory, physical DPI, or screen FPS"}};
        QSaveFile file(QStringLiteral("/data/storage/el2/base/files/browser-shared-lifecycle-report.json"));
        if (file.open(QIODevice::WriteOnly)) { file.setPermissions(QFileDevice::ReadOwner|QFileDevice::WriteOwner);file.write(QJsonDocument(report).toJson());file.commit(); }
    }
    void finish(char const* error=nullptr)
    {
        if (error) checks[QString::fromUtf8(error)]=false;
        if (temporary) temporary->close();
        save(true);
        if(timer) {timer->stop();timer->deleteLater();}
    }
    QAction* action(BrowserWindow& owner, QString const& text)
    {
        auto actions=owner.current_tab()->findChildren<QAction*>();
        actions.append(owner.actions());
        actions.append(owner.findChildren<QAction*>());
        for (auto* candidate : actions) {
            auto label=candidate->text();label.remove('&');
            if(label==text) return candidate;
        }
        return nullptr;
    }
    void navigate(BrowserWindow& owner, QString const& name)
    {
        auto html=QStringLiteral("<!doctype html><meta charset=utf-8><style>html,body{margin:0;height:3000px;background:white}div{position:absolute;left:0;right:0}#r{top:0;height:400px;background:#ff0000}#g{top:1200px;height:400px;background:#00ff00}#b{top:2800px;height:200px;background:#0000ff}canvas{position:absolute;top:420px;left:20px}</style><div id=r></div><div id=g></div><div id=b></div><canvas id=c width=80 height=80></canvas><script>const ctx=c.getContext('2d');ctx.fillStyle='#ffff00';ctx.fillRect(0,0,80,80);const p=ctx.getImageData(20,20,1,1).data;let errors=p[0]!==255||p[1]!==255||p[2]!==0||p[3]!==255?1:0;let frame=0;function tick(){frame++;ctx.fillStyle=frame%2?'#ffff00':'#ffffff';ctx.fillRect(0,0,2,2);document.title='OH-SHARED %1 scroll='+Math.round(scrollY)+' frames='+frame+' errors='+errors;requestAnimationFrame(tick)}tick()</script>").arg(name);
        auto text=QStringLiteral("data:text/html;charset=utf-8,")+QString::fromLatin1(QUrl::toPercentEncoding(html));
        auto utf8=text.toUtf8();auto url=URL::Parser::basic_parse(StringView{utf8.constData(),static_cast<size_t>(utf8.size())});
        if(url.has_value()) owner.view().load(*url);
    }
    QJsonObject snapshot(QString const& name)
    {
        auto parent=QJsonObject::fromVariantMap(QApplication::instance()->property("ohosSharedImageLifecycleMetrics").toMap());
        auto [pid,ipc]=ChildProcessManager::the().compositor_ipc();
        SharedWindowStats child;
        bool queried=ipc && ipc->shared_window_stats(child);
        int views=0,windows=0;
        for(auto* widget:QApplication::topLevelWidgets())
            if(auto* browser=qobject_cast<BrowserWindow*>(widget)){++windows;views+=browser->findChildren<WebContentView*>().size();}
        QJsonObject item{{"name",name},{"elapsedMs",clock.elapsed()},{"parent",parent},{"compositorPid",pid},
            {"queried",queried},{"registered",static_cast<double>(child.registered)},
            {"pixels",static_cast<double>(child.pixels)},{"producerSurfaces",static_cast<double>(child.producer_surfaces)},
            {"destroyErrors",static_cast<double>(child.surface_destroy_errors)},{"windows",windows},{"views",views}};
        resources.append(item);return item;
    }
    void request_screenshot(QString name, bool full)
    {
        screenshot_name=std::move(name);QFile::remove(QString::fromUtf8(current_path));
        auto* request=action(*window,full?QStringLiteral("Take Full Screenshot"):QStringLiteral("Take Visible Screenshot"));
        checks[screenshot_name+QStringLiteral("MenuAction")]=request && request->isEnabled();
        // The real menu action opens a modal saved-file confirmation. Use a
        // separate diagnostic timer because the step timer is inside trigger().
        auto* confirmation=new QTimer(QApplication::instance());
        confirmation->setInterval(100);
        QPointer<QTimer> guarded=timer;
        auto key=screenshot_name+QStringLiteral("ConfirmationAccepted");
        QObject::connect(confirmation,&QTimer::timeout,[this,confirmation,guarded,key,attempts=0]() mutable {
            if(!guarded || ++attempts>100){confirmation->stop();confirmation->deleteLater();return;}
            for(auto* widget:QApplication::topLevelWidgets())
                if(auto* box=qobject_cast<QMessageBox*>(widget);box && box->text()==QStringLiteral("Screenshot saved to: ")+QString::fromUtf8(current_path)){
                    if(auto* button=box->button(QMessageBox::Ok)){checks[key]=true;button->click();}
                    confirmation->stop();confirmation->deleteLater();return;
                }
        });
        checks[key]=false;confirmation->start();save(false);
        if(request)request->trigger();
    }
    bool capture_screenshot()
    {
        QImage image(QString::fromUtf8(current_path));if(image.isNull())return false;
        auto path=image_path(screenshot_name);
        // These app-private diagnostic outputs were collected by the previous
        // run. QFile::rename refuses to replace an existing destination.
        bool saved=(!QFile::exists(path) || QFile::remove(path)) && QFile::rename(QString::fromUtf8(current_path),path);
        if(saved)QFile::setPermissions(path,QFileDevice::ReadOwner|QFileDevice::WriteOwner);
        auto& view=window->view();
        captures.append(QJsonObject{{"name",screenshot_name},{"saved",saved},{"pixelWidth",image.width()},
            {"pixelHeight",image.height()},{"viewportPixelWidth",qRound(view.width()*view.devicePixelRatioF())},
            {"viewportPixelHeight",qRound(view.height()*view.devicePixelRatioF())},{"dpr",view.devicePixelRatioF()},
            {"viewportPixelTolerance",viewport_pixel_tolerance},
            {"title",window->windowTitle()},{"pid",static_cast<int>(getpid())}});
        checks[screenshot_name+QStringLiteral("Saved")]=saved;
        checks[screenshot_name+QStringLiteral("Dimensions")]=screenshot_name==QStringLiteral("full")
            ? image.height()>qRound(view.height()*view.devicePixelRatioF())*3
            : qAbs(image.width()-qRound(view.width()*view.devicePixelRatioF()))<=viewport_pixel_tolerance
                && qAbs(image.height()-qRound(view.height()*view.devicePixelRatioF()))<=viewport_pixel_tolerance;
        return true;
    }
    void step()
    {
        if(clock.elapsed()>120000){finish("boundedDeadline");return;}
        if(clock.elapsed()<next)return;
        if(phase==0){
            for(auto* widget:QApplication::topLevelWidgets())
                if(auto* browser=qobject_cast<BrowserWindow*>(widget);browser && browser->is_private()==WebView::IsPrivate::No){window=browser;break;}
            if(!window)return;
            navigate(*window,QStringLiteral("primary"));phase=1;next=clock.elapsed()+2500;return;
        }
        if(!window){finish("mainWindowSurvived");return;}
        auto& view=window->view();
        switch(phase){
        case 1:
            if(!window->windowTitle().startsWith(QStringLiteral("OH-SHARED primary")))return;
            checks["fixtureLoadedAndPixelRead"]=window->windowTitle().contains(QStringLiteral("errors=0"));
            snapshot(QStringLiteral("initial"));request_screenshot(QStringLiteral("visible"),false);phase=2;next=clock.elapsed()+1000;break;
        case 2:
            if(!capture_screenshot())return;
            request_screenshot(QStringLiteral("full"),true);phase=3;next=clock.elapsed()+1000;break;
        case 3:
            if(!capture_screenshot())return;
            view.setFocus();
            for(int i=0;i<3;++i){QKeyEvent event(QEvent::KeyPress,Qt::Key_PageDown,Qt::NoModifier);QApplication::sendEvent(&view,&event);}
            phase=4;next=clock.elapsed()+1500;break;
        case 4:
            checks["scrollChanged"]=!window->windowTitle().contains(QStringLiteral("scroll=0 "));
            request_screenshot(QStringLiteral("scrolled"),false);phase=5;next=clock.elapsed()+1000;break;
        case 5:{
            if(!capture_screenshot())return;
            auto preview = view.grab().scaled(QSize(320, 240), Qt::KeepAspectRatio, Qt::SmoothTransformation);
            bool saved = !preview.isNull() && preview.save(image_path(QStringLiteral("preview")), "PNG");
            if(saved)QFile::setPermissions(image_path(QStringLiteral("preview")),QFileDevice::ReadOwner|QFileDevice::WriteOwner);
            checks["visibleWidgetThumbnailSaved"] = saved;
            baseline=snapshot(QStringLiteral("baseline"));phase=6;break;
        }
        case 6:{
            auto* create=action(*window,QStringLiteral("New Private Window"));
            checks["privateWindowAction"]=create && create->isEnabled();
            if(!create){finish("privateWindowActionMissing");return;}
            create->trigger();phase=7;next=clock.elapsed()+500;break;
        }
        case 7:
            for(auto* widget:QApplication::topLevelWidgets())
                if(auto* browser=qobject_cast<BrowserWindow*>(widget);browser && browser!=window && browser->is_private()==WebView::IsPrivate::Yes){temporary=browser;break;}
            if(!temporary)return;
            navigate(*temporary,QStringLiteral("child%1").arg(cycle));
            temporary->resize(640+(cycle%4)*80,480+(cycle%3)*50);phase=8;next=clock.elapsed()+1500;break;
        case 8:{
            if(!temporary){finish("temporaryWindowPresent");return;}
            if(!temporary->windowTitle().startsWith(QStringLiteral("OH-SHARED child%1 ").arg(cycle)))return;
            checks[QStringLiteral("cycle%1WindowLoaded").arg(cycle)]=temporary->windowTitle().contains(QStringLiteral("errors=0"));
            auto* create=action(*temporary,QStringLiteral("New Tab"));
            checks["newTabAction"]=create && create->isEnabled();
            if(!create){finish("newTabActionMissing");return;}
            create->trigger();navigate(*temporary,QStringLiteral("tab%1").arg(cycle));phase=9;next=clock.elapsed()+1500;break;
        }
        case 9:
            if(!temporary){finish("temporaryWindowPresent");return;}
            if(!temporary->windowTitle().startsWith(QStringLiteral("OH-SHARED tab%1 ").arg(cycle)))return;
            checks[QStringLiteral("cycle%1TabLoaded").arg(cycle)]=temporary->windowTitle().contains(QStringLiteral("errors=0"));
            snapshot(QStringLiteral("open%1").arg(cycle));temporary->close();phase=10;next=clock.elapsed()+2000;break;
        case 10:{
            auto closed=snapshot(QStringLiteral("closed%1").arg(cycle));
            bool okay=!temporary && closed["views"]==baseline["views"] && closed["windows"]==baseline["windows"];
            if(sharing){auto p=closed["parent"].toObject(),start=baseline["parent"].toObject();okay=okay && closed["queried"].toBool()
                && p["liveConsumers"].toDouble()==start["liveConsumers"].toDouble()
                && p["liveImages"].toDouble()<=start["liveImages"].toDouble()
                && closed["registered"].toDouble()<=baseline["registered"].toDouble()
                // Surface creation is lazy: a previously registered main-view
                // queue can receive its first EGL surface after the baseline.
                && closed["producerSurfaces"].toDouble()<=closed["registered"].toDouble()
                && closed["destroyErrors"].toDouble()==0;}
            checks[QStringLiteral("cycle%1Released").arg(cycle)]=okay;
            ++cycle;phase=cycle<10?6:11;save(false);break;
        }
        case 11:{
            window->raise();window->activateWindow();view.setFocus();
            request_screenshot(QStringLiteral("after"),false);phase=12;next=clock.elapsed()+1000;break;
        }
        case 12:
            if(!capture_screenshot())return;
            checks["mainWindowSurvived"]=window->windowTitle().startsWith(QStringLiteral("OH-SHARED primary")) && window->windowTitle().contains(QStringLiteral("errors=0"));
            checks["noPageGpuFallback"]=!QApplication::instance()->property("ohosPageGpuRuntimeFallback").toBool();
            checks["noSharingFallback"]=QApplication::instance()->property("ohosGpuImageSharingFallbackReason").toString().isEmpty();
            snapshot(QStringLiteral("final"));finish();break;
        default:finish("unknownPhase");
        }
    }
};
void startup()
{
    QTimer::singleShot(0,QApplication::instance(),[]{
        if(!QApplication::instance()->property("ohosSharedLifecycleCheck").toBool())return;
        auto state=std::make_shared<Validation>();state->clock.start();state->timer=new QTimer(QApplication::instance());
        state->timer->setInterval(500);QObject::connect(state->timer,&QTimer::timeout,[state]{state->step();});state->next=7000;state->save(false);state->timer->start();
    });
}
}
extern "C" __attribute__((visibility("default"))) void LadybirdOhosStartSharedDisplayValidation() { startup(); }
}
