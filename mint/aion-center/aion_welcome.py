"""Native GTK3 AION Welcome, Model Initializer & Windows Compatibility Center."""

from __future__ import annotations

import json
import shutil
import subprocess
import threading
import urllib.request

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402


class AIONWelcomeWindow(Gtk.Window):
    def __init__(self) -> None:
        super().__init__(title="Welcome to AION OS")
        self.set_default_size(760, 560)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_icon_name("aion-ai-icon")
        self.set_border_width(18)
        self._selected_model = "qwen2.5:0.5b"

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        title = Gtk.Label()
        title.set_markup("<span size='xx-large' weight='bold' foreground='#0FB6A8'>Welcome to AION OS 1.0</span>")
        title.set_halign(Gtk.Align.START)
        box.pack_start(title, False, False, 0)

        subtitle = Gtk.Label(
            label="Linux Mint 22.3 Cinnamon Foundation • Security-Brokered AI • APT + Flathub + Wine"
        )
        subtitle.set_halign(Gtk.Align.START)
        box.pack_start(subtitle, False, False, 0)

        self.hw_label = Gtk.Label(label="Detecting hardware & AI acceleration...")
        self.hw_label.set_halign(Gtk.Align.START)
        self.hw_label.set_line_wrap(True)
        box.pack_start(self.hw_label, False, False, 4)

        btn_row = Gtk.Box(spacing=10)
        actions = [
            ("Open AI Command Center", ["/usr/bin/python3", "/opt/aion/mint/aion-center/aion_center.py"]),
            ("Software Manager", ["mintinstall"]),
            ("System Settings", ["cinnamon-settings"]),
        ]
        if shutil.which("ubiquity") and (subprocess.run(["grep", "-qs", "casper", "/proc/cmdline"], check=False).returncode == 0):
            actions.append(("Install AION OS to Disk", ["ubiquity", "--desktop"]))
        for label, cmd in actions:
            b = Gtk.Button(label=label)
            b.connect("clicked", lambda _w, c=cmd: subprocess.Popen(c))
            btn_row.pack_start(b, True, True, 0)
        box.pack_start(btn_row, False, False, 6)

        model_row = Gtk.Box(spacing=10)
        self.pull_btn = Gtk.Button(label="Download Recommended Local AI Model")
        self.pull_btn.connect("clicked", self._pull_model)
        self.pull_status = Gtk.Label(label="Local Ollama model weights download on demand (offline UI fallback stays active).")
        self.pull_status.set_halign(Gtk.Align.START)
        self.pull_status.set_line_wrap(True)
        model_row.pack_start(self.pull_btn, False, False, 0)
        model_row.pack_start(self.pull_status, True, True, 0)
        box.pack_start(model_row, False, False, 4)

        compat = Gtk.Frame(label="Windows Application Compatibility & Security Guarantees")
        compat_lbl = Gtk.Label(
            label=(
                "• Native Linux Ecosystem: Full Mint Software Manager (APT) + Flathub auto-discovery.\n"
                "• Windows .exe Support (Wine): Compatible installers run via Wine/Bottles guidance.\n"
                "• Full Windows Software: Optional isolated Windows VM via KVM/QEMU (license required).\n"
                "• Kernel & Boot Safety: Broker permanently blocks AI access to /boot, /sys, /proc, EFI, and .ssh."
            )
        )
        compat_lbl.set_padding(10, 10)
        compat_lbl.set_halign(Gtk.Align.START)
        compat.add(compat_lbl)
        box.pack_start(compat, True, True, 4)

        self.add(box)
        self.connect("destroy", Gtk.main_quit)
        threading.Thread(target=self._load_hw, daemon=True).start()

    def _load_hw(self) -> None:
        import time
        for _ in range(25):
            try:
                with urllib.request.urlopen("http://127.0.0.1:8787/api/hardware/status", timeout=2.0) as r:
                    d = json.loads(r.read().decode())
                    cpu = d["profile"]["cpu"]
                    plan = d["telemetry"]["active_plan"]
                    self._selected_model = plan["selected_model"]
                    txt = (
                        f"CPU: {cpu['model']} ({cpu['physical_cores']}c/{cpu['logical_threads']}t) | "
                        f"RAM: {d['profile']['memory']['total_mb']} MB | "
                        f"Recommended Model: {self._selected_model} ({plan['execution_mode'].upper()})"
                    )
                    GLib.idle_add(self.hw_label.set_text, txt)
                    return
            except Exception:
                time.sleep(1.5)
        GLib.idle_add(self.hw_label.set_text, "AION Intelligence Core unavailable on port 8787.")

    def _pull_model(self, _w) -> None:
        self.pull_btn.set_sensitive(False)
        self.pull_status.set_text(f"Downloading {self._selected_model} via local Ollama...")
        def worker() -> None:
            proc = subprocess.run(
                ["/opt/aion/tools/ollama/bin/ollama", "pull", self._selected_model],
                env={"OLLAMA_HOST": "127.0.0.1:11434", "PATH": "/usr/bin:/bin"},
                capture_output=True, text=True, check=False,
            )
            msg = f"Ready: {self._selected_model}" if proc.returncode == 0 else f"Connect to network and retry ({proc.stderr.strip()[:120]})"
            GLib.idle_add(self.pull_status.set_text, msg)
            GLib.idle_add(self.pull_btn.set_sensitive, True)
        threading.Thread(target=worker, daemon=True).start()


if __name__ == "__main__":
    w = AIONWelcomeWindow()
    w.show_all()
    Gtk.main()
