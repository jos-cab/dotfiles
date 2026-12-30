#!/usr/bin/env python3
"""GTK3 widgets in every state that a theme has to get right."""
import sys

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

HOVER, ACTIVE = Gtk.StateFlags.PRELIGHT, Gtk.StateFlags.ACTIVE


def row(*widgets):
    box = Gtk.Box(spacing=6)
    for widget in widgets:
        box.pack_start(widget, False, False, 0)
    return box


def button(label, *classes, state=None, sensitive=True, kind=Gtk.Button):
    widget = kind(label=label)
    for name in classes:
        widget.get_style_context().add_class(name)
    if state:
        widget.connect("realize", lambda w: w.set_state_flags(state, False))
        widget.connect("map", lambda w: GLib.timeout_add(300, w.set_state_flags, state, False) and None)
    widget.set_sensitive(sensitive)
    return widget


def entry(text="", placeholder="", *classes, sensitive=True):
    widget = Gtk.Entry(text=text, placeholder_text=placeholder, sensitive=sensitive, width_chars=13)
    for name in classes:
        widget.get_style_context().add_class(name)
    return widget


def controls():
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=10)
    toggled = Gtk.ToggleButton(label="Toggled", active=True)
    box.add(row(button("Normal"), button("Hover", state=HOVER), button("Pressed", state=ACTIVE), toggled,
                button("Disabled", sensitive=False)))
    box.add(row(button("Suggested", "suggested-action"), button("Delete", "destructive-action"),
                button("Flat", "flat"), button("Flat hover", "flat", state=HOVER),
                Gtk.LinkButton(uri="https://example.org", label="Link")))
    focused = entry("Focused")
    box.add(row(entry("Text"), entry("", "Placeholder"), focused, entry("Wrong", "", "error"),
                entry("Disabled", sensitive=False)))
    group = Gtk.RadioButton(label="Radio on")
    group.set_active(True)
    mixed = Gtk.CheckButton(label="Mixed", inconsistent=True)
    box.add(row(Gtk.CheckButton(label="Off"), Gtk.CheckButton(label="On", active=True), mixed,
                Gtk.CheckButton(label="Disabled", active=True, sensitive=False), group,
                Gtk.RadioButton(label="Radio off", group=group)))
    scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
    scale.set_value(60)
    scale.set_size_request(150, -1)
    combo = Gtk.ComboBoxText()
    combo.append_text("Combo")
    combo.set_active(0)
    switches = [Gtk.Switch(active=True), Gtk.Switch(), Gtk.Switch(active=True, sensitive=False)]
    for switch in switches:
        switch.set_valign(Gtk.Align.CENTER)
    box.add(row(*switches, scale,
                Gtk.SpinButton.new_with_range(0, 10, 1), combo))
    progress = Gtk.ProgressBar(fraction=0.6, text="Progress", show_text=True)
    box.add(progress)
    dim = Gtk.Label(label="Secondary text")
    dim.get_style_context().add_class("dim-label")
    box.add(row(Gtk.Label(label="Normal text"), dim, Gtk.Label(label="Disabled text", sensitive=False)))
    box.add(Gtk.Separator())
    for kind, text in ((Gtk.MessageType.INFO, "Info"), (Gtk.MessageType.WARNING, "Warning"),
                       (Gtk.MessageType.ERROR, "Error")):
        bar = Gtk.InfoBar(message_type=kind, show_close_button=True)
        bar.get_content_area().add(Gtk.Label(label=f"{text} message"))
        box.add(bar)
    frame = Gtk.Frame(label="Frame")
    frame.add(Gtk.Label(label="Framed content", margin=8))
    box.add(frame)
    return box, focused


def lists():
    paned = Gtk.Paned()
    side = Gtk.ListBox()
    side.get_style_context().add_class("navigation-sidebar")
    for name in ("Home", "Documents", "Music", "Trash"):
        side.add(Gtk.Label(label=name, xalign=0, margin=6))
    side.select_row(side.get_row_at_index(1))
    sidebar = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    sidebar.get_style_context().add_class("sidebar")
    sidebar.add(side)
    sidebar.set_size_request(130, -1)
    store = Gtk.TreeStore(str, str)
    for folder in ("Folder", "Another folder"):
        parent = store.append(None, [folder, "—"])
        for number in range(12):
            store.append(parent, [f"file-{number}.txt", f"{number * 7} kB"])
    tree = Gtk.TreeView(model=store)
    for index, title in enumerate(("Name", "Size")):
        column = Gtk.TreeViewColumn(title, Gtk.CellRendererText(), text=index)
        column.set_expand(index == 0)
        tree.append_column(column)
    tree.expand_all()
    tree.get_selection().select_path("0:2")
    scrolled = Gtk.ScrolledWindow(overlay_scrolling=False)
    scrolled.add(tree)
    paned.pack1(sidebar, False, False)
    paned.pack2(scrolled, True, False)
    return paned


def menu():
    result = Gtk.Menu()
    result.append(Gtk.MenuItem(label="Open"))
    hovered = Gtk.MenuItem(label="Hovered item")
    result.append(hovered)
    result.append(Gtk.CheckMenuItem(label="Checked", active=True))
    result.append(Gtk.SeparatorMenuItem())
    result.append(Gtk.MenuItem(label="Disabled", sensitive=False))
    result.show_all()
    return result, hovered


window = Gtk.Window(title="GTK3 gallery")
window.set_default_size(1100, 760)
header = Gtk.HeaderBar(title="GTK3 gallery", subtitle="Subtitle", show_close_button=True)
header.pack_start(button("Header"))
header.pack_end(Gtk.MenuButton())
window.set_titlebar(header)
root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
bar = Gtk.MenuBar()
for name in ("File", "Edit", "View"):
    bar.append(Gtk.MenuItem(label=name))
root.add(bar)
toolbar = Gtk.Toolbar()
for icon in ("document-new", "document-open", "document-save"):
    toolbar.insert(Gtk.ToolButton(icon_name=icon), -1)
root.add(toolbar)
tabs = Gtk.Notebook()
content, focus = controls()
split = Gtk.Box(spacing=0)
split.pack_start(content, True, True, 0)
split.pack_start(lists(), True, True, 0)
tabs.append_page(split, Gtk.Label(label="Current tab"))
for name in ("Second tab", "Third tab"):
    tabs.append_page(Gtk.Label(label=name), Gtk.Label(label=name))
root.pack_start(tabs, True, True, 0)
window.add(root)
status = Gtk.Statusbar()
status.push(0, "Status bar")
root.add(status)
window.connect("destroy", Gtk.main_quit)
window.show_all()
focus.grab_focus()

if len(sys.argv) > 1:  # "popup": show a popover and a menu too
    popover = Gtk.Popover(relative_to=content.get_children()[4])
    inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, border_width=10)
    inner.add(Gtk.Label(label="Popover text"))
    inner.add(entry("Entry in popover"))
    inner.add(button("Button"))
    inner.show_all()
    popover.add(inner)
    popover.set_modal(False)
    popup, item = menu()
    popup.attach_to_widget(window, None)

    def show():
        popover.popup()
        popup.popup_at_widget(content.get_children()[1], 6, 1, None)
        popup.select_item(item)
        return False
    GLib.timeout_add(500, show)
Gtk.main()
