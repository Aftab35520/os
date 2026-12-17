const Applet = imports.ui.applet;
const PopupMenu = imports.ui.popupMenu;
const Util = imports.misc.util;
const GLib = imports.gi.GLib;
const Gio = imports.gi.Gio;

class AIONApplet extends Applet.TextIconApplet {
    constructor(orientation, panelHeight, instanceId) {
        super(orientation, panelHeight, instanceId);
        this.set_applet_icon_symbolic_name("aion-logo-symbolic");
        this.set_applet_label(" AION AI");
        this.set_applet_tooltip("Click for AION AI Command Center & System Controls");

        this.menuManager = new PopupMenu.PopupMenuManager(this);
        this.menu = new Applet.AppletPopupMenu(this, orientation);
        this.menuManager.addMenu(this.menu);

        this._statusItem = new PopupMenu.PopupMenuItem("AI Engine: Starting...", { reactive: false });
        this.menu.addMenuItem(this._statusItem);
        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        let openAI = new PopupMenu.PopupMenuItem("Open AION Command Center");
        openAI.connect("activate", () => Util.spawnCommandLine("/usr/bin/python3 /opt/aion/mint/aion-center/aion_center.py"));
        this.menu.addMenuItem(openAI);

        let openStore = new PopupMenu.PopupMenuItem("Software Manager (APT + Flatpak)");
        openStore.connect("activate", () => Util.spawnCommandLine("mintinstall"));
        this.menu.addMenuItem(openStore);

        let openWelcome = new PopupMenu.PopupMenuItem("AION Welcome & Windows Apps Guide");
        openWelcome.connect("activate", () => Util.spawnCommandLine("/usr/bin/python3 /opt/aion/mint/aion-center/aion_welcome.py"));
        this.menu.addMenuItem(openWelcome);

        this._refreshStatus();
        GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 6, () => {
            this._refreshStatus();
            return true;
        });
    }

    _refreshStatus() {
        try {
            let proc = Gio.Subprocess.new(
                ["curl", "-fsS", "--max-time", "1", "http://127.0.0.1:8787/api/health"],
                Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE
            );
            proc.communicate_utf8_async(null, null, (p, res) => {
                try {
                    let [, stdout] = p.communicate_utf8_finish(res);
                    if (stdout) {
                        let data = JSON.parse(stdout);
                        this._statusItem.label.text = "Model: " + data.active_model + " (" + data.execution_mode.toUpperCase() + ")";
                        this.set_applet_label(" AION • " + data.execution_mode.toUpperCase());
                        return;
                    }
                } catch (e) {}
                this._statusItem.label.text = "AION Core starting...";
            });
        } catch (e) {
            this._statusItem.label.text = "AION Core starting...";
        }
    }

    on_applet_clicked() {
        this._refreshStatus();
        this.menu.toggle();
    }
}

function main(metadata, orientation, panelHeight, instanceId) {
    return new AIONApplet(orientation, panelHeight, instanceId);
}
