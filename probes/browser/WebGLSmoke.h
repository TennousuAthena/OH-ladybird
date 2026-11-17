// SPDX-License-Identifier: BSD-2-Clause
#pragma once
#include <QFocusEvent>
#include <QInputMethodEvent>
#include <QKeyEvent>
#include <QUrl>
#include <EGL/egl.h>

static void observe_ui_native_egl()
{
    QJsonObject result { {"pid", static_cast<int>(getpid())}, {"uid", static_cast<int>(getuid())} };
    auto* library = dlopen("libEGL.so", RTLD_NOW | RTLD_LOCAL);
    result["libraryLoaded"] = library != nullptr;
    if (!library) {
        result["error"] = QString::fromUtf8(dlerror());
        s_report["uiNativeEglDiagnostic"] = result;
        return;
    }
    auto get_display = reinterpret_cast<PFNEGLGETDISPLAYPROC>(dlsym(library, "eglGetDisplay"));
    auto initialize = reinterpret_cast<PFNEGLINITIALIZEPROC>(dlsym(library, "eglInitialize"));
    auto get_error = reinterpret_cast<PFNEGLGETERRORPROC>(dlsym(library, "eglGetError"));
    auto query_string = reinterpret_cast<PFNEGLQUERYSTRINGPROC>(dlsym(library, "eglQueryString"));
    result["entryPointsAvailable"] = get_display && initialize && get_error;
    if (get_display && initialize && get_error) {
        Dl_info identity {};
        if (dladdr(reinterpret_cast<void*>(get_display), &identity) && identity.dli_fname)
            result["eglGetDisplayLibrary"] = QString::fromUtf8(identity.dli_fname);
        auto display = get_display(EGL_DEFAULT_DISPLAY);
        result["displayAvailable"] = display != EGL_NO_DISPLAY;
        EGLint major = 0, minor = 0;
        auto initialized = display != EGL_NO_DISPLAY && initialize(display, &major, &minor) == EGL_TRUE;
        result["initialized"] = initialized;
        result["eglError"] = get_error();
        result["major"] = major;
        result["minor"] = minor;
        if (initialized && query_string) {
            auto* extensions = query_string(display, EGL_EXTENSIONS);
            if (extensions) {
                auto extension_list = QString::fromUtf8(extensions);
                result["nativeCreateContextRobustness"] = extension_list.split(' ').contains(QStringLiteral("EGL_EXT_create_context_robustness"));
                result["nativeSurfacelessContext"] = extension_list.split(' ').contains(QStringLiteral("EGL_KHR_surfaceless_context"));
                result["nativeEglExtensions"] = extension_list;
            }
        }
        // The default display can be shared with Qt; its lifetime stays with
        // the application. This diagnostic does not change any child policy.
    }
    s_report["uiNativeEglDiagnostic"] = result;
}

static void begin_webgl_smoke()
{
    QTimer::singleShot(10000, observe_ui_native_egl);
    static constexpr char html[] = R"HTML(<!doctype html><meta charset="utf-8">
<title>OH-Ladybird WEBGL1 loading</title>
<style>body{margin:24px;font:18px sans-serif;background:#fafafa;color:#151515}h1{font-size:30px;margin:0 0 16px}.layout{display:flex;gap:20px;align-items:flex-start}canvas{width:180px;height:180px;image-rendering:pixelated}pre{margin:0;white-space:pre-wrap;overflow-wrap:anywhere;font:12px monospace;flex:1}</style>
<h1>WebGL 1 真机绘制</h1><div class="layout"><canvas id="canvas" width="128" height="128"></canvas><pre id="result">等待真实 WebGL 上下文</pre></div>
<script>
const out=document.getElementById('result'), canvas=document.getElementById('canvas');
const evidence={};
const expectedEnabled=__OHOS_EXPECT_WEBGL__;
function check(value,label){evidence[label]=!!value;if(!value)throw new Error(label);}
function shader(gl,type,source){const s=gl.createShader(type);gl.shaderSource(s,source);gl.compileShader(s);check(gl.getShaderParameter(s,gl.COMPILE_STATUS),'compile '+type);return s;}
try {
 const gl=canvas.getContext('webgl',{alpha:false,antialias:false,preserveDrawingBuffer:true});
 if (!expectedEnabled) {
  check(gl===null,'disabledContextIsNull');
  evidence.result='DISABLED';out.textContent=JSON.stringify(evidence,null,2);document.title='OH-Ladybird WEBGL1 DISABLED';
 } else {
 check(gl!==null,'actualContext');
 evidence.version=gl.getParameter(gl.VERSION);evidence.renderer=gl.getParameter(gl.RENDERER);
 evidence.vendor=gl.getParameter(gl.VENDOR);evidence.shadingLanguage=gl.getParameter(gl.SHADING_LANGUAGE_VERSION);
 const vs=shader(gl,gl.VERTEX_SHADER,'attribute vec2 pos;void main(){gl_Position=vec4(pos,0.0,1.0);}');
 const fs=shader(gl,gl.FRAGMENT_SHADER,'precision mediump float;void main(){gl_FragColor=vec4(0.0,0.5,1.0,1.0);}');
 const program=gl.createProgram();gl.attachShader(program,vs);gl.attachShader(program,fs);gl.linkProgram(program);
 check(gl.getProgramParameter(program,gl.LINK_STATUS),'linkProgram');gl.useProgram(program);
 const buffer=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
 gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-0.8,-0.8,0.8,-0.8,0,0.8]),gl.STATIC_DRAW);
 const pos=gl.getAttribLocation(program,'pos');gl.enableVertexAttribArray(pos);gl.vertexAttribPointer(pos,2,gl.FLOAT,false,0,0);
 function drawAndRead(){gl.viewport(0,0,canvas.width,canvas.height);gl.clearColor(1,0,0,1);gl.clear(gl.COLOR_BUFFER_BIT);gl.drawArrays(gl.TRIANGLES,0,3);const pixel=new Uint8Array(4);gl.readPixels(canvas.width/2,canvas.height/2,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel);check(pixel[0]===0&&Math.abs(pixel[1]-128)<=1&&pixel[2]===255&&pixel[3]===255,'triangleReadback');evidence.centerPixel=Array.from(pixel);gl.readPixels(0,0,1,1,gl.RGBA,gl.UNSIGNED_BYTE,pixel);check(pixel[0]===255&&pixel[1]===0&&pixel[2]===0&&pixel[3]===255,'clearReadback');check(gl.getError()===gl.NO_ERROR,'noDrawError');}
 drawAndRead();canvas.width=64;canvas.height=64;drawAndRead();evidence.resizeReadback=true;
 const invalid=gl.createShader(gl.FRAGMENT_SHADER);gl.shaderSource(invalid,'this is not a GLSL shader');gl.compileShader(invalid);
 check(gl.getShaderParameter(invalid,gl.COMPILE_STATUS)===false,'invalidShaderRejected');gl.deleteShader(invalid);
 gl.drawArrays(0xdead,0,3);check(gl.getError()===gl.INVALID_ENUM,'invalidEnumRejected');
 gl.deleteBuffer(buffer);gl.deleteProgram(program);gl.deleteShader(vs);gl.deleteShader(fs);
 evidence.result='PASS';out.textContent=JSON.stringify(evidence,null,2);document.title='OH-Ladybird WEBGL1 PASS';
 }
} catch(error){evidence.result='FAIL';evidence.error=String(error);out.textContent=JSON.stringify(evidence,null,2);document.title='OH-Ladybird WEBGL1 FAIL';}
</script>)HTML";
    QTimer::singleShot(7000, [] {
        for (auto* window : QApplication::topLevelWidgets()) {
            if (!window->isVisible() || QByteArray(window->metaObject()->className()) != "Ladybird::BrowserWindow") continue;
            for (auto* edit : window->findChildren<QLineEdit*>()) {
                if (!edit->isVisible() || QByteArray(edit->metaObject()->className()) != "Ladybird::LocationEdit") continue;
                edit->setFocus();
                QFocusEvent focus(QEvent::FocusIn, Qt::OtherFocusReason);
                QApplication::sendEvent(edit, &focus);
                edit->selectAll();
                auto page = QString::fromUtf8(html).replace(QStringLiteral("__OHOS_EXPECT_WEBGL__"),
                    s_webgl_enabled ? QStringLiteral("true") : QStringLiteral("false"));
                auto url = QStringLiteral("data:text/html;charset=utf-8,")
                    + QString::fromLatin1(QUrl::toPercentEncoding(page));
                QInputMethodEvent input;
                input.setCommitString(url);
                QApplication::sendEvent(edit, &input);
                s_report["webglFixtureAddressCommitMatches"] = edit->text() == url;
                QKeyEvent enter(QEvent::KeyPress, Qt::Key_Return, Qt::NoModifier);
                QApplication::sendEvent(edit, &enter);
                s_report["webglFixtureNavigationSent"] = true;
                return;
            }
        }
    });
}
