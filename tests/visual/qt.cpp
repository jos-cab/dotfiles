// Qt5 and Qt6 widgets in every state that a theme has to get right.
#include <QtWidgets>

int main(int argc, char **argv)
{
    QApplication app(argc, argv);
    QMainWindow window;
    window.setWindowTitle(QString("Qt%1 gallery").arg(QT_VERSION_MAJOR));
    window.resize(1100, 760);
    auto file = window.menuBar()->addMenu("File");
    file->addAction(app.style()->standardIcon(QStyle::SP_FileIcon), "Open");
    auto hovered = file->addAction("Hovered item");
    auto checked = file->addAction("Checked");
    checked->setCheckable(true);
    checked->setChecked(true);
    file->addSeparator();
    file->addAction("Disabled")->setEnabled(false);
    window.menuBar()->addMenu("Edit");
    window.menuBar()->addMenu("View");
    auto tools = window.addToolBar("Tools");
    tools->addAction(QIcon::fromTheme("document-new"), "New");
    auto pressed = tools->addAction(QIcon::fromTheme("document-open"), "Open");
    pressed->setCheckable(true);
    pressed->setChecked(true);
    tools->addAction(QIcon::fromTheme("document-save"), "Save")->setEnabled(false);
    window.statusBar()->showMessage("Status bar");

    auto tabs = new QTabWidget;
    auto page = new QWidget;
    auto split = new QHBoxLayout(page);
    auto left = new QVBoxLayout;
    split->addLayout(left, 1);
    auto row = [&](std::initializer_list<QWidget *> widgets) {
        auto line = new QHBoxLayout;
        for (auto widget : widgets)
            line->addWidget(widget);
        line->addStretch();
        left->addLayout(line);
    };
    auto button = [](const char *text, bool enabled = true) {
        auto b = new QPushButton(text);
        b->setEnabled(enabled);
        b->setAutoDefault(false);
        return b;
    };
    auto standard = button("Default");
    standard->setDefault(true);
    auto down = button("Pressed");
    down->setDown(true);
    auto toggled = button("Toggled");
    toggled->setCheckable(true);
    toggled->setChecked(true);
    auto over = button("Hover");
    row({button("Normal"), over, standard, down, toggled, button("Disabled", false)});
    auto edit = [](const char *text, const char *hint = "", bool enabled = true) {
        auto e = new QLineEdit(text);
        e->setPlaceholderText(hint);
        e->setEnabled(enabled);
        e->setFixedWidth(120);
        return e;
    };
    auto focused = edit("Focused");
    auto selected = edit("Selected");
    row({edit("Text"), edit("", "Placeholder"), focused, edit("Disabled", "", false)});
    auto check = [](const char *text, Qt::CheckState state, bool enabled = true) {
        auto c = new QCheckBox(text);
        c->setTristate(state == Qt::PartiallyChecked);
        c->setCheckState(state);
        c->setEnabled(enabled);
        return c;
    };
    row({check("Off", Qt::Unchecked), check("On", Qt::Checked), check("Mixed", Qt::PartiallyChecked),
         check("Disabled", Qt::Checked, false)});
    auto on = new QRadioButton("Radio on");
    on->setChecked(true);
    row({on, new QRadioButton("Radio off"), selected});
    auto slider = new QSlider(Qt::Horizontal);
    slider->setValue(60);
    slider->setFixedWidth(150);
    auto combo = new QComboBox;
    combo->addItems({"Combo box", "Other"});
    row({slider, new QSpinBox, combo});
    auto progress = new QProgressBar;
    progress->setValue(60);
    left->addWidget(progress);
    auto off = new QLabel("Disabled text");
    off->setEnabled(false);
    row({new QLabel("Normal text"), new QLabel("<a href='x'>Link</a>"), off});
    auto line = new QFrame;
    line->setFrameShape(QFrame::HLine);
    line->setFrameShadow(QFrame::Sunken);
    left->addWidget(line);
    auto group = new QGroupBox("Group box");
    auto inner = new QVBoxLayout(group);
    inner->addWidget(new QLabel("Grouped content"));
    left->addWidget(group);
    auto text = new QPlainTextEdit("Text area\nsecond line");
    left->addWidget(text);
    auto tip = new QLabel("Tooltip colours");
    tip->setPalette(QToolTip::palette());
    tip->setBackgroundRole(QPalette::ToolTipBase);
    tip->setForegroundRole(QPalette::ToolTipText);
    tip->setAutoFillBackground(true);
    tip->setMargin(6);
    left->addWidget(tip);

    auto tree = new QTreeWidget;
    tree->setHeaderLabels({"Name", "Size"});
    tree->setAlternatingRowColors(true);
    for (auto name : {"Folder", "Another folder"}) {
        auto folder = new QTreeWidgetItem(tree, {name, "-"});
        for (int i = 0; i < 14; i++)
            new QTreeWidgetItem(folder, {QString("file-%1.txt").arg(i), QString::number(i * 7)});
    }
    tree->expandAll();
    tree->setCurrentItem(tree->topLevelItem(0)->child(2));
    split->addWidget(tree, 1);
    tabs->addTab(page, "Current tab");
    tabs->addTab(new QLabel("2"), "Second tab");
    tabs->addTab(new QLabel("3"), "Third tab");
    tabs->addTab(new QLabel("4"), "Disabled tab");
    tabs->setTabEnabled(3, false);
    window.setCentralWidget(tabs);
    window.show();
    QTimer::singleShot(300, [&] {
        focused->setFocus();
        selected->selectAll();
        over->setAttribute(Qt::WA_UnderMouse);
        over->update();
        if (argc > 1) {
            file->popup(window.menuBar()->mapToGlobal(QPoint(0, 26)));
            file->setActiveAction(hovered);
        }
    });
    return app.exec();
}
