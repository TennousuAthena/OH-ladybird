#include "OhosMemoryPressureObserver.h"
#include <QtCore/private/qohosjstools_p.h>
#include <QCoreApplication>
#include <QThread>
#include <thread>

static int trims;

int main(int argc, char** argv)
{
    QCoreApplication app(argc, argv);
    {
        Ladybird::OhosMemoryPressureObserver observer([] {
            if (!QThread::isMainThread())
                qFatal("Cache trim ran outside the Qt main thread");
            ++trims;
        });
        if (!Fixture::registered)
            qFatal("Missing application environment subscription");
        for (double level : { -1, 3, 7 })
            Fixture::notify({ level });
        app.processEvents();
        if (trims)
            qFatal("A hidden or unknown level triggered a trim");
        for (double level : { 0, 1, 2, 4, 5, 6 }) {
            auto before = trims;
            std::thread sender([level] {
                Fixture::notify({ level });
                Fixture::notify({ level });
            });
            sender.join();
            if (trims != before)
                qFatal("Trim was dispatched synchronously");
            app.processEvents();
            if (trims != before + 1)
                qFatal("Expected one queued trim for level %g", level);
        }
        Fixture::notify({ 2 });
    }
    Fixture::notify({ 2 });
    app.processEvents();
    if (Fixture::registered || trims != 6)
        qFatal("Subscription or pending work survived shutdown");
}
