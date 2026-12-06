#pragma once

#include "UIText.h"
#include <QCheckBox>
#include <QDialog>
#include <QDialogButtonBox>
#include <QFrame>
#include <QHBoxLayout>
#include <QImage>
#include <QLabel>
#include <QMouseEvent>
#include <QPainter>
#include <QPushButton>
#include <QScreen>
#include <QScrollArea>
#include <QStyle>
#include <QVBoxLayout>
#include <QVariantAnimation>

// The 实验性功能 page and its confirmations look like Ladybird's own settings page (about:settings): a heading, then
// rows of a title over a quieter description with a switch at the end, divided by soft lines, and the accent color for
// what is on. The colors follow the browser window's, so dark mode and the accent the user chose carry over.
struct SettingsColors {
    bool dark { false };
    QColor background;
    QColor surface;
    QColor text;
    QColor secondary;
    QColor divider;
    QColor switch_off;
    QColor knob;
    QColor accent;
    QColor on_accent;

    static SettingsColors for_widget(QWidget const* widget)
    {
        auto palette = widget ? widget->window()->palette() : QPalette();
        auto dark = palette.color(QPalette::Window).lightnessF() < 0.5;
        auto accent = palette.color(QPalette::Highlight);
        if (!accent.isValid() || accent.saturationF() < 0.15)
            accent = QColor(0x25, 0x63, 0xEB);
        SettingsColors colors;
        colors.dark = dark;
        colors.background = dark ? QColor(0x1E, 0x1E, 0x20) : QColor(0xF5, 0xF5, 0xF7);
        colors.surface = dark ? QColor(0x2A, 0x2A, 0x2D) : QColor(0xFF, 0xFF, 0xFF);
        colors.text = dark ? QColor(0xF2, 0xF2, 0xF7) : QColor(0x1D, 0x1D, 0x1F);
        colors.secondary = dark ? QColor(0xA1, 0xA1, 0xA6) : QColor(0x6E, 0x6E, 0x73);
        colors.divider = dark ? QColor(255, 255, 255, 22) : QColor(0, 0, 0, 20);
        colors.switch_off = dark ? QColor(0x48, 0x48, 0x4A) : QColor(0xD1, 0xD1, 0xD6);
        colors.knob = QColor(Qt::white);
        colors.accent = accent;
        colors.on_accent = accent.lightnessF() > 0.7 ? QColor(0x1D, 0x1D, 0x1F) : QColor(Qt::white);
        return colors;
    }

    QString style_sheet(QString const& dialog_name) const
    {
        auto rgba = [](QColor const& color) {
            return QStringLiteral("rgba(%1, %2, %3, %4)").arg(color.red()).arg(color.green()).arg(color.blue()).arg(color.alphaF());
        };
        return QStringLiteral(
            "QDialog#%1 { background: %2; }"
            "QDialog#%1 QScrollArea, QDialog#%1 QScrollArea > QWidget > QWidget { background: transparent; }"
            "QDialog#%1 QLabel { color: %3; background: transparent; }"
            "QDialog#%1 QLabel[settingsRole=\"heading\"] { font-size: 20px; font-weight: 600; }"
            "QDialog#%1 QLabel[settingsRole=\"title\"] { font-size: 15px; font-weight: 500; }"
            "QDialog#%1 QLabel[settingsRole=\"secondary\"] { color: %4; font-size: 13px; }"
            "QDialog#%1 QFrame[settingsRole=\"card\"] { background: %5; border-radius: 12px; }"
            "QDialog#%1 QFrame[settingsRole=\"divider\"] { background: %6; border: none; }"
            "QDialog#%1 QFrame[settingsRole=\"notice\"] { background: %7; border-radius: 10px; }"
            "QDialog#%1 QPushButton { min-height: 36px; padding: 0 20px; border-radius: 18px; font-size: 15px; font-weight: 500;"
            "  border: none; color: %3; background: %8; }"
            "QDialog#%1 QPushButton[settingsRole=\"primary\"] { color: %9; background: %10; }")
            .arg(dialog_name, rgba(background), rgba(text), rgba(secondary), rgba(surface), rgba(divider),
                rgba(QColor(accent.red(), accent.green(), accent.blue(), 36)), rgba(dark ? QColor(255, 255, 255, 30) : QColor(0, 0, 0, 14)),
                rgba(on_accent), rgba(accent));
    }
};

// A switch like the settings page's: a pill that turns the accent color, with a knob that slides across.
class SettingsSwitch final : public QCheckBox {
public:
    SettingsSwitch(SettingsColors const& colors, QWidget* parent)
        : QCheckBox(parent)
        , m_colors(colors)
    {
        setCursor(Qt::PointingHandCursor);
        setFocusPolicy(Qt::TabFocus);
        m_animation.setDuration(140);
        m_animation.setEasingCurve(QEasingCurve::OutCubic);
        QObject::connect(&m_animation, &QVariantAnimation::valueChanged, this, [this] { update(); });
        QObject::connect(this, &QCheckBox::toggled, this, [this](bool on) {
            m_animation.stop();
            // A switch set before it shows starts where it belongs.
            if (!isVisible()) {
                update();
                return;
            }
            m_animation.setStartValue(on ? 0.0 : 1.0);
            m_animation.setEndValue(on ? 1.0 : 0.0);
            m_animation.start();
        });
    }

    QSize sizeHint() const override { return { 44, 26 }; }
    QSize minimumSizeHint() const override { return sizeHint(); }

protected:
    bool hitButton(QPoint const& position) const override { return rect().contains(position); }

    void paintEvent(QPaintEvent*) override
    {
        // NB: The GPU build paints widgets through QOpenGLPaintDevice, which ignores antialiasing; the pill and the
        //     knob are drawn on an image first, in the byte order every OpenGL ES texture takes as it is.
        auto ratio = devicePixelRatioF();
        QImage image(size() * ratio, QImage::Format_RGBA8888_Premultiplied);
        image.setDevicePixelRatio(ratio);
        image.fill(Qt::transparent);
        QPainter painter(&image);
        painter.setRenderHint(QPainter::Antialiasing);
        auto position = m_animation.state() == QAbstractAnimation::Running ? m_animation.currentValue().toReal() : (isChecked() ? 1.0 : 0.0);
        QRectF track(0, 0, 40, 24);
        track.moveCenter(QRectF(rect()).center());
        auto mix = [](QColor a, QColor b, qreal t) {
            return QColor::fromRgbF(a.redF() + (b.redF() - a.redF()) * t, a.greenF() + (b.greenF() - a.greenF()) * t,
                a.blueF() + (b.blueF() - a.blueF()) * t, a.alphaF() + (b.alphaF() - a.alphaF()) * t);
        };
        painter.setOpacity(isEnabled() ? 1.0 : 0.4);
        painter.setPen(Qt::NoPen);
        painter.setBrush(mix(m_colors.switch_off, m_colors.accent, position));
        painter.drawRoundedRect(track, track.height() / 2, track.height() / 2);
        auto knob_size = track.height() - 4;
        QRectF knob(track.left() + 2 + position * (track.width() - knob_size - 4), track.top() + 2, knob_size, knob_size);
        painter.setBrush(QColor(0, 0, 0, 40));
        painter.drawEllipse(knob.translated(0, 0.5));
        painter.setBrush(m_colors.knob);
        painter.drawEllipse(knob);
        if (hasFocus()) {
            painter.setBrush(Qt::NoBrush);
            painter.setPen(QPen(m_colors.accent, 2));
            painter.drawRoundedRect(track.adjusted(-2, -2, 2, 2), track.height() / 2 + 2, track.height() / 2 + 2);
        }
        painter.end();
        QPainter(this).drawImage(QPoint(), image);
    }

private:
    SettingsColors m_colors;
    QVariantAnimation m_animation;
};

// A setting: its title over a description, the switch at the end. Touching anywhere on the row flips the switch.
class SettingsRow final : public QWidget {
public:
    SettingsRow(QString const& title, QString const& description, QCheckBox* control, QWidget* parent)
        : QWidget(parent)
        , m_control(control)
    {
        auto* layout = new QHBoxLayout(this);
        layout->setContentsMargins(16, 12, 16, 12);
        layout->setSpacing(16);
        m_text = new QVBoxLayout;
        m_text->setSpacing(3);
        auto* title_label = new QLabel(title, this);
        title_label->setProperty("settingsRole", "title");
        title_label->setWordWrap(true);
        m_text->addWidget(title_label);
        if (!description.isEmpty())
            add_detail(description);
        layout->addLayout(m_text, 1);
        control->setParent(this);
        layout->addWidget(control, 0, Qt::AlignVCenter);
        control->setAccessibleName(title);
    }

    QLabel* add_detail(QString const& text, QString const& object_name = {})
    {
        auto* label = new QLabel(text, this);
        label->setProperty("settingsRole", "secondary");
        label->setWordWrap(true);
        label->setTextFormat(Qt::PlainText);
        if (!object_name.isEmpty())
            label->setObjectName(object_name);
        m_text->addWidget(label);
        return label;
    }

protected:
    void mouseReleaseEvent(QMouseEvent* event) override
    {
        if (event->button() == Qt::LeftButton && rect().contains(event->position().toPoint()) && m_control->isEnabled())
            m_control->click();
    }

private:
    QCheckBox* m_control;
    QVBoxLayout* m_text;
};

// Rows on a rounded surface, divided by lines that start where the text does.
class SettingsCard final : public QFrame {
public:
    explicit SettingsCard(QWidget* parent)
        : QFrame(parent)
    {
        setProperty("settingsRole", "card");
        m_layout = new QVBoxLayout(this);
        m_layout->setContentsMargins(0, 4, 0, 4);
        m_layout->setSpacing(0);
    }

    void add_row(SettingsRow* row)
    {
        if (m_layout->count() > 0) {
            auto* divider = new QFrame(this);
            divider->setProperty("settingsRole", "divider");
            divider->setFixedHeight(1);
            auto* inset = new QHBoxLayout;
            inset->setContentsMargins(16, 0, 0, 0);
            inset->addWidget(divider);
            m_layout->addLayout(inset);
        }
        m_layout->addWidget(row);
    }

private:
    QVBoxLayout* m_layout;
};

class SettingsDialogLayout {
public:
    explicit SettingsDialogLayout(QDialog* dialog, QString const& heading = {}, QString const& subheading = {})
        : frame(new QVBoxLayout(dialog))
    {
        colors = SettingsColors::for_widget(dialog->parentWidget() ? dialog->parentWidget() : dialog);
        dialog->setStyleSheet(colors.style_sheet(dialog->objectName()));
        frame->setContentsMargins(20, 20, 20, 16);
        frame->setSpacing(16);
        if (!heading.isEmpty()) {
            // NB: Popups on tablets have no title bar, so the dialog names itself.
            auto* header = new QVBoxLayout;
            header->setSpacing(4);
            auto* title = new QLabel(heading, dialog);
            title->setProperty("settingsRole", "heading");
            title->setWordWrap(true);
            header->addWidget(title);
            if (!subheading.isEmpty()) {
                auto* text = new QLabel(subheading, dialog);
                text->setProperty("settingsRole", "secondary");
                text->setWordWrap(true);
                header->addWidget(text);
            }
            frame->addLayout(header);
        }
        auto* scroll = new QScrollArea(dialog);
        scroll->setWidgetResizable(true);
        scroll->setFrameShape(QFrame::NoFrame);
        scroll->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
        contents = new QWidget(scroll);
        body = new QVBoxLayout(contents);
        body->setContentsMargins(0, 0, 0, 0);
        body->setSpacing(12);
        scroll->setWidget(contents);
        frame->addWidget(scroll, 1);
    }

    // A note above the buttons, on a tint of the accent color: what happens next, or what went wrong.
    QLabel* add_notice(QDialog* dialog, QString const& object_name)
    {
        notice = new QFrame(dialog);
        notice->setProperty("settingsRole", "notice");
        auto* layout = new QHBoxLayout(notice);
        layout->setContentsMargins(12, 10, 12, 10);
        auto* label = new QLabel(notice);
        label->setObjectName(object_name);
        label->setWordWrap(true);
        label->setTextFormat(Qt::PlainText);
        layout->addWidget(label);
        frame->addWidget(notice);
        return label;
    }

    void show(QDialog* dialog, QWidget* parent, QWidget* buttons)
    {
        // NB: Aligned items only get the height of their size hint, which a wrapped description exceeds when the dialog
        //     is narrow; space at the end keeps the content at the top instead.
        body->addStretch(1);
        frame->addWidget(buttons);
        auto available = parent->size().boundedTo(parent->screen()->availableGeometry().size());
        auto margins = frame->contentsMargins();
        auto width = qMin(520, available.width() - 16);
        auto inner_width = width - margins.left() - margins.right();
        auto content_height = body->hasHeightForWidth() ? body->totalHeightForWidth(inner_width) : body->totalSizeHint().height();
        auto height = margins.top() + margins.bottom() + content_height;
        for (int i = 0; i < frame->count(); ++i) {
            auto* item = frame->itemAt(i);
            if (item->widget() && item->widget()->inherits("QScrollArea"))
                continue;
            if (item->widget() && item->widget()->isHidden())
                continue;
            height += (item->hasHeightForWidth() ? item->heightForWidth(inner_width) : item->sizeHint().height()) + frame->spacing();
        }
        dialog->resize(QSize(width, height).boundedTo(available));
        dialog->show();
    }

    SettingsColors colors;
    QVBoxLayout* frame;
    QWidget* contents { nullptr };
    QVBoxLayout* body;
    QFrame* notice { nullptr };
};

// The dialog's buttons at its end, in the order given.
inline QWidget* settings_buttons(QWidget* parent, std::initializer_list<QPushButton*> buttons)
{
    auto* row = new QWidget(parent);
    auto* layout = new QHBoxLayout(row);
    layout->setContentsMargins(0, 0, 0, 0);
    layout->setSpacing(12);
    layout->addStretch(1);
    for (auto* button : buttons)
        layout->addWidget(button);
    return row;
}

// The button that carries on, in the accent color.
inline void set_primary(QPushButton* button)
{
    button->setProperty("settingsRole", QStringLiteral("primary"));
    button->style()->unpolish(button);
    button->style()->polish(button);
}

class SettingsConsentDialog final : public QDialog {
public:
    SettingsConsentDialog(QWidget* parent, QString name, QString title, QString description)
        : QDialog(parent)
    {
        setObjectName(name);
        setWindowTitle(title);
        setModal(true);
        SettingsDialogLayout layout(this, title);
        auto* label = new QLabel(description, this);
        label->setWordWrap(true);
        label->setTextFormat(Qt::PlainText);
        layout.body->addWidget(label);
        // NB: HarmonyOS puts the button that goes back first and the one that carries on last, on every device.
        cancel = new QPushButton(ui_qstring("Cancel"), this);
        accept_button = new QPushButton(ui_qstring("Turn On"), this);
        set_primary(accept_button);
        accept_button->setAutoDefault(false);
        cancel->setDefault(true);
        cancel->setFocus();
        connect(cancel, &QPushButton::clicked, this, &QDialog::reject);
        connect(accept_button, &QPushButton::clicked, this, &QDialog::accept);
        layout.show(this, parent, settings_buttons(this, { cancel, accept_button }));
    }

    QPushButton* cancel;
    QPushButton* accept_button;
};
