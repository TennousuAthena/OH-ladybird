#include <QAction>
#include <QApplication>
#include <QCommandLineParser>
#include <QDateTime>
#include <QDebug>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QFontDatabase>
#include <QHash>
#include <QImage>
#include <QInputMethodEvent>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QKeyEvent>
#include <QLabel>
#include <QLineEdit>
#include <QMainWindow>
#include <QMenuBar>
#include <QMouseEvent>
#include <QPainter>
#include <QPlainTextEdit>
#include <QPixmap>
#include <QPushButton>
#include <QSaveFile>
#include <QScreen>
#include <QScrollArea>
#include <QStandardPaths>
#include <QStatusBar>
#include <QSysInfo>
#include <QTimer>
#include <QToolBar>
#include <QTouchEvent>
#include <QVBoxLayout>
#include <QWheelEvent>
#include <QtGui/private/qguiapplication_p.h>
#include <cstdio>
#include <cstdlib>

#ifdef OH_LADYBIRD_TOOLCHAIN_PROBE
extern "C" unsigned int ohos_platform_probe();
#endif
#ifdef OH_LADYBIRD_AK_PROBE
extern "C" unsigned int ohos_ak_probe();
#endif
#ifdef OH_LADYBIRD_CORE_PROBE
extern "C" unsigned int ohos_core_probe();
extern "C" char const* ohos_core_probe_details();
#endif
#ifdef OH_LADYBIRD_IPC_PROBE
extern "C" unsigned int ohos_ipc_probe();
#endif
#ifdef OH_LADYBIRD_JS_PROBE
extern "C" unsigned int ohos_js_probe();
extern "C" char const* ohos_js_probe_details();
#endif

#ifdef OH_LADYBIRD_GFX_PROBE
extern "C" unsigned int ohos_gfx_probe();
extern "C" char const* ohos_gfx_probe_details();
extern "C" unsigned int ohos_gfx_render(void*, size_t, unsigned int, unsigned int, size_t, unsigned int);
#endif
#ifdef OH_LADYBIRD_IMAGE_PROBE
extern "C" unsigned int ohos_image_probe();
extern "C" char const* ohos_image_probe_details();
#endif
#ifdef OH_LADYBIRD_CHILD_PROBE
extern "C" unsigned int ohos_child_probe();
extern "C" char const* ohos_child_probe_details();
extern "C" char const* ohos_child_probe_metrics();
extern "C" int32_t ohos_child_start_liveness();
extern "C" int32_t ohos_child_liveness_pid();
#endif

#ifdef OH_LADYBIRD_WEB_PROBE
extern "C" unsigned int ohos_web_probe();
extern "C" char const* ohos_web_probe_details();
extern "C" char const* ohos_web_probe_metrics();
#endif
#ifdef OH_LADYBIRD_PAGE_PROBE
extern "C" unsigned int ohos_page_probe();
extern "C" char const* ohos_page_probe_details();
extern "C" char const* ohos_page_probe_metrics();
extern "C" unsigned int ohos_page_probe_copy_bitmap(void*, unsigned int, unsigned int);
#endif
#ifdef OH_LADYBIRD_SERVICE_PROBE
extern "C" unsigned int ohos_service_probe();
extern "C" char const* ohos_service_probe_details();
extern "C" char const* ohos_service_probe_metrics();
#endif

class BitmapCanvas final : public QWidget {
public:
    explicit BitmapCanvas(QWidget* parent = nullptr) : QWidget(parent)
    {
        setObjectName("bitmapCanvas");
        setMinimumSize(320, 240);
        setFocusPolicy(Qt::StrongFocus);
        setAttribute(Qt::WA_AcceptTouchEvents);
        connect(&m_timer, &QTimer::timeout, this, [this] { ++m_frame; update(); });
        m_timer.start(33);
    }

    QJsonObject metrics() const
    {
        QJsonObject result {{"frames", m_frame}, {"paintEvents", m_paints},
            {"width", m_bitmap.width()}, {"height", m_bitmap.height()},
            {"stride", m_bitmap.bytesPerLine()}, {"format", "ARGB32_Premultiplied"},
            {"devicePixelRatio", devicePixelRatioF()}};
#ifdef OH_LADYBIRD_GFX_PROBE
        result.insert("renderer", "LibGfx/Skia CPU");
        result.insert("nativeFrames", m_nativeFrames);
        result.insert("nativeRenderErrors", m_nativeRenderErrors);
#endif
        return result;
    }

protected:
    void paintEvent(QPaintEvent*) override
    {
        const qreal ratio = devicePixelRatioF();
        const QSize pixels(qBound(1, qRound(width() * ratio), 4096),
            qBound(1, qRound(height() * ratio), 4096));
        if (m_bitmap.size() != pixels) {
            m_bitmap = QImage(pixels, QImage::Format_ARGB32_Premultiplied);
            m_bitmap.setDevicePixelRatio(ratio);
        }
        if (m_bitmap.isNull())
            return;
        m_bitmap.fill(QColor("#e9eef4"));
#ifdef OH_LADYBIRD_GFX_PROBE
        auto native_result = ohos_gfx_render(m_bitmap.bits(), m_bitmap.sizeInBytes(),
            m_bitmap.width(), m_bitmap.height(), m_bitmap.bytesPerLine(), m_frame);
        if (native_result == 0)
            ++m_nativeFrames;
        else
            ++m_nativeRenderErrors;
#endif
        {
            QPainter imagePainter(&m_bitmap);
#ifndef OH_LADYBIRD_GFX_PROBE
            const QColor colors[] = {Qt::red, Qt::green, Qt::blue, QColor(255, 180, 0)};
            const qreal bandWidth = width() / 4.0;
            for (int i = 0; i < 4; ++i)
                imagePainter.fillRect(QRectF(i * bandWidth, 0, bandWidth, height() / 3.0), colors[i]);
#endif
            imagePainter.setPen(QColor("#142638"));
            imagePainter.drawText(QRect(16, height() / 3 + 16, width() - 32, 100),
                Qt::AlignLeft | Qt::TextWordWrap,
                QString("CPU bitmap · frame %1\n%2 × %3 px · stride %4 · DPR %5\n"
                        "Drag, click, touch, and scroll here.\n中文字体与 DPI 检查")
                    .arg(m_frame).arg(pixels.width()).arg(pixels.height())
                    .arg(m_bitmap.bytesPerLine()).arg(ratio));
#ifndef OH_LADYBIRD_GFX_PROBE
            imagePainter.fillRect(QRect(16 + m_frame % qMax(1, width() - 64), height() - 48, 32, 32),
                QColor("#006b76"));
#endif
        }
        QPainter painter(this);
        painter.drawImage(rect(), m_bitmap);
        ++m_paints;
    }

private:
    QTimer m_timer;
    QImage m_bitmap;
    int m_frame = 0;
    int m_paints = 0;
#ifdef OH_LADYBIRD_GFX_PROBE
    int m_nativeFrames = 0;
    int m_nativeRenderErrors = 0;
#endif
};

class ProbeWindow final : public QMainWindow {
public:
    ProbeWindow()
    {
        setObjectName("probeWindow");
#ifdef OH_LADYBIRD_TOOLCHAIN_PROBE
        m_toolchainResult = ohos_platform_probe();
        setWindowTitle("OH-Ladybird · Stage 1 C++/Rust Toolchain Smoke");
#else
        setWindowTitle("OH-Ladybird · Qt Widgets Gate A Probe");
#endif
#ifdef OH_LADYBIRD_AK_PROBE
        m_akResult = ohos_ak_probe();
        setWindowTitle("OH-Ladybird · Stage 1 AK Runtime Smoke");
#endif
#ifdef OH_LADYBIRD_CORE_PROBE
        m_coreResult = ohos_core_probe();
        setWindowTitle("OH-Ladybird · Stage 1 Native Core Smoke");
#endif
#ifdef OH_LADYBIRD_IPC_PROBE
        if (m_coreResult == 0)
            m_ipcResult = ohos_ipc_probe();
        setWindowTitle("OH-Ladybird · Stage 1 Native IPC Smoke");
#endif
#ifdef OH_LADYBIRD_JS_PROBE
        if (m_coreResult == 0 && m_ipcResult == 0)
            m_jsResult = ohos_js_probe();
        setWindowTitle("OH-Ladybird · Stage 1 JavaScript Runtime Smoke");
#endif
#ifdef OH_LADYBIRD_GFX_PROBE
        if (m_coreResult == 0 && m_ipcResult == 0 && m_jsResult == 0)
            m_gfxResult = ohos_gfx_probe();
        setWindowTitle("OH-Ladybird · Stage 1 LibGfx and Skia CPU Smoke");
#endif
#ifdef OH_LADYBIRD_IMAGE_PROBE
        if (m_coreResult == 0 && m_ipcResult == 0 && m_jsResult == 0 && m_gfxResult == 0)
            m_imageResult = ohos_image_probe();
        setWindowTitle("OH-Ladybird · Stage 1 Full Image Decoder Smoke");
#endif
#ifdef OH_LADYBIRD_CHILD_PROBE
        if (m_coreResult == 0 && m_ipcResult == 0 && m_jsResult == 0 && m_gfxResult == 0)
            m_childResult = ohos_child_probe();
        setWindowTitle("OH-Ladybird · Native Child IPC and Bitmap Smoke");
#endif
#ifdef OH_LADYBIRD_WEB_PROBE
        if (m_coreResult == 0 && m_ipcResult == 0 && m_jsResult == 0 && m_gfxResult == 0 && m_imageResult == 0)
            m_webResult = ohos_web_probe();
        setWindowTitle("OH-Ladybird · Web Foundation Smoke");
#endif
#ifdef OH_LADYBIRD_PAGE_PROBE
        if (m_coreResult == 0 && m_ipcResult == 0 && m_jsResult == 0 && m_gfxResult == 0 && m_imageResult == 0 && m_webResult == 0)
            m_pageResult = ohos_page_probe();
        if (m_pageResult == 0) {
            m_pageImage = QImage(512, 256, QImage::Format_ARGB32_Premultiplied);
            if (m_pageImage.isNull() || ohos_page_probe_copy_bitmap(m_pageImage.bits(), m_pageImage.sizeInBytes(), m_pageImage.bytesPerLine()) != 0)
                m_pageResult = 101;
        }
        setWindowTitle("OH-Ladybird · LibWeb HTML/CSS/JS Page Smoke");
#endif
#ifdef OH_LADYBIRD_SERVICE_PROBE
        if (m_pageResult == 0 && m_childResult == 0)
            m_serviceResult = ohos_service_probe();
        setWindowTitle("OH-Ladybird · Real Native Service Smoke");
#endif
        resize(1000, 760);
        auto* body = new QWidget(this);
        auto* layout = new QVBoxLayout(body);
        auto* intro = new QLabel("Stage 0: window, CPU bitmap, DPI, keyboard, touch, IME, and lifecycle", body);
        intro->setWordWrap(true);
        layout->addWidget(intro);
#ifdef OH_LADYBIRD_PAGE_PROBE
        auto* pageLabel = new QLabel(body);
        pageLabel->setObjectName("nativeLibWebPage");
        pageLabel->setPixmap(QPixmap::fromImage(m_pageImage));
        layout->addWidget(pageLabel);
#endif
        m_line = new QLineEdit(body);
        m_line->setObjectName("imeLineEdit");
        m_line->setPlaceholderText("Type English / 中文 here; Ctrl+L focuses this field");
        layout->addWidget(m_line);
        m_editor = new QPlainTextEdit(body);
        m_editor->setObjectName("imeTextEdit");
        m_editor->setPlaceholderText("Multiline IME, cursor, and selection check");
        m_editor->setMaximumHeight(100);
        layout->addWidget(m_editor);
        m_canvas = new BitmapCanvas(body);
        auto* scroll = new QScrollArea(body);
        scroll->setWidgetResizable(true);
        scroll->setWidget(m_canvas);
        layout->addWidget(scroll, 1);
        m_log = new QPlainTextEdit(body);
        m_log->setReadOnly(true);
        m_log->setMaximumBlockCount(500);
        m_log->setMaximumHeight(170);
        layout->addWidget(m_log);
        setCentralWidget(body);

        auto* toolbar = addToolBar("Window checks");
        auto* windowMenu = menuBar()->addMenu("Window");
        const auto addAction = [this, toolbar, windowMenu](const QString& title, auto callback) {
            auto* action = toolbar->addAction(title);
            windowMenu->addAction(action);
            connect(action, &QAction::triggered, this, callback);
        };
        addAction("Normal", [this] { showNormal(); });
        addAction("Maximize", [this] { showMaximized(); });
        addAction("Minimize", [this] { showMinimized(); });
        addAction("Fullscreen", [this] { isFullScreen() ? showNormal() : showFullScreen(); });
        addAction("Save report", [this] { saveReport(QString()); });
        auto* focus = new QAction(this);
        focus->setShortcut(QKeySequence("Ctrl+L"));
        QMainWindow::addAction(focus);
        connect(focus, &QAction::triggered, m_line, [this] { m_line->setFocus(); });

        for (QObject* object : {static_cast<QObject*>(this), static_cast<QObject*>(m_canvas),
                 static_cast<QObject*>(m_line), static_cast<QObject*>(m_editor)})
            object->installEventFilter(this);
        connect(qApp, &QGuiApplication::applicationStateChanged, this,
            [this](Qt::ApplicationState state) { record("applicationState", QString::number(state)); });
        connect(qApp, &QGuiApplication::primaryScreenChanged, this,
            [this](QScreen*) { record("primaryScreenChanged", "screen changed"); });
        record("startup", QString("Qt %1 / platform %2 / CPU %3")
                .arg(qVersion(), QGuiApplication::platformName(), QSysInfo::currentCpuArchitecture()));
        statusBar()->showMessage("Report directory: " + QStandardPaths::writableLocation(QStandardPaths::AppDataLocation));
    }

    bool saveReport(const QString& requestedPath, bool announce = true)
    {
        const QString path = requestedPath.isEmpty()
            ? QStandardPaths::writableLocation(QStandardPaths::AppDataLocation) + "/gate-a-report.json"
            : requestedPath;
        if (!QDir().mkpath(QFileInfo(path).absolutePath())) {
            record("reportError", "Cannot create report directory");
            return false;
        }
        QJsonArray screens;
        for (QScreen* screen : QGuiApplication::screens())
            screens.append(QJsonObject{{"name", screen->name()}, {"width", screen->size().width()},
                {"height", screen->size().height()}, {"logicalDpi", screen->logicalDotsPerInch()},
                {"devicePixelRatio", screen->devicePixelRatio()}});
        QJsonObject counts;
        for (auto it = m_counts.cbegin(); it != m_counts.cend(); ++it)
            counts.insert(it.key(), it.value());
        QJsonObject report{{"schemaVersion", 1}, {"capturedAt", QDateTime::currentDateTimeUtc().toString(Qt::ISODate)},
            {"processId", static_cast<double>(QCoreApplication::applicationPid())},
            {"qtVersion", qVersion()}, {"platform", QGuiApplication::platformName()},
            {"guiPrivatePlatformIntegration", QGuiApplicationPrivate::platformIntegration() != nullptr},
            {"cpu", QSysInfo::currentCpuArchitecture()}, {"os", QSysInfo::prettyProductName()},
            {"fontFamilies", QFontDatabase::families().size()}, {"screens", screens},
            {"bitmap", m_canvas->metrics()}, {"eventCounts", counts}, {"events", m_events},
            {"appDataPath", QStandardPaths::writableLocation(QStandardPaths::AppDataLocation)},
            {"windowState", static_cast<int>(windowState())},
            {"gateA", "PENDING_MANUAL_DEVICE_ACCEPTANCE"}};
#ifdef OH_LADYBIRD_TOOLCHAIN_PROBE
        report.insert("nativeToolchain", QJsonObject{{"rustFfiResult", static_cast<int>(m_toolchainResult)},
            {"expectedResult", 13}, {"passed", m_toolchainResult == 13},
            {"scope", "AK Platform/Types headers and standalone Rust std linkage; full core libraries pending"}});
#endif
#ifdef OH_LADYBIRD_AK_PROBE
        report.insert("nativeAK", QJsonObject{{"result", static_cast<int>(m_akResult)},
            {"expectedResult", 0}, {"passed", m_akResult == 0},
            {"checks", QJsonArray{"utf8ToUtf16", "jsonAndFloat", "osCsprngUuid", "threadId", "currentThreadStack", "workerThreadIdAndStack"}},
            {"scope", "Complete upstream AK source list; LibCore/IPC/Gfx/Web/JS pending"}});
#endif
#ifdef OH_LADYBIRD_CORE_PROBE
        report.insert("nativeCore", QJsonObject{{"result", static_cast<int>(m_coreResult)},
            {"details", QString::fromUtf8(ohos_core_probe_details())},
            {"expectedResult", 0}, {"passed", m_coreResult == 0},
            {"checks", QJsonArray{"icu78.3", "unicodeNormalization", "rustGb18030Decoder", "applicationContextPaths", "privateRuntimeDirectory", "memfdAndSeals", "snapshot", "eventLoop", "fileIo", "futexNotify", "rejectOversizedBuffer", "secureEnvironment"}},
            {"scope", "Complete AK/Unicode/TextCodec/Core source lists and upstream Unicode/TextCodec Rust crates; Core process integration pending"}});
#endif
#ifdef OH_LADYBIRD_IPC_PROBE
        report.insert("nativeIPC", QJsonObject{{"result", static_cast<int>(m_ipcResult)},
            {"expectedResult", 0}, {"passed", m_ipcResult == 0},
            {"checks", QJsonArray{"rustUrlParser", "publicSuffix", "framedTransport", "scmRights", "sharedBuffer", "reply", "peerClose", "ohIpcParcelFd"}},
            {"scope", "Complete IPC/URL/Regex/Threading libraries; two endpoints in the main process; Native Child Process pending"}});
#endif
#ifdef OH_LADYBIRD_JS_PROBE
        report.insert("nativeJS", QJsonObject{{"result", static_cast<int>(m_jsResult)},
            {"details", QString::fromUtf8(ohos_js_probe_details())},
            {"expectedResult", 0}, {"passed", m_jsResult == 0},
            {"checks", QJsonArray{"openssl3.6.3", "sha256", "opensslRandom", "tlsContext", "rustJsParser", "arm64Interpreter", "closures", "classes", "exceptions", "bigInt", "json", "unicodeRegExp", "chineseIntl", "typedArray", "promiseJobs", "gcRetention", "syntaxRejection"}},
            {"scope", "Complete LibJS/GC/Crypto/FileSystem/Syntax source lists; browser, network TLS handshake and child process pending"}});
#endif
#ifdef OH_LADYBIRD_GFX_PROBE
        report.insert("nativeGfx", QJsonObject{{"result", static_cast<int>(m_gfxResult)},
            {"expectedResult", 0}, {"passed", m_gfxResult == 0},
            {"details", QString::fromUtf8(ohos_gfx_probe_details())},
            {"checks", QJsonArray{"zlibRoundTrip", "brotliRoundTrip", "skiaCpuSurface", "bgraPixels", "alphaBlend", "pngWriterDecoder", "shareableBitmapFd", "sharedPixelMutation", "ohosSystemFont", "freeTypeChineseGlyphs", "harfbuzzShaping", "chineseGlyphInk", "rejectInvalidBitmapBacking"}},
            {"scope", "Complete LibGfx/Compress and Gfx Rust crate; Skia CPU/text; same-process shared bitmap; LibImageDecoders/Web and child process pending"}});
#endif
#ifdef OH_LADYBIRD_IMAGE_PROBE
        report.insert("nativeImages", QJsonObject{{"result", static_cast<int>(m_imageResult)},
            {"expectedResult", 0}, {"passed", m_imageResult == 0},
            {"details", QString::fromUtf8(ohos_image_probe_details())},
            {"checks", QJsonArray{"pngRoundTrip", "bmpRoundTrip", "jpegRoundTrip", "webpRoundTrip", "webpAlpha", "gifWuffs", "apngPixelsDuration", "avifDav1d", "rustJpegXl", "malformedImageRejection"}},
            {"scope", "Complete LibImageDecoders and Rust JPEG XL crate; main process; Web, ImageDecoder child and exhaustive formats pending"}});
#endif
#ifdef OH_LADYBIRD_WEB_PROBE
        report.insert("nativeWebFoundation", QJsonObject{{"result", static_cast<int>(m_webResult)},
            {"expectedResult", 0}, {"passed", m_webResult == 0},
            {"details", QString::fromUtf8(ohos_web_probe_details())},
            {"metrics", QJsonDocument::fromJson(ohos_web_probe_metrics()).object()},
            {"scope", "Database/XML/HTTP/TLS/Wasm/Media and service clients; LibWeb, production helpers, system CA and OHAudio pending"}});
#endif
#ifdef OH_LADYBIRD_PAGE_PROBE
        report.insert("nativePage", QJsonObject{{"result", static_cast<int>(m_pageResult)},
            {"expectedResult", 0}, {"passed", m_pageResult == 0},
            {"details", QString::fromUtf8(ohos_page_probe_details())},
            {"metrics", QJsonDocument::fromJson(ohos_page_probe_metrics()).object()},
            {"scope", "Complete LibWeb/WebCommon/Compositing; in-process HTML fragment, CSS, JS DOM and CPU pixels; browser navigation, production helpers and GPU pending"}});
        if (m_pageResult == 0 && !m_pageImage.isNull()) {
            const auto bitmapPath = QFileInfo(path).dir().filePath("libweb-page.png");
            if (m_pageImage.save(bitmapPath, "PNG"))
                QFile::setPermissions(bitmapPath, QFileDevice::ReadOwner | QFileDevice::WriteOwner);
        }
#endif
#ifdef OH_LADYBIRD_SERVICE_PROBE
        report.insert("nativeServices", QJsonObject{{"result", static_cast<int>(m_serviceResult)},
            {"expectedResult", 0}, {"passed", m_serviceResult == 0},
            {"details", QString::fromUtf8(ohos_service_probe_details())},
            {"metrics", QJsonDocument::fromJson(ohos_service_probe_metrics()).object()},
            {"scope", "Original ImageDecoder NCP service and browser process bridge; actual PNG IPC, malformed rejection, independent UID, EOF/kill/restart; full browser and other service runtime pending"}});
#endif
#ifdef OH_LADYBIRD_CHILD_PROBE
        report.insert("nativeChildren", QJsonObject{{"result", static_cast<int>(m_childResult)},
            {"expectedResult", 0}, {"passed", m_childResult == 0},
            {"details", QString::fromUtf8(ohos_child_probe_details())},
            {"metrics", QJsonDocument::fromJson(ohos_child_probe_metrics()).object()},
            {"scope", "Four real diagnostic NCP helpers; production WebContent/RequestServer/ImageDecoder entries pending"}});
#ifdef OH_LADYBIRD_PARENT_EXIT_PROBE
        report.insert("parentExitProbe", QJsonObject{{"childPid", ohos_child_liveness_pid()}, {"delayMs", 12000}});
#endif
#endif
        QSaveFile file(path);
        const QByteArray data = QJsonDocument(report).toJson();
        if (!file.open(QIODevice::WriteOnly) || file.write(data) != data.size() || !file.commit()) {
            record("reportError", file.errorString());
            return false;
        }
        if (announce)
            record("reportSaved", path);
        return true;
    }

    bool nativeToolchainPassed() const
    {
        bool passed = true;
#ifdef OH_LADYBIRD_TOOLCHAIN_PROBE
        passed = passed && m_toolchainResult == 13;
#endif
#ifdef OH_LADYBIRD_AK_PROBE
        passed = passed && m_akResult == 0;
#endif
#ifdef OH_LADYBIRD_CORE_PROBE
        passed = passed && m_coreResult == 0;
#endif
#ifdef OH_LADYBIRD_IPC_PROBE
        passed = passed && m_ipcResult == 0;
#endif
#ifdef OH_LADYBIRD_JS_PROBE
        passed = passed && m_jsResult == 0;
#endif
#ifdef OH_LADYBIRD_GFX_PROBE
        passed = passed && m_gfxResult == 0;
#endif
#ifdef OH_LADYBIRD_IMAGE_PROBE
        passed = passed && m_imageResult == 0;
#endif
#ifdef OH_LADYBIRD_CHILD_PROBE
        passed = passed && m_childResult == 0;
#endif
#ifdef OH_LADYBIRD_WEB_PROBE
        passed = passed && m_webResult == 0;
#endif
#ifdef OH_LADYBIRD_PAGE_PROBE
        passed = passed && m_pageResult == 0;
#endif
#ifdef OH_LADYBIRD_SERVICE_PROBE
        passed = passed && m_serviceResult == 0;
#endif
        return passed;
    }

protected:
    bool eventFilter(QObject* watched, QEvent* event) override
    {
        QString type;
        QString detail = watched->objectName();
        switch (event->type()) {
        case QEvent::KeyPress:
        case QEvent::KeyRelease: {
            auto* key = static_cast<QKeyEvent*>(event);
            type = event->type() == QEvent::KeyPress ? "keyPress" : "keyRelease";
            detail += QString(" key=%1 modifiers=%2 textLength=%3 repeat=%4")
                .arg(key->key()).arg(static_cast<int>(key->modifiers())).arg(key->text().size()).arg(key->isAutoRepeat());
            break;
        }
        case QEvent::InputMethod: {
            auto* ime = static_cast<QInputMethodEvent*>(event);
            type = "inputMethod";
            detail += QString(" preeditLength=%1 commitLength=%2 replacementStart=%3 replacementLength=%4")
                .arg(ime->preeditString().size()).arg(ime->commitString().size())
                .arg(ime->replacementStart()).arg(ime->replacementLength());
            break;
        }
        case QEvent::MouseButtonPress:
        case QEvent::MouseButtonRelease: {
            auto* mouse = static_cast<QMouseEvent*>(event);
            type = event->type() == QEvent::MouseButtonPress ? "mousePress" : "mouseRelease";
            detail += QString(" button=%1 x=%2 y=%3").arg(mouse->button()).arg(mouse->position().x()).arg(mouse->position().y());
            break;
        }
        case QEvent::Wheel: {
            auto* wheel = static_cast<QWheelEvent*>(event);
            type = "wheel";
            detail += QString(" angleY=%1 pixelY=%2").arg(wheel->angleDelta().y()).arg(wheel->pixelDelta().y());
            break;
        }
        case QEvent::TouchBegin: type = "touchBegin"; break;
        case QEvent::TouchUpdate: type = "touchUpdate"; break;
        case QEvent::TouchEnd: type = "touchEnd"; break;
        case QEvent::TouchCancel: type = "touchCancel"; break;
        case QEvent::FocusIn: type = "focusIn"; break;
        case QEvent::FocusOut: type = "focusOut"; break;
        case QEvent::Resize: type = "resize"; break;
        case QEvent::WindowStateChange: type = "windowStateChange"; break;
        case QEvent::DevicePixelRatioChange: type = "devicePixelRatioChange"; break;
        case QEvent::Show: type = "show"; break;
        case QEvent::Hide: type = "hide"; break;
        case QEvent::Close: type = "close"; break;
        default: break;
        }
        if (!type.isEmpty())
            record(type, detail);
        if (watched == m_canvas && (event->type() == QEvent::TouchBegin
                || event->type() == QEvent::TouchUpdate || event->type() == QEvent::TouchEnd
                || event->type() == QEvent::TouchCancel)) {
            event->accept();
            return true;
        }
        return QMainWindow::eventFilter(watched, event);
    }

private:
    void record(const QString& type, const QString& detail)
    {
        ++m_counts[type];
        const QString timestamp = QDateTime::currentDateTimeUtc().toString(Qt::ISODateWithMs);
        m_events.append(QJsonObject{{"time", timestamp}, {"type", type}, {"detail", detail}});
        if (m_events.size() > 500)
            m_events.removeFirst();
        const QString line = timestamp + " " + type + " " + detail;
        m_log->appendPlainText(line);
        qInfo().noquote() << "OHLadybird.QtProbe" << line;
    }

    BitmapCanvas* m_canvas = nullptr;
    QLineEdit* m_line = nullptr;
    QPlainTextEdit* m_editor = nullptr;
    QPlainTextEdit* m_log = nullptr;
    QJsonArray m_events;
    QHash<QString, int> m_counts;
#ifdef OH_LADYBIRD_TOOLCHAIN_PROBE
    unsigned int m_toolchainResult = 0;
#endif
#ifdef OH_LADYBIRD_AK_PROBE
    unsigned int m_akResult = 0;
#endif
#ifdef OH_LADYBIRD_CORE_PROBE
    unsigned int m_coreResult = 0;
#endif
#ifdef OH_LADYBIRD_IPC_PROBE
    unsigned int m_ipcResult = 99;
#endif
#ifdef OH_LADYBIRD_JS_PROBE
    unsigned int m_jsResult = 99;
#endif
#ifdef OH_LADYBIRD_GFX_PROBE
    unsigned int m_gfxResult = 99;
#endif
#ifdef OH_LADYBIRD_IMAGE_PROBE
    unsigned int m_imageResult = 99;
#endif
#ifdef OH_LADYBIRD_CHILD_PROBE
    unsigned int m_childResult = 99;
#endif
#ifdef OH_LADYBIRD_WEB_PROBE
    unsigned int m_webResult = 99;
#endif
#ifdef OH_LADYBIRD_PAGE_PROBE
    unsigned int m_pageResult = 99;
    QImage m_pageImage;
#endif
#ifdef OH_LADYBIRD_SERVICE_PROBE
    unsigned int m_serviceResult = 99;
#endif
};

int main(int argc, char** argv)
{
    QApplication app(argc, argv);
    QCoreApplication::setOrganizationName("OH-Ladybird");
    QCoreApplication::setApplicationName("QtWidgetsProbe");
    QCoreApplication::setApplicationVersion("0.1.0");
    QCommandLineParser parser;
    parser.setApplicationDescription("Stage 0 Qt Widgets device diagnostics");
    parser.addHelpOption();
    parser.addVersionOption();
    parser.addOption({"auto-exit-ms", "Exit after a bounded diagnostic run", "milliseconds"});
    parser.addOption({"report-path", "Write a JSON diagnostic report on exit", "path"});
    parser.process(app);
#ifdef OH_LADYBIRD_JS_PROBE
    const auto nativeLogPath = QStandardPaths::writableLocation(QStandardPaths::AppDataLocation)
        + "/native-probe-stderr.log";
    if (!std::freopen(nativeLogPath.toLocal8Bit().constData(), "w", stderr)) {
        qCritical() << "Cannot open native probe diagnostic log";
        return 3;
    }
    QFile::setPermissions(nativeLogPath, QFileDevice::ReadOwner | QFileDevice::WriteOwner);
    std::setvbuf(stderr, nullptr, _IONBF, 0);
#endif
    ProbeWindow window;
    if (!window.nativeToolchainPassed()) {
        window.saveReport(parser.value("report-path"));
        qCritical() << "OHOS native runtime check failed; see probe report";
        return 2;
    }
    window.show();
#ifdef OH_LADYBIRD_PARENT_EXIT_PROBE
    if (ohos_child_start_liveness() <= 0) {
        qCritical() << "Cannot start parent-exit liveness helper";
        return 4;
    }
    QTimer::singleShot(12000, &app, &QCoreApplication::quit);
#endif
    // Keep evidence available when device mirroring is unavailable or the
    // platform terminates the ability without emitting aboutToQuit.
    QTimer reportTimer;
    QObject::connect(&reportTimer, &QTimer::timeout, &window,
        [&] { window.saveReport(parser.value("report-path"), false); });
    reportTimer.start(5000);
    bool reportSaved = true;
    QObject::connect(&app, &QCoreApplication::aboutToQuit, &window,
        [&] { reportSaved = window.saveReport(parser.value("report-path")); });
    if (parser.isSet("auto-exit-ms")) {
        bool valid = false;
        const int delay = parser.value("auto-exit-ms").toInt(&valid);
        if (!valid || delay < 1 || delay > 3600000)
            parser.showHelp(2);
        QTimer::singleShot(delay, &app, &QCoreApplication::quit);
    }
    const int result = app.exec();
#ifdef OH_LADYBIRD_PARENT_EXIT_PROBE
    // Qt's native main can return while the Ability runtime still owns the
    // OS process. This diagnostic explicitly exits that process, allowing
    // the platform's parent-death cleanup to be measured independently.
    std::_Exit(reportSaved ? result : 1);
#endif
    return reportSaved ? result : 1;
}
