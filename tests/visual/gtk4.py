#!/usr/bin/env python3
"""GTK4 widgets. With `adw` as first argument, as a libadwaita application."""
import sys

import gi

ADW = "adw" in sys.argv
POPUP = "popup" in sys.argv
gi.require_version("Gtk", "4.0")
if ADW:
    gi.require_version("Adw", "1")
    from gi.repository import Adw
from gi.repository import Gio, GLib, Gtk  # noqa: E402

HOVER, ACTIVE = Gtk.StateFlags.PRELIGHT, Gtk.StateFlags.ACTIVE


def row(*widgets):
    box = Gtk.Box(spacing=6)
    for widget in widgets:
        box.append(widget)
    return box


def button(label, *classes, state=None, sensitive=True):
    widget = Gtk.Button(label=label, sensitive=sensitive, css_classes=[*classes, "text-button"])
    if state:
        widget.connect("map", lambda w: GLib.timeout_add(300, w.set_state_flags, state, False) and None)
    return widget


def entry(text="", placeholder="", *classes, sensitive=True):
    return Gtk.Entry(text=text, placeholder_text=placeholder, sensitive=sensitive, width_chars=12,
                     max_width_chars=12, css_classes=list(classes))


def controls():
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=10, margin_bottom=10,
                  margin_start=10, margin_end=10)
    box.append(row(button("Normal"), button("Hover", state=HOVER), button("Pressed", state=ACTIVE),
                   Gtk.ToggleButton(label="Toggled", active=True), button("Disabled", sensitive=False)))
    box.append(row(button("Suggested", "suggested-action"), button("Delete", "destructive-action"),
                   button("Flat", "flat"), button("Flat hover", "flat", state=HOVER),
                   Gtk.LinkButton(uri="https://example.org", label="Link")))
    focused = entry("Focused")
    box.append(row(entry("Text"), entry("", "Placeholder"), focused, entry("Wrong", "", "error"),
                   entry("Disabled", sensitive=False)))
    on = Gtk.CheckButton(label="Radio on", active=True)
    box.append(row(Gtk.CheckButton(label="Off"), Gtk.CheckButton(label="On", active=True),
                   Gtk.CheckButton(label="Mixed", inconsistent=True),
                   Gtk.CheckButton(label="Disabled", active=True, sensitive=False), on,
                   Gtk.CheckButton(label="Radio off", group=on)))
    scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
    scale.set_value(60)
    scale.set_size_request(140, -1)
    switches = [Gtk.Switch(active=True), Gtk.Switch(), Gtk.Switch(active=True, sensitive=False)]
    for switch in switches:
        switch.set_valign(Gtk.Align.CENTER)
    box.append(row(*switches, scale, Gtk.SpinButton.new_with_range(0, 10, 1),
                   Gtk.DropDown.new_from_strings(["Drop-down", "Other"])))
    box.append(Gtk.ProgressBar(fraction=0.6, text="Progress", show_text=True))
    box.append(row(Gtk.Label(label="Normal text"), Gtk.Label(label="Secondary text", css_classes=["dim-label"]),
                   Gtk.Label(label="Disabled text", sensitive=False), Gtk.Label(label="Error", css_classes=["error"]),
                   Gtk.Label(label="Success", css_classes=["success"]),
                   Gtk.Label(label="Warning", css_classes=["warning"]),
                   Gtk.Label(label="Accent", css_classes=["accent"])))
    box.append(Gtk.Separator())
    boxed = Gtk.ListBox(css_classes=["boxed-list"])
    for name in ("Card row", "Selected card row", "Another card row"):
        boxed.append(Gtk.Label(label=name, xalign=0, margin_top=8, margin_bottom=8, margin_start=8))
    boxed.select_row(boxed.get_row_at_index(1))
    box.append(boxed)
    frame = Gtk.Frame(label="Frame", child=Gtk.Label(label="Framed content", margin_top=8, margin_bottom=8))
    box.append(frame)
    return box, focused


def lists():
    side = Gtk.ListBox(css_classes=["navigation-sidebar"])
    for name in ("Home", "Documents", "Music", "Trash"):
        side.append(Gtk.Label(label=name, xalign=0))
    side.select_row(side.get_row_at_index(1))
    sidebar = Gtk.ScrolledWindow(child=side, hscrollbar_policy=Gtk.PolicyType.NEVER, width_request=140,
                                 css_classes=["sidebar"])
    names = Gtk.StringList.new([f"file-{n}.txt" for n in range(40)])
    factory = Gtk.SignalListItemFactory()
    factory.connect("setup", lambda _, item: item.set_child(Gtk.Label(xalign=0)))
    factory.connect("bind", lambda _, item: item.get_child().set_label(item.get_item().get_string()))
    selection = Gtk.SingleSelection(model=names, selected=2)
    view = Gtk.ColumnView(model=selection)
    view.append_column(Gtk.ColumnViewColumn(title="Name", factory=factory, expand=True))
    scrolled = Gtk.ScrolledWindow(child=view, overlay_scrolling=False, hexpand=True)
    return Gtk.Paned(start_child=sidebar, end_child=scrolled, resize_start_child=False)


def activate(app):
    content, focus = controls()
    split = Gtk.Box(homogeneous=True)
    split.append(content)
    split.append(lists())
    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    if ADW:
        view = Adw.TabView(vexpand=True)
        for name, child in (("Current tab", split), ("Second tab", Gtk.Label(label="2")),
                            ("Third tab", Gtk.Label(label="3"))):
            view.append(child).set_title(name)
        header = Adw.HeaderBar()
        root.append(header)
        root.append(Adw.TabBar(view=view, autohide=False))
        root.append(Adw.Banner(title="Banner message", button_label="Act", revealed=True))
        root.append(view)
        window = Adw.ApplicationWindow(application=app, title="libadwaita gallery", content=root)
    else:
        book = Gtk.Notebook(vexpand=True)
        for name, child in (("Current tab", split), ("Second tab", Gtk.Label(label="2")),
                            ("Third tab", Gtk.Label(label="3"))):
            book.append_page(child, Gtk.Label(label=name))
        root.append(book)
        header = Gtk.HeaderBar()
        window = Gtk.ApplicationWindow(application=app, title="GTK4 gallery", child=root, titlebar=header)
    header.pack_start(button("Header"))
    model = Gio.Menu()
    model.append("Open", "app.open")
    model.append("Hovered item", "app.open")
    section = Gio.Menu()
    section.append("Disabled", "app.none")
    model.append_section(None, section)
    app.add_action(Gio.SimpleAction.new("open", None))
    menu = Gtk.MenuButton(menu_model=model, icon_name="open-menu-symbolic")
    header.pack_end(menu)
    window.set_default_size(1100, 760)
    window.present()
    focus.grab_focus()
    if POPUP:
        def show():
            menu.popup()
            if ADW:
                dialog = Adw.AlertDialog(heading="Dialog", body="Text inside a dialog.")
                dialog.add_response("cancel", "Cancel")
                dialog.add_response("delete", "Delete")
                dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
                dialog.present(window)
            return False
        GLib.timeout_add(600, show)


application = (Adw if ADW else Gtk).Application(application_id="org.example.gallery",
                                                flags=Gio.ApplicationFlags.NON_UNIQUE)
application.connect("activate", activate)
application.run([])
