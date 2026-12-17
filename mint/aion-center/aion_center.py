"""Native GTK3 + WebKit2 AION Command Center window integrated with Linux Mint Cinnamon."""

from __future__ import annotations

import os
import sys
import threading
import time
import urllib.parse
import urllib.request

# WebKitGTK 2.52 DMABUF/accelerated compositing frequently renders blank on QEMU virtio-vga,
# VirtualBox, and mixed Mesa setups. Disable DMABUF & compositing by default unless opted in.
if os.environ.get("AION_WEBKIT_HW") != "1":
    os.environ.setdefault("WEBKIT_DISABLE_DMABUF_RENDERER", "1")
    os.environ.setdefault("WEBKIT_DISABLE_COMPOSITING_MODE", "1")
    os.environ.setdefault("GDK_GL", "disable")

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, GLib, Gtk, WebKit2  # noqa: E402

BASE_URL = "http://127.0.0.1:8787/?mode=center"
HEALTH_URL = "http://127.0.0.1:8787/api/health"


class AIONCenterWindow(Gtk.Window):
    def __init__(self, initial_prompt: str | None = None) -> None:
        super().__init__(title="AION AI Command Center")
        self.set_default_size(1080, 700)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_icon_name("aion-ai-icon")

        # Match dark #101820 window background before WebKit paints
        rgba = Gdk.RGBA()
        rgba.parse("#101820")
        self.override_background_color(Gtk.StateFlags.NORMAL, rgba)

        target_url = BASE_URL
        if initial_prompt:
            target_url += "&prompt=" + urllib.parse.quote(initial_prompt)
        self.target_url = target_url

        self.webview = WebKit2.WebView()
        self.webview.set_background_color(rgba)
        settings = self.webview.get_settings()
        settings.set_enable_javascript(True)
        try:
            settings.set_hardware_acceleration_policy(WebKit2.HardwareAccelerationPolicy.NEVER)
        except Exception:
            pass
        self.webview.load_html(
            "<html><body style='margin:0;background:#101820;color:#E8F0F2;"
            "font-family:sans-serif;display:grid;place-items:center;height:100vh'>"
            "<div style='text-align:center'><h2 style='color:#0FB6A8'>AION AI</h2>"
            "<p style='color:#8B9BA8'>Connecting to AION Intelligence Engine...</p></div></body></html>",
            "http://127.0.0.1:8787/",
        )
        self.add(self.webview)
        self.connect("destroy", Gtk.main_quit)
        threading.Thread(target=self._wait_and_load, daemon=True).start()

    def _wait_and_load(self) -> None:
        for _ in range(40):
            try:
                with urllib.request.urlopen(HEALTH_URL, timeout=1.0) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.5)
        GLib.idle_add(self._open_uri)

    def _open_uri(self) -> bool:
        self.webview.load_uri(self.target_url)
        return False


def main() -> None:
    prompt = None
    if "--ask" in sys.argv:
        idx = sys.argv.index("--ask")
        if idx + 1 < len(sys.argv):
            prompt = sys.argv[idx + 1]
    win = AIONCenterWindow(initial_prompt=prompt)
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
