"""GTK frontend: debounced live results and a single toggleable window."""

from concurrent.futures import ThreadPoolExecutor
import fcntl
import os
from pathlib import Path
import re
import shlex
import socket
import subprocess
import sys
import threading
import time

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gdk, Gio, GLib, Gtk, GtkLayerShell

import wofi_engine as engine


def launch_application(app, context):
    if not isinstance(app, Gio.DesktopAppInfo) or not app.get_boolean("Terminal"):
        return app.launch([], context)

    terminal = shlex.split(os.environ.get("TERMINAL") or "kitty")
    if not terminal:
        raise ValueError("TERMINAL must name a terminal executable")
    entry = "Desktop Entry"
    keyfile = GLib.KeyFile()
    filename = app.get_filename()
    keyfile.load_from_file(filename, GLib.KeyFileFlags.KEEP_TRANSLATIONS)
    command = keyfile.get_string(entry, "Exec")
    # An in-memory desktop entry has no filename for Gio's %k expansion.
    original_file = GLib.shell_quote(filename.replace("%", "%%"))
    command = re.sub(r"%[%k]", lambda match: original_file if match[0] == "%k" else "%%", command)
    prefix = " ".join(GLib.shell_quote(arg.replace("%", "%%")) for arg in [*terminal, "-e"])
    # Gio's terminal fallback ignores TERMINAL and can choose Konsole before Kitty.
    # Keep Gio's Exec field-code parsing and Path handling, but select the terminal ourselves.
    keyfile.set_string(entry, "Exec", f"{prefix} {command}")
    keyfile.set_boolean(entry, "Terminal", False)
    keyfile.set_boolean(entry, "DBusActivatable", False)
    return Gio.DesktopAppInfo.new_from_keyfile(keyfile).launch([], context)


class Launcher:
    def __init__(self, *, normal_window=False, refresh=True):
        self.closed = False
        self.generation = 0
        self.pending = None
        self.mode = "main"
        self.history = []
        self.rate_job = None
        self.repo_job = None
        self.repos_refreshed = False
        self.lifetime_cancelled = threading.Event()
        self.cancelled = threading.Event()
        self.pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="launcher")
        self.apps = {app.get_id(): app for app in Gio.AppInfo.get_all()
                     if app.get_id() and app.should_show()}
        applications = sorted(((key, app.get_display_name(), app.get_description() or "")
                               for key, app in self.apps.items()), key=lambda row: row[1].casefold())
        self.search = engine.SearchEngine(applications)
        self.window = Gtk.Window(title="Launcher")
        self.window.set_default_size(600, 500)
        self.window.set_resizable(False)
        self.window.set_decorated(False)
        self.window.set_position(Gtk.WindowPosition.CENTER)
        self.window.connect("destroy", self.close)
        self.window.connect("key-press-event", self.key_press)
        if not normal_window and GtkLayerShell.is_supported():
            GtkLayerShell.init_for_window(self.window)
            GtkLayerShell.set_namespace(self.window, "wofi")
            GtkLayerShell.set_layer(self.window, GtkLayerShell.Layer.OVERLAY)
            GtkLayerShell.set_keyboard_mode(self.window, GtkLayerShell.KeyboardMode.EXCLUSIVE)
            display = Gdk.Display.get_default()
            if display.get_n_monitors():
                position = display.get_default_seat().get_pointer().get_position()
                GtkLayerShell.set_monitor(self.window, display.get_monitor_at_point(position.x, position.y))
        provider = Gtk.CssProvider()
        provider.load_from_path(str(engine.CONFIG / "menu.css"))
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        extra = Gtk.CssProvider()
        extra.load_from_data(b"#launcher-status { color: #cdd6f4; padding: 6px 16px; } #entry label:not(.secondary-detail) { color: #cdd6f4; } #entry:selected label:not(.secondary-detail) { color: #1e1e2e; } #entry { padding: 6px; }")
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), extra,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        outer.set_name("outer-box")
        self.window.add(outer)
        self.entry = Gtk.Entry()
        self.entry.set_name("input")
        self.entry.set_placeholder_text("Search applications…")
        self.entry.connect("changed", self.changed)
        self.entry.connect("activate", self.activate_selected)
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.back = Gtk.Button(label="← Back")
        self.back.set_name("launcher-back")
        self.back.set_valign(Gtk.Align.CENTER)
        self.back.set_no_show_all(True)
        self.back.connect("clicked", lambda _: self.go_back())
        header.pack_start(self.back, False, False, 8)
        header.pack_start(self.entry, True, True, 0)
        outer.pack_start(header, False, False, 0)
        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_name("scroll")
        self.scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        outer.pack_start(self.scroll, True, True, 0)
        self.results = Gtk.ListBox()
        self.results.set_name("inner-box")
        self.results.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.results.connect("row-activated", lambda _, row: self.activate(row.suggestion))
        self.scroll.add(self.results)
        self.status = Gtk.Label(label="Enter launches/opens submenu · Tab completes · Esc closes")
        self.status.set_name("launcher-status")
        self.status.set_xalign(0)
        outer.pack_end(self.status, False, False, 0)
        self.render(self.search.suggestions(""))
        self.window.show_all()
        self.entry.grab_focus()
        if refresh:
            self.request_rate_refresh()
            self.pool.submit(self.refresh_files)

    def request_rate_refresh(self, *, force=False):
        if self.closed or self.rate_job is not None:
            return
        if force:
            self.set_status("Refreshing currency rates…")
        self.rate_job = self.pool.submit(self.search.refresh_rates, force)
        self.rate_job.add_done_callback(lambda job: GLib.idle_add(self.rates_received, job))

    def rates_received(self, job):
        self.rate_job = None
        if self.closed:
            return False
        try:
            job.result()
            self.set_status("Enter opens/copies · Tab completes · Esc goes back" if self.mode != "main"
                            else "Enter launches/opens submenu · Tab completes · Esc closes")
            if self.search.rate_status == "offline cache":
                self.set_status("Offline · using cached rates; connect and press Enter/Tab to retry missing rates")
        except Exception as error:
            self.search.rate_status = "offline cache" if self.search.rates else ""
            self.set_status(str(error))
        self.resubmit()
        return False

    def refresh_files(self):
        try:
            # Startup performs the full refresh; refresh an old index on launch
            # too so a machine kept running for days sees newly created files.
            if not engine.index_is_current() or time.time() - engine.FILE_INDEX.stat().st_mtime > 300:
                engine.refresh_file_index()
        except Exception as error:
            GLib.idle_add(self.set_status, str(error))
        GLib.idle_add(self.resubmit)

    def request_repo_refresh(self):
        if self.closed or self.repo_job is not None or self.repos_refreshed:
            return
        self.search.repos_loading = True
        self.repo_job = self.pool.submit(engine.discover_repositories, self.lifetime_cancelled)
        self.repo_job.add_done_callback(lambda job: GLib.idle_add(self.repos_received, job))

    def repos_received(self, job):
        self.repo_job = None
        if self.closed:
            return False
        self.search.repos_loading = False
        self.repos_refreshed = True
        try:
            paths = job.result()
            if paths is not None:
                self.search.repositories = paths
        except Exception as error:
            self.search.repo_error = str(error)
        if self.mode == "repos":
            self.resubmit()
        return False

    def set_status(self, text):
        if not self.closed:
            self.status.set_text(text)
        return False

    def resubmit(self):
        if not self.closed:
            self.changed(self.entry)
        return False

    def changed(self, entry):
        if self.closed:
            return
        self.generation += 1
        self.cancelled.set()
        self.cancelled = threading.Event()
        if self.pending:
            GLib.source_remove(self.pending)
        # Clear old actions immediately: Enter must never copy/open a result
        # from an earlier expression while the new worker is still running.
        self.render([engine.Suggestion("message", "Updating suggestions…")])
        self.pending = GLib.timeout_add(100, self.submit, entry.get_text(), self.generation, self.cancelled, self.mode)

    def submit(self, text, generation, cancelled, mode):
        self.pending = None
        if not self.closed:
            future = self.pool.submit(self.search.suggestions, text, cancelled, mode)
            future.add_done_callback(lambda job: GLib.idle_add(self.receive, job, generation))
        return False

    def receive(self, future, generation):
        if self.closed or generation != self.generation:
            return False
        try:
            rows = future.result()
        except Exception as error:
            rows = [engine.Suggestion("message", "Search unavailable", str(error))]
        self.render(rows or [engine.Suggestion("message", "No fuzzy matches")])
        return False

    def render(self, suggestions):
        for row in self.results.get_children():
            self.results.remove(row)
        for suggestion in suggestions:
            row = Gtk.ListBoxRow()
            row.set_name("entry")
            row.suggestion = suggestion
            row.set_activatable(suggestion.kind != "message")
            row.set_selectable(suggestion.kind != "message")
            box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            if suggestion.kind == "app" and self.apps[suggestion.value].get_icon():
                icon = Gtk.Image.new_from_gicon(self.apps[suggestion.value].get_icon(), Gtk.IconSize.DIALOG)
                icon.set_pixel_size(32)
                icon.set_name("img")
                box.pack_start(icon, False, False, 0)
            labels = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            for index, text in enumerate((suggestion.title, suggestion.detail)):
                if not text:
                    continue
                # Filename labels are plain text, never markup or executable input.
                label = Gtk.Label(label=text.encode("utf-8", errors="replace").decode("utf-8"))
                label.set_name("text")
                if index == 1 and (suggestion.kind in ("app", "repo", "path", "action")
                                   or self.mode == "conversions" or self.mode.startswith("convert:")):
                    label.get_style_context().add_class("secondary-detail")
                    label.set_tooltip_text(text)
                label.set_xalign(0)
                label.set_ellipsize(3)
                labels.pack_start(label, False, False, 0)
            box.pack_start(labels, True, True, 0)
            row.add(box)
            self.results.add(row)
        self.results.show_all()
        self.scroll.get_vadjustment().set_value(0)
        children = self.results.get_children()
        first = next((row for row in children if row.get_selectable()), None)
        if first:
            self.results.select_row(first)

    def activate_selected(self, _entry=None):
        row = self.results.get_selected_row()
        if row:
            self.activate(row.suggestion)

    def activate(self, suggestion):
        if suggestion.kind == "submenu":
            self.switch_mode(suggestion.value, text=suggestion.completion)
            return
        if suggestion.kind == "source":
            self.switch_mode(suggestion.value, text=suggestion.completion)
            return
        if suggestion.kind == "refresh":
            self.entry.set_text(suggestion.completion)
            self.entry.set_position(-1)
            self.changed(self.entry)
            self.request_rate_refresh(force=True)
            return
        if suggestion.kind == "complete":
            self.entry.set_text(suggestion.completion)
            self.entry.set_position(-1)
            return
        if suggestion.kind == "message":
            return
        try:
            if suggestion.kind in ("copy", "clipboard"):
                value = engine.clipboard_text(suggestion.value) if suggestion.kind == "clipboard" else suggestion.value
                subprocess.run(["wl-copy", "--type", "text/plain"], input=value,
                               text=True, check=True, timeout=3)
            elif suggestion.kind == "app":
                launch_application(self.apps[suggestion.value], Gdk.Display.get_default().get_app_launch_context())
            elif suggestion.kind == "path":
                if not Path(suggestion.value).exists():
                    raise ValueError("This path no longer exists; reopen to refresh suggestions")
                subprocess.Popen(["dolphin" if Path(suggestion.value).is_dir() else "xdg-open", suggestion.value])
            elif suggestion.kind == "web":
                engine.web_search(suggestion.value)
            elif suggestion.kind == "repo":
                path = Path(suggestion.value)
                if not path.is_dir() or not (path / ".git").exists():
                    raise ValueError("This repository no longer exists; reopen to refresh")
                subprocess.Popen(["kitty", "--working-directory", str(path), "-e", "nvim", "."])
            elif suggestion.kind == "action":
                subprocess.Popen([sys.executable, str(Path(__file__).with_name("wofi_launcher.py")),
                                  "--quick-action", suggestion.value], start_new_session=True)
            if suggestion.kind in ("path", "repo"):
                try:
                    engine.record_path_use(suggestion.value)
                except OSError as error:
                    print(f"Launcher path history: {error}", file=sys.stderr)
            self.close()
        except Exception as error:
            self.set_status(str(error))

    def switch_mode(self, mode, *, text="", remember=True):
        if remember and mode != self.mode:
            self.history.append((self.mode, self.entry.get_text()))
            if mode != "main":
                try:
                    engine.record_submenu_use(mode)
                except OSError as error:
                    print(f"Launcher submenu order: {error}", file=sys.stderr)
        self.mode = mode
        placeholders = {
            "main": "Search applications…",
            "files": "Files and directories: type a fuzzy name…",
            "web": "Search the web…",
            "conversions": "Search all conversions, or choose a category…",
            "calculator": "Calculate: 6*10 · sqrt(81)…",
            "clipboard": "Search clipboard history…",
            "repos": "Search repositories…",
            "quick-actions": "Search all quick actions, or choose a type…",
        }
        if mode.startswith("convert:"):
            title, _ = engine.CONVERSION_CATEGORIES[mode.split(":", 1)[1]]
            self.entry.set_placeholder_text(f"{title}: select a source, or type an amount and unit…")
        elif mode.startswith("quick:"):
            title, _ = engine.QUICK_ACTION_CATEGORIES[mode.split(":", 1)[1]]
            self.entry.set_placeholder_text(f"{title}: search actions…")
        else:
            self.entry.set_placeholder_text(placeholders[mode])
        self.back.set_label("← Conversions" if mode.startswith("convert:") else
                            "← Quick Actions" if mode.startswith("quick:") else "← Back")
        self.back.set_visible(mode != "main")
        self.status.set_text("Enter launches/opens submenu · Tab completes · Esc closes" if mode == "main"
                             else "Enter opens/copies · Tab completes · Esc goes back")
        # set_text need not emit changed when both old and new text are empty.
        self.entry.handler_block_by_func(self.changed)
        self.entry.set_text(text)
        self.entry.handler_unblock_by_func(self.changed)
        self.changed(self.entry)
        self.entry.set_position(-1)
        self.entry.grab_focus()
        if mode == "repos":
            self.request_repo_refresh()

    def go_back(self):
        mode, text = self.history.pop() if self.history else ("main", "")
        self.switch_mode(mode, text=text, remember=False)

    def key_press(self, _, event):
        if event.keyval == Gdk.KEY_Escape:
            if self.mode != "main":
                self.go_back()
            else:
                self.close()
            return True
        if event.keyval in (Gdk.KEY_Up, Gdk.KEY_Down):
            rows = [row for row in self.results.get_children() if row.get_selectable()]
            if rows:
                current = self.results.get_selected_row()
                index = rows.index(current) if current in rows else -1
                index = (index + (1 if event.keyval == Gdk.KEY_Down else -1)) % len(rows)
                self.results.select_row(rows[index])
                allocation = rows[index].get_allocation()
                adjustment = self.scroll.get_vadjustment()
                visible_top = adjustment.get_value()
                page = adjustment.get_page_size()
                center = allocation.y + allocation.height / 2
                middle = visible_top + page / 2
                down = event.keyval == Gdk.KEY_Down
                # Keep the first half stationary, then follow the selection
                # at the middle. Also reveal it when navigation wraps around.
                if (down and center > middle or not down and center < middle
                        or allocation.y < visible_top
                        or allocation.y + allocation.height > visible_top + page):
                    maximum = max(adjustment.get_lower(), adjustment.get_upper() - page)
                    adjustment.set_value(max(adjustment.get_lower(), min(center - page / 2, maximum)))
            return True
        if event.keyval == Gdk.KEY_Tab:
            row = self.results.get_selected_row()
            if row and row.suggestion.kind in ("submenu", "source", "refresh"):
                self.activate(row.suggestion)
            elif row and row.suggestion.completion:
                self.entry.set_text(row.suggestion.completion)
                self.entry.set_position(-1)
            return True
        return False

    def close(self, *_):
        if self.closed:
            return
        self.closed = True
        self.lifetime_cancelled.set()
        self.cancelled.set()
        if self.pending:
            GLib.source_remove(self.pending)
            self.pending = None
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.window.destroy()
        if Gtk.main_level():
            Gtk.main_quit()


def run(*, normal_window=False):
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR", engine.CACHE))
    runtime.mkdir(parents=True, exist_ok=True)
    lock = (runtime / "wofi-launcher.lock").open("a+")
    address = str(runtime / "wofi-launcher.socket")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        # A second Super+Space toggles the existing window, without targeting
        # unrelated Python processes or risking a reused PID.
        for _ in range(10):
            try:
                with socket.socket(socket.AF_UNIX) as client:
                    client.settimeout(0.1)
                    client.connect(address)
                    client.sendall(b"close")
                return 0
            except OSError:
                time.sleep(0.05)
        return 0
    server = socket.socket(socket.AF_UNIX)
    try:
        Path(address).unlink(missing_ok=True)
        server.bind(address)
        os.chmod(address, 0o600)
        server.listen(2)
        server.setblocking(False)
        launcher = Launcher(normal_window=normal_window)

        def close_request(_fd, _condition):
            try:
                client, _ = server.accept()
                client.close()
                launcher.close()
            except BlockingIOError:
                pass
            return True

        watch = GLib.io_add_watch(server.fileno(), GLib.IO_IN, close_request)
        try:
            Gtk.main()
        finally:
            GLib.source_remove(watch)
            launcher.close()
    finally:
        server.close()
        Path(address).unlink(missing_ok=True)
        lock.close()
    return 0
