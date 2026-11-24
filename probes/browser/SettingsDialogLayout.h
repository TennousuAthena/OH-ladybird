#pragma once

#include <QDialog>
#include <QDialogButtonBox>
#include <QLabel>
#include <QPushButton>
#include <QScreen>
#include <QScrollArea>
#include <QVBoxLayout>

class SettingsDialogLayout {
public:
    explicit SettingsDialogLayout(QDialog* dialog)
        : frame(new QVBoxLayout(dialog))
    {
        auto* scroll = new QScrollArea(dialog);
        scroll->setWidgetResizable(true);
        scroll->setFrameShape(QFrame::NoFrame);
        auto* contents = new QWidget(scroll);
        body = new QVBoxLayout(contents);
        body->setContentsMargins(0, 0, 0, 0);
        body->setAlignment(Qt::AlignTop);
        scroll->setWidget(contents);
        frame->addWidget(scroll);
    }

    void show(QDialog* dialog, QWidget* parent, QWidget* buttons)
    {
        frame->addWidget(buttons);
        auto available = parent->size().boundedTo(parent->screen()->availableGeometry().size());
        auto margins = frame->contentsMargins();
        auto size = body->sizeHint().expandedTo(buttons->sizeHint());
        size.rwidth() += margins.left() + margins.right();
        size.rheight() += buttons->sizeHint().height() + frame->spacing() + margins.top() + margins.bottom();
        dialog->resize(size.boundedTo(available));
        dialog->show();
    }

    QVBoxLayout* frame;
    QVBoxLayout* body;
};

class SettingsConsentDialog final : public QDialog {
public:
    SettingsConsentDialog(QWidget* parent, QString name, QString title, QString description)
        : QDialog(parent)
    {
        setObjectName(name);
        setWindowTitle(title);
        setModal(true);
        SettingsDialogLayout layout(this);
        auto* label = new QLabel(description, this);
        label->setWordWrap(true);
        label->setTextFormat(Qt::PlainText);
        layout.body->addWidget(label);
        auto* buttons = new QDialogButtonBox(this);
        cancel = buttons->addButton(QStringLiteral("取消"), QDialogButtonBox::RejectRole);
        accept_button = buttons->addButton(QStringLiteral("确认开启"), QDialogButtonBox::AcceptRole);
        accept_button->setAutoDefault(false);
        cancel->setDefault(true);
        cancel->setFocus();
        connect(buttons, &QDialogButtonBox::accepted, this, &QDialog::accept);
        connect(buttons, &QDialogButtonBox::rejected, this, &QDialog::reject);
        layout.show(this, parent, buttons);
    }

    QPushButton* cancel;
    QPushButton* accept_button;
};
