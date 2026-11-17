// SPDX-License-Identifier: BSD-2-Clause
// Bounded development fixture. Reports travel through the real page title,
// then the original Qt window; there is no extra network endpoint or service.
#pragma once
#include <QUuid>
#ifdef OH_LADYBIRD_WEBGL2_VALIDATION
#    include "WebGL2Validation.h"
#endif

static constexpr char validation_marker[] = "|OHWGL|";

static void observe_webgl_validation(QString const& title)
{
    auto marker = title.indexOf(QString::fromLatin1(validation_marker));
    if (marker < 0)
        return;
    auto encoded = title.mid(marker + sizeof(validation_marker) - 1);
    if (encoded.endsWith(QStringLiteral(" - Ladybird")))
        encoded.chop(QStringLiteral(" - Ladybird").size());
    if (encoded.size() > 24000)
        return;
    auto bytes = QByteArray::fromBase64(encoded.toLatin1());
    auto result = QJsonDocument::fromJson(bytes).object();
    if (result["schemaVersion"].toInt() != 1 || result["runId"] != s_report["webglValidationRunId"])
        return;
    s_report["webglValidation"] = result;
    s_report["webglValidationTitleReceived"] = true;
}

static void begin_webgl_validation()
{
    auto run_id = QUuid::createUuid().toString(QUuid::WithoutBraces);
    s_report["webglValidationRunId"] = run_id;
    static constexpr char html[] = R"WEBGL(<!doctype html><meta charset="utf-8">
<title>OH-Ladybird WEBGL__OHOS_VERSION__ VALIDATION loading</title>
<style>body{margin:16px;font:14px sans-serif;background:#fafafa;color:#151515}h1{font-size:22px;margin:0 0 10px}.layout{display:flex;gap:18px;align-items:flex-start}canvas{width:140px;height:140px;image-rendering:pixelated}#tests{flex:1;font-size:12px;line-height:17px}#device{font-size:10px;overflow-wrap:anywhere}#status{font-weight:bold}p{margin:8px 0}</style>
<h1>WebGL __OHOS_VERSION__ 真机验证</h1><div class="layout"><canvas id="canvas" width="128" height="128"></canvas><div id="tests"></div></div><p id="status">准备测试</p><p id="device"></p>
<script>
const canvas=document.getElementById('canvas'),out=document.getElementById('tests'),status=document.getElementById('status');
const expectedEnabled=__OHOS_EXPECT_WEBGL__;
const report={schemaVersion:1,runId:'__OHOS_RUN_ID__',webglVersion:__OHOS_VERSION__,result:'RUNNING',cases:[],startedAt:Date.now(),limitations:[]};
const labels={contextAndZeroInitialization:'创建绘图环境和清零',shaderCompileAndLink:'着色器编译与链接',indexedTriangleReadback:'三角形绘制与像素检查',typedTextureUploadAndSampling:'上传贴图并绘制',canvasTextureUploadAndFlipY:'画布贴图和方向',framebufferReadback:'离屏绘图与像素读取',depthOcclusion:'前后遮挡',stencilMask:'区域遮罩',alphaBlend:'半透明颜色混合',resizeAndDrawingBuffer:'反复改变画布大小',invalidShaderRejected:'拒绝错误着色器',invalidEnumRejected:'拒绝错误绘图参数',bufferBoundsRejected:'拒绝越界数据',resourceCreateDeleteCycles:'反复创建与删除资源',multipleCanvasContexts:'多个画布分别绘图',continuousRendering:'连续三分钟绘图'};
function publish(){
 out.textContent=report.cases.map(x=>(x.status==='PASS'?'✓ ':'✗ ')+(labels[x.name]||x.name)+(x.error?' — '+x.error:'')).join('\n');out.style.whiteSpace='pre-wrap';
 status.textContent=report.result==='PASS'?'全部项目通过':report.result==='FAIL'?'有项目未通过':report.result==='DISABLED'?'开关已关闭，网页无法创建 WebGL':('正在绘制：'+(report.frames||0)+' 帧，'+Math.floor((report.renderElapsedMs||0)/1000)+' 秒');
 const bytes=new TextEncoder().encode(JSON.stringify(report));let text='';for(const b of bytes)text+=String.fromCharCode(b);
 document.title='OH-Ladybird WEBGL__OHOS_VERSION__ VALIDATION '+report.result+' |OHWGL|'+btoa(text);
}
function assert(value,label){if(!value)throw new Error(label);}
function pixel(gl,x,y,expected,label){const p=new Uint8Array(4);gl.readPixels(x,y,1,1,gl.RGBA,gl.UNSIGNED_BYTE,p);assert(expected.every((v,i)=>Math.abs(p[i]-v)<=1),label+' actual='+Array.from(p));return Array.from(p);}
function noError(gl){const e=gl.getError();assert(e===gl.NO_ERROR,'GL error '+e);}
function compile(gl,type,source){const shader=gl.createShader(type);gl.shaderSource(shader,source);gl.compileShader(shader);assert(gl.getShaderParameter(shader,gl.COMPILE_STATUS),gl.getShaderInfoLog(shader)||'shader compilation');return shader;}
function program(gl,vertex,fragment){const v=compile(gl,gl.VERTEX_SHADER,vertex),f=compile(gl,gl.FRAGMENT_SHADER,fragment),p=gl.createProgram();gl.attachShader(p,v);gl.attachShader(p,f);gl.linkProgram(p);assert(gl.getProgramParameter(p,gl.LINK_STATUS),gl.getProgramInfoLog(p)||'program link');gl.deleteShader(v);gl.deleteShader(f);return p;}
function test(name,fn){try{const detail=fn();report.cases.push({name,status:'PASS',detail:detail||{}});}catch(e){report.cases.push({name,status:'FAIL',error:String(e)});}publish();}
function texture(gl,width,height,data){const t=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,t);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.NEAREST);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.NEAREST);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,width,height,0,gl.RGBA,gl.UNSIGNED_BYTE,data);return t;}
(async()=>{let gl,p,textureProgram,vertices,indices;
 try{
  gl=canvas.getContext('__OHOS_CONTEXT__',{alpha:true,depth:true,stencil:true,antialias:false,preserveDrawingBuffer:true});
  if(!expectedEnabled){assert(gl===null,'disabled WebGL context');const c1=document.createElement('canvas'),c2=document.createElement('canvas');assert(c1.getContext('webgl')===null&&c2.getContext('webgl2')===null,'both disabled contexts');report.disabledContextIsNull=true;report.bothDisabledContextsAreNull=true;report.result='DISABLED';publish();return;}
  assert(gl!==null,'actual WebGL context unavailable');report.version=gl.getParameter(gl.VERSION);report.renderer=gl.getParameter(gl.RENDERER);report.attributes=gl.getContextAttributes();report.extensions=gl.getSupportedExtensions();
  document.getElementById('device').textContent=report.renderer;
  test('contextAndZeroInitialization',()=>{assert(gl.drawingBufferWidth===128&&gl.drawingBufferHeight===128,'initial dimensions');const initial=pixel(gl,64,64,[0,0,0,0],'initial clear');noError(gl);return {initialPixel:initial,attributes:report.attributes};});
  test('shaderCompileAndLink',()=>{
   p=program(gl,'attribute vec2 pos;uniform float z;void main(){gl_Position=vec4(pos,z,1.0);}','precision mediump float;uniform vec4 color;void main(){gl_FragColor=color;}');
   textureProgram=program(gl,'attribute vec2 pos;varying vec2 uv;void main(){gl_Position=vec4(pos,0.0,1.0);uv=(pos+1.0)*0.5;}','precision mediump float;varying vec2 uv;uniform sampler2D image;void main(){gl_FragColor=texture2D(image,uv);}');
   vertices=gl.createBuffer();indices=gl.createBuffer();noError(gl);
  });
  assert(p&&textureProgram&&vertices&&indices,'drawing resources unavailable');
  function geometry(prog,triangle){gl.useProgram(prog);gl.bindBuffer(gl.ARRAY_BUFFER,vertices);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(triangle?[-.8,-.8,.8,-.8,0,.8]:[-1,-1,1,-1,1,1,-1,1]),gl.STATIC_DRAW);const pos=gl.getAttribLocation(prog,'pos');gl.enableVertexAttribArray(pos);gl.vertexAttribPointer(pos,2,gl.FLOAT,false,0,0);gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,indices);gl.bufferData(gl.ELEMENT_ARRAY_BUFFER,new Uint16Array(triangle?[0,1,2]:[0,1,2,0,2,3]),gl.STATIC_DRAW);}
  function draw(color,triangle,z){geometry(p,!!triangle);gl.uniform1f(gl.getUniformLocation(p,'z'),z||0);gl.uniform4fv(gl.getUniformLocation(p,'color'),new Float32Array(color));gl.drawElements(gl.TRIANGLES,triangle?3:6,gl.UNSIGNED_SHORT,0);}
  function reset(){for(let i=0;i<8&&gl.getError()!==gl.NO_ERROR;i++){}gl.bindFramebuffer(gl.FRAMEBUFFER,null);gl.disable(gl.DEPTH_TEST);gl.disable(gl.STENCIL_TEST);gl.disable(gl.SCISSOR_TEST);gl.disable(gl.BLEND);gl.colorMask(true,true,true,true);gl.depthMask(true);gl.stencilMask(255);gl.viewport(0,0,canvas.width,canvas.height);gl.clearColor(0,0,0,1);gl.clearDepth(1);gl.clearStencil(0);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT|gl.STENCIL_BUFFER_BIT);}
  test('indexedTriangleReadback',()=>{reset();gl.clearColor(1,0,0,1);gl.clear(gl.COLOR_BUFFER_BIT);draw([0,.5,1,1],true);const center=pixel(gl,64,64,[0,128,255,255],'triangle');pixel(gl,0,0,[255,0,0,255],'corner');noError(gl);return {centerPixel:center};});
  function sampleTexture(){geometry(textureProgram,false);gl.uniform1i(gl.getUniformLocation(textureProgram,'image'),0);gl.drawElements(gl.TRIANGLES,6,gl.UNSIGNED_SHORT,0);}
  test('typedTextureUploadAndSampling',()=>{reset();gl.activeTexture(gl.TEXTURE0);const t=texture(gl,2,2,new Uint8Array([255,0,0,255,0,255,0,255,0,0,255,255,255,255,0,255]));try{sampleTexture();pixel(gl,4,4,[255,0,0,255],'lower left');pixel(gl,124,4,[0,255,0,255],'lower right');pixel(gl,4,124,[0,0,255,255],'upper left');pixel(gl,124,124,[255,255,0,255],'upper right');noError(gl);}finally{gl.deleteTexture(t);}});
  test('canvasTextureUploadAndFlipY',()=>{reset();const source=document.createElement('canvas');source.width=2;source.height=2;const ctx=source.getContext('2d');ctx.fillStyle='#ff0000';ctx.fillRect(0,0,2,1);ctx.fillStyle='#0000ff';ctx.fillRect(0,1,2,1);gl.activeTexture(gl.TEXTURE0);const t=texture(gl,2,2,null);try{gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL,true);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,source);sampleTexture();pixel(gl,64,4,[0,0,255,255],'flipped bottom');pixel(gl,64,124,[255,0,0,255],'flipped top');noError(gl);}finally{gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL,false);gl.deleteTexture(t);}});
  test('framebufferReadback',()=>{reset();const t=texture(gl,32,32,null),fb=gl.createFramebuffer();try{gl.bindFramebuffer(gl.FRAMEBUFFER,fb);gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,t,0);assert(gl.checkFramebufferStatus(gl.FRAMEBUFFER)===gl.FRAMEBUFFER_COMPLETE,'framebuffer completeness');gl.viewport(0,0,32,32);gl.clearColor(1,0,1,1);gl.clear(gl.COLOR_BUFFER_BIT);pixel(gl,16,16,[255,0,255,255],'offscreen clear');noError(gl);}finally{gl.bindFramebuffer(gl.FRAMEBUFFER,null);gl.deleteFramebuffer(fb);gl.deleteTexture(t);}});
  test('depthOcclusion',()=>{reset();assert(gl.getParameter(gl.DEPTH_BITS)>=16,'depth precision');gl.enable(gl.DEPTH_TEST);gl.depthFunc(gl.LESS);draw([1,0,0,1],false,.6);draw([0,1,0,1],false,-.6);draw([0,0,1,1],false,.8);pixel(gl,64,64,[0,255,0,255],'near fragment');noError(gl);});
  test('stencilMask',()=>{reset();assert(gl.getParameter(gl.STENCIL_BITS)>=8,'stencil precision');gl.enable(gl.STENCIL_TEST);gl.enable(gl.SCISSOR_TEST);gl.scissor(0,0,64,128);gl.stencilFunc(gl.ALWAYS,1,255);gl.stencilOp(gl.KEEP,gl.KEEP,gl.REPLACE);draw([1,1,1,1],false);gl.disable(gl.SCISSOR_TEST);gl.stencilFunc(gl.EQUAL,1,255);gl.stencilOp(gl.KEEP,gl.KEEP,gl.KEEP);draw([0,1,0,1],false);pixel(gl,32,64,[0,255,0,255],'stencil left');pixel(gl,96,64,[0,0,0,255],'stencil right');noError(gl);});
  test('alphaBlend',()=>{reset();gl.clearColor(0,0,1,1);gl.clear(gl.COLOR_BUFFER_BIT);gl.enable(gl.BLEND);gl.blendFuncSeparate(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA,gl.ONE,gl.ONE_MINUS_SRC_ALPHA);draw([1,0,0,.5],false);const color=pixel(gl,64,64,[128,0,128,255],'alpha blend');noError(gl);return {pixel:color};});
  test('resizeAndDrawingBuffer',()=>{const sizes=[64,96,192,128];for(const size of sizes){canvas.width=size;canvas.height=size;reset();assert(gl.drawingBufferWidth===size&&gl.drawingBufferHeight===size,'resized dimensions');draw([0,.5,1,1],true);pixel(gl,size/2,size/2,[0,128,255,255],'resized triangle');noError(gl);}return {sizes};});
  test('invalidShaderRejected',()=>{reset();const s=gl.createShader(gl.FRAGMENT_SHADER);gl.shaderSource(s,'this is not GLSL');gl.compileShader(s);assert(gl.getShaderParameter(s,gl.COMPILE_STATUS)===false,'invalid shader accepted');gl.deleteShader(s);noError(gl);});
  test('invalidEnumRejected',()=>{reset();gl.drawArrays(0xdead,0,3);assert(gl.getError()===gl.INVALID_ENUM,'invalid enum accepted');noError(gl);});
  test('bufferBoundsRejected',()=>{reset();gl.bindBuffer(gl.ARRAY_BUFFER,vertices);gl.bufferData(gl.ARRAY_BUFFER,16,gl.STATIC_DRAW);gl.bufferSubData(gl.ARRAY_BUFFER,20,new Uint8Array([1]));assert(gl.getError()===gl.INVALID_VALUE,'buffer bounds accepted');noError(gl);});
  test('resourceCreateDeleteCycles',()=>{reset();for(let i=0;i<100;i++){const b=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,b);gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([i,1,2,3]),gl.STATIC_DRAW);const t=texture(gl,4,4,null),f=gl.createFramebuffer();gl.bindFramebuffer(gl.FRAMEBUFFER,f);gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,t,0);assert(gl.checkFramebufferStatus(gl.FRAMEBUFFER)===gl.FRAMEBUFFER_COMPLETE,'cycle framebuffer');gl.clearColor(0,1,0,1);gl.clear(gl.COLOR_BUFFER_BIT);pixel(gl,1,1,[0,255,0,255],'cycle pixel');gl.bindFramebuffer(gl.FRAMEBUFFER,null);gl.deleteFramebuffer(f);gl.deleteTexture(t);gl.deleteBuffer(b);}noError(gl);return {cycles:100};});
  test('multipleCanvasContexts',()=>{for(let i=0;i<4;i++){const c=document.createElement('canvas');c.width=16;c.height=16;const other=c.getContext('__OHOS_CONTEXT__',{alpha:false,antialias:false,preserveDrawingBuffer:true});assert(other!==null,'secondary context');other.clearColor(i%2,1,0,1);other.clear(other.COLOR_BUFFER_BIT);pixel(other,8,8,[i%2?255:0,255,0,255],'secondary clear');noError(other);}reset();return {contexts:4};});
  __OHOS_WEBGL2_CASES__
  const loss=gl.getExtension('WEBGL_lose_context');report.contextLossExtensionAvailable=!!loss;
  report.limitations.push(loss?'Context-loss/recovery not exercised by this bounded fixture':'WEBGL_lose_context unavailable; context-loss/recovery not verified');
  report.driverResetRecoveryVerified=false;
  reset();const start=Date.now();let nextPublish=0,resizeCount=0,frames=0;report.timerDriven=true;report.documentHidden=document.hidden;
  try{while(Date.now()-start<180000){
   if(frames>0&&frames%100===0){const size=canvas.width===128?96:128;canvas.width=size;canvas.height=size;resizeCount++;}
   reset();gl.clearColor(1,0,0,1);gl.clear(gl.COLOR_BUFFER_BIT);const green=frames%2?192:64;draw([0,green/255,1,1],true);pixel(gl,canvas.width/2,canvas.height/2,[0,green,255,255],'continuous changing pixel');noError(gl);frames++;
   report.frames=frames;report.renderElapsedMs=Date.now()-start;report.continuousResizeCount=resizeCount;
   if(report.renderElapsedMs>=nextPublish){publish();nextPublish=report.renderElapsedMs+2000;}
   await new Promise(resolve=>setTimeout(resolve,16));
  }assert(frames>=120&&resizeCount>=1,'insufficient continuous frames');report.renderElapsedMs=Date.now()-start;report.cases.push({name:'continuousRendering',status:'PASS',detail:{frames,elapsedMs:report.renderElapsedMs,resizeCount,timerDriven:true}});
  }catch(e){report.cases.push({name:'continuousRendering',status:'FAIL',error:String(e)});}
  canvas.width=128;canvas.height=128;reset();gl.clearColor(1,0,0,1);gl.clear(gl.COLOR_BUFFER_BIT);draw([0,.5,1,1],true);noError(gl);
  gl.deleteBuffer(vertices);gl.deleteBuffer(indices);gl.deleteProgram(p);gl.deleteProgram(textureProgram);
  report.completedAt=Date.now();report.result=report.cases.every(x=>x.status==='PASS')?'PASS':'FAIL';publish();
 }catch(e){report.result='FAIL';report.fatalError=String(e);report.completedAt=Date.now();publish();}
})();
</script>)WEBGL";
    QTimer::singleShot(7000, [run_id] {
        for (auto* window : QApplication::topLevelWidgets()) {
            if (!window->isVisible() || QByteArray(window->metaObject()->className()) != "Ladybird::BrowserWindow")
                continue;
            for (auto* edit : window->findChildren<QLineEdit*>()) {
                if (!edit->isVisible() || QByteArray(edit->metaObject()->className()) != "Ladybird::LocationEdit")
                    continue;
                edit->setMaxLength(100000); // Bounded diagnostic data URL only.
                edit->setFocus();
                QFocusEvent focus(QEvent::FocusIn, Qt::OtherFocusReason);
                QApplication::sendEvent(edit, &focus);
                edit->selectAll();
                auto page = QString::fromUtf8(html).replace(QStringLiteral("__OHOS_EXPECT_WEBGL__"),
                    s_webgl_enabled ? QStringLiteral("true") : QStringLiteral("false"))
                    .replace(QStringLiteral("__OHOS_RUN_ID__"), run_id);
#ifdef OH_LADYBIRD_WEBGL2_VALIDATION
                page.replace(QStringLiteral("__OHOS_VERSION__"), QStringLiteral("2"));
                page.replace(QStringLiteral("__OHOS_CONTEXT__"), QStringLiteral("webgl2"));
                page.replace(QStringLiteral("__OHOS_WEBGL2_CASES__"), QString::fromUtf8(webgl2_validation_cases));
                s_report["webglValidationVersion"] = 2;
#else
                page.replace(QStringLiteral("__OHOS_VERSION__"), QStringLiteral("1"));
                page.replace(QStringLiteral("__OHOS_CONTEXT__"), QStringLiteral("webgl"));
                page.replace(QStringLiteral("__OHOS_WEBGL2_CASES__"), QString {});
                s_report["webglValidationVersion"] = 1;
#endif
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
