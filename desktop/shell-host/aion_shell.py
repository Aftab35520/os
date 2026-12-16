"""Native GTK4 + WebKitGTK 6.0 fullscreen desktop shell window for AION OS."""

from __future__ import annotations

import os
import threading
import time
import urllib.request

# Ensure fast, crisp rendering in VirtualBox/QEMU software DRM environments
if not os.path.exists("/dev/dri/renderD128"):
    os.environ.setdefault("WEBKIT_DISABLE_DMABUF_RENDERER", "1")
    os.environ.setdefault("GSK_RENDERER", "cairo")
    os.environ.setdefault("LIBGL_ALWAYS_SOFTWARE", "1")
os.environ.setdefault("GDK_BACKEND", "wayland,x11")

import gi
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
gi.require_version("WebKit", "6.0")
from gi.repository import Gdk, GLib, Gtk, WebKit  # noqa: E402

AION_URL = os.environ.get("AION_SHELL_URL", "http://127.0.0.1:8787/")
HEALTH_URL = AION_URL.rstrip("/") + "/api/health"


class AIONShellApp(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(application_id="org.aion.DesktopShell")
        self.webview: WebKit.WebView | None = None

    def do_activate(self) -> None:
        win = Gtk.ApplicationWindow(application=self)
        win.set_title("AION OS Desktop")
        win.set_decorated(False)

        css = Gtk.CssProvider()
        css.load_from_data(b"window { background-color: #0d1321; }")
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        self.webview = WebKit.WebView()
        settings = self.webview.get_settings()
        settings.set_enable_javascript(True)
        settings.set_javascript_can_access_clipboard(True)
        self.webview.set_hexpand(True)
        self.webview.set_vexpand(True)
        self.webview.load_html(
            "<html><body style='margin:0;background:#0d1321;color:#f1f5f9;"
            "font-family:sans-serif;display:grid;place-items:center;height:100vh'>"
            "<div style='text-align:center'><h2>AION OS</h2>"
            "<p style='color:#94a3b8'>Starting AI Intelligence Layer...</p></div></body></html>",
            "http://127.0.0.1:8787/",
        )

        win.set_child(self.webview)
        win.fullscreen()
        win.present()

        threading.Thread(target=self._wait_and_load, daemon=True).start()

    def _wait_and_load(self) -> None:
        deadline = time.time() + 45.0
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(HEALTH_URL, timeout=1.5) as resp:
                    if resp.status == 200:
                        break
            except Exception:
                time.sleep(0.5)
        GLib.idle_add(self._load_main)

    def _load_main(self) -> bool:
        if self.webview is not None:
            self.webview.load_uri(AION_URL)
        return False


def main() -> None:
    app = AIONShellApp()
    app.run([])


if __name__ == "__main__":
    main()
