#!/usr/bin/env python3
"""Skiller GTK4/libadwaita GUI — manages AI agent skills via skills.sh."""

import json
import os
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk  # noqa: E402

SKILLER_BIN = os.environ.get(
    "SKILLER_BIN",
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dist", "index.js"),
)


# ── Async subprocess helper ─────────────────────────────────────────


def skiller_json(args: list[str], callback, error_callback=None):
    """Run `node <skiller> --json <args>` asynchronously via Gio.Subprocess."""
    argv = ["node", SKILLER_BIN, "--json"] + args
    try:
        proc = Gio.Subprocess.new(
            argv,
            Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE,
        )
    except GLib.Error as e:
        if error_callback:
            error_callback(str(e))
        return

    proc.communicate_utf8_async(None, None, _on_process_done, callback, error_callback)


def _on_process_done(proc, result, callback, error_callback):
    try:
        ok, stdout, stderr = proc.communicate_utf8_finish(result)
    except GLib.Error as e:
        if error_callback:
            GLib.idle_add(error_callback, str(e))
        return

    if not stdout or not stdout.strip():
        if error_callback:
            GLib.idle_add(error_callback, stderr or "No output from skiller")
        return

    try:
        data = json.loads(stdout.strip())
    except json.JSONDecodeError as e:
        if error_callback:
            GLib.idle_add(error_callback, f"Invalid JSON: {e}\n{stdout[:200]}")
        return

    if data.get("ok"):
        GLib.idle_add(callback, data["data"])
    else:
        if error_callback:
            GLib.idle_add(error_callback, data.get("error", "Unknown error"))


# ── Application ──────────────────────────────────────────────────────


class SkillerApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id="sh.skills.Skiller", flags=Gio.ApplicationFlags.DEFAULT_FLAGS)

    def do_activate(self):
        win = self.props.active_window
        if not win:
            win = SkillerWindow(application=self)
        win.present()


# ── Main window ──────────────────────────────────────────────────────


class SkillerWindow(Adw.ApplicationWindow):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.set_title("Skiller")
        self.set_default_size(750, 650)

        self._agents_cache = None
        self._skills_cache = []

        # Main layout
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.set_content(box)

        # Header bar
        header = Adw.HeaderBar()
        box.append(header)

        # Refresh button
        refresh_btn = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Refresh")
        refresh_btn.connect("clicked", self._on_refresh)
        header.pack_start(refresh_btn)

        # Menu button (right side)
        menu_btn = Gtk.MenuButton(icon_name="open-menu-symbolic", tooltip_text="Menu")
        menu = Gio.Menu()
        menu.append("Check for Updates", "win.check-updates")
        menu.append("Update All Skills", "win.update-all")
        menu.append("System Info", "win.system-info")
        menu.append("About Skiller", "win.about")
        menu_btn.set_menu_model(menu)
        header.pack_end(menu_btn)

        # Actions
        check_action = Gio.SimpleAction.new("check-updates", None)
        check_action.connect("activate", self._on_check_updates)
        self.add_action(check_action)

        update_action = Gio.SimpleAction.new("update-all", None)
        update_action.connect("activate", self._on_update_all)
        self.add_action(update_action)

        info_action = Gio.SimpleAction.new("system-info", None)
        info_action.connect("activate", self._on_system_info)
        self.add_action(info_action)

        about_action = Gio.SimpleAction.new("about", None)
        about_action.connect("activate", self._on_about)
        self.add_action(about_action)

        # View stack + switcher
        self._stack = Adw.ViewStack()

        switcher_bar = Adw.ViewSwitcherBar()
        switcher_bar.set_stack(self._stack)
        switcher_bar.set_reveal(True)

        switcher = Adw.ViewSwitcher()
        switcher.set_stack(self._stack)
        switcher.set_policy(Adw.ViewSwitcherPolicy.WIDE)
        header.set_title_widget(switcher)

        # Toast overlay wraps the stack
        self._toast_overlay = Adw.ToastOverlay()
        self._toast_overlay.set_child(self._stack)
        self._toast_overlay.set_vexpand(True)
        box.append(self._toast_overlay)
        box.append(switcher_bar)

        # ── Installed tab ────────────────────────────────────────────
        installed_page = self._build_installed_page()
        self._stack.add_titled_with_icon(installed_page, "installed", "Installed", "computer-symbolic")

        # ── Browse tab ───────────────────────────────────────────────
        browse_page = self._build_browse_page()
        self._stack.add_titled_with_icon(browse_page, "browse", "Browse", "system-search-symbolic")

        # ── Dashboard tab ────────────────────────────────────────────
        dashboard_page = self._build_dashboard_page()
        self._stack.add_titled_with_icon(dashboard_page, "dashboard", "Dashboard", "utilities-system-monitor-symbolic")

        # Load data
        self._load_installed()
        self._load_dashboard()

    # ══════════════════════════════════════════════════════════════════
    # INSTALLED PAGE
    # ══════════════════════════════════════════════════════════════════

    def _build_installed_page(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

        self._installed_spinner = Gtk.Spinner(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, vexpand=True)

        self._installed_listbox = Gtk.ListBox()
        self._installed_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self._installed_listbox.add_css_class("boxed-list")
        self._installed_listbox.set_margin_top(12)
        self._installed_listbox.set_margin_bottom(12)
        self._installed_listbox.set_margin_start(12)
        self._installed_listbox.set_margin_end(12)

        self._installed_empty = Adw.StatusPage(
            title="No Skills Installed",
            description="Browse and install skills from the Browse tab.",
            icon_name="folder-symbolic",
        )

        # Disabled section
        self._disabled_group_label = Gtk.Label(
            label="Deactivated Skills",
            xalign=0,
            margin_start=16,
            margin_top=16,
            margin_bottom=4,
        )
        self._disabled_group_label.add_css_class("heading")
        self._disabled_group_label.set_visible(False)

        self._disabled_listbox = Gtk.ListBox()
        self._disabled_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self._disabled_listbox.add_css_class("boxed-list")
        self._disabled_listbox.set_margin_top(4)
        self._disabled_listbox.set_margin_bottom(12)
        self._disabled_listbox.set_margin_start(12)
        self._disabled_listbox.set_margin_end(12)
        self._disabled_listbox.set_visible(False)

        inner_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        inner_box.append(self._installed_listbox)
        inner_box.append(self._disabled_group_label)
        inner_box.append(self._disabled_listbox)

        scroll = Gtk.ScrolledWindow(vexpand=True)
        scroll.set_child(inner_box)
        self._installed_scroll = scroll

        page.append(self._installed_spinner)
        page.append(scroll)
        page.append(self._installed_empty)

        scroll.set_visible(False)
        self._installed_empty.set_visible(False)

        return page

    def _load_installed(self):
        self._installed_spinner.set_visible(True)
        self._installed_spinner.set_spinning(True)
        self._installed_scroll.set_visible(False)
        self._installed_empty.set_visible(False)

        skiller_json(["list"], self._on_installed_loaded, self._on_installed_error)

    def _on_installed_loaded(self, data):
        self._skills_cache = data.get("skills", [])

        # Also load disabled skills
        skiller_json(["disabled"], self._on_disabled_loaded, self._on_disabled_error)

    def _on_disabled_loaded(self, data):
        self._installed_spinner.set_spinning(False)
        self._installed_spinner.set_visible(False)

        skills = self._skills_cache
        disabled = data.get("skills", [])

        # Clear old rows
        while row := self._installed_listbox.get_first_child():
            self._installed_listbox.remove(row)
        while row := self._disabled_listbox.get_first_child():
            self._disabled_listbox.remove(row)

        if not skills and not disabled:
            self._installed_empty.set_visible(True)
            self._installed_scroll.set_visible(False)
            return

        self._installed_scroll.set_visible(True)
        self._installed_empty.set_visible(False)

        for skill in sorted(skills, key=lambda s: s["name"]):
            row = self._make_skill_row(skill)
            self._installed_listbox.append(row)

        # Disabled section
        if disabled:
            self._disabled_group_label.set_visible(True)
            self._disabled_listbox.set_visible(True)
            for item in sorted(disabled, key=lambda s: s["name"]):
                row = self._make_disabled_row(item)
                self._disabled_listbox.append(row)
        else:
            self._disabled_group_label.set_visible(False)
            self._disabled_listbox.set_visible(False)

    def _on_disabled_error(self, msg):
        # Still show installed skills even if disabled list fails
        self._on_disabled_loaded({"skills": []})

    def _on_installed_error(self, msg):
        self._installed_spinner.set_spinning(False)
        self._installed_spinner.set_visible(False)
        self._installed_empty.set_visible(True)
        self._installed_empty.set_description(f"Error: {msg}")
        self._toast(f"Failed to load skills: {msg}")

    def _make_skill_row(self, skill):
        meta = skill.get("metadata") or {}
        name = meta.get("name") or skill["name"]
        desc = meta.get("description") or ""
        agents = ", ".join(skill.get("agents", []))
        scope = skill.get("scope", "")
        source = ""
        lock = skill.get("lockEntry")
        if lock:
            source = lock.get("source", "")

        expander = Adw.ExpanderRow()
        expander.set_title(GLib.markup_escape_text(name))
        subtitle_parts = []
        if desc:
            short = desc if len(desc) <= 80 else desc[:77] + "..."
            subtitle_parts.append(short)
        if agents:
            subtitle_parts.append(f"Agents: {agents}")
        expander.set_subtitle(GLib.markup_escape_text(" | ".join(subtitle_parts)))

        # Detail rows
        if desc and len(desc) > 80:
            desc_row = Adw.ActionRow(title="Description")
            desc_row.set_subtitle(GLib.markup_escape_text(desc))
            expander.add_row(desc_row)

        if source:
            src_row = Adw.ActionRow(title="Source", subtitle=GLib.markup_escape_text(source))
            expander.add_row(src_row)

        scope_row = Adw.ActionRow(title="Scope", subtitle=scope)
        expander.add_row(scope_row)

        path_row = Adw.ActionRow(title="Path", subtitle=GLib.markup_escape_text(skill.get("path", "")))
        expander.add_row(path_row)

        # Action buttons row
        actions_row = Adw.ActionRow(title="Actions")

        # Deactivate button
        deactivate_btn = Gtk.Button(label="Deactivate", valign=Gtk.Align.CENTER, margin_end=8)
        deactivate_btn.connect("clicked", self._on_deactivate_clicked, skill)
        actions_row.add_suffix(deactivate_btn)

        # Move button
        if lock and lock.get("source"):
            move_btn = Gtk.Button(label="Move", valign=Gtk.Align.CENTER, margin_end=8)
            move_btn.connect("clicked", self._on_move_clicked, skill)
            actions_row.add_suffix(move_btn)

        # Update button
        if lock and lock.get("source"):
            update_btn = Gtk.Button(label="Update", valign=Gtk.Align.CENTER, margin_end=8)
            update_btn.add_css_class("suggested-action")
            update_btn.connect("clicked", self._on_update_single, skill)
            actions_row.add_suffix(update_btn)

        # Remove button
        remove_btn = Gtk.Button(label="Remove", valign=Gtk.Align.CENTER)
        remove_btn.add_css_class("destructive-action")
        remove_btn.connect("clicked", self._on_remove_clicked, skill)
        actions_row.add_suffix(remove_btn)

        expander.add_row(actions_row)

        return expander

    def _make_disabled_row(self, item):
        name = item["name"]
        disabled_at = item.get("disabledAt", "")
        date_str = disabled_at.split("T")[0] if disabled_at else ""

        row = Adw.ActionRow()
        row.set_title(GLib.markup_escape_text(name))
        row.set_subtitle(f"Deactivated {date_str}" if date_str else "Deactivated")
        row.add_css_class("dim-label")

        reactivate_btn = Gtk.Button(label="Reactivate", valign=Gtk.Align.CENTER)
        reactivate_btn.add_css_class("suggested-action")
        reactivate_btn.connect("clicked", self._on_reactivate_clicked, name)
        row.add_suffix(reactivate_btn)

        return row

    # ── Deactivate / Reactivate ──────────────────────────────────────

    def _on_deactivate_clicked(self, btn, skill):
        name = skill["name"]
        dialog = Adw.AlertDialog(
            heading=f"Deactivate {name}?",
            body="The skill will be disabled but not removed. You can reactivate it later.",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("deactivate", "Deactivate")
        dialog.set_response_appearance("deactivate", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.connect("response", self._on_deactivate_confirmed, name)
        dialog.present(self)

    def _on_deactivate_confirmed(self, dialog, response, name):
        if response != "deactivate":
            return
        self._toast(f"Deactivating {name}...")
        skiller_json(
            ["deactivate", name],
            lambda _d: self._on_deactivate_done(name),
            lambda e: self._toast(f"Deactivate failed: {e}"),
        )

    def _on_deactivate_done(self, name):
        self._toast(f"Deactivated {name}")
        self._load_installed()
        self._load_dashboard()

    def _on_reactivate_clicked(self, btn, name):
        self._toast(f"Reactivating {name}...")
        skiller_json(
            ["reactivate", name],
            lambda _d: self._on_reactivate_done(name),
            lambda e: self._toast(f"Reactivate failed: {e}"),
        )

    def _on_reactivate_done(self, name):
        self._toast(f"Reactivated {name}")
        self._load_installed()
        self._load_dashboard()

    # ── Move ─────────────────────────────────────────────────────────

    def _on_move_clicked(self, btn, skill):
        name = skill["name"]
        current_scope = skill.get("scope", "global")

        if self._agents_cache is not None:
            self._show_move_dialog(name, skill, self._agents_cache)
        else:
            skiller_json(
                ["agents"],
                lambda d: self._show_move_dialog(name, skill, d.get("agents", [])),
                lambda e: self._toast(f"Could not load agents: {e}"),
            )

    def _show_move_dialog(self, name, skill, agents):
        self._agents_cache = agents
        current_scope = skill.get("scope", "global")
        current_agents = skill.get("agents", [])

        dialog = Adw.AlertDialog(
            heading=f"Move {name}",
            body=f"Currently: {current_scope} scope, agents: {', '.join(current_agents)}",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("move", "Move")
        dialog.set_response_appearance("move", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("move")

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        content.set_margin_top(8)

        # Scope
        scope_group = Adw.PreferencesGroup(title="New Scope")
        self._move_scope_global = Gtk.CheckButton(label="Global")
        self._move_scope_project = Gtk.CheckButton(label="Project", group=self._move_scope_global)
        if current_scope == "global":
            self._move_scope_global.set_active(True)
        else:
            self._move_scope_project.set_active(True)
        scope_group.add(self._move_scope_global)
        scope_group.add(self._move_scope_project)
        content.append(scope_group)

        # Agents
        agent_group = Adw.PreferencesGroup(title="Target Agents")
        self._move_agent_checks = []
        for agent in agents:
            cb = Gtk.CheckButton(label=agent.get("displayName", agent.get("name", "")))
            cb._agent_name = agent.get("name", "")
            cb.set_active(cb._agent_name in current_agents)
            agent_group.add(cb)
            self._move_agent_checks.append(cb)
        content.append(agent_group)

        dialog.set_extra_child(content)
        dialog.connect("response", self._on_move_confirmed, skill)
        dialog.present(self)

    def _on_move_confirmed(self, dialog, response, skill):
        if response != "move":
            return

        name = skill["name"]
        new_scope = "global" if self._move_scope_global.get_active() else "project"
        selected_agents = [cb._agent_name for cb in self._move_agent_checks if cb.get_active()]

        if not selected_agents:
            self._toast("Select at least one agent")
            return

        self._toast(f"Moving {name}...")
        args = ["move", name, "--scope", new_scope, "--agents", ",".join(selected_agents)]
        skiller_json(
            args,
            lambda _d: self._on_move_done(name),
            lambda e: self._toast(f"Move failed: {e}"),
        )

    def _on_move_done(self, name):
        self._toast(f"Moved {name}")
        self._load_installed()
        self._load_dashboard()

    # ── Update single skill ──────────────────────────────────────────

    def _on_update_single(self, btn, skill):
        name = skill["name"]
        self._toast(f"Updating {name}...")
        skiller_json(
            ["update", name],
            lambda d: self._on_update_result(name, d),
            lambda e: self._toast(f"Update failed: {e}"),
        )

    def _on_update_result(self, name, data):
        if data.get("success"):
            self._toast(f"Updated {name}")
            self._load_installed()
            self._load_dashboard()
        else:
            self._toast(f"Update failed: {data.get('output', 'Unknown error')}")

    # ── Remove ───────────────────────────────────────────────────────

    def _on_remove_clicked(self, btn, skill):
        name = skill["name"]
        dialog = Adw.AlertDialog(
            heading=f"Remove {name}?",
            body="This will permanently uninstall the skill.",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("remove", "Remove")
        dialog.set_response_appearance("remove", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.connect("response", self._on_remove_confirmed, skill)
        dialog.present(self)

    def _on_remove_confirmed(self, dialog, response, skill):
        if response != "remove":
            return
        name = skill["name"]
        self._toast(f"Removing {name}...")
        args = ["remove", name]
        scope = skill.get("scope")
        if scope:
            args += ["--scope", scope]
        skiller_json(args, lambda _d: self._on_remove_done(name), lambda e: self._toast(f"Remove failed: {e}"))

    def _on_remove_done(self, name):
        self._toast(f"Removed {name}")
        self._load_installed()
        self._load_dashboard()

    # ══════════════════════════════════════════════════════════════════
    # BROWSE PAGE
    # ══════════════════════════════════════════════════════════════════

    def _build_browse_page(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

        search_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        search_box.set_margin_top(12)
        search_box.set_margin_start(12)
        search_box.set_margin_end(12)
        search_box.set_margin_bottom(8)

        self._search_entry = Gtk.SearchEntry(placeholder_text="Search skills.sh...", hexpand=True)
        self._search_entry.connect("activate", self._on_search)
        search_box.append(self._search_entry)

        search_btn = Gtk.Button(label="Search")
        search_btn.add_css_class("suggested-action")
        search_btn.connect("clicked", self._on_search)
        search_box.append(search_btn)
        page.append(search_box)

        self._browse_spinner = Gtk.Spinner(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, vexpand=True)
        page.append(self._browse_spinner)

        scroll = Gtk.ScrolledWindow(vexpand=True)
        self._browse_listbox = Gtk.ListBox()
        self._browse_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self._browse_listbox.add_css_class("boxed-list")
        self._browse_listbox.set_margin_top(4)
        self._browse_listbox.set_margin_bottom(12)
        self._browse_listbox.set_margin_start(12)
        self._browse_listbox.set_margin_end(12)
        scroll.set_child(self._browse_listbox)
        self._browse_scroll = scroll
        page.append(scroll)

        self._browse_status = Adw.StatusPage(
            title="Search Skills",
            description="Type a query above to search the skills.sh registry.",
            icon_name="system-search-symbolic",
        )
        page.append(self._browse_status)
        scroll.set_visible(False)

        return page

    def _on_search(self, *_args):
        query = self._search_entry.get_text().strip()
        if not query:
            return

        self._browse_spinner.set_visible(True)
        self._browse_spinner.set_spinning(True)
        self._browse_scroll.set_visible(False)
        self._browse_status.set_visible(False)

        skiller_json(["search", query], self._on_search_results, self._on_search_error)

    def _on_search_results(self, data):
        self._browse_spinner.set_spinning(False)
        self._browse_spinner.set_visible(False)

        results = data.get("results", [])

        while row := self._browse_listbox.get_first_child():
            self._browse_listbox.remove(row)

        if not results:
            self._browse_status.set_title("No Results")
            self._browse_status.set_description("Try a different search query.")
            self._browse_status.set_visible(True)
            return

        self._browse_scroll.set_visible(True)

        for item in results:
            row = Adw.ActionRow()
            row.set_title(GLib.markup_escape_text(item.get("name", "")))
            subtitle = item.get("description") or item.get("source", "")
            if subtitle:
                row.set_subtitle(GLib.markup_escape_text(subtitle[:120]))

            install_btn = Gtk.Button(label="Install", valign=Gtk.Align.CENTER)
            install_btn.add_css_class("suggested-action")
            install_btn.connect("clicked", self._on_install_clicked, item)
            row.add_suffix(install_btn)
            row.set_activatable_widget(install_btn)

            self._browse_listbox.append(row)

    def _on_search_error(self, msg):
        self._browse_spinner.set_spinning(False)
        self._browse_spinner.set_visible(False)
        self._browse_status.set_title("Search Failed")
        self._browse_status.set_description(msg)
        self._browse_status.set_visible(True)

    # ── Install dialog ───────────────────────────────────────────────

    def _on_install_clicked(self, btn, item):
        source = item.get("installSource") or item.get("source", "")
        name = item.get("name", source)

        if not source:
            self._toast("No install source available")
            return

        if self._agents_cache is not None:
            self._show_install_dialog(name, source, self._agents_cache)
        else:
            skiller_json(
                ["agents"],
                lambda d: self._show_install_dialog(name, source, d.get("agents", [])),
                lambda e: self._toast(f"Could not load agents: {e}"),
            )

    def _show_install_dialog(self, name, source, agents):
        self._agents_cache = agents

        dialog = Adw.AlertDialog(
            heading=f"Install {name}",
            body=f"Source: {source}",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("install", "Install")
        dialog.set_response_appearance("install", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("install")

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        content.set_margin_top(8)

        scope_group = Adw.PreferencesGroup(title="Scope")
        self._scope_global = Gtk.CheckButton(label="Global")
        self._scope_project = Gtk.CheckButton(label="Project", group=self._scope_global)
        self._scope_global.set_active(True)
        scope_group.add(self._scope_global)
        scope_group.add(self._scope_project)
        content.append(scope_group)

        agent_group = Adw.PreferencesGroup(title="Agents")
        self._agent_checks = []
        for agent in agents:
            cb = Gtk.CheckButton(label=agent.get("displayName", agent.get("name", "")))
            cb._agent_name = agent.get("name", "")
            cb.set_active(True)
            agent_group.add(cb)
            self._agent_checks.append(cb)
        content.append(agent_group)

        dialog.set_extra_child(content)
        dialog.connect("response", self._on_install_confirmed, source)
        dialog.present(self)

    def _on_install_confirmed(self, dialog, response, source):
        if response != "install":
            return

        scope = "global" if self._scope_global.get_active() else "project"
        selected_agents = [cb._agent_name for cb in self._agent_checks if cb.get_active()]

        self._toast(f"Installing {source}...")

        args = ["install", source, "--scope", scope]
        if selected_agents:
            args += ["--agents", ",".join(selected_agents)]

        skiller_json(
            args,
            lambda _d: self._on_install_done(source),
            lambda e: self._toast(f"Install failed: {e}"),
        )

    def _on_install_done(self, source):
        self._toast(f"Installed {source}")
        self._load_installed()
        self._load_dashboard()

    # ══════════════════════════════════════════════════════════════════
    # DASHBOARD PAGE
    # ══════════════════════════════════════════════════════════════════

    def _build_dashboard_page(self):
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

        self._dashboard_spinner = Gtk.Spinner(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, vexpand=True)
        page.append(self._dashboard_spinner)

        scroll = Gtk.ScrolledWindow(vexpand=True)
        self._dashboard_content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._dashboard_content.set_margin_top(12)
        self._dashboard_content.set_margin_bottom(12)
        self._dashboard_content.set_margin_start(12)
        self._dashboard_content.set_margin_end(12)
        scroll.set_child(self._dashboard_content)
        self._dashboard_scroll = scroll
        page.append(scroll)
        scroll.set_visible(False)

        return page

    def _load_dashboard(self):
        self._dashboard_spinner.set_visible(True)
        self._dashboard_spinner.set_spinning(True)
        self._dashboard_scroll.set_visible(False)

        skiller_json(["dashboard"], self._on_dashboard_loaded, self._on_dashboard_error)

    def _on_dashboard_loaded(self, data):
        self._dashboard_spinner.set_spinning(False)
        self._dashboard_spinner.set_visible(False)
        self._dashboard_scroll.set_visible(True)

        # Clear
        while child := self._dashboard_content.get_first_child():
            self._dashboard_content.remove(child)

        # Overview group
        overview = Adw.PreferencesGroup(title="Overview")

        total_row = Adw.ActionRow(title="Total Skills", subtitle=str(data.get("totalSkills", 0)))
        overview.add(total_row)

        global_row = Adw.ActionRow(title="Global Skills", subtitle=str(data.get("globalSkills", 0)))
        overview.add(global_row)

        project_row = Adw.ActionRow(title="Project Skills", subtitle=str(data.get("projectSkills", 0)))
        overview.add(project_row)

        disabled_row = Adw.ActionRow(title="Deactivated", subtitle=str(data.get("disabledCount", 0)))
        overview.add(disabled_row)

        lock_row = Adw.ActionRow(title="Lock File Entries", subtitle=str(data.get("lockEntries", 0)))
        overview.add(lock_row)

        self._dashboard_content.append(overview)

        # Agents group
        agents = data.get("agents", [])
        if agents:
            agents_group = Adw.PreferencesGroup(title="Detected Agents")
            for agent in agents:
                total = agent.get("globalCount", 0) + agent.get("projectCount", 0)
                parts = []
                if agent.get("globalCount", 0):
                    parts.append(f"{agent['globalCount']} global")
                if agent.get("projectCount", 0):
                    parts.append(f"{agent['projectCount']} project")
                subtitle = ", ".join(parts) if parts else "no skills"

                row = Adw.ActionRow(
                    title=GLib.markup_escape_text(agent.get("displayName", agent.get("name", ""))),
                    subtitle=subtitle,
                )
                agents_group.add(row)
            self._dashboard_content.append(agents_group)

        # Recent activity
        recent = data.get("recentActivity", [])
        if recent:
            recent_group = Adw.PreferencesGroup(title="Recent Activity")
            for item in recent:
                date_str = item.get("updatedAt", "").split("T")[0]
                row = Adw.ActionRow(
                    title=GLib.markup_escape_text(item.get("name", "")),
                    subtitle=f"{item.get('source', '')} \u2014 {date_str}",
                )
                recent_group.add(row)
            self._dashboard_content.append(recent_group)

    def _on_dashboard_error(self, msg):
        self._dashboard_spinner.set_spinning(False)
        self._dashboard_spinner.set_visible(False)
        self._toast(f"Dashboard error: {msg}")

    # ══════════════════════════════════════════════════════════════════
    # MENU ACTIONS
    # ══════════════════════════════════════════════════════════════════

    def _on_check_updates(self, action, param):
        self._toast("Checking for updates...")
        skiller_json(
            ["check"],
            self._on_check_result,
            lambda e: self._toast(f"Check failed: {e}"),
        )

    def _on_check_result(self, data):
        if data.get("success"):
            output = data.get("output", "").strip()
            if output:
                self._show_text_dialog("Update Check", output)
            else:
                self._toast("All skills are up to date")
        else:
            self._toast(f"Check failed: {data.get('output', 'Unknown error')}")

    def _on_update_all(self, action, param):
        dialog = Adw.AlertDialog(
            heading="Update All Skills",
            body="This will update all installed skills to their latest versions.",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("update", "Update All")
        dialog.set_response_appearance("update", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("update")
        dialog.connect("response", self._on_update_all_confirmed)
        dialog.present(self)

    def _on_update_all_confirmed(self, dialog, response):
        if response != "update":
            return
        self._toast("Updating all skills...")
        skiller_json(
            ["update"],
            self._on_update_all_result,
            lambda e: self._toast(f"Update failed: {e}"),
        )

    def _on_update_all_result(self, data):
        if data.get("success"):
            self._toast("All skills updated")
            self._load_installed()
            self._load_dashboard()
        else:
            self._toast(f"Update failed: {data.get('output', 'Unknown error')}")

    def _on_system_info(self, action, param):
        skiller_json(
            ["info"],
            self._on_info_loaded,
            lambda e: self._toast(f"Could not load system info: {e}"),
        )

    def _on_info_loaded(self, data):
        lines = [
            f"Node.js: {data.get('nodeVersion', '?')}",
            f"Platform: {data.get('platform', '?')}",
            f"npx: {'available' if data.get('npxAvailable') else 'not found'}",
            f"skills CLI: {data.get('skillsCliVersion') or 'not detected'}",
            "",
            f"Agents dir: {data.get('agentsDir', '?')}",
            f"Skills store: {data.get('skillsStore', '?')}",
            f"Lock file: {'exists' if data.get('lockFileExists') else 'not found'}",
            f"Lock entries: {data.get('lockEntryCount', 0)}",
            "",
            f"Detected agents: {len(data.get('detectedAgents', []))} / {data.get('totalRegisteredAgents', '?')}",
        ]
        for agent in data.get("detectedAgents", []):
            lines.append(f"  {agent['displayName']}: {agent.get('globalSkillsDir', '')}")

        self._show_text_dialog("System Info", "\n".join(lines))

    def _on_about(self, action, param):
        about = Adw.AboutDialog(
            application_name="Skiller",
            application_icon="sh.skills.Skiller",
            version="0.1.0",
            website="https://skills.sh",
            developer_name="skills.sh",
            comments="AI agent skills manager for the skills.sh ecosystem.",
        )
        about.present(self)

    # ══════════════════════════════════════════════════════════════════
    # HELPERS
    # ══════════════════════════════════════════════════════════════════

    def _on_refresh(self, *_args):
        page = self._stack.get_visible_child_name()
        if page == "installed":
            self._load_installed()
        elif page == "browse":
            self._on_search()
        elif page == "dashboard":
            self._load_dashboard()

    def _toast(self, msg):
        toast = Adw.Toast(title=msg, timeout=3)
        self._toast_overlay.add_toast(toast)

    def _show_text_dialog(self, title, text):
        dialog = Adw.AlertDialog(heading=title, body=text)
        dialog.add_response("ok", "OK")
        dialog.set_default_response("ok")
        dialog.present(self)


# ── Main ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app = SkillerApp()
    app.run(sys.argv)
