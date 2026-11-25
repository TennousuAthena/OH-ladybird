#include <QtWidgets/QtWidgets>
#include <QtTest/QTest>
#include <OhosToolbarMetrics.h>
#include <algorithm>
#include <optional>

namespace Ladybird {
namespace OHOS {
static qreal injected_ratio;
static qreal logical_pixels_per_vp(QScreen*, qreal) { return injected_ratio; }
}

using std::max;
using std::min;
enum class ToolbarArrangement { Row, Sidebar };
struct NavigationAction {
    QAction forward;
    QAction& action() { return forward; }
};
struct ToolbarButton : QToolButton {
    using QToolButton::QToolButton;
    void set_size(QSize size) { setFixedSize(size); }
};
struct FieldPanel : QWidget {
    using QWidget::QWidget;
    bool is_expanded() const { return false; }
    void set_expanded(bool) { qFatal("unexpected expanded panel"); }
    void set_in_sidebar(bool sidebar) { if (sidebar) qFatal("unexpected sidebar"); }
};

struct WindowToolbar : QWidget {
    QWidget* m_toolbar = new QWidget(this);
    QWidget* m_navigation_buttons = new QWidget(m_toolbar);
    ToolbarButton* m_reload_button = new ToolbarButton(m_navigation_buttons);
    ToolbarButton* forward = new ToolbarButton(m_navigation_buttons);
    QToolButton* m_ohos_actions = new QToolButton(m_toolbar);
    QWidget* m_field_slot = new QWidget(m_toolbar);
    FieldPanel* m_field_panel = new FieldPanel(this);
    QWidget* m_location_edit_container = m_field_panel;
    QHBoxLayout* m_location_edit_layout = new QHBoxLayout(m_location_edit_container);
    QLineEdit* address = new QLineEdit;
    QWidget* m_suggestions_area = nullptr;
    NavigationAction m_navigate_forward_action;
    ToolbarArrangement m_arrangement = ToolbarArrangement::Row;
    std::optional<QRect> m_field_clip;
    bool m_ohos_separate_address = false;
    qreal m_ohos_logical_per_vp = 1;

    WindowToolbar()
    {
        auto* outer = new QVBoxLayout(this);
        auto* row = new QHBoxLayout(m_toolbar);
        auto* buttons = new QHBoxLayout(m_navigation_buttons);
        buttons->setContentsMargins(0, 0, 0, 0);
        outer->addWidget(m_toolbar);
        row->addWidget(m_navigation_buttons);
        row->addWidget(m_field_slot, 1);
        row->addWidget(m_ohos_actions);
        forward->setDefaultAction(&m_navigate_forward_action.action());
        buttons->addWidget(forward);
        buttons->addWidget(m_reload_button);
        m_location_edit_layout->setContentsMargins(field_margins_at_rest());
        m_location_edit_layout->addWidget(address);
    }
    void update_ohos_layout(bool);
    void update_field_panel();
    void size_navigation_buttons(QSize, int);
    QMargins field_margins_at_rest() const;
    bool field_panel_should_expand() const { return false; }
    void raise_field_panel() { m_field_panel->raise(); }
};

struct View : QWidget {
    using QWidget::QWidget;
    void find_in_page_previous_match() { }
    void find_in_page_next_match() { }
};
using NativeTextEditingLineEdit = QLineEdit;

#define AK_OS_OHOS 1
struct FindInPageWidget : QWidget {
    QWidget* m_tab;
    View* m_content_view;
    QWidget* m_field;
    QLabel *m_result_label, *m_search_icon;
    QLineEdit* m_find_text;
    QPushButton *m_previous_button, *m_next_button, *m_match_case, *m_exit_button;
    qreal m_logical_per_vp = 1;
    qreal m_opening_offset = 0;
    FindInPageWidget(QWidget* tab, View* view) : QWidget(tab), m_tab(tab), m_content_view(view)
    {
#include "find-layout.inc"
    }
    void reposition();
    void find_text_changed() { }
    void close_bar() { hide(); }
};
#include "methods.inc"

static QRect bounds(QWidget& child, QWidget& parent)
{
    return { child.mapTo(&parent, QPoint()), child.size() };
}

static void sample(qreal ratio, int width, bool compact, WindowToolbar& toolbar, FindInPageWidget& find)
{
    OHOS::injected_ratio = ratio;
    toolbar.resize(width + 16, 140);
    toolbar.setContentsMargins(8, 0, 8, 0);
    find.m_content_view->resize(width, 320);
    find.m_logical_per_vp = ratio;
    toolbar.update_ohos_layout(true);
    find.reposition();
    QApplication::processEvents();
    toolbar.update_field_panel();
    QApplication::processEvents();
    auto require = [&](bool ok, const char* detail) {
        if (!ok) qFatal("ratio=%g width=%d: %s", ratio, width, detail);
    };
    require(toolbar.contentsRect().width() == width && find.m_content_view->width() == width, "width clamped");
    require(toolbar.m_ohos_actions->isVisible() == compact && toolbar.forward->isVisible() != compact
        && toolbar.m_reload_button->isVisible() != compact, "toolbar controls");
    auto slot = bounds(*toolbar.m_field_slot, toolbar);
    auto address = bounds(*toolbar.address, toolbar);
    require(slot.contains(address) && address.width() > 4, "address outside slot");
    for (auto* button : { static_cast<QToolButton*>(toolbar.forward), static_cast<QToolButton*>(toolbar.m_reload_button), toolbar.m_ohos_actions })
        require(!button->isVisible() || !address.intersects(bounds(*button, toolbar)), "address overlaps button");
    toolbar.activateWindow();
    for (QPoint point : { QPoint(address.left()+1, address.center().y()), QPoint(address.right()-1, address.center().y()),
             QPoint(address.center().x(), address.top()), QPoint(address.center().x(), address.bottom()) }) {
        toolbar.address->clearFocus();
        require(toolbar.childAt(point) == toolbar.address, "address hit target");
        QTest::mouseClick(toolbar.windowHandle(), Qt::LeftButton, Qt::NoModifier, point);
        require(toolbar.address->hasFocus(), "address click missed");
    }
    for (int vertical : { address.top()-1, address.bottom()+1 }) {
        QPoint point(address.center().x(), vertical);
        toolbar.address->clearFocus();
        require(toolbar.childAt(point) != toolbar.address, "outside address hits edit");
        QTest::mouseClick(toolbar.windowHandle(), Qt::LeftButton, Qt::NoModifier, point);
        require(!toolbar.address->hasFocus(), "outside address gained focus");
    }
    auto field = bounds(*find.m_field, find);
    int last_right = -1;
    for (auto* button : { find.m_previous_button, find.m_next_button, find.m_match_case, find.m_exit_button }) {
        auto box = bounds(*button, find);
        if (!find.rect().contains(box) || box.left() <= last_right)
            qWarning() << find.rect() << find.layout()->sizeHint() << field << button->accessibleName() << box << last_right;
        require(find.rect().contains(box) && box.left() > last_right, "find button outside or overlapping");
        require(compact ? field.bottom() < box.top() : field.right() < box.left() && box.top() <= field.center().y() && field.center().y() <= box.bottom(), "find row geometry");
        require(find.childAt(box.center()) == button, "find button hit target");
        last_right = box.right();
    }
    qInfo() << "ratio" << ratio << "width" << width << "compact" << compact << "address" << address << "find field" << field << "previous" << bounds(*find.m_previous_button, find);
}
}

int main(int argc, char** argv)
{
    QApplication application(argc, argv);
    using namespace Ladybird;
    struct Case { qreal ratio; int below, equal, above; };
    for (auto test : { Case{0.5, 299, 300, 301}, Case{1.5, 899, 900, 901}, Case{2.0, 1199, 1200, 1201} }) {
        QWidget tab;
        tab.resize(1450, 400);
        View view(&tab);
        view.resize(test.above, 320);
        FindInPageWidget find(&tab, &view);
        find.m_logical_per_vp = test.ratio;
        WindowToolbar toolbar;
        tab.show();
        toolbar.show();
        find.reposition();
        QApplication::processEvents();
        find.reposition();
        sample(test.ratio, test.below, true, toolbar, find);
        sample(test.ratio, test.equal, false, toolbar, find);
        sample(test.ratio, test.above, false, toolbar, find);
    }
}
