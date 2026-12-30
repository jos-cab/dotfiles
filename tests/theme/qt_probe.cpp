// Prints the application font and palette that Qt gets from qt5ct or qt6ct.
#include <QApplication>
#include <QFontInfo>
#include <QFontMetrics>
#include <QPalette>
#include <QProxyStyle>
#include <cstdio>

int main(int argc, char **argv)
{
    QApplication app(argc, argv);
    const QFont font = QApplication::font();
    const QFont plain(argv[1], QByteArray(argv[2]).toInt());
    const QString text = "Button Text";
    std::printf("%s|%d|%d|%d|%d\n", QFontInfo(font).family().toUtf8().constData(),
                font.pointSize(), font.stretch(), QFontMetrics(font).horizontalAdvance(text),
                QFontMetrics(plain).horizontalAdvance(text));
    const QPalette palette = QApplication::palette();
    for (auto role : {QPalette::Window, QPalette::WindowText, QPalette::Base, QPalette::Text,
                      QPalette::Button, QPalette::ButtonText, QPalette::Highlight,
                      QPalette::HighlightedText, QPalette::Link, QPalette::ToolTipBase,
                      QPalette::ToolTipText, QPalette::PlaceholderText})
        std::printf("%s ", palette.color(role).name().toUtf8().constData());
    // qt5ct and qt6ct wrap the chosen style.
    const QStyle *style = QApplication::style();
    if (auto proxy = qobject_cast<const QProxyStyle *>(style))
        style = proxy->baseStyle();
    std::printf("\n%s\n", style->metaObject()->className());
}
