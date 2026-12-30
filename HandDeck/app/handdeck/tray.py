"""The HandDeck icon next to the clock (Windows notification area).

It shows that HandDeck is running and what it is doing (hover over it), and its right-click menu has
Restart, Stop, Open HandDeck folder, Customize HandDeck ... (the key editor in a window), Import Stream Deck
profile ..., Show the panel on the desktop, Connect a phone or tablet ..., Save the last 2 minutes for a bug report
(BLACK BOX), Check for updates (or Install x.y.z) and Support HandDeck - Buy Me a Coffee.
HandDeck works the same without it: if the icon can't be made, it is simply not there.
"""
import os
import threading
import time

BMC_URL = "https://buymeacoffee.com/shogy_hr"


class Tray:
    def __init__(self, version, home, log, upd):
        self.version, self.home, self.log, self.upd = version, home, log, upd
        self.status = "starting"
        self.icon = None
        # what the menu does; main() points these at the running HandDeck once SteamVR is connected
        self.restart = lambda: None
        self.stop = lambda: os._exit(0)
        self.leave_for_update = lambda: os._exit(0)
        self.import_profile = lambda path: None     # main() sets it: the chosen file becomes HandDeck's pages
        self.customize = lambda: None               # main() sets it: opens the editor window (CUSTOMIZE HANDDECK)
        self.save_blackbox = lambda: None           # main() sets it: BLACK BOX, the last 2 minutes to a file
        self.show_desktop = lambda: None            # main() sets it: the panel on the desktop (show / hide)
        self.connect_phone = lambda: None           # main() sets it: the QR code for a phone or a tablet
        self.win_start = lambda: False              # main() sets it: START WITH WINDOWS is on now
        self.toggle_win_start = lambda: None        # main() sets it: turns START WITH WINDOWS on or off

    # --- icon ------------------------------------------------------------------------------------
    def start(self):
        try:
            import pystray
            from PIL import Image
        except Exception as e:
            self.log("no tray icon (%r)" % e)
            return False
        try:
            img = Image.open(os.path.join(self.home, "handdeck.ico"))
            if (32, 32) in img.ico.sizes():
                img.size = (32, 32)
            img = img.convert("RGBA")
        except Exception:
            img = Image.new("RGBA", (32, 32), (88, 237, 212, 255))
        M, I = pystray.Menu, pystray.MenuItem
        menu = M(
            I(lambda item: "HandDeck %s: %s" % (self.version, self.status), None, enabled=False),
            M.SEPARATOR,
            I("Restart HandDeck", self._do(lambda: self.restart())),
            I("Stop HandDeck", self._do(lambda: self.stop())),
            I("Open HandDeck folder", self._do(lambda: os.startfile(self.home))),
            I("Customize HandDeck ...", self._do(lambda: self.customize())),
            I("Import Stream Deck profile ...", self._do(self._import)),
            I("Show the panel on the desktop", self._do(lambda: self.show_desktop())),
            I("Connect a phone or tablet ...", self._do(lambda: self.connect_phone())),
            I("Start with Windows", self._do(lambda: self.toggle_win_start()), checked=lambda item: bool(self.win_start())),
            I("Save the last 2 minutes for a bug report", self._do(lambda: self.save_blackbox())),
            M.SEPARATOR,
            I(lambda item: self._update_text(), self._do(self._update_action)),
            M.SEPARATOR,
            I("Support HandDeck - Buy Me a Coffee", self._do(lambda: os.startfile(BMC_URL))),
        )
        self.icon = pystray.Icon("ShoGy-HandDeck", img, self._title(), menu)
        threading.Thread(target=self.icon.run, name="tray", daemon=True).start()
        self.log("tray icon shown (next to the clock)")
        return True

    def _do(self, fn):
        def run(icon, item):
            try:
                fn()
            except Exception as e:
                self.log("tray: %r" % e)
        return run

    def _title(self):
        return ("HandDeck %s - %s" % (self.version, self.status))[:127]

    def set_status(self, text):
        if text == self.status:
            return
        self.status = text
        if self.icon:
            try:
                self.icon.title = self._title()
                self.icon.update_menu()
            except Exception:
                pass

    def notify(self, text):
        if self.icon:
            try:
                self.icon.notify(text, "HandDeck")
            except Exception:
                pass

    def close(self):
        if self.icon:
            try:
                self.icon.visible = False
                self.icon.stop()
            except Exception:
                pass

    # --- import a Stream Deck profile -------------------------------------------------------------
    def _import(self):
        if getattr(self, "_picking", False):
            return
        self._picking = True
        threading.Thread(target=self._import_run, name="import", daemon=True).start()

    def _import_run(self):
        try:
            from . import filedialog
            start = os.path.join(os.path.expanduser("~"), "Downloads")
            path = filedialog.pick_file("Import a Stream Deck profile into HandDeck",
                                        [("Stream Deck profile or HandDeck deck (*.streamDeckProfile; *.json)",
                                          "*.streamDeckProfile;*.json"), ("All files", "*.*")], start)
            if path:
                self.log("import: %s chosen" % os.path.basename(path))       # the name only (no user folder in the log)
                self.import_profile(path)
        except Exception as e:
            self.log("import: %r" % e)
        finally:
            self._picking = False

    # --- updates -------------------------------------------------------------------------------
    def _update_text(self):
        u = self.upd
        if u.state == "available":
            if not u.can_install():
                return "HandDeck %s is out (shogy-hr.com/handdeck)" % u.info["version"]
            return ("Install HandDeck %s" % u.info["version"]) + ("" if u.installed() else " (setup)")
        if u.state == "checking":
            return "Checking for updates ..."
        if u.state in ("downloading", "starting"):
            return "Installing the update ..."
        return "Check for updates"

    def _update_action(self):
        u = self.upd
        if u.state == "available":
            if u.can_install():
                self.log("update to %s chosen from the tray icon" % u.info["version"])
                self.notify("Downloading HandDeck %s ..." % u.info["version"])
                u.install(self.leave_for_update)
            else:
                os.startfile("https://shogy-hr.com/handdeck")
            return
        if u.state in ("checking", "downloading", "starting"):
            return
        u.on = True
        u.check()
        threading.Thread(target=self._report_check, daemon=True).start()

    def _report_check(self):
        for _ in range(60):
            time.sleep(0.5)
            u = self.upd
            if u.state == "latest":
                self.notify("HandDeck %s is up to date." % self.version)
                break
            if u.state == "available":
                u.news = False        # said here, not again on the panel
                self.notify("HandDeck %s is out. Right-click the icon > Install HandDeck %s"
                            % (u.info["version"], u.info["version"]) if u.can_install() else
                            "HandDeck %s is out: shogy-hr.com/handdeck" % u.info["version"])
                break
            if u.state == "failed":
                self.notify("Could not check for updates (no internet?).")
                break
        try:
            self.icon.update_menu()
        except Exception:
            pass
