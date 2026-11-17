// SPDX-License-Identifier: BSD-2-Clause
// Bounded diagnostic events in the genuine Qt frontend and WebContent IPC.
#pragma once
#include <QFocusEvent>
#include <QInputMethodEvent>
#include <QKeyEvent>
#include <QUrl>

static QWidget* smoke_browser_window()
{
    for (auto* window : QApplication::topLevelWidgets())
        if (window->isVisible() && QByteArray(window->metaObject()->className()) == "Ladybird::BrowserWindow")
            return window;
    return nullptr;
}

static void begin_browser_smoke()
{
    static constexpr char html[] = R"HTML(<!doctype html><meta charset="utf-8">
<title>OH-Ladybird loading</title>
<style>body{margin:24px;background:#fafafa;color:#151515;font:20px sans-serif}
h1{font-size:30px} .row{display:flex;width:256px;height:80px}.a{width:64px;background:#d32f2f}.b{width:192px;background:#2e7d32}
input{display:block;width:360px;height:44px;font:22px sans-serif;margin:20px 0}#explicit{font-family:"HarmonyOS Sans SC","Noto Sans CJK SC",sans-serif}</style>
<h1>OH-Ladybird 真机页面</h1><p>默认字体：中文排版与脚本</p><p id="explicit">指定字体：中文排版与脚本</p>
<div class="row"><div class="a"></div><div class="b"></div></div>
<img id="png" alt="16 by 8 red PNG" src="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAABAAAAAICAYAAADwdn+XAAAAFUlEQVR4nGP4z8DwnxLMMGrAcDAAAA01/wGXrQmDAAAAAElFTkSuQmCC">
<input id="entry" aria-label="输入测试" autofocus><p id="status">等待真实 Qt 输入事件</p>
<script>
const entry=document.getElementById('entry');
entry.addEventListener('input',()=>{document.getElementById('status').textContent=entry.value;
if(entry.value==='English ')document.title='OH-Ladybird KEYBOARD PASS';
if(entry.value==='English 中文')document.title='OH-Ladybird INPUT PASS';});
async function run(){await Promise.resolve();const image=document.getElementById('png');
if(!image.complete)await new Promise((resolve,reject)=>{image.onload=resolve;image.onerror=reject;});
const a=document.querySelector('.a').getBoundingClientRect(),b=document.querySelector('.b').getBoundingClientRect();
const canvas=document.createElement('canvas');canvas.width=16;canvas.height=8;
const ctx=canvas.getContext('2d');ctx.drawImage(image,0,0);const pixel=ctx.getImageData(0,0,1,1).data;
if(a.width!==64||b.width!==192||b.left!==a.right||image.naturalWidth!==16||image.naturalHeight!==8||pixel[0]!==255||pixel[1]!==0||pixel[2]!==0||pixel[3]!==255||BigInt(40)+2n!==42n){document.title='OH-Ladybird FIXTURE FAIL';return;}
document.getElementById('status').textContent='DOM / flex / JS / PNG PASS';entry.focus();
document.title='OH-Ladybird DOM CSS JS PNG PASS';}
run().catch(()=>document.title='OH-Ladybird FIXTURE ERROR');
</script>)HTML";
    QTimer::singleShot(7000, [] {
        auto* window = smoke_browser_window();
        if (!window) return;
        for (auto* edit : window->findChildren<QLineEdit*>()) {
            if (!edit->isVisible() || QByteArray(edit->metaObject()->className()) != "Ladybird::LocationEdit") continue;
            edit->setFocus();
            // The bounded diagnostic also runs when the device grants no
            // native activation. Deliver the same Qt focus handler explicitly.
            QFocusEvent focus(QEvent::FocusIn, Qt::OtherFocusReason);
            QApplication::sendEvent(edit, &focus);
            edit->selectAll();
            auto url = QString::fromLatin1("data:text/html;charset=utf-8,")
                + QString::fromLatin1(QUrl::toPercentEncoding(QString::fromUtf8(html)));
            QInputMethodEvent input;
            input.setCommitString(url);
            QApplication::sendEvent(edit, &input);
            s_report["smokeAddressBarCommitMatches"] = edit->text() == url;
            QKeyEvent enter(QEvent::KeyPress, Qt::Key_Return, Qt::NoModifier);
            QApplication::sendEvent(edit, &enter);
            s_report["smokeNavigationSent"] = true;
            break;
        }
    });
    auto* timer = new QTimer;
    timer->setInterval(250);
    QObject::connect(timer, &QTimer::timeout, [timer, attempts = 0, keyboard_sent = false]() mutable {
        auto* window = smoke_browser_window();
        if (++attempts > 100) { timer->stop(); timer->deleteLater(); return; }
        if (!window) return;
        auto keyboard_stage = !keyboard_sent && window->windowTitle() == "OH-Ladybird DOM CSS JS PNG PASS - Ladybird";
        auto ime_stage = keyboard_sent && window->windowTitle() == "OH-Ladybird KEYBOARD PASS - Ladybird";
        if (!keyboard_stage && !ime_stage) return;
        for (auto* view : window->findChildren<QWidget*>()) {
            if (!view->isVisible() || QByteArray(view->metaObject()->className()) != "Ladybird::WebContentView") continue;
            view->setFocus();
            QFocusEvent focus(QEvent::FocusIn, Qt::OtherFocusReason);
            QApplication::sendEvent(view, &focus);
            if (keyboard_stage) {
              for (auto character : QStringLiteral("English ")) {
                QKeyEvent press(QEvent::KeyPress, character.toUpper().unicode(), Qt::NoModifier, QString(character));
                QKeyEvent release(QEvent::KeyRelease, character.toUpper().unicode(), Qt::NoModifier, QString(character));
                QApplication::sendEvent(view, &press);
                QApplication::sendEvent(view, &release);
              }
              keyboard_sent = true;
              s_report["smokeDomCssJsPngTitleObserved"] = true;
              break;
            }
            QInputMethodEvent preedit(QStringLiteral("zhongwen"), {});
            QApplication::sendEvent(view, &preedit);
            QTimer::singleShot(500, view, [view] {
                QInputMethodEvent commit;
                commit.setCommitString(QString::fromUtf8("中文"));
                QApplication::sendEvent(view, &commit);
                s_report["smokeKeyboardAndImeEventsSent"] = true;
            });
            s_report["smokeKeyboardTitleObserved"] = true;
            timer->stop();
            timer->deleteLater();
            break;
        }
    });
    timer->start();
}
