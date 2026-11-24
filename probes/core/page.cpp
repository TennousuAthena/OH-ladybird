#include <AK/Queue.h>
#include <AK/ScopeGuard.h>
#include <BrowserProcessBridge.h>
#include <ChildProcessManager.h>
#include <LibWeb/Compositor/CompositorConnection.h>
#include <LibWeb/Layout/NodeArena.h>
#include <LibWeb/Layout/RenderDocument.h>
#include <LibWebView/CompositorClient.h>
#include <LibCore/AnonymousBuffer.h>
#include <LibCore/EventLoop.h>
#include <LibGC/Root.h>
#include <LibGfx/Bitmap.h>
#include <LibGfx/Font/Font.h>
#include <LibGfx/Palette.h>
#include <LibGfx/SystemTheme.h>
#include <LibWeb/Bindings/MainThreadVM.h>
#include <LibWeb/CSS/CSSStyleProperties.h>
#include <LibWeb/DOM/Document.h>
#include <LibWeb/DOM/Element.h>
#include <LibWeb/HTML/LocalTraversableNavigable.h>
#include <LibWeb/HTML/EventLoop/EventLoop.h>
#include <LibWeb/HTML/Scripting/Agent.h>
#include <LibWeb/HTML/PaintConfig.h>
#include <LibWeb/HTML/Scripting/ClassicScript.h>
#include <LibWeb/HTML/Scripting/Environments.h>
#include <LibWeb/HTML/Window.h>
#include <LibWeb/InvalidateDisplayList.h>
#include <LibWeb/Page/Page.h>
#include <LibWeb/Painting/DocumentPaintState.h>
#include <LibWeb/Platform/EventLoopPlugin.h>
#include <LibWeb/Platform/FontPlugin.h>
#include "../../platform/ohos/SystemFontProvider.h"
#include <stdio.h>
#include <string.h>

extern "C" unsigned int ohos_page_probe();
extern "C" char const* ohos_page_probe_details();
extern "C" char const* ohos_page_probe_metrics();
extern "C" unsigned int ohos_page_probe_copy_bitmap(void*, unsigned int, unsigned int);

namespace {

constexpr int width = 512;
constexpr int height = 256;
constexpr Web::DevicePixelSize viewport { Web::DevicePixels(width), Web::DevicePixels(height) };
static char s_details[1024] = "Not run";
static char s_metrics[2048] = "{}";
static RefPtr<Gfx::Bitmap> s_bitmap;

void checkpoint(char const* message)
{
    snprintf(s_details, sizeof(s_details), "%s", message);
    fprintf(stderr, "OHLadybird.PageProbe %s\n", message);
}

class ProbePageClient final : public Web::PageClient {
    GC_CELL(ProbePageClient, Web::PageClient);
    GC_DECLARE_ALLOCATOR(ProbePageClient);
public:
    ProbePageClient()
    {
        auto buffer = MUST(Core::AnonymousBuffer::create_with_size(sizeof(Gfx::SystemTheme)));
        memset(buffer.data<void>(), 0, sizeof(Gfx::SystemTheme));
        auto* theme = buffer.data<Gfx::SystemTheme>();
        theme->color[to_underlying(Gfx::ColorRole::Window)] = Gfx::Color(Gfx::Color::White).value();
        theme->color[to_underlying(Gfx::ColorRole::Base)] = Gfx::Color(Gfx::Color::White).value();
        theme->color[to_underlying(Gfx::ColorRole::BaseText)] = Gfx::Color(Gfx::Color::Black).value();
        m_palette = Gfx::PaletteImpl::create_with_anonymous_buffer(move(buffer));
    }
    void set_page(GC::Ref<Web::Page> page) { m_page = page; }
    virtual Web::PageId id() const override { return Web::PageId { 1 }; }
    virtual Web::Page& page() override { return *m_page; }
    virtual Web::Page const& page() const override { return *m_page; }
    virtual bool is_connection_open() const override { return true; }
    virtual Gfx::Palette palette() const override { return Gfx::Palette(*m_palette); }
    virtual Web::DevicePixelRect screen_rect() const override { return { {}, viewport }; }
    virtual double zoom_level() const override { return 1; }
    virtual double device_pixel_ratio() const override { return 1; }
    virtual double device_pixels_per_css_pixel() const override { return 1; }
    virtual Web::CSS::PreferredColorScheme preferred_color_scheme() const override { return Web::CSS::PreferredColorScheme::Light; }
    virtual Web::CSS::PreferredContrast preferred_contrast() const override { return Web::CSS::PreferredContrast::NoPreference; }
    virtual Web::CSS::PreferredMotion preferred_motion() const override { return Web::CSS::PreferredMotion::NoPreference; }
    virtual size_t screen_count() const override { return 1; }
    virtual Queue<Web::QueuedInputEvent>& input_event_queue() override { return m_input; }
    virtual void report_finished_handling_input_event(Web::PageId, u64, Web::EventResult) override { }
    virtual Web::HTML::CrossProcessId allocate_cross_process_id() override { return { 1, m_next_id++ }; }
    virtual void request_frame() override { }
    virtual void request_file(Web::FileRequest) override { }
    virtual bool is_headless() const override { return true; }
    virtual bool has_rendering_opportunity() const override { return false; }
private:
    virtual void visit_edges(JS::Cell::Visitor& visitor) override
    {
        Base::visit_edges(visitor);
        visitor.visit(m_page);
    }
    GC::Ptr<Web::Page> m_page;
    RefPtr<Gfx::PaletteImpl> m_palette;
    Queue<Web::QueuedInputEvent> m_input;
    u64 m_next_id { 1 };
};
GC_DEFINE_ALLOCATOR(ProbePageClient);

unsigned int run_checks()
{
    checkpoint("Initialize genuine Web VM / OHOS font catalog / Core event loop");
    Core::EventLoop event_loop;
    auto& manager = Ladybird::OHOS::ChildProcessManager::the();
    if (manager.initialize() != 0)
        return 15;
    Vector<ByteString> arguments { "--resource-root", "/data/storage/el1/bundle/entry/resources/resfile/Lagom" };
    Core::ProcessSpawnOptions options { .name = "Compositor"sv, .executable = "Compositor"sv, .arguments = arguments };
    auto launched = WebView::launch_native_helper(WebView::ProcessType::Compositor, options, false);
    if (launched.is_error())
        return 16;
    auto helper = launched.release_value();
    ScopeGuard stop_compositor = [&] {
        auto pid = helper.process.pid();
        if (!manager.wait_for_exit(pid, std::chrono::milliseconds(250))) {
            manager.terminate(pid);
            manager.wait_for_exit(pid, std::chrono::seconds(2));
        }
        manager.forget_exited(pid);
    };
    auto control = adopt_ref(*new WebView::CompositorClient(move(helper.transport)));
    auto channel = control->try_connect_web_content();
    if (channel.is_error())
        return 17;
    auto transport = channel.value().take_handle().create_transport();
    if (transport.is_error())
        return 18;
    auto compositor = adopt_ref(*new Web::Compositor::CompositorConnection(transport.release_value()));
    Web::Platform::EventLoopPlugin::install(*new Web::Platform::EventLoopPlugin);
    auto provider = OHOS::SystemFontProvider::create();
    if (provider.is_error()) {
        checkpoint("Failed to load the real OHOS system font catalog");
        dbgln("OHOS font provider: {}", provider.error());
        return 1;
    }
    auto fonts = provider.release_value();
    auto face_count = fonts->face_count();
    auto& font_provider = Gfx::FontDatabase::the().install_system_font_provider(move(fonts));
    Web::Platform::FontPlugin::install(*new Web::Platform::FontPlugin(false, &font_provider));
    auto chinese_font = font_provider.get_font_for_code_point(U'中', 18, 400, Gfx::FontWidth::Normal, 0, false);
    if (!chinese_font || !chinese_font->glyph_id_for_code_point(U'中'))
        return 2;
    Web::Bindings::initialize_agent(Web::HTML::AgentType::SimilarOriginWindow);
    auto& vm = Web::Bindings::main_thread_vm();
    auto client = GC::make_root(vm.heap().allocate<ProbePageClient>());
    auto page = GC::make_root(Web::Page::create(*client));
    client->set_page(*page);
    page->set_is_scripting_enabled(true);
    page->set_window_size(viewport);
    auto traversable = Web::HTML::LocalTraversableNavigable::create_a_new_top_level_traversable(*page, nullptr, {});
    page->set_top_level_traversable(traversable);
    traversable->set_viewport_size({ Web::CSSPixels(width), Web::CSSPixels(height) }, Web::InvalidateDisplayList::PaintCommandsAndHitTestList);
    auto document = GC::make_root(*traversable->active_document());
    ScopeGuard discard_page = [&] { page->discard(); };
    document->set_quirks_mode(Web::DOM::QuirksMode::No);

    checkpoint("HTML fragment parser / CSS cascade / flex layout / Chinese DOM");
    auto markup = Utf16String::from_utf8_without_validation(R"HTML(
<head><style>
html,body{margin:0;padding:0;background:white;font:20px sans-serif;color:#111}
#panel{position:absolute;left:16px;top:16px;display:flex;width:160px;height:48px}
.box{width:80px;height:48px;flex:none}
#first{background:#ff0000}#second{background:#0000ff}
#label{position:absolute;left:16px;top:88px;font-size:28px}
</style></head><body><div id="panel"><div class="box" id="first"></div><div class="box" id="second"></div></div>
<p id="label">中文 Ladybird</p><div id="result"></div></body>
)HTML"sv);
    if (document->document_element()->set_inner_html(markup).is_error())
        return 3;
    auto first = document->get_element_by_id("first"_utf16);
    auto second = document->get_element_by_id("second"_utf16);
    auto label = document->get_element_by_id("label"_utf16);
    if (!first || !second || !label || label->text_content() != "中文 Ladybird"_utf16)
        return 4;
    document->update_layout(Web::DOM::UpdateLayoutReason::Debugging);
    auto first_rect = first->get_bounding_client_rect();
    auto second_rect = second->get_bounding_client_rect();
    if (first_rect.x() != Web::CSSPixels(16) || first_rect.y() != Web::CSSPixels(16)
        || first_rect.width() != Web::CSSPixels(80) || first_rect.height() != Web::CSSPixels(48)
        || second_rect.x() != Web::CSSPixels(96))
        return 5;
    auto resolved = Web::CSS::CSSStyleProperties::create_resolved_style(Web::DOM::AbstractElement { *first });
    if (resolved->get_property_value("background-color"_utf16_fly_string) != "rgb(255, 0, 0)"_utf16)
        return 6;

    checkpoint("Web realm JavaScript / DOM bindings / event listener / Promise");
    auto evaluate = [&](StringView source, double expected) {
        auto utf16 = Utf16String::from_utf8_without_validation(source);
        auto& settings = document->window()->relevant_settings_object();
        auto script = GC::make_root(Web::HTML::ClassicScript::create("ohos-page-test.js", move(utf16), settings, document->url()));
        auto completion = script->run(Web::HTML::ClassicScript::RethrowErrors::Yes);
        return !completion.is_abrupt() && completion.value().is_number() && completion.value().as_double() == expected;
    };
    if (!evaluate(R"JS((() => {
        const first = document.getElementById('first');
        first.style.backgroundColor = '#00ff00';
        first.addEventListener('ohos-probe', () => { document.getElementById('result').textContent = '42'; });
        first.dispatchEvent(new Event('ohos-probe'));
        return Number(document.getElementById('result').textContent);
    })())JS"sv, 42))
        return 7;
    if (!evaluate("globalThis.probePromise = 0; Promise.resolve(6).then(x => { globalThis.probePromise = x * 7; }); 42"sv, 42))
        return 8;
    Web::HTML::main_thread_event_loop().perform_a_microtask_checkpoint();
    if (!evaluate("probePromise"sv, 42))
        return 9;
    vm.heap().collect_garbage();
    if (!evaluate("document.getElementById('label').textContent === '中文 Ladybird' ? 42 : 0"sv, 42))
        return 10;

    checkpoint("Rust layout / display-list recording / real Skia CPU replay");
    document->update_layout(Web::DOM::UpdateLayoutReason::Debugging);
    Web::Layout::ForcedReadScope read { *document };
    Web::HTML::PaintConfig config { .paint_overlay = false, .canvas_fill_rect = Gfx::IntRect { 0, 0, width, height } };
    if (!document->record_display_list(read, config, Web::Painting::PaintCommandCacheMode::ReadWrite))
        return 11;
    auto bitmap = Gfx::Bitmap::create_shareable(Gfx::BitmapFormat::BGRA8888, Gfx::AlphaType::Premultiplied, { width, height });
    if (bitmap.is_error())
        return 12;
    if (!compositor->rasterize_last_recording(*document->layout_node_arena().host(), read, bitmap.value()))
        return 19;
    s_bitmap = bitmap.release_value();
    if (s_bitmap->get_pixel(24, 24) != Gfx::Color::Green || s_bitmap->get_pixel(104, 24) != Gfx::Color::Blue
        || s_bitmap->get_pixel(300, 24) != Gfx::Color::White)
        return 13;
    unsigned ink = 0;
    // The first two characters occupy this range; Latin glyphs start farther right.
    for (int y = 88; y < 155; ++y) {
        for (int x = 16; x < 69; ++x) {
            auto color = s_bitmap->get_pixel(x, y);
            if (color.red() < 80 && color.green() < 80 && color.blue() < 80)
                ++ink;
        }
    }
    if (!ink)
        return 14;
    snprintf(s_metrics, sizeof(s_metrics), "{\"fontFaces\":%zu,\"chineseFallback\":true,\"htmlDom\":true,\"cssCascade\":true,\"flexLayout\":true,\"jsDomEvents\":true,\"promise\":true,\"gcRetention\":true,\"displayListRecorded\":true,\"skiaCpuReplay\":true,\"chineseInkPixels\":%u,\"width\":%d,\"height\":%d}",
        face_count, ink, width, height);
    checkpoint("PASS: real LibWeb HTML/CSS/flex/JS DOM/event/Promise/GC, Rust display list, CPU pixels and Chinese text");
    return 0;
}

}

extern "C" unsigned int ohos_page_probe()
{
    static bool ran = false;
    if (ran)
        return 100;
    ran = true;
    return run_checks();
}
extern "C" char const* ohos_page_probe_details() { return s_details; }
extern "C" char const* ohos_page_probe_metrics() { return s_metrics; }
extern "C" unsigned int ohos_page_probe_copy_bitmap(void* output, unsigned int capacity, unsigned int stride)
{
    if (!output || !s_bitmap || stride < width * 4 || stride > capacity / height)
        return 1;
    for (int row = 0; row < height; ++row)
        memcpy(static_cast<unsigned char*>(output) + row * stride, s_bitmap->scanline(row), width * 4);
    return 0;
}
