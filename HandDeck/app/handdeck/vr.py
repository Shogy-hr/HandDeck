"""SteamVR side: the panel overlay, a fingertip marker, and finger "pokes" on the panel.

The fingertip comes from SteamVR's skeletal input (the same API the Steam Frame uses for hand and
finger tracking). If a hand has no skeleton, the hand's own pose plus a fixed offset stands in.
"""
import collections
import ctypes
import json
import math
import os
import sys
import time

import numpy as np
import openvr

from handdeck import handpic

INDEX_TIP = 10          # HandSkeletonBone: eBone_IndexFinger4
INDEX_MID = 8           # eBone_IndexFinger2 (the middle joint): with the tip it gives the finger's direction
THUMB_TIP = 5           # eBone_Thumb3
FINGER_TIPS4 = (10, 15, 20, 25)   # index, middle, ring and little fingertips (eBone_*Finger4)
APP_KEY = "shogy.handdeck"
BONES = 31


def m34_to_np(m):
    return np.array([[m.m[r][c] for c in range(4)] for r in range(3)], dtype=float)


def np_to_m34(a):
    m = openvr.HmdMatrix34_t()
    for r in range(3):
        for c in range(4):
            m.m[r][c] = float(a[r][c])
    return m


def quat_to_m(w, x, y, z):
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def write_action_manifest(folder):
    """Action manifest + default bindings: one skeleton action per hand."""
    os.makedirs(folder, exist_ok=True)
    manifest = {
        "default_bindings": [],
        "actions": [
            {"name": "/actions/handdeck/in/skel_left", "type": "skeleton", "skeleton": "/skeleton/hand/left"},
            {"name": "/actions/handdeck/in/skel_right", "type": "skeleton", "skeleton": "/skeleton/hand/right"},
        ],
        "action_sets": [{"name": "/actions/handdeck", "usage": "leftright"}],
        "localization": [{"language_tag": "en_US", "/actions/handdeck": "HandDeck",
                          "/actions/handdeck/in/skel_left": "Left hand skeleton",
                          "/actions/handdeck/in/skel_right": "Right hand skeleton"}],
    }
    binding = {
        "action_manifest_version": 0, "category": "steamvr_input", "name": "HandDeck skeleton",
        "bindings": {"/actions/handdeck": {"skeleton": [
            {"output": "/actions/handdeck/in/skel_left", "path": "/user/hand/left/input/skeleton/left"},
            {"output": "/actions/handdeck/in/skel_right", "path": "/user/hand/right/input/skeleton/right"}]}},
    }
    # UmeFrame's tracked hands (fht_hand), the Frame's controllers, older Valve gear and common others; unknown types fall back to "generic".
    for ct in ["fht_hand", "frame_controller", "frame_hand", "steam_frame_hand", "hand_tracking", "knuckles", "oculus_touch",
               "vive_controller", "generic", "khr_simple_controller"]:
        fn = "bindings_%s.json" % ct
        with open(os.path.join(folder, fn), "w") as f:
            json.dump(dict(binding, controller_type=ct), f, indent=1)
        manifest["default_bindings"].append({"controller_type": ct, "binding_url": fn})
    path = os.path.join(folder, "actions.json")
    with open(path, "w") as f:
        json.dump(manifest, f, indent=1)
    return path


class AlreadyRunning(Exception):
    """Another HandDeck already has its panel in SteamVR."""


def probe():
    """Is SteamVR's server up and answering? Asks as a background app, which never starts SteamVR (an overlay app
    starts it when it isn't there, also while it is closing). Raises the OpenVR error when it isn't ready."""
    openvr.init(openvr.VRApplication_Background)
    try:
        openvr.shutdown()
    except Exception:
        pass


class VR:
    def __init__(self, cfg, log):
        self.cfg, self.log = cfg, log
        openvr.init(openvr.VRApplication_Overlay)
        try:
            self._check_free()
            self._setup(cfg)
        except openvr.error_code.OverlayError_KeyInUse:
            self._close()
            raise AlreadyRunning()
        except BaseException:
            self._close()          # so the next try can start OpenVR again, without restarting SteamVR
            raise

    KEYS = ("shogy.handdeck.panel", "shogy.handdeck.panel2", "shogy.handdeck.dash", "shogy.handdeck.tip")

    @staticmethod
    def _close():
        try:
            openvr.shutdown()
        except Exception:
            pass

    def _check_free(self):
        """Another HandDeck (for example one SteamVR started) still has its overlays: say so instead of failing."""
        ov = openvr.VROverlay()
        for key in self.KEYS:
            try:
                ov.findOverlay(key)
            except openvr.OpenVRError:
                continue          # not there: good
            raise AlreadyRunning()

    def _setup(self, cfg):
        self.sys = openvr.VRSystem()
        self.ov = openvr.VROverlay()
        self.inp = None
        self.skel = {}
        try:
            self.inp = openvr.VRInput()
            path = write_action_manifest(cfg["actions_dir"])
            self._identify(path)
            self.inp.setActionManifestPath(path)
            self.aset = self.inp.getActionSetHandle("/actions/handdeck")
            for side in ("left", "right"):
                self.skel[side] = self.inp.getActionHandle("/actions/handdeck/in/skel_" + side)
            self.sets = (openvr.VRActiveActionSet_t * 1)()
            self.sets[0].ulActionSet = self.aset
            self._global_input()
            self.log("skeletal input ready")
        except Exception as e:
            self.log("skeletal input not available: %r" % e)
            self.inp = None
        self.bones = (openvr.VRBoneTransform_t * BONES)()
        self.poses = (openvr.TrackedDevicePose_t * openvr.k_unMaxTrackedDeviceCount)()

        self.dash_mode = cfg.get("window") == "steamvr"
        self.dash = self.dash_thumb = None
        self.dash_width = None
        self._dash_note = None
        if self.dash_mode:
            # version A: one window, HandDeck's tab in the SteamVR dashboard; "Float in World" keeps it out
            try:
                self.dash, self.dash_thumb = self.ov.createDashboardOverlay("shogy.handdeck.dash", "HandDeck")
            except openvr.error_code.OverlayError_KeyInUse:
                raise AlreadyRunning()
            self.panel = self.dash
            self.back = None
        else:
            # two panels in turn: a new picture loads into the hidden one, which then takes the place of the one on
            # show. SteamVR shows nothing for a moment while it loads a picture, so one panel alone flickers.
            try:
                self.panel = self.ov.createOverlay("shogy.handdeck.panel", "HandDeck")
                self.back = self.ov.createOverlay("shogy.handdeck.panel2", "HandDeck")
                self._ov_size = None
                self._laser_input = None
            except openvr.error_code.OverlayError_KeyInUse:
                raise AlreadyRunning()
            laser = True
            for h in (self.panel, self.back):
                self.ov.setOverlayWidthInMeters(h, self.width_m())
                # the controller laser (or the Frame's side button) works on the panel too, even with the dashboard closed
                try:
                    self.ov.setOverlayInputMethod(h, openvr.VROverlayInputMethod_Mouse)
                    sc = openvr.HmdVector2_t()
                    sc.v[0], sc.v[1] = cfg["panel_size"]
                    self.ov.setOverlayMouseScale(h, sc)
                    self.ov.setOverlayFlag(h, openvr.VROverlayFlags_MakeOverlaysInteractiveIfVisible, True)
                except Exception as e:
                    laser = False
                    self.log("no laser input on the panel (%r); fingers still work" % e)
            if laser:
                self.log("laser input on the panel: ready")
        self._swap_at, self._queued = 0.0, None
        self.set_alpha(cfg["opacity"])
        for h in self._panels():
            self.ov.setOverlaySortOrder(h, 10)
        self.dot = self.ov.createOverlay("shogy.handdeck.tip", "HandDeck fingertip")
        self.ov.setOverlayWidthInMeters(self.dot, 0.012)
        self.ov.setOverlaySortOrder(self.dot, 20)       # above the drawn hands (SHOW HANDS)
        self._upload_dot()
        self.panel_m = None      # 3x4 panel pose in standing space
        self.dot_shown = False
        self.dot_dim = False
        self._hand_src, self._last = {}, {}
        self._live, self._filt, self._pending = {}, {}, {}
        self._hands_static, self._quest_ctl, self._qm = {}, {}, {}
        self.quest_events = []           # "QUEST: HANDS" / "QUEST: CONTROLLER" for the panel to show
        self.learnt, self._learn_saved = {}, 0.0
        try:
            with open(cfg["offsets_path"]) as f:
                self.learnt = {k: np.array(v, dtype=float) for k, v in json.load(f).items() if len(v) == 3}
        except (OSError, ValueError):
            pass
        self.tex_w = self.tex_h = None
        self.main_x0, self.main_w = 0, None     # SIDE PAGES: where the panel itself sits in the panel picture
        self._buf = None
        self.hand_bones, self._hand_pics, self._d3d = {}, {}, None
        self._ptex, self._panel_dx_failed = None, False     # the panel picture as a DirectX texture
        self.upload_fails, self._refused_t0, self._heal_step = 0, None, 0
        self.heal = None                                     # "restart": SteamVR keeps refusing the panel picture
        self._rec_q = {}
        self.raw_tip, self._moved = {}, {}
        self._gun, self._fist = {}, {}
        self.ume = None          # umeframe.Fingers: finger data straight from UmeFrame's driver (main.py starts it)
        self.calib_path = os.path.join(os.path.dirname(cfg["offsets_path"]), "finger_calibration.json")
        self.calib, self.calib_pose, self.calib_ctl = {}, {}, {}
        try:
            with open(self.calib_path) as f:
                saved = json.load(f)
            self.calib = {k: np.array(v, dtype=float) for k, v in saved.items() if k in ("left", "right") and len(v) == 3}
            self.calib_pose = {k[:-5]: np.array(v, dtype=float) for k, v in saved.items()
                               if k in ("left_pose", "right_pose") and len(v) == 3}
            self.calib_ctl = {k[:-4]: np.array(v, dtype=float) for k, v in saved.items()
                              if k in ("left_ctl", "right_ctl") and len(v) == 3}
            if self.calib or self.calib_pose or self.calib_ctl:
                self.log("finger calibration: " + ", ".join(
                    ["%s %.1f cm" % (k, 100 * float(np.linalg.norm(v))) for k, v in self.calib.items()] +
                    ["%s hand pose %.1f cm" % (k, 100 * float(np.linalg.norm(v))) for k, v in self.calib_pose.items()] +
                    ["%s controller tip %.1f cm" % (k, 100 * float(np.linalg.norm(v))) for k, v in self.calib_ctl.items()]))
        except (OSError, ValueError):
            pass
        self.shown = True
        self._last_down = {}
        self.pinch = {}
        self._dash_flip = 0
        self.log_devices()
        self._make_dashboard()

    def _global_input(self):
        """Finger data also while Star Citizen has the input focus. SteamVR gives an overlay app's actions to it
        only while it has focus, unless its action set has a global priority (SteamVR's "globalActionSetPriority"
        setting allows that). Without it the fingers drop out the moment the game is in front: only the hand's
        pose is left. The skeleton is only read, so the game keeps all of its own input."""
        try:
            openvr.VRSettings().setBool(openvr.k_pch_SteamVR_Section, openvr.k_pch_SteamVR_AllowGlobalActionSetPriority, True)
        except Exception as e:
            self.log("global input priority: SteamVR setting not changed (%r)" % e)
        self.sets[0].nPriority = openvr.k_nActionSetOverlayGlobalPriorityMin
        try:
            self.inp.updateActionState(self.sets)
            self.log("finger data also while the game has focus (global input priority)")
        except Exception as e:
            self.sets[0].nPriority = 0
            self.log("global input priority refused (%r): finger data only while HandDeck has focus" % e)

    def _manifest(self, action_manifest):
        """HandDeck's SteamVR app entry. SteamVR starts it with HandDeck.exe (pythonw.exe in copies without it; no
        window) when START WITH STEAMVR is on."""
        home = self.cfg["home"]
        pyw = os.path.join(home, "py", "HandDeck.exe")
        if not os.path.exists(pyw):
            pyw = os.path.join(home, "py", "pythonw.exe")
        if not os.path.exists(pyw):
            pyw = os.path.abspath(sys.executable)
        vrm = os.path.join(self.cfg["actions_dir"], "handdeck.vrmanifest")
        with open(vrm, "w") as f:
            json.dump({"source": "builtin", "applications": [{
                "app_key": APP_KEY, "launch_type": "binary",
                "binary_path_windows": pyw,
                "arguments": '"%s" --steamvr' % os.path.join(home, "app", "handdeck", "main.py"),
                "is_dashboard_overlay": True, "action_manifest_path": os.path.abspath(action_manifest),
                "image_path": os.path.abspath(self.cfg["icon_png"]),
                "strings": {"en_us": {"name": "HandDeck (ShoGy-HR)", "description": "Star Citizen finger panel (unofficial)"}}}]}, f, indent=1)
        return os.path.abspath(vrm)

    def _identify(self, action_manifest):
        """Registers HandDeck with SteamVR so its hand bindings and dashboard tab show under its own name.
        Not needed for hand input: if SteamVR says no, everything else still works."""
        try:
            self.vrm = self._manifest(action_manifest)
            apps = openvr.VRApplications()
            apps.addApplicationManifest(self.vrm, not self.cfg["autostart"])
        except Exception as e:
            self.log("SteamVR app entry not added (%r); hand input still works" % e)
            return
        last = None
        for pid in (os.getpid(), 0):
            for _ in range(3):
                try:
                    apps.identifyApplication(pid, APP_KEY)
                    self.log("registered with SteamVR as " + APP_KEY)
                    return
                except Exception as e:
                    last = e
                    time.sleep(0.2)
        self.log("SteamVR did not take the HandDeck name (%r); not needed, hand input still works" % last)

    def controller_timeout(self):
        try:
            return float(openvr.VRSettings().getFloat(openvr.k_pch_Power_Section, openvr.k_pch_Power_TurnOffControllersTimeout_Float))
        except Exception:
            return None

    def set_controller_timeout(self, secs):
        """SteamVR's own setting (Settings > Startup / Shutdown > Turn off controllers after). Whether a controller
        really switches off is up to its driver."""
        try:
            openvr.VRSettings().setFloat(openvr.k_pch_Power_Section, openvr.k_pch_Power_TurnOffControllersTimeout_Float, float(secs))
            self.log("SteamVR: turn off controllers after %d s" % secs)
            return True
        except Exception as e:
            self.log("could not change SteamVR's controller timeout (%r)" % e)
            return False

    def set_autostart(self, on):
        """Lets SteamVR start HandDeck by itself (pythonw, no window), or stops that."""
        try:
            apps = openvr.VRApplications()
            if on:
                apps.addApplicationManifest(self.vrm, False)
            apps.setApplicationAutoLaunch(APP_KEY, bool(on))
            self.log("start with SteamVR: %s" % ("on" if on else "off"))
            return True
        except Exception as e:
            self.log("could not change start with SteamVR (%r)" % e)
            return False

    # --- devices --------------------------------------------------------------------------------
    def log_devices(self):
        for i in range(openvr.k_unMaxTrackedDeviceCount):
            cls = self.sys.getTrackedDeviceClass(i)
            if cls == openvr.TrackedDeviceClass_Invalid:
                continue
            def prop(p):
                try:
                    return self.sys.getStringTrackedDeviceProperty(i, p)
                except Exception:
                    return "?"
            role = self.sys.getControllerRoleForTrackedDeviceIndex(i)
            self.log("device %d: class=%d role=%d type=%s model=%s" % (
                i, cls, role, prop(openvr.Prop_ControllerType_String), prop(openvr.Prop_ModelNumber_String)))

    def update_poses(self):
        self.sys.getDeviceToAbsoluteTrackingPose(openvr.TrackingUniverseStanding, 0, self.poses)

    def device_m(self, idx):
        if idx is None or idx >= openvr.k_unMaxTrackedDeviceCount:
            return None
        p = self.poses[idx]
        if not p.bPoseIsValid:
            return None
        return m34_to_np(p.mDeviceToAbsoluteTracking)

    def hmd_m(self):
        return self.device_m(openvr.k_unTrackedDeviceIndex_Hmd)

    # --- panel placement --------------------------------------------------------------------------
    def _head_frame(self):
        """(head position, level forward, right, up) from the headset, or None."""
        h = self.hmd_m()
        if h is None:
            return None
        fwd = -h[:, 2]
        fwd = np.array([fwd[0], 0.0, fwd[2]])
        n = np.linalg.norm(fwd)
        fwd = fwd / n if n > 1e-6 else np.array([0.0, 0.0, -1.0])
        up = np.array([0.0, 1.0, 0.0])
        return h[:, 3], fwd, np.cross(fwd, up), up

    def follow_wrist(self, side):
        """Panel on one forearm, like a smartwatch (side = "left" / "right"): raise that hand in front of you and
        turn it so you look at it, and the panel shows above the wrist, between your eyes and the hand.
        Lower or turn the hand away and it hides. Returns True while it shows."""
        now = time.time()
        hf = self._head_frame()
        hands = self._hand_devices(now)
        idx = hands.get(side) if self.pose_ok(hands.get(side)) else None
        if idx is None:
            role = openvr.TrackedControllerRole_LeftHand if side == "left" else openvr.TrackedControllerRole_RightHand
            idx = self.sys.getTrackedDeviceIndexForControllerRole(role)
        dm = self.device_m(idx) if idx not in (None, openvr.k_unTrackedDeviceIndexInvalid) else None
        w = self._watch = getattr(self, "_watch", {"on": False, "since": 0.0, "pos": None})
        if hf is None or dm is None:
            return self._watch_keep(w, now, False)
        head, fwd, _right, up = hf
        wrist = dm[:, 3]
        to_head = head - wrist
        dist = float(np.linalg.norm(to_head))
        look = to_head / max(dist, 1e-6)
        # which way the fingers point: from finger tracking when we have it, else the hand's forward axis
        live = self._live.get(side)
        fv = live[0] if live is not None else self.learnt.get(side)
        fingers = dm[:, :3] @ fv if fv is not None else -dm[:, 2]
        fingers = fingers / max(float(np.linalg.norm(fingers)), 1e-6)
        held = w.get("on", False)
        raised = dist < 0.65 and (wrist - head) @ fwd > 0.08 and to_head[1] < 0.6
        # looking at a watch: the fingers point across your view, not at you or away from you
        across = abs(float(fingers @ look)) < 0.55
        if held:
            # once it shows it stays while the arm is up in front of you and you look its way, or while the other
            # hand is working on the panel; it hides only when you really lower the arm or look away
            h = self.hmd_m()
            gaze = -h[:, 2] if h is not None else fwd
            in_view = float(gaze @ (-look)) > 0.55            # within about 55 degrees of where you look
            busy = now - getattr(self, "wrist_busy", 0.0) < 1.0
            want = busy or (dist < 0.85 and in_view and (wrist - head) @ fwd > 0.0)
        else:
            want = raised and across
        gesture = self._watch_keep(w, now, want)
        if self.cfg.get("arm_style", "front") == "front":
            return self._front_panel(w, gesture, hf, now, wrist)
        if not gesture:
            return False
        # centred over the watch (or where it would be), its lower edge arm_gap_cm above it, a little towards
        # your eyes so the hand stays behind it
        wf = self.watch_frame(side, now)
        base = wf[0] if wf is not None else wrist - fingers * 0.04
        wm = self.width_m()
        hm = wm * (self.tex_h or 720) / (self.tex_w or 768)
        gap = self.cfg.get("arm_gap_m", 0.05)
        pos = base + up * (hm / 2 + gap)         # as far from your eyes as the hand itself (sharp text)
        # SteamVR draws your real hands over the panel, so keep the panel above the hand that carries it: raise it
        # until the hand (seen from your eyes) stays below its lower edge
        pts = self.hand_points(side, now)
        if pts is not None and len(pts):
            n = look
            lift = 0.0
            for p in pts:
                d = p - head
                den = float(d @ n)
                if abs(den) < 1e-6:
                    continue
                s_ = float((pos - head) @ n) / den
                if s_ <= 0:
                    continue
                q = head + d * s_                          # where that point of the hand shows on the panel
                lift = max(lift, float((q - pos) @ up) + hm / 2 + 0.015)
            pos = pos + up * min(max(lift, 0.0), 0.15)
        if w["pos"] is None:
            w["pos"] = pos
        else:                                    # steady when the hand is still, no lag when it moves
            k = min(1.0, 0.35 + float(np.linalg.norm(pos - w["pos"])) / 0.03)
            w["pos"] = w["pos"] * (1 - k) + pos * k
        pos = w["pos"]
        facing = head - pos
        facing /= max(float(np.linalg.norm(facing)), 1e-6)
        level = np.array([facing[0], 0.0, facing[2]])
        n = float(np.linalg.norm(level))
        if n < 1e-3:
            return False
        right = np.cross(up, level / n)
        right /= max(float(np.linalg.norm(right)), 1e-6)
        y = np.cross(facing, right)              # face the eyes exactly
        m = np.zeros((3, 4))
        m[:, 0], m[:, 1], m[:, 2], m[:, 3] = right, y, facing, pos
        self.panel_m = m
        self.ov.setOverlayTransformAbsolute(self.panel, openvr.TrackingUniverseStanding, np_to_m34(self._ov_m(m)))
        return True

    def hand_points(self, side, now=None):
        """Wrist, knuckles and fingertips of a hand in the room (from finger tracking), or None."""
        now = now or time.time()
        hb = self.hand_bones.get(side)
        if not hb or now - hb[2] > 0.3:
            return None
        dm = self.device_m(hb[0])
        if dm is None:
            return None
        b = hb[1][[1, 5, 7, 10, 12, 15, 17, 20, 22, 25]]
        return b @ dm[:, :3].T + dm[:, 3]

    def watch_device(self, side, now=None):
        """The SteamVR device of the hand the watch is on (the one its finger bones come from; without them the
        controller in that hand), or None."""
        now = now or time.time()
        hb = self.hand_bones.get(side)
        if not hb or now - hb[2] > 1.0:
            return self.ctl_in_hand(side, now)
        return hb[0]

    def _ctl_watch_frame(self, side, now):
        """The watch on the wrist behind a controller you hold (no finger data): from the controller's pose and its
        shape (front and back, from SteamVR's model of it)."""
        idx = self.ctl_in_hand(side, now)
        dm = self.device_m(idx) if idx is not None else None
        if dm is None:
            return None
        shp = self.ctl_shape(idx) if getattr(self, "ctl_shape", None) else None
        front = shp["front"] if shp else np.array([0.0, -0.005, 0.02])
        back = shp["back"] if shp else np.array([0.0, -0.01, 0.14])
        R, t = dm[:, :3], dm[:, 3]
        ax = back - front
        ax = ax / max(float(np.linalg.norm(ax)), 1e-6)
        wrist = R @ (back + ax * 0.05) + t                     # a hand's width behind the grip
        along = R @ (-ax)                                      # towards the fingers
        across = R @ np.array([0.0, 1.0, 0.0])                 # the thumb side (the top of the controller)
        across = across - along * float(across @ along)
        across /= max(float(np.linalg.norm(across)), 1e-6)
        dorsal = np.cross(along, across) * (1.0 if side == "right" else -1.0)
        if self.cfg.get("watch_flip"):
            dorsal = -dorsal
        return wrist, along, dorsal, across

    def watch_frame(self, side, now=None):
        """Where a watch sits on that hand: (centre of the wrist a little towards the elbow, direction to the
        fingers, back of the hand, thumb side), all in the room, from the finger tracking bones; None without them."""
        now = now or time.time()
        hb = self.hand_bones.get(side)
        if not hb or now - hb[2] > 1.0:          # a short tracking drop: keep the watch on the hand (up to 1 s)
            return self._ctl_watch_frame(side, now)
        dm = self.device_m(hb[0])
        if dm is None:
            return None
        b = hb[1]
        R, t = dm[:, :3], dm[:, 3]
        wrist = R @ b[1] + t
        kn = [R @ b[i] + t for i in (7, 12, 17, 22)]
        along = np.mean(kn, axis=0) - wrist
        n = float(np.linalg.norm(along))
        if n < 0.02:
            return None
        along /= n
        across = kn[0] - kn[3]                     # little finger knuckle -> index knuckle
        across -= along * float(across @ along)
        across /= max(float(np.linalg.norm(across)), 1e-6)
        dorsal = np.cross(along, across) * (1.0 if side == "right" else -1.0)
        if self.cfg.get("watch_flip"):
            dorsal = -dorsal
        return wrist - along * 0.035, along, dorsal, across

    def _front_panel(self, w, gesture, hf, now, wrist):
        """Like Star Citizen's mobiGlas: look at your wrist and the panel opens there, between your eyes and the
        hand, at a comfortable distance, and stays (both hands can press it) until you look away from it for 2 s.
        Once open it doesn't move (grab it to move it)."""
        head, _fwd, _right, up = hf
        rising = gesture and not w.get("g_prev")
        w["g_prev"] = gesture
        if rising and not w.get("open"):
            wm = self.width_m()
            hm = wm * (self.tex_h or 720) / (self.tex_w or 768)
            target = wrist + up * (hm / 2 + self.cfg.get("arm_gap_m", 0.05))     # just above the hand you look at
            to = target - head
            dist = float(np.linalg.norm(to))
            pos = head + to / max(dist, 1e-6) * min(dist, self.cfg.get("front_dist_m", 0.45))
            facing = head - pos
            facing /= max(float(np.linalg.norm(facing)), 1e-6)
            right = np.cross(up, np.array([facing[0], 0.0, facing[2]]))
            right /= max(float(np.linalg.norm(right)), 1e-6)
            m = np.zeros((3, 4))
            m[:, 0], m[:, 1], m[:, 2], m[:, 3] = right, np.cross(facing, right), facing, pos
            w["m"], w["open"], w["away"] = m, True, 0.0
            self.log("panel opened in front of you (wrist gesture)")
        return self._front_show(w, now)

    def _front_show(self, w, now):
        if not w.get("open"):
            return False
        m = w["m"]
        h = self.hmd_m()
        if h is not None:          # looked away from it for 2 s: it closes
            to = m[:, 3] - h[:, 3]
            cos = float(-h[:, 2] @ to) / max(float(np.linalg.norm(to)), 1e-6)
            if cos < 0.34:                          # about 70 degrees off
                w["away"] = w.get("away") or now
                if now - w["away"] > 2.0:
                    w["open"] = False
                    self.log("panel closed (looked away)")
                    return False
            else:
                w["away"] = 0.0
        self.panel_m = m
        self.ov.setOverlayTransformAbsolute(self.panel, openvr.TrackingUniverseStanding, np_to_m34(self._ov_m(m)))
        return True

    @staticmethod
    def _watch_keep(w, now, want):
        """Shows after the pose is held 0.25 s, hides after it is gone 0.6 s: no flicker."""
        if want != w["on"]:
            if not w.get("pend_t") or w.get("pend") != want:
                w["pend"], w["pend_t"] = want, now
            elif now - w["pend_t"] >= (0.25 if want else 1.0):
                w["on"], w["pend_t"] = want, 0.0
                if not want:
                    w["pos"] = None
        else:
            w["pend_t"] = 0.0
        return w["on"]

    def follow_dash(self):
        """Version A: where SteamVR shows HandDeck's window (dashboard tab, or pinned with "Float in World"),
        for finger presses. Logs what SteamVR tells about the window, to learn how a pinned window behaves."""
        if not self.dash_mode:
            return
        now = time.time()
        if now - getattr(self, "_dash_t", 0) < 0.05:
            return
        self._dash_t = now
        try:
            vis = bool(self.ov.isOverlayVisible(self.dash))
        except openvr.OpenVRError:
            vis = False
        dash_open = self.dashboard_open()
        m, width, why = None, None, ""
        try:
            w, h = self.mouse
            pts = {}
            for name, (x, y) in (("c", (w / 2, h / 2)), ("r", (w, h / 2)), ("t", (w / 2, h))):
                v = openvr.HmdVector2_t()
                v.v[0], v.v[1] = x, y          # overlay coordinates: (0, 0) is the lower left
                pts[name] = m34_to_np(self.ov.getTransformForOverlayCoordinates(self.dash, openvr.TrackingUniverseStanding, v))[:, 3]
            xr, yt = pts["r"] - pts["c"], pts["t"] - pts["c"]
            half_w = float(np.linalg.norm(xr))
            if half_w >= 0.01 and np.linalg.norm(yt) >= 0.01:
                x = xr / half_w
                y = yt - x * (yt @ x)
                y /= np.linalg.norm(y)
                m = np.zeros((3, 4))
                m[:, 0], m[:, 1], m[:, 2], m[:, 3] = x, y, np.cross(x, y), pts["c"]
                width = 2 * half_w
            else:
                why = "zero size"
        except openvr.OpenVRError as e:
            why = repr(e)
        try:
            kind = int(self.ov.getOverlayTransformType(self.dash))
        except Exception:
            kind = -1
        # finger presses: while SteamVR shows the window, or when it gives a position with the dashboard closed
        # (what a window pinned with Float in World should do; config [panel] finger_when_pinned)
        use = m is not None and (vis or (not dash_open and self.cfg.get("finger_when_pinned", True)))
        self.panel_m = m if use else None
        self.dash_width = width if use else None
        hd = self.hmd_m()
        if m is not None:
            c = m[:, 3]
            dist = float(np.linalg.norm(c - hd[:, 3])) if hd is not None else -1
            where = "%.0f cm wide, %.0f cm from your head, at (%.2f, %.2f, %.2f)" % (width * 100, dist * 100, c[0], c[1], c[2])
            key = (vis, dash_open, kind, tuple(np.round(c / 0.05).astype(int)), round(width * 20))
        else:
            where, key = "no position (%s)" % why, (vis, dash_open, kind, why)
        if key != self._dash_note and now - getattr(self, "_dash_logged", 0) > 0.5:
            self._dash_note, self._dash_logged = key, now
            self.log("HandDeck window: visible=%s, dashboard open=%s, transform type %d, %s, finger presses %s" % (
                vis, dash_open, kind, where, "on" if use else "off"))

    def _note_dash(self, what, key=None):
        key = key or what
        if key != self._dash_note:
            self._dash_note = key
            self.log("HandDeck window: " + what)

    def _set_panel(self, pos, right):
        """Puts the panel at pos, with its x axis along right (level), tilted back by tilt_deg like a console."""
        up = np.array([0.0, 1.0, 0.0])
        fwd = np.cross(up, right)
        t = math.radians(self.cfg["tilt_deg"])
        y = up * math.cos(t) + fwd * math.sin(t)
        z = np.cross(right, y)
        m = np.zeros((3, 4))
        m[:, 0], m[:, 1], m[:, 2], m[:, 3] = right, y, z, pos
        self.panel_m = m
        self.ov.setOverlayTransformAbsolute(self.panel, openvr.TrackingUniverseStanding, np_to_m34(self._ov_m(m)))
        if self.shown:
            self.ov.showOverlay(self.panel)

    def restore_panel(self, m):
        """Puts the panel back exactly where it was (an accidental grab undone)."""
        if self.dash_mode or m is None:
            return
        self.panel_m = m.copy()
        self.ov.setOverlayTransformAbsolute(self.panel, openvr.TrackingUniverseStanding, np_to_m34(self._ov_m(self.panel_m)))

    def place_panel(self):
        """Puts the panel in front of and below the head, facing the player."""
        if self.dash_mode:
            return True
        hf = self.hmd_m() is not None and self._head_frame()
        if not hf:
            return False
        head, fwd, right, up = hf
        c = self.cfg
        self._set_panel(head + fwd * c["forward_m"] + right * c["right_m"] - up * c["down_m"], right)
        self.log("panel placed %.2f m ahead, %.2f m down, tilt %d deg" % (c["forward_m"], c["down_m"], c["tilt_deg"]))
        return True

    def move_panel(self, pos):
        """Moves the panel to pos, turned to face the head."""
        if self.dash_mode:
            return
        hf = self._head_frame()
        if hf is None:
            return
        to = pos - hf[0]
        to = np.array([to[0], 0.0, to[2]])
        n = np.linalg.norm(to)
        fwd = to / n if n > 0.05 else hf[1]
        self._set_panel(pos, np.cross(fwd, np.array([0.0, 1.0, 0.0])))

    def nudge_panel(self, d_forward=0.0, d_down=0.0):
        """Moves the panel from where it is now: further away from you (or closer) and down (or up)."""
        if self.dash_mode or self.panel_m is None:
            return False
        hf = self._head_frame()
        if hf is None:
            return False
        head, fwd, right, up = hf
        pos = self.panel_m[:, 3].copy()
        away = pos - head
        away[1] = 0.0
        n = float(np.linalg.norm(away))
        away = away / n if n > 0.05 else fwd
        self.move_panel(pos + away * d_forward - up * d_down)
        return True

    def panel_offsets(self):
        """Where the panel is now, as (forward_m, right_m, down_m) from the head: saved, so it comes back there."""
        hf = self._head_frame()
        if hf is None or self.panel_m is None:
            return None
        head, fwd, right, up = hf
        d = self.panel_m[:, 3] - head
        return float(d @ fwd), float(d @ right), float(-(d @ up))

    def retilt(self):
        if self.panel_m is not None and not self.dash_mode:
            self._set_panel(self.panel_m[:, 3].copy(), self.panel_m[:, 0].copy())

    def _panels(self):
        return [h for h in (self.panel, getattr(self, "back", None)) if h is not None]

    def set_alpha(self, a):
        try:
            for h in self._panels():
                self.ov.setOverlayAlpha(h, float(a))
        except openvr.OpenVRError:
            pass

    def set_width(self, w):
        self.cfg["width_m"] = w
        if not self.dash_mode:
            for h in self._panels():
                self.ov.setOverlayWidthInMeters(h, self.width_m())

    def flip(self):
        """Once the hidden panel has its new picture: it shows where the panel is, and the old one hides."""
        if self.back is None or not self._swap_at or time.time() < self._swap_at:
            return
        front, back = self.panel, self.back
        try:
            if self.panel_m is not None:
                self.ov.setOverlayTransformAbsolute(back, openvr.TrackingUniverseStanding, np_to_m34(self._ov_m(self.panel_m)))
            if self.shown:
                self.ov.showOverlay(back)          # the new one first, so there is never a moment without a panel
            self.ov.hideOverlay(front)
        except openvr.OpenVRError:
            pass
        self.panel, self.back = back, front
        self._swap_at = 0.0
        if self._queued is not None:
            img, self._queued = self._queued, None
            self.upload_panel(img)

    FADE_S = 0.25                  # the panel comes and goes this smoothly (raise or lower the arm)

    def fade(self, want, world, now, busy, level):
        """Smooth showing and hiding, and FADE WHEN NOT LOOKING: the panel in front of you (world) dims to `level`
        (1.0 = never) while you look more than about 40 degrees away from it, unless a hand or the laser works on it
        (busy). Uses where your head points, so it works on every headset. Returns whether to show the overlay."""
        if self.dash_mode:
            return want
        f = self.__dict__.setdefault("_fade", {"k": 0.0, "t": now, "g": 1.0, "a": -1.0})
        dt = min(0.1, max(0.0, now - f["t"]))
        f["t"] = now
        step = dt / self.FADE_S
        f["k"] = min(1.0, f["k"] + step) if want else max(0.0, f["k"] - step)
        g = 1.0
        if world and want and level < 1.0 and not busy and self.panel_m is not None:
            h = self.hmd_m()
            if h is not None:
                to = self.panel_m[:, 3] - h[:, 3]
                to = to / max(float(np.linalg.norm(to)), 1e-6)
                c = float(-h[:, 2] @ to)                 # 1 = looking straight at it
                t = min(1.0, max(0.0, (c - 0.64) / (0.87 - 0.64)))   # full within ~30 deg, dim past ~50 deg
                g = level + (1.0 - level) * t
        rate = dt / (0.15 if g > f["g"] else 0.5)        # back quickly when you look, fades slowly
        f["g"] += min(rate, max(-rate, g - f["g"]))
        k = f["k"] * f["k"] * (3 - 2 * f["k"])            # smoothstep
        a = float(self.cfg.get("opacity", 1.0)) * k * f["g"]
        if abs(a - f["a"]) > 0.008 or (a == 0.0) != (f["a"] == 0.0):
            f["a"] = a
            self.set_alpha(a)
        return f["k"] > 0.0

    def show_panel(self, on):
        if self.dash_mode or on == self.shown:
            return
        self.shown = on
        if on:
            self.ov.showOverlay(self.panel)
        else:
            self.ov.hideOverlay(self.panel)
            self.show_dot(None)

    # --- SteamVR dashboard tab -------------------------------------------------------------------
    def _make_dashboard(self):
        try:
            if self.dash is None:
                self.dash, self.dash_thumb = self.ov.createDashboardOverlay("shogy.handdeck.dash", "HandDeck")
            self.ov.setOverlayWidthInMeters(self.dash, 2.4)
            self.ov.setOverlayInputMethod(self.dash, openvr.VROverlayInputMethod_Mouse)
            self.mouse = self.cfg["panel_size"] if self.dash_mode else self.cfg["dash_size"]
            scale = openvr.HmdVector2_t()
            scale.v[0], scale.v[1] = self.mouse
            self.ov.setOverlayMouseScale(self.dash, scale)
            self.ov.setOverlayFromFile(self.dash_thumb, os.path.abspath(self.cfg["icon_png"]))
            self.log("SteamVR dashboard tab ready")
        except Exception as e:
            self.dash = None
            self.log("no SteamVR dashboard tab (%r)" % e)

    # --- REC tab in the SteamVR dashboard (OBS recording) -------------------------------------
    REC_SIZE = (640, 400)

    def make_rec(self, thumb_img):
        try:
            self.rec, self.rec_thumb = self.ov.createDashboardOverlay("shogy.handdeck.rec", "REC")
            self.ov.setOverlayWidthInMeters(self.rec, 1.6)
            self.ov.setOverlayInputMethod(self.rec, openvr.VROverlayInputMethod_Mouse)
            sc = openvr.HmdVector2_t()
            sc.v[0], sc.v[1] = self.REC_SIZE
            self.ov.setOverlayMouseScale(self.rec, sc)
            self.set_rec_thumb(thumb_img)
            self.log("SteamVR dashboard REC tab ready")
        except Exception as e:
            self.rec = None
            self.log("no REC tab (%r)" % e)

    def _file_img(self, handle, img, name):
        self._flips = getattr(self, "_flips", {})
        k = 1 - self._flips.get(name, 0)
        self._flips[name] = k
        path = os.path.abspath(os.path.join(self.cfg["actions_dir"], "%s_%d.png" % (name, k)))
        try:
            img.save(path, compress_level=1)
            self.ov.setOverlayFromFile(handle, path)
            return True
        except (openvr.OpenVRError, OSError):
            return False

    def set_rec_thumb(self, img):
        return getattr(self, "rec", None) is not None and self._file_img(self.rec_thumb, img, "rec_thumb")

    def upload_rec(self, img):
        return getattr(self, "rec", None) is not None and self._file_img(self.rec, img, "rec_page")

    def rec_events(self):
        if getattr(self, "rec", None) is None:
            return []
        return self._events(self.rec, self.REC_SIZE[1])

    def rec_visible(self):
        try:
            return getattr(self, "rec", None) is not None and self.ov.isOverlayVisible(self.rec)
        except openvr.OpenVRError:
            return False

    def upload_dash(self, img):
        if self.dash is None:
            return False
        self._dash_flip = 1 - self._dash_flip
        path = os.path.abspath(os.path.join(self.cfg["actions_dir"], "dash_%d.png" % self._dash_flip))
        try:
            img.convert("RGB").save(path, compress_level=1)
            self.ov.setOverlayFromFile(self.dash, path)
            return True
        except (openvr.OpenVRError, OSError):
            return False

    def panel_events(self):
        """Laser events on the panel (own-panel mode)."""
        if self.dash_mode:
            return []
        out = self._events(self.panel, self.cfg["panel_size"][1])
        if self.back is not None:
            out += self._events(self.back, self.cfg["panel_size"][1])
        return out

    def dashboard_open(self):
        try:
            return bool(self.ov.isDashboardVisible())
        except Exception:
            return False

    def dash_events(self):
        """Laser-pointer events on the dashboard tab: [("move"|"down"|"up"|"leave", x, y)], origin top left."""
        if self.dash is None:
            return []
        return self._events(self.dash, self.mouse[1])

    def _events(self, handle, h):
        out = []
        ev = openvr.VREvent_t()
        for _ in range(50):
            ok, ev = self.ov.pollNextOverlayEvent(handle, ev)
            if not ok:
                break
            if ev.eventType == openvr.VREvent_MouseMove:
                out.append(("move", ev.data.mouse.x, h - ev.data.mouse.y))
            elif ev.eventType == openvr.VREvent_MouseButtonDown:
                # one click can arrive as two button-downs (e.g. the Frame's side button): count it once
                now = time.time()
                last = self._last_down.get(handle, 0)
                self._last_down[handle] = now
                if now - last < 0.35:
                    continue
                out.append(("down", ev.data.mouse.x, h - ev.data.mouse.y))
                if ev.trackedDeviceIndex != openvr.k_unTrackedDeviceIndexInvalid:
                    self.last_click = (ev.trackedDeviceIndex, now)     # which controller clicked
            elif ev.eventType == openvr.VREvent_MouseButtonUp:
                out.append(("up", ev.data.mouse.x, h - ev.data.mouse.y))
            elif ev.eventType == openvr.VREvent_MouseLeave:
                out.append(("leave", 0, 0))
        return out

    def dash_visible(self):
        try:
            return self.dash is not None and self.ov.isOverlayVisible(self.dash)
        except openvr.OpenVRError:
            return False

    # --- textures -------------------------------------------------------------------------------
    def upload_panel(self, img, main=None):
        """Gives SteamVR the panel picture. Default (upload = auto): as a DirectX texture that SteamVR copies each
        time, else through a PNG file (SteamVR loads it itself). In the 0.9.18 Quest test SteamVR refused pictures
        from files after half a minute and showed the old one for 5 minutes, while the hand pictures (DirectX) went
        on; raw pixel uploads ([panel] upload = raw) were refused after a few hundred updates on the Steam Frame.
        Refused for 3 s: the other way; still refused: HandDeck starts again (self.heal), as RESTART HANDDECK did.
        main = (x, width) of the panel itself in the picture when side pages stand beside it."""
        w, h = img.size
        mx, mw = main or (0, w)
        if (w, h) != getattr(self, "_ov_size", None) or (mx, mw) != (self.main_x0, self.main_w):
            # first picture, or another shape (a Stream Deck XL is wider, side pages): the overlay's width in
            # metres and its laser scale must follow, or the finger would be checked against a panel of another
            # size; the panel itself stays where it is (the overlay shifts by the side pages)
            self.tex_w, self.tex_h = w, h
            self.main_x0, self.main_w = mx, mw
            self._resized(w, h)
            if (w, h) != getattr(self, "_ov_size", None):
                self.log("panel picture %dx%d, %.1f cm wide" % (w, h, 100 * self.width_m()))
            self._ov_size = (w, h)
            self._apply_ov()
        self.tex_w, self.tex_h = w, h
        how = self.cfg.get("upload", "auto")
        try:
            if how in ("auto", "dx") and not self._panel_dx_failed and self._panel_dx(img):
                pass
            elif how == "raw":
                raw = img.tobytes()
                if self._buf is None or len(self._buf) != len(raw):
                    self._buf = (ctypes.c_ubyte * len(raw))()
                ctypes.memmove(self._buf, raw, len(raw))
                self.ov.setOverlayRaw(self.panel, self._buf, w, h, 4)
            elif self.back is not None:
                if self._swap_at:                 # the hidden panel is still loading: show this picture after it
                    self._queued = img
                    return True
                self._flip = 1 - getattr(self, "_flip", 0)      # two files in turn, so SteamVR never reads a half-written one
                path = os.path.abspath(os.path.join(self.cfg["actions_dir"], "panel_%d.png" % self._flip))
                img.save(path, compress_level=1)
                self.ov.setOverlayFromFile(self.back, path)
                self._swap_at = time.time() + 0.15
            else:
                self._flip = 1 - getattr(self, "_flip", 0)
                path = os.path.abspath(os.path.join(self.cfg["actions_dir"], "panel_%d.png" % self._flip))
                img.save(path, compress_level=1)
                self.ov.setOverlayFromFile(self.panel, path)
        except (openvr.OpenVRError, OSError) as e:
            # skip this picture and try the next one; never take the panel away
            self.upload_fails += 1
            now = time.time()
            self._refused_t0 = self._refused_t0 or now
            if self.upload_fails in (1, 10) or self.upload_fails % 100 == 0:
                self.log("SteamVR refused the panel picture (%r), trying again (%d)" % (e, self.upload_fails))
            if now - self._refused_t0 >= self.REFUSED_S:
                self._heal(e)
            return False
        self.uploads = getattr(self, "uploads", 0) + 1
        if self.upload_fails:
            self.log("panel picture accepted again after %d refusals (%s)" % (
                self.upload_fails, self.upload_way()))
            self.upload_fails, self._refused_t0 = 0, None
        return True

    REFUSED_S = 3.0          # the panel picture refused this long: another way (then HandDeck starts again)

    def upload_way(self):
        if self.cfg.get("upload", "auto") == "raw":
            return "raw pixels"
        return "DirectX texture" if self._ptex is not None and not self._panel_dx_failed else "files"

    def _heal(self, e):
        """The panel picture has been refused for REFUSED_S: the other way first; refused that way too, HandDeck
        asks to be started again (a new start always got the panel back)."""
        self._refused_t0 = time.time()
        way = self.upload_way()
        if self._heal_step == 0 and way != "files":
            self._heal_step = 1
            if way == "DirectX texture":
                self._panel_dx_failed = True                  # through files from now on
            else:
                self.cfg["upload"] = "auto"                   # raw pixels: a DirectX texture (or files) now
            self.log("panel picture: SteamVR refuses it as %s (%r); the other way now" % (way, e))
            return
        self._heal_step = 2
        if self.heal is None:
            self.heal = "restart"
            self.log("panel picture: SteamVR keeps refusing it (%d times, %s): HandDeck starts again" % (
                self.upload_fails, way))

    def _panel_dx(self, img):
        """The panel picture as a DirectX texture, which SteamVR copies each time it is handed over (the way the
        hand pictures go). False when DirectX can't be used here (then files)."""
        if self._d3d is None:
            if getattr(self, "_d3d_failed", False):
                return False
            try:
                from handdeck import d3dtex
                self._d3d = d3dtex.Device(luid=self.sys.getOutputDevice(openvr.TextureType_DirectX),
                                          adapter=self.sys.getDXGIOutputInfo())
            except Exception as e:
                self._d3d, self._d3d_failed = None, True
                self.log("panel picture: no DirectX texture (%r); through files" % (e,))
                return False
        try:
            return self._panel_dx_put(img)
        except (openvr.OpenVRError, OSError):
            raise                                    # a refusal: counted, the other way after REFUSED_S
        except Exception as e:
            self._panel_dx_failed = True
            self.log("panel picture: the DirectX texture didn't work (%r); through files" % (e,))
            return False

    def _panel_dx_put(self, img):
        w, h = img.size
        p = self._ptex
        if p is None or p["w"] != w or p["h"] != h:
            if p is not None:
                self._d3d.release(p["tex"])
            tex = self._d3d.texture(w, h)
            vt = openvr.Texture_t()
            vt.handle, vt.eType, vt.eColorSpace = tex.value, openvr.TextureType_DirectX, openvr.ColorSpace_Auto
            first = p is None
            p = self._ptex = {"tex": tex, "vt": vt, "w": w, "h": h}
            if first:
                self.log("panel picture: as a DirectX texture (%s)" % self._d3d.name)
        if self._swap_at:                            # a picture from a file was still loading: not shown now
            self._swap_at, self._queued = 0.0, None
            try:
                self.ov.hideOverlay(self.back)
            except openvr.OpenVRError:
                pass
        a = np.asarray(img if img.mode == "RGBA" else img.convert("RGBA"))
        if not a.flags["C_CONTIGUOUS"]:
            a = np.ascontiguousarray(a)
        self._d3d.update(p["tex"], a)
        self.ov.setOverlayTexture(self.panel, p["vt"])
        return True

    def _upload_dot(self, dim=False):
        """Gold dot for the main hand; a smaller, fainter blue-white one for the other hand."""
        n = 32
        a = np.zeros((n, n, 4), dtype=np.uint8)
        yy, xx = np.mgrid[0:n, 0:n]
        r = np.hypot(xx - n / 2 + 0.5, yy - n / 2 + 0.5)
        if dim:
            a[..., 0], a[..., 1], a[..., 2] = 150, 205, 225
            a[..., 3] = (np.clip((n / 2 - 3 - r) * 80, 0, 255) * 0.55).astype(np.uint8)
        else:
            a[..., 0], a[..., 1], a[..., 2] = 255, 220, 120
            a[..., 3] = np.clip((n / 2 - r) * 80, 0, 255).astype(np.uint8)
        raw = a.tobytes()
        self._dotbuf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
        self.ov.setOverlayRaw(self.dot, self._dotbuf, n, n, 4)

    # --- fingertips -----------------------------------------------------------------------------
    HAND_TYPES = ("fht_hand", "frame_hand", "steam_frame_hand", "hand_tracking")

    # Virtual Desktop (and Meta's own link) pass a Quest's hands and its controllers on as the same controllers
    # (Index controllers with STREAMING > Emulate Index controllers, else Quest controllers), tracking system "oculus"
    QUEST_SYSTEMS = ("oculus",)

    def _scan_hand_devices(self, now):
        """Looks for hand devices (every 2 s): bare-hand tracking devices (UmeFrame's fht_hand and similar) that are
        connected, and a Quest's controllers (whose finger data then says hand or controller, see _quest_seen)."""
        self._hands_t, found, quest = now, {}, {}
        connected = getattr(self.sys, "isTrackedDeviceConnected", None)
        for i in range(1, openvr.k_unMaxTrackedDeviceCount):
            if self.sys.getTrackedDeviceClass(i) != openvr.TrackedDeviceClass_Controller:
                continue
            try:
                if connected is not None and not connected(i):
                    continue          # UmeFrame's hands stay in SteamVR, not connected, while the Frame isn't used
            except Exception:
                pass
            try:
                ct = self.sys.getStringTrackedDeviceProperty(i, openvr.Prop_ControllerType_String).lower()
            except Exception:
                continue
            hand = any(h in ct for h in self.HAND_TYPES)
            if not hand:
                try:
                    ts = self.sys.getStringTrackedDeviceProperty(i, openvr.Prop_TrackingSystemName_String).lower()
                except Exception:
                    ts = ""
                if not any(q in ts for q in self.QUEST_SYSTEMS):
                    continue
            side = None
            try:
                hint = self.sys.getInt32TrackedDeviceProperty(i, openvr.Prop_ControllerRoleHint_Int32)
                side = {openvr.TrackedControllerRole_LeftHand: "left", openvr.TrackedControllerRole_RightHand: "right"}.get(hint)
            except Exception:
                pass
            if side is None:
                try:
                    name = (self.sys.getStringTrackedDeviceProperty(i, openvr.Prop_ModelNumber_String) + " " +
                            self.sys.getStringTrackedDeviceProperty(i, openvr.Prop_RenderModelName_String)).lower()
                except Exception:
                    name = ""
                side = "left" if "left" in name else "right" if "right" in name else None
            target = found if hand else quest
            if side and side not in target:
                target[side] = i
        if quest != getattr(self, "_quest_ctl", {}):
            self.log("Quest hands / controllers (Virtual Desktop): %s" % (
                ", ".join("%s = device %d" % kv for kv in sorted(quest.items())) or "none"))
        self._hands_static, self._quest_ctl = found, quest

    def _hand_devices(self, now):
        """{side: device index} of bare hands: hand-tracking devices, and a Quest's hand while hand tracking (not the
        controller) drives it (QUEST HANDS in SET: auto, hands or controllers)."""
        if now - getattr(self, "_hands_t", -1e9) >= 2.0:
            self._scan_hand_devices(now)
        self._quest_tick(now)
        found = dict(self._hands_static)
        for side, idx in self._quest_ctl.items():
            if side not in found and self.quest_hand(side, now):
                found[side] = idx
        if found != getattr(self, "_hands", None):
            self.log("tracked hands found: %s" % (", ".join("%s = device %d" % kv for kv in sorted(found.items())) or "none"))
        self._hands = found
        return found

    def quest_sides(self):
        """{side: device} of a Quest's hands/controllers that AUTO sorts out (none with QUEST HANDS on HANDS or
        CONTROLLERS)."""
        if self.cfg.get("quest_hands", "auto") != "auto":
            return {}
        return dict(self._quest_ctl)

    def quest_hand(self, side, now=None):
        """True while that Quest hand counts as a bare hand. In AUTO it counts as a hand until HandDeck is sure a
        controller is in it: no SteamVR laser then, so the finger data keeps coming and tells which it is. A device
        not sorted out yet that lies still (a controller put down) counts as neither."""
        mode = self.cfg.get("quest_hands", "auto")
        if mode == "hands":
            return True
        if mode == "controllers":
            return False
        q = self._qm.get(side)
        if q is not None and q["mode"] == "hand":
            return True
        if q is not None and q["mode"] == "ctl":
            return False
        idx = self._quest_ctl.get(side)
        return idx is not None and not self._resting(idx, now or time.time(), 2.0)

    def bare_hand_sure(self):
        """A bare hand HandDeck is sure of: a hand-tracking device, or a Quest hand that hand tracking drives (AUTO
        has decided so, or QUEST HANDS is on HANDS). A Quest device not sorted out yet doesn't count."""
        for side, idx in (getattr(self, "_hands", None) or {}).items():
            if not self.pose_ok(idx):
                continue
            if self._quest_ctl.get(side) == idx:
                if self.cfg.get("quest_hands", "auto") == "hands" or (self._qm.get(side) or {}).get("mode") == "hand":
                    return True
                continue
            return True
        return False

    def quest_free_hands(self):
        """True when a Quest is there and none of its devices works as a controller just now (hands, or not sorted
        out yet): SteamVR's laser has no business on the panel then."""
        if not self._quest_ctl:
            return False
        mode = self.cfg.get("quest_hands", "auto")
        if mode in ("hands", "controllers"):
            return mode == "hands"
        return not any((self._qm.get(s) or {}).get("mode") == "ctl" for s in self._quest_ctl)

    def quest_points(self):
        """{side: where a Quest hand or controller presses}, from its pose alone, never from the finger data:
        SteamVR holds the finger data back while its laser is on, and a point that jumped when the laser went on or
        off made the laser blink (0.9.17)."""
        out = {}
        for side, idx in self.quest_sides().items():
            if not self.pose_ok(idx):
                continue
            dm = self.device_m(idx)
            if dm is None:
                continue
            q = self._qm.get(side)
            off = self.ctl_tip_offset(side) if q is not None and q["mode"] == "ctl" else self._hand_offset(side)
            out[side] = dm[:, :3] @ np.asarray(off, dtype=float) + dm[:, 3]
        return out

    QUEST_SPREAD_HAND = 0.01  # middle, ring and little finger this far apart: never a controller (one grip value)
    QUEST_STILL_M = 0.00001   # moved less than 0.01 mm since the last frame: standing still (a frozen, lost hand)
    QUEST_FROZEN_POSE_S = 0.5  # a controller's pose frozen this long: the Quest lost it (Virtual Desktop holds it)
    QUEST_FROZEN_M = 0.0002  # on a controller the fingers are drawn, not tracked: they don't move at all (0.2 mm)
    QUEST_TO_CTL_S = 0.8     # this long all of the above (and the controller itself moving): you hold the controller
    QUEST_TO_HAND_S = 0.4    # ... seen this long: the controller is down, the hand drives it
    QUEST_LOST_S = 0.5       # tracking lost this long: sorted out again (a controller put down comes back as a hand)
    QUEST_NODATA_S = 2.0     # tracked, moving, SteamVR's laser off, and finger data in under half the frames this
                             # long: a controller without finger data (Virtual Desktop without Emulate Index)

    def _q(self, side, now):
        q = self._qm.get(side)
        if q is None:
            q = self._qm[side] = {"mode": "unknown", "t": -1e9, "win": None, "alive": None, "live": None, "n": 0,
                                  "last": -1e9, "lost": None, "nd": None, "tips": None, "pos": None}
        return q

    def _quest_tick(self, now):
        """Every frame, for a Quest's hands (AUTO only): a controller whose tracking is lost for a moment is sorted
        out again; a device that is tracked and moving but sends hardly any finger data while SteamVR's laser is
        off is a controller (no finger data without Emulate Index controllers in Virtual Desktop)."""
        if self.cfg.get("quest_hands", "auto") != "auto":
            return
        for side, idx in self._quest_ctl.items():
            q = self._q(side, now)
            if not self.pose_ok(idx):
                q["lost"] = q["lost"] or now
                q["nd"] = None
                if q["mode"] == "ctl" and now - q["lost"] >= self.QUEST_LOST_S:
                    self._quest_switch(side, q, "unknown", "tracking lost for a moment: sorted out again, as a hand "
                                                           "until it is clear")
                continue
            q["lost"] = None
            dm = self.device_m(idx) if hasattr(self, "device_m") else None
            if dm is not None:                          # Virtual Desktop holds a lost hand or controller where it was
                p = np.asarray(dm, dtype=float)[:, 3]
                fz = q.get("fz")
                if fz is None or float(np.linalg.norm(p - fz[0])) > self.QUEST_STILL_M:
                    q["fz"] = (p.copy(), now)
                elif q["mode"] == "ctl" and now - fz[1] >= self.QUEST_FROZEN_POSE_S:
                    q["fz"] = (p.copy(), now)
                    self._quest_switch(side, q, "unknown", "it stands frozen, the Quest lost it: sorted out again, "
                                                           "as a hand until it is clear")
                    continue
            if q["mode"] != "unknown" or getattr(self, "_laser_input", False) or self._resting(idx, now, 2.0):
                q["nd"] = None
                continue
            nd = q["nd"]
            if nd is None:
                nd = q["nd"] = {"t0": now, "f": 0, "d": 0}
            nd["f"] += 1
            nd["d"] += now - q["t"] < 0.05
            if now - nd["t0"] >= self.QUEST_NODATA_S:
                if nd["f"] >= 20 and nd["d"] < nd["f"] / 10:   # (a hand the Quest loses now and then sends some)
                    self._quest_switch(side, q, "ctl", "finger data in only %d%% of frames: works as a controller"
                                       % round(100.0 * nd["d"] / nd["f"]))
                q["nd"] = None

    def _quest_seen(self, side, c, now, ti=None, tips4=None, pos=None, ok=True):
        """Hand or controller, from a Quest's finger data: curls c (thumb, index, middle, ring, little; 0 =
        straight, as Virtual Desktop reports them), ti = thumb tip to index tip (m), tips4 = the four fingertips in
        the hand's own frame, pos = where the device is, ok = its pose is tracked.

        Virtual Desktop draws a controller's fingers from its buttons: the middle, ring and little finger are one grip
        value (exactly the same, always), the index finger lies at exactly 0 (off the trigger) or 0.2 (resting on it)
        and goes on from 0.2 only when the trigger is pulled, the thumb sits at 0.766 on the stick. A real hand's
        fingers differ and move on their own. When the Quest loses a hand, Virtual Desktop freezes it where it was,
        fingers straight: then nothing moves at all, unlike a controller in your hand (0.9.18 took that for a
        controller and switched SteamVR's laser on; and took a controller for a hand when the index finger left
        the trigger)."""
        q = self._q(side, now)
        q["t"] = now
        idx, mrp = c[1], c[2:5]
        spread = max(mrp) - min(mrp)
        tied = spread <= 0.0005
        clamped = tied and (max(mrp) <= 0.0005 or min(mrp) >= 0.9995)
        idx_rest = idx <= 0.001 or abs(idx - 0.2) <= 0.001
        ctl_ev = tied and (not clamped or idx_rest)
        # values a controller never has: the three fingers apart, or the index finger between 0 and the trigger
        hand_ev = spread >= self.QUEST_SPREAD_HAND or 0.002 < idx < 0.198
        # values only a controller has: the index finger resting on the trigger, a half pressed grip, the thumb on
        # the stick (a hand lying open has all four at 0 too: then the fingertips must stand still as well)
        unique = abs(idx - 0.2) <= 0.001 or (tied and not clamped) or abs(c[0] - 0.766) <= 0.001
        moved = 0.0
        if pos is not None:
            if q["pos"] is not None:
                moved = float(np.linalg.norm(pos - q["pos"]))
            q["pos"] = pos
        moving = moved > self.QUEST_STILL_M
        tips4 = None if tips4 is None else np.asarray(tips4, dtype=float)
        if q["mode"] != "ctl":
            # the last QUEST_TO_CTL_S, all drawn from buttons: is it a controller in your hand?
            w = q.get("cq")
            if not (ctl_ev and ok and not hand_ev) or w is None:
                w = q["cq"] = collections.deque()
            if ctl_ev and ok and not hand_ev:
                w.append((now, moving, unique, tips4, moved, c[0]))
                while w and now - w[0][0] > self.QUEST_TO_CTL_S:
                    w.popleft()
                if len(w) >= 8 and now - w[0][0] >= self.QUEST_TO_CTL_S - 0.05:
                    n = len(w)
                    # a controller in your hand never stands still (a frame may repeat the last pose now and then)
                    held = sum(1 for x in w if x[1]) >= 0.5 * n and sum(x[4] for x in w) >= 0.0005
                    nu = sum(1 for x in w if x[2])
                    dev = 0.0
                    if not nu:
                        ref = w[0][3]
                        if ref is None:
                            dev = 1.0
                        else:
                            dev = max(float(np.max(np.abs(x[3] - ref))) if x[3] is not None else 1.0 for x in w)
                    if held and (nu or dev <= self.QUEST_FROZEN_M):
                        th = [x[5] for x in w]
                        self._quest_switch(side, q, "ctl", "fingers drawn from the buttons (index %.2f, grip %.2f, "
                                           "thumb %.2f-%.2f, %s), moved %.1f mm in %.1f s" % (
                                               idx, mrp[0], min(th), max(th),
                                               "button values in %d%% of frames" % round(100.0 * nu / n)
                                               if nu else "fingertips still (%.2f mm)" % (1000 * dev),
                                               1000 * sum(x[4] for x in w), now - w[0][0]))
                        q["cq"] = None
                        return
        else:
            q["cq"] = None
        if q["mode"] == "hand":
            q["hq"] = None
            return
        # a controller (or not sorted out yet): values no controller has, most of the time for a moment = a hand
        hq = q.get("hq")
        if hq is None or (hq and now - hq[-1][0] > 0.3):
            hq = q["hq"] = collections.deque()
        hq.append((now, hand_ev, spread, idx))
        while hq and now - hq[0][0] > self.QUEST_TO_HAND_S:
            hq.popleft()
        q["last"] = now
        if len(hq) >= 6 and now - hq[0][0] >= self.QUEST_TO_HAND_S - 0.05:
            nh = sum(1 for x in hq if x[1])
            if nh >= 0.6 * len(hq):
                sp = max(x[2] for x in hq if x[1])
                ix = next(x[3] for x in reversed(hq) if x[1])
                self._quest_switch(side, q, "hand", "fingers move on their own in %d%% of frames (middle/ring/"
                                   "little up to %.2f apart, index %.2f)" % (round(100.0 * nh / len(hq)), sp, ix))
                q["hq"] = None
                return

    QUEST_TOASTS = {"hand": "QUEST: HANDS", "ctl": "QUEST: CONTROLLER"}

    def _quest_switch(self, side, q, mode, why=""):
        q["mode"], q["win"], q["alive"], q["live"], q["n"], q["nd"] = mode, None, None, None, 0, None
        q["hq"] = q["cq"] = None
        text = {"hand": "Quest hand tracking: works as a bare hand", "ctl": "Quest controller in your hand: works as a "
                "controller", "unknown": "Quest hand or controller?"}[mode]
        self.log("%s hand: %s%s" % (side, text, " (%s)" % why if why else ""))
        if mode in self.QUEST_TOASTS and q.get("shown") != mode:     # shown on the panel once per change
            q["shown"] = mode
            self.quest_events.append(self.QUEST_TOASTS[mode])

    def pose_ok(self, idx):
        if idx is None or idx >= openvr.k_unMaxTrackedDeviceCount:
            return False
        p = self.poses[idx]
        return bool(p.bPoseIsValid and p.bDeviceIsConnected and p.eTrackingResult == openvr.TrackingResult_Running_OK)

    def _hand_offset(self, side):
        """Fingertip offset from a tracked hand's pose: from CALIBRATE FINGER if done, else learnt from finger
        tracking (either hand, mirrored)."""
        mirror = np.array([-1.0, 1.0, 1.0])
        other = "left" if side == "right" else "right"
        if side in self.calib_pose:
            return self.calib_pose[side]
        if other in self.calib_pose:
            return self.calib_pose[other] * mirror
        off = self.learnt.get(side)
        if off is not None:
            return off
        other = self.learnt.get("left" if side == "right" else "right")
        if other is not None:
            return other * np.array([-1.0, 1.0, 1.0])
        return np.array(self.cfg["hand_tip_offset"])

    def _learn(self, side, p):
        """Remembers where the index fingertip sits when the finger is stretched out (for frames without finger data)."""
        if np.linalg.norm(p) < 0.09:      # finger bent: not a pointing pose
            return
        old = self.learnt.get(side)
        self.learnt[side] = p.copy() if old is None else old * 0.95 + p * 0.05
        now = time.time()
        if now - self._learn_saved > 30:
            self._learn_saved = now
            try:
                with open(self.cfg["offsets_path"], "w") as f:
                    json.dump({k: [float(x) for x in v] for k, v in self.learnt.items()}, f)
            except OSError:
                pass

    def fingertips(self):
        """{side: world position of the index fingertip} for every tracked hand.

        Order per hand: a bare hand with finger tracking; a bare hand seen by hand tracking without finger data
        (for example while a controller lying on the desk still holds that hand's slot in SteamVR); a controller's
        finger tracking; any device in the hand's slot plus a fixed offset. A hand lost for a moment keeps its last
        fingertip for grace_ms, so a short tracking drop doesn't blink the dot or break a press."""
        now = time.time()
        hands = self._hand_devices(now)
        hand_idx = set(hands.values())
        skel = {}
        if self.inp is not None:
            try:
                self.inp.updateActionState(self.sets)
            except Exception:
                pass
            for side, act in self.skel.items():
                try:
                    data = self.inp.getSkeletalActionData(act)
                    if not data.bActive:
                        continue
                    info = self.inp.getOriginTrackedDeviceInfo(data.activeOrigin)
                    self.inp.getSkeletalBoneData(act, openvr.VRSkeletalTransformSpace_Model,
                                                 openvr.VRSkeletalMotionRange_WithoutController, self.bones)
                    dev = info.trackedDeviceIndex
                    if dev == self._quest_ctl.get(side) and self.cfg.get("quest_hands", "auto") == "auto":
                        try:                                   # a Quest: hand or controller? (from the fingers)
                            sm = self.inp.getSkeletalSummaryData(act, openvr.VRSummaryType_FromDevice)
                            curls = [float(sm.flFingerCurl[k]) for k in range(5)]
                            tips4 = np.array([[self.bones[k].position.v[0], self.bones[k].position.v[1],
                                               self.bones[k].position.v[2]] for k in FINGER_TIPS4])
                            ti = float(np.linalg.norm(tips4[0] - np.array([self.bones[THUMB_TIP].position.v[j] for j in range(3)])))
                            dmq = self.device_m(dev)
                            self._quest_seen(side, curls, now, ti=ti, tips4=tips4,
                                             pos=None if dmq is None else dmq[:, 3].copy(), ok=self.pose_ok(dev))
                            self._rec_q[side] = (now, curls, tips4, ti)       # for the BLACK BOX
                        except Exception as e:
                            if not getattr(self, "_quest_err", None):
                                self._quest_err = True
                                self.log("Quest finger data: can't read it (%r)" % e)
                    if dev in hand_idx or not self._resting(dev, now):     # no hand drawn on a controller on the desk
                        self.hand_bones[side] = (dev,
                                                 np.array([[b.position.v[0], b.position.v[1], b.position.v[2]] for b in self.bones[:26]]),
                                                 now)
                    p = self.bones[INDEX_TIP].position.v
                    q = self.bones[THUMB_TIP].position.v
                    mid = self.bones[INDEX_MID].position.v
                    tip = np.array([p[0], p[1], p[2]], dtype=float)
                    thumb = np.array([q[0], q[1], q[2]], dtype=float)
                    self.raw_tip[side] = (info.trackedDeviceIndex, tip.copy(), now)
                    # hand trackers tend to put the "tip" short of the real fingertip: reach on along the finger
                    reach = self.cfg.get("tip_reach_m", 0.03)
                    if side in self.calib and info.trackedDeviceIndex in hand_idx:
                        tip = tip + self.calib[side]          # calibrated: where you really touch
                    elif reach and info.trackedDeviceIndex in hand_idx:
                        d = tip - np.array([mid[0], mid[1], mid[2]], dtype=float)
                        n = float(np.linalg.norm(d))
                        if n > 1e-4:
                            tip = tip + d / n * reach
                    skel[side] = (info.trackedDeviceIndex, tip, thumb)
                except Exception:
                    continue
        # SteamVR held the finger data back (a game has the focus): take it straight from UmeFrame's driver
        ume_sides = set()
        if self.ume is not None:
            for side in ("left", "right"):
                if side in skel or hands.get(side) is None:
                    continue
                b = self.ume.get(side)
                if b is None:
                    continue
                dev = hands[side]
                self.hand_bones[side] = (dev, b[:26].copy(), now)
                tip, thumb, mid = b[INDEX_TIP].copy(), b[THUMB_TIP].copy(), b[INDEX_MID]
                self.raw_tip[side] = (dev, tip.copy(), now)
                reach = self.cfg.get("tip_reach_m", 0.03)
                if side in self.calib:
                    tip = tip + self.calib[side]
                elif reach:
                    d = tip - mid
                    n = float(np.linalg.norm(d))
                    if n > 1e-4:
                        tip = tip + d / n * reach
                skel[side] = (dev, tip, thumb)
                ume_sides.add(side)
        # how often finger data comes in (logged every 30 s while hands are seen)
        st = getattr(self, "_fstats", None) or {"t": now, "left": [0, 0, 0], "right": [0, 0, 0]}
        self._fstats = st
        for side in ("left", "right"):
            if hands.get(side) is not None:
                st[side][1] += 1
                st[side][0] += side in skel
                st[side][2] += side in ume_sides
        if now - st["t"] > 30:
            parts = ["%s %d%%%s" % (sd, round(100.0 * st[sd][0] / st[sd][1]),
                                    " (%d%% from UmeFrame)" % round(100.0 * st[sd][2] / st[sd][1]) if st[sd][2] else "")
                     for sd in ("left", "right") if st[sd][1]]
            if parts:
                self.log("finger data in the last 30 s: " + ", ".join(parts))
            self._fstats = {"t": now, "left": [0, 0, 0], "right": [0, 0, 0]}
        out = {}
        self.pinch = {}
        for side, (dev, tip_l, thumb_l) in skel.items():
            dm = self.device_m(dev)
            if dm is not None:      # thumb and index tips together = a pinch (used to grab the panel)
                a, b = dm[:, :3] @ tip_l + dm[:, 3], dm[:, :3] @ thumb_l + dm[:, 3]
                self.pinch[side] = (float(np.linalg.norm(a - b)), (a + b) / 2)
        for side, role in (("left", openvr.TrackedControllerRole_LeftHand), ("right", openvr.TrackedControllerRole_RightHand)):
            s = skel.get(side)
            hd = hands.get(side)
            tip, bare = None, True
            if s and s[0] in hand_idx and self.pose_ok(s[0]):
                dm = self.device_m(s[0])
                tip = dm[:, :3] @ s[1] + dm[:, 3]
                self._learn(side, s[1])
                self._live[side] = (s[1].copy(), now)       # where the fingertip was on this hand just now
                self._note(side, "finger tracking, bare hand (device %d, tip %.3f m from the hand pose)" % (s[0], float(np.linalg.norm(s[1]))))
            elif hd is not None and self.pose_ok(hd):
                dm = self.device_m(hd)
                live = self._live.get(side)
                # finger data drops for a moment: keep the fingertip where it last was on the hand, so it doesn't jump
                off = live[0] if live and now - live[1] < 2.0 else self._hand_offset(side)
                tip = dm[:, :3] @ off + dm[:, 3]
                ctl = self.sys.getTrackedDeviceIndexForControllerRole(role)
                why = ("; the controller (device %d) still holds the %s-hand slot, HandDeck ignores it" % (ctl, side)
                       if ctl not in (openvr.k_unTrackedDeviceIndexInvalid, hd) else "")
                self._note(side, "bare hand without finger data (device %d): fingertip from the hand pose%s" % (hd, why))
            elif self._recent_bare(side, now):
                out[side] = self._last[side][0]      # bare hand lost for a moment: don't jump to the controller
                continue
            elif s and self.device_m(s[0]) is not None and not self._resting(s[0], now):
                bare = False
                dm = self.device_m(s[0])
                tip = dm[:, :3] @ s[1] + dm[:, 3]
                self._note(side, "finger tracking, controller (device %d, tip %.3f m from the hand pose)" % (s[0], float(np.linalg.norm(s[1]))))
            else:
                idx = self.sys.getTrackedDeviceIndexForControllerRole(role)
                dm = self.device_m(idx) if idx != openvr.k_unTrackedDeviceIndexInvalid else None
                if dm is not None and idx not in hand_idx and self._resting(idx, now):
                    dm = None      # a controller lying on the desk (hasn't moved for 4 s): not your finger
                if dm is not None:
                    bare = idx in hand_idx
                    off = self._hand_offset(side) if bare else self.ctl_tip_offset(side)
                    tip = dm[:, :3] @ off + dm[:, 3]
                    self._note(side, "hand pose only, no finger data (device %d): using the fixed fingertip offset" % idx)
            if tip is not None:
                tip = self._smooth(side, tip, now)
                self._last[side] = (tip, now, bare)
                out[side] = tip
            elif side in self._last and now - self._last[side][1] <= self.cfg["grace_s"]:
                out[side] = self._last[side][0]
            else:
                self._last.pop(side, None)
                self._filt.pop(side, None)
                self._note(side, "not tracked")
        return out

    def ctl_tip_offset(self, side):
        """Where a controller presses (its tip, in the controller's own frame): from CALIBRATE FINGER done with the
        controller, else fallback_tip_offset in config.ini."""
        if side in self.calib_ctl:
            return self.calib_ctl[side]
        other = "left" if side == "right" else "right"
        if other in self.calib_ctl:
            return self.calib_ctl[other] * np.array([-1.0, 1.0, 1.0])
        return np.array(self.cfg["fallback_tip_offset"])

    def ctl_index(self, side):
        """The real controller (not a tracked bare hand) in that hand's slot, or None."""
        role = openvr.TrackedControllerRole_LeftHand if side == "left" else openvr.TrackedControllerRole_RightHand
        idx = self.sys.getTrackedDeviceIndexForControllerRole(role)
        if idx == openvr.k_unTrackedDeviceIndexInvalid or idx in set(self._hand_devices(time.time()).values()):
            return None
        return idx

    def bare_hands_tracked(self, now=None):
        """True while hand tracking really sees a hand (in the last 3 s). UmeFrame's hands stay in SteamVR as devices
        when its tracking is off; those don't count."""
        now = now or time.time()
        for idx in self._hand_devices(now).values():
            if self.pose_ok(idx):
                self._bare_seen = now
        return now - getattr(self, "_bare_seen", -1e9) < 3.0

    def _resting(self, idx, now, rest_s=4.0):
        """True for a controller that hasn't moved for rest_s (put down on the desk)."""
        try:
            v = self.poses[idx].vVelocity.v
            if abs(v[0]) + abs(v[1]) + abs(v[2]) > 0.06:
                self._moved[idx] = now
        except (AttributeError, IndexError, TypeError):
            return False
        try:
            w = self.poses[idx].vAngularVelocity.v
            if abs(w[0]) + abs(w[1]) + abs(w[2]) > 0.35:
                self._moved[idx] = now
        except (AttributeError, IndexError, TypeError):
            pass
        return now - self._moved.setdefault(idx, now) > rest_s

    # --- finger calibration: touch three dots on the panel ------------------------------------------
    def calib_capture(self, side, target, controller=False):
        """The fingertip is held still on target (a world point on the panel). Returns {"tip": how far off the
        tracked fingertip is, in the hand's own frame (None without fresh finger data), "pose": where the target
        sits from the bare hand's pose (used while finger data is missing)}, or None without a tracked bare hand."""
        now = time.time()
        target = np.asarray(target, dtype=float)
        out = {"tip": None, "pose": None}
        r = self.raw_tip.get(side)
        if r is not None and now - r[2] <= 0.3 and r[0] in set(self._hand_devices(now).values()):
            dm = self.device_m(r[0])
            if dm is not None:
                out["tip"] = dm[:, :3].T @ (target - dm[:, 3]) - r[1]
        hd = self._hand_devices(now).get(side)
        if hd is not None and self.pose_ok(hd):
            dm = self.device_m(hd)
            if dm is not None:
                out["pose"] = dm[:, :3].T @ (target - dm[:, 3])
        out["ctl"] = None
        ci = self.ctl_index(side)
        if controller:                       # the controller's front is on the dot: only the controller counts
            out["tip"] = out["pose"] = None
        if out["tip"] is None and out["pose"] is None and ci is not None and self.pose_ok(ci):
            dm = self.device_m(ci)          # no bare hand: calibrate where the controller's tip touches
            if dm is not None:
                out["ctl"] = dm[:, :3].T @ (target - dm[:, 3])
        return out if out["pose"] is not None or out["tip"] is not None or out["ctl"] is not None else None

    def calib_set(self, side, caps):
        tips = [c["tip"] for c in caps if c.get("tip") is not None]
        poses = [c["pose"] for c in caps if c.get("pose") is not None]
        d = np.mean(np.array(tips), axis=0) if len(tips) == len(caps) else None
        q = np.mean(np.array(poses), axis=0) if len(poses) == len(caps) else None
        if d is not None and float(np.linalg.norm(d)) > 0.09:
            self.log("finger calibration for the %s hand: fingertip part refused, %.1f cm is too far (tracking jumped?)" % (side, 100 * float(np.linalg.norm(d))))
            d = None
        if q is not None:
            spread = max(float(np.linalg.norm(x - q)) for x in poses)
            if not 0.04 <= float(np.linalg.norm(q)) <= 0.25 or spread > 0.03:
                self.log("finger calibration for the %s hand: hand pose part refused (%.1f cm from the hand, spread %.1f cm)" % (
                    side, 100 * float(np.linalg.norm(q)), 100 * spread))
                q = None
        ctls = [c["ctl"] for c in caps if c.get("ctl") is not None]
        g = np.mean(np.array(ctls), axis=0) if ctls and len(ctls) == len(caps) else None
        if g is not None:
            spread = max(float(np.linalg.norm(x - g)) for x in ctls)
            if not 0.0 <= float(np.linalg.norm(g)) <= 0.25 or spread > 0.03:
                self.log("finger calibration for the %s controller refused (%.1f cm from the controller, spread %.1f cm)" % (
                    side, 100 * float(np.linalg.norm(g)), 100 * spread))
                g = None
        if d is None and q is None and g is None:
            return False
        if d is not None:
            self.calib[side] = d
        if q is not None:
            self.calib_pose[side] = q
        if g is not None:
            self.calib_ctl[side] = g
            self.log("finger calibration for the %s controller: it presses %.1f cm from the controller's centre" % (
                side, 100 * float(np.linalg.norm(g))))
        try:
            data = {k: [float(x) for x in v] for k, v in self.calib.items()}
            data.update({k + "_pose": [float(x) for x in v] for k, v in self.calib_pose.items()})
            data.update({k + "_ctl": [float(x) for x in v] for k, v in self.calib_ctl.items()})
            with open(self.calib_path, "w") as f:
                json.dump(data, f)
        except OSError:
            pass
        if d is not None or q is not None:
            self.log("finger calibration for the %s hand: %s" % (side, "; ".join(
            ([("fingertip moves %.1f cm" % (100 * float(np.linalg.norm(d))))] if d is not None else []) +
            ([("tip %.1f cm from the hand pose without finger data" % (100 * float(np.linalg.norm(q))))] if q is not None else []))))
        return True

    def _recent_bare(self, side, now):
        last = self._last.get(side)
        return bool(last and last[2] and now - last[1] <= self.cfg["grace_s"])

    def _smooth(self, side, p, now):
        """One Euro filter: steadies a shaky fingertip when it is still, follows it closely when it moves."""
        if self.cfg.get("smooth_hz", 1.2) <= 0:
            return p
        f = self._filt.get(side)
        if f is None or now - f["t"] > 0.5:
            self._filt[side] = {"x": p.copy(), "dx": np.zeros(3), "t": now}
            return p
        dt = max(1e-3, now - f["t"])
        a_d = 1.0 / (1.0 + 1.0 / (2 * math.pi * 1.0 * dt))          # derivative cutoff 1 Hz
        dx = (p - f["x"]) / dt
        f["dx"] = f["dx"] + a_d * (dx - f["dx"])
        cutoff = self.cfg.get("smooth_hz", 1.2) + 0.6 * float(np.linalg.norm(f["dx"]) * 10)
        a = 1.0 / (1.0 + 1.0 / (2 * math.pi * cutoff * dt))
        f["x"] = f["x"] + a * (p - f["x"])
        f["t"] = now
        return f["x"].copy()

    def _note(self, side, what):
        """Logs how each hand is tracked: a change is written once it has lasted half a second (no flicker)."""
        key = what.split(" (")[0]
        now = time.time()
        pend = self._pending.get(side)
        if self._hand_src.get(side) == key:
            self._pending.pop(side, None)
            return
        if pend is None or pend[0] != key:
            self._pending[side] = (key, now, what)
            return
        if now - pend[1] >= 0.5:
            self._hand_src[side] = key
            self._pending.pop(side, None)
            self.log("%s hand: %s" % (side, pend[2]))

    # --- two-finger laser: index and middle finger out and together, ring and little finger in -------------
    @staticmethod
    def _straight(b, f0):
        """How straight a finger is (1 = straight): bones f0+1..f0+4 are proximal, middle, distal, tip."""
        p = b[f0 + 1:f0 + 5]
        seg = float(np.linalg.norm(p[1] - p[0]) + np.linalg.norm(p[2] - p[1]) + np.linalg.norm(p[3] - p[2]))
        return float(np.linalg.norm(p[3] - p[0])) / seg if seg > 1e-4 else 0.0

    def two_finger(self, side, now=None):
        """The two-finger laser of one hand: {"o": origin, "d": direction (world), "trigger": thumb down (bool)},
        or None while the hand doesn't make the gesture. Like a finger gun: the thumb pressed down onto the side of
        the hand is the trigger."""
        now = now or time.time()
        g = self._gun.setdefault(side, {"on": False, "since": 0.0, "down": False, "seen": 0.0})
        hb = self.hand_bones.get(side)
        if not hb or now - hb[2] > 0.2:
            g["on"] = g["down"] = False
            return None
        dev, b, _t = hb
        dm = self.device_m(dev)
        if dm is None:
            return None
        si, sm, sr, sl = (self._straight(b, f) for f in (6, 11, 16, 21))
        apart = float(np.linalg.norm(b[10] - b[15]))
        want = si > 0.88 and sm > 0.88 and sr < 0.80 and sl < 0.80 and apart < 0.035
        stay = si > 0.80 and sm > 0.80 and sr < 0.90 and sl < 0.90 and apart < 0.05
        if not g["on"]:
            if want:
                g["since"] = g["since"] or now
                if now - g["since"] >= 0.15:
                    g["on"] = True
                    self.log("%s hand: two-finger laser" % side)
            else:
                g["since"] = 0.0
        elif not stay:
            g["seen"] = g["seen"] or now
            if now - g["seen"] > 0.2:
                g["on"], g["down"], g["since"], g["seen"] = False, False, 0.0, 0.0
                g["armed"], g["aim"], g["d"] = False, None, None
                st = g.get("stats")
                if st and st["hi"] > 0:
                    self.log("%s hand: finger gun off (thumb %.1f-%.1f cm, %d shots)" % (side, 100 * st["lo"], 100 * st["hi"], st["shots"]))
                g.pop("stats", None)
        else:
            g["seen"] = 0.0
        if not g["on"]:
            return None
        # thumb tip to the side of the index finger's first bone. Like a revolver's hammer: thumb UP cocks it
        # (a big, easy-to-track move), thumb down onto the index finger fires. While the thumb travels down the aim
        # is held where it was when the thumb was up, so the shot lands where you aimed (no jump as the hand tenses).
        a, c = b[7], b[8]
        ab = c - a
        k = float(np.clip((b[5] - a) @ ab / max(float(ab @ ab), 1e-9), 0, 1))
        dist = float(np.linalg.norm(b[5] - (a + ab * k)))
        tip = (b[10] + b[15]) / 2
        base = (b[7] + b[12]) / 2
        o = dm[:, :3] @ tip + dm[:, 3]
        d = dm[:, :3] @ (tip - base)
        d = d / max(float(np.linalg.norm(d)), 1e-6)
        if g.get("d") is not None:                       # a little steadier
            d = g["d"] * 0.5 + d * 0.5
            d = d / max(float(np.linalg.norm(d)), 1e-6)
        g["d"] = d
        arm_m = self.cfg.get("thumb_arm_m", 0.05)
        fire_m = self.cfg.get("thumb_fire_m", 0.035)
        rel_m = self.cfg.get("thumb_release_m", 0.04)
        st = g.setdefault("stats", {"lo": 9.0, "hi": 0.0, "shots": 0, "since": now})
        st["lo"], st["hi"] = min(st["lo"], dist), max(st["hi"], dist)
        if dist > arm_m:                                  # cocked: aim follows the fingers
            if not g.get("armed"):
                g["armed"] = True
            g["down"] = False
            g["aim"], g["aim_t"] = (o, d), now
        elif g["down"]:
            if dist > rel_m:
                g["down"] = False
        elif g.get("armed") and dist < fire_m:            # hammer falls: fire, at the held aim
            g["down"], g["armed"] = True, False
            st["shots"] += 1
        elif g.get("armed") and now - g.get("aim_t", now) > 0.6:
            g["armed"] = False                            # thumb hovering half-way: not a shot
        held = (g["down"] or (g.get("armed") and dist <= arm_m)) and g.get("aim") and now - g.get("aim_t", 0) < 1.5
        if held:
            o, d = g["aim"]
        return {"o": o, "d": d, "trigger": g["down"], "thumb": dist, "armed": bool(g.get("armed"))}

    def gun_stats(self, side):
        """The thumb's range during the last finger-gun use, then forgets it (for the log: tuning the trigger)."""
        g = self._gun.get(side) or {}
        return g.pop("stats", None)

    def fist(self, side, now=None):
        """A closed hand (all four fingers bent): (closed, palm point in the world), or None without finger data.
        Closing needs all four fingers bent; it counts as open again once two of them are straight."""
        now = now or time.time()
        hb = self.hand_bones.get(side)
        if not hb or now - hb[2] > 0.2:
            return None
        dev, b, _t = hb
        dm = self.device_m(dev)
        if dm is None:
            return None
        st = [self._straight(b, f) for f in (6, 11, 16, 21)]
        f = self._fist.setdefault(side, False)
        # closed: the index finger bent (a pointing finger is never a fist), three of the four fingers well bent and
        # none straight (tracking often loses the little finger)
        if not f and st[0] < 0.6 and sorted(st)[2] < 0.7 and max(st) < 0.85:
            f = True
        elif f and st[0] > 0.8:
            f = False                       # the index finger straightened: not a fist any more
        elif f and sum(1 for s in st if s > 0.85) >= 2:
            f = False
        self._fist[side] = f
        palm = np.mean(b[[7, 12, 17, 22]], axis=0)
        return f, dm[:, :3] @ palm + dm[:, 3]

    def ray_panel(self, o, d):
        """Where a ray meets the panel: (u, v, world point) or None if it misses."""
        if self.panel_m is None or self.tex_w is None:
            return None
        m = self.panel_m
        n = m[:, 2]
        den = float(d @ n)
        if abs(den) < 1e-6:
            return None
        s = float((m[:, 3] - o) @ n) / den
        if s <= 0 or s > 5:
            return None
        p = o + d * s
        u, v, _dist, inside = self.to_panel(p)
        return (u, v, p) if inside else None

    def draw_beam(self, o=None, end=None, on_panel=False, armed=True):
        """The laser beam from the fingers (a thin overlay turned towards the eyes); no arguments hides it."""
        try:
            slot = self._beam_slot()
            if slot is None:
                return
            h = self.hmd_m()
            if o is None or h is None:
                self._hide(slot)
                return
            v = end - o
            ln = float(np.linalg.norm(v))
            ax = self._facing(v / ln, (o + end) / 2, h[:, 3]) if ln > 0.01 else None
            if ax is None:
                self._hide(slot)
                return
            m = np.zeros((3, 4))
            m[:, 0], m[:, 1], m[:, 2], m[:, 3] = ax[0], ax[1], ax[2], (o + end) / 2
            t = 0.004 if on_panel else 0.0025
            bw, bh = self._beam_tex[1], self._beam_tex[2]
            self._place(slot, m, ln, min(1.0, (ln / t) / (bw / bh)))
            a = (0.95 if on_panel else 0.45) * (1.0 if armed else 0.55)    # thumb up (cocked): brighter
            if abs(slot.get("a", -1) - a) > 0.01:
                self.ov.setOverlayAlpha(slot["o"], a)
                slot["a"] = a
        except openvr.OpenVRError:
            pass

    def _beam_slot(self):
        if getattr(self, "_beam", None) is not None:
            return self._beam or None
        bw, bh = 2048, 4
        a = np.zeros((bh, bw, 4))
        a[..., 0], a[..., 1], a[..., 2] = 110, 220, 235
        a[..., 3] = np.array([90, 255, 255, 90])[:, None]
        self._beam_tex = (self._tex(a), bw, bh)
        try:
            o = self.ov.createOverlay("shogy.handdeck.beam", "HandDeck laser")
            self.ov.setOverlayRaw(o, self._beam_tex[0], bw, bh, 4)
            self.ov.setOverlaySortOrder(o, 15)
            self._beam = {"o": o, "kind": "beam", "w": 0.0, "u": 1.0, "shown": False}
        except openvr.OpenVRError as e:
            self.log("can't draw the laser beam (%r)" % e)
            self._beam = False
        return self._beam or None

    def controllers_active(self, now=None, rest_s=4.0):
        """True while a real controller (not a tracked bare hand) is in use, i.e. not lying still on the desk for
        rest_s."""
        now = now or time.time()
        hand_idx = set(self._hand_devices(now).values())
        for role in (openvr.TrackedControllerRole_LeftHand, openvr.TrackedControllerRole_RightHand):
            idx = self.sys.getTrackedDeviceIndexForControllerRole(role)
            if idx == openvr.k_unTrackedDeviceIndexInvalid or idx in hand_idx or self.device_m(idx) is None:
                continue
            if not self._resting(idx, now, rest_s):
                return True
        return False

    def ctl_in_hand(self, side, now=None, rest_s=2.0):
        """The controller in that hand's slot while it is held (moved in the last rest_s), else None."""
        now = now or time.time()
        idx = self.ctl_index(side)
        if idx is None or not self.pose_ok(idx) or self._resting(idx, now, rest_s):
            return None
        return idx

    def arm_trackable(self, side, now=None):
        """Something the arm panel and the watch can follow on that side: a hand that hand tracking sees, or a
        controller in that hand."""
        now = now or time.time()
        hd = self._hand_devices(now).get(side)
        if hd is not None and self.pose_ok(hd) and self.bare_hands_tracked(now):
            return True
        return self.ctl_in_hand(side, now) is not None

    BELT_DOWN_M = 0.58        # the virtual belt: this far below your eyes ...
    BELT_FORWARD_M = 0.35     # ... and this far in front of you
    BELT_TURN_DEG = 40        # it turns with you once you have turned further than this

    def follow_belt(self, now=None):
        """VIRTUAL BELT: with no hand tracking and no controller in your hand, the arm panel sits at your waist,
        in front of you, tilted up to your eyes (look down to see it). It follows where you are, and turns with you
        when you turn further than BELT_TURN_DEG (not with every look to the side). Returns True."""
        now = now or time.time()
        hf = self._head_frame()
        if hf is None:
            return False
        head, fwd, _right, up = hf
        b = getattr(self, "_belt", None)
        yaw = math.atan2(fwd[0], -fwd[2])
        if b is None or now - b["t"] > 1.0:
            b = self._belt = {"yaw": yaw, "pos": None, "t": now}
        dt = max(1e-3, now - b["t"])
        b["t"] = now
        d = (yaw - b["yaw"] + math.pi) % (2 * math.pi) - math.pi
        if abs(d) > math.radians(self.BELT_TURN_DEG):          # you turned: the belt comes round (90 deg a second)
            b["turning"] = True
        if b.get("turning"):
            step = math.radians(90) * dt
            b["yaw"] += max(-step, min(step, d))
            if abs(d) < math.radians(8):                       # in front of you again
                b["turning"] = False
        bf = np.array([math.sin(b["yaw"]), 0.0, -math.cos(b["yaw"])])
        right = np.cross(bf, up)
        pos = head + bf * self.BELT_FORWARD_M - up * self.BELT_DOWN_M
        k = min(1.0, dt / 0.25)                                # steadied: head bobbing doesn't shake it
        b["pos"] = pos if b["pos"] is None else b["pos"] + (pos - b["pos"]) * k
        to_eye = head - b["pos"]
        z = to_eye / max(float(np.linalg.norm(to_eye)), 1e-6)
        z = z - right * float(z @ right)
        z = z / max(float(np.linalg.norm(z)), 1e-6)
        y = np.cross(z, right)
        m = np.zeros((3, 4))
        m[:, 0], m[:, 1], m[:, 2], m[:, 3] = right, y, z, b["pos"]
        self.panel_m = m
        self.ov.setOverlayTransformAbsolute(self.panel, openvr.TrackingUniverseStanding, np_to_m34(self._ov_m(m)))
        if self.shown:
            self.ov.showOverlay(self.panel)
        return True

    def set_laser_input(self, on):
        """SteamVR's own laser on the panel: on while a controller is in use, off with bare hands (then the
        two-finger laser points instead), so no laser hangs from your hand all the time."""
        if on == getattr(self, "_laser_input", None):
            return
        self._laser_input = on
        try:
            for h in self._panels():
                self.ov.setOverlayFlag(h, openvr.VROverlayFlags_MakeOverlaysInteractiveIfVisible, bool(on))
            self.log("SteamVR laser on the panel: %s" % ("on (a controller is in use)" if on else "off (bare hands: two-finger laser)"))
        except Exception as e:
            self.log("SteamVR laser on the panel: can't change it (%r)" % e)

    def near_panel(self, p, front=0.12, margin=0.05, back=0.03):
        """True when a point is in front of the panel (or up to back behind its surface) and over it (or its side
        pages), give or take margin."""
        if self.panel_m is None or self.tex_w is None:
            return False
        m = self.panel_m
        loc = m[:, :3].T @ (p - m[:, 3])
        x0, x1, y0, y1 = self.side_bounds_m()
        return -back <= loc[2] <= front and x0 - margin <= loc[0] <= x1 + margin and y0 - margin <= loc[1] <= y1 + margin

    def panel_depth(self, p):
        """How far a point is in front of the panel (m; behind it: negative), or None without a panel."""
        if self.panel_m is None:
            return None
        m = self.panel_m
        return float((m[:, :3].T @ (p - m[:, 3]))[2])

    def width_m(self):
        """The panel's real width: our own setting, the wrist size, or what SteamVR gave its window.
        A wider picture (a Stream Deck XL's 8 columns) makes the panel wider, so the keys keep their size."""
        if self.dash_mode and self.dash_width:
            return self.dash_width
        wide = (getattr(self, "tex_w", None) or 768) / 768.0
        if self.cfg.get("anchor", "world") != "world":    # close to the eyes: a wide picture grows much less
            w = self.cfg["width_m"] * 0.6 * wide ** 0.33
        else:
            w = self.cfg["width_m"] * wide
        ea = getattr(self, "_wease", None)              # arm size <-> in-front size: quick (0.3 s), not a jump
        if ea:
            k = (time.time() - ea[0]) / 0.3
            if k >= 1:
                self._wease = None
            else:
                k = k * k * (3 - 2 * k)
                w = ea[1] + (w - ea[1]) * k
        return w

    def ease_width(self, from_w):
        """The next width changes grow or shrink smoothly from from_w (call width_tick() every frame)."""
        self._wease = (time.time(), float(from_w))

    def width_tick(self):
        """While the width eases: give SteamVR the width of this moment."""
        if getattr(self, "_wease", None) and not self.dash_mode:
            w = self.width_m()
            for h in self._panels():
                self.ov.setOverlayWidthInMeters(h, w)

    def _resized(self, w, h):
        """The panel picture changed size (another Stream Deck shape): laser and width follow."""
        self.cfg["panel_size"] = (w, h)
        try:
            sc = openvr.HmdVector2_t()
            sc.v[0], sc.v[1] = w, h
            for p in self._panels():
                self.ov.setOverlayMouseScale(p, sc)
            if self.dash_mode:
                self.mouse = (w, h)
            else:
                self.tex_w = w
                for p in self._panels():
                    self.ov.setOverlayWidthInMeters(p, self.width_m())
        except Exception as e:
            self.log("panel size change: %r" % e)

    def panel_point(self, u, v):
        """World position of pixel (u, v) of the panel itself."""
        s = self.px_m()
        mw, th = self._main_wh()
        m = self.panel_m
        return m[:, 3] + m[:, 0] * (u - mw / 2) * s + m[:, 1] * (th / 2 - v) * s

    def trigger_down(self, dev):
        """Is the controller's trigger (or the Frame's side button, the SteamVR laser's click) held? None = unknown."""
        try:
            ok, st = self.sys.getControllerState(dev)
        except Exception:
            return None
        if not ok:
            return None
        mask = (1 << openvr.k_EButton_SteamVR_Trigger) | (1 << openvr.k_EButton_A)
        if st.ulButtonPressed & mask:
            return True
        # the trigger's own axis (not always axis 1): half pulled counts, no need to squeeze it all the way
        tax = self._trigger_axes.get(dev) if hasattr(self, "_trigger_axes") else None
        if tax is None:
            tax = []
            for i in range(5):
                try:
                    t = self.sys.getInt32TrackedDeviceProperty(dev, openvr.Prop_Axis0Type_Int32 + i)
                except Exception:
                    t = None
                if t == openvr.k_eControllerAxis_Trigger:
                    tax.append(i)
            if not tax:
                tax = [1]
            if not hasattr(self, "_trigger_axes"):
                self._trigger_axes = {}
            self._trigger_axes[dev] = tax
        return any(st.rAxis[i].x > 0.4 for i in tax)

    def pick_pointer(self, target):
        """The controller whose laser points at target (the one being used), or None."""
        if self.panel_m is None:
            return None
        lc = getattr(self, "last_click", None)
        if lc and time.time() - lc[1] < 2.0 and self.device_m(lc[0]) is not None:
            return lc[0]                       # the controller that just clicked (not a tracked hand beside it)
        from .panel import LAYOUT
        b = LAYOUT.box(target)
        aim = self.panel_point((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
        best = None
        for role in (openvr.TrackedControllerRole_LeftHand, openvr.TrackedControllerRole_RightHand):
            idx = self.sys.getTrackedDeviceIndexForControllerRole(role)
            dm = self.device_m(idx) if idx != openvr.k_unTrackedDeviceIndexInvalid else None
            if dm is None:
                continue
            d = -dm[:, 2]
            to = aim - dm[:, 3]
            miss = float(np.linalg.norm(to - d * max(0.0, to @ d)))
            if best is None or miss < best[0]:
                best = (miss, idx)
        return best[1] if best else None

    def px_m(self):
        """Metres per picture pixel."""
        return self.width_m() / self.tex_w

    def _main_wh(self):
        return (self.main_w or self.tex_w), self.tex_h

    def to_panel(self, p):
        """World point -> (u, v) pixels of the panel itself (u from 0 to its width; side pages beyond) and signed
        distance in front of the panel (m). inside: on the panel picture (side pages included)."""
        m = self.panel_m
        loc = m[:, :3].T @ (p - m[:, 3])
        s = self.px_m()
        mw, th = self._main_wh()
        u = loc[0] / s + mw / 2
        v = th / 2 - loc[1] / s
        return u, v, loc[2], (-self.main_x0 <= u <= self.tex_w - self.main_x0 and 0 <= v <= th)

    def _ov_m(self, m):
        """The overlay's transform for the panel's: the picture's centre is off the panel's own centre by the side
        pages (none: the same)."""
        if m is None or not self.main_x0 and (self.main_w or self.tex_w) == self.tex_w:
            return m
        s = self.px_m()
        c = (self.main_x0 + (self.main_w or self.tex_w) / 2 - self.tex_w / 2) * s
        o = m.copy()
        o[:, 3] = m[:, 3] - m[:, 0] * c
        return o

    def _apply_ov(self):
        if self.panel_m is None or self.dash_mode:
            return
        try:
            for h in self._panels():
                self.ov.setOverlayTransformAbsolute(h, openvr.TrackingUniverseStanding, np_to_m34(self._ov_m(self.panel_m)))
        except openvr.OpenVRError:
            pass

    def side_bounds_m(self):
        """The whole picture (side pages included) from the panel's own centre, in metres: (x0, x1, y0, y1)."""
        s = self.px_m()
        mw, th = self._main_wh()
        return (-self.main_x0 - mw / 2) * s, (self.tex_w - self.main_x0 - mw / 2) * s, -th / 2 * s, th / 2 * s

    def resize_live(self, width_m, keep_local):
        """CORNER handle: the panel's size (SET SIZE) changes while you pull; the point keep_local (metres from the
        panel's centre, the opposite corner) stays where it is."""
        old = self.cfg["width_m"]
        if old <= 0 or self.panel_m is None:
            return
        k = width_m / old
        kl = np.asarray(keep_local, dtype=float)
        self.panel_m[:, 3] = self.panel_m[:, 3] + self.panel_m[:, :2] @ (kl[:2] - kl[:2] * k)
        self.cfg["width_m"] = width_m
        try:
            for h in self._panels():
                self.ov.setOverlayWidthInMeters(h, self.width_m())
        except openvr.OpenVRError:
            pass
        self._apply_ov()

    def show_dot(self, p, dim=False, facing=False):
        """The fingertip dot at p (None hides it); facing: turned towards your eyes (FINGER DOT ALWAYS, away from
        the panel), else lying on the panel."""
        try:
            self._show_dot(p, dim, facing)
        except openvr.OpenVRError:
            pass

    def _facing_m(self, p):
        """3x4 at p turned towards your eyes (a dot in the air)."""
        h = self.hmd_m()
        m = np.eye(3, 4)
        if h is not None:
            z = h[:, 3] - p
            nz = float(np.linalg.norm(z))
            if nz > 1e-4:
                z = z / nz
                x = np.cross(np.array([0.0, 1.0, 0.0]), z)
                if float(np.linalg.norm(x)) < 1e-4:
                    x = np.array([1.0, 0.0, 0.0])
                x = x / float(np.linalg.norm(x))
                m[:, 0], m[:, 1], m[:, 2] = x, np.cross(z, x), z
        m[:, 3] = p
        return m

    def _show_dot(self, p, dim=False, facing=False):
        if p is not None and dim != self.dot_dim:
            self.dot_dim = dim
            self._upload_dot(dim)
        if p is None:
            if self.dot_shown:
                self.ov.hideOverlay(self.dot)
                self.dot_shown = False
            return
        if facing or self.panel_m is None:
            m = self._facing_m(p)
        else:
            m = np.array(self.panel_m)
            m[:, 3] = p
        self.ov.setOverlayTransformAbsolute(self.dot, openvr.TrackingUniverseStanding, np_to_m34(m))
        if not self.dot_shown:
            self.ov.showOverlay(self.dot)
            self.dot_shown = True

    @staticmethod
    def _dot_picture(gold):
        n = 32
        a = np.zeros((n, n, 4), dtype=np.uint8)
        yy, xx = np.mgrid[0:n, 0:n]
        r = np.hypot(xx - n / 2 + 0.5, yy - n / 2 + 0.5)
        if gold:
            a[..., 0], a[..., 1], a[..., 2] = 255, 220, 120
            a[..., 3] = np.clip((n / 2 - r) * 80, 0, 255).astype(np.uint8)
        else:
            a[..., 0], a[..., 1], a[..., 2] = 150, 205, 225
            a[..., 3] = (np.clip((n / 2 - 3 - r) * 80, 0, 255) * 0.55).astype(np.uint8)
        return a

    def show_dot2(self, p, gold=False):
        """FINGER DOT ALWAYS: the dot on the other hand (faint; gold when both hands are main hands). Its picture
        goes to SteamVR as a file."""
        d2 = getattr(self, "_dot2", None)
        try:
            if p is None:
                if d2 and d2["shown"]:
                    self.ov.hideOverlay(d2["o"])
                    d2["shown"] = False
                return
            if d2 is None:
                o = self.ov.createOverlay("shogy.handdeck.tip2", "HandDeck fingertip")
                self.ov.setOverlayWidthInMeters(o, 0.012)
                self.ov.setOverlaySortOrder(o, 20)
                d2 = self._dot2 = {"o": o, "shown": False, "gold": None}
            if not d2:
                return
            if d2["gold"] != gold:
                self.set_tex(d2["o"], "dot_gold" if gold else "dot_faint", self._dot_picture(gold))
                d2["gold"] = gold
            self.ov.setOverlayTransformAbsolute(d2["o"], openvr.TrackingUniverseStanding, np_to_m34(self._facing_m(p)))
            if not d2["shown"]:
                self.ov.showOverlay(d2["o"])
                d2["shown"] = True
        except openvr.OpenVRError as e:
            if d2 is None or d2:
                self.log("FINGER DOT: can't show the second dot (%r)" % (e,))
            self._dot2 = False

    def bare_tips(self):
        """{side: fingertip} of the bare hands from the last fingertips() (FINGER DOT ALWAYS)."""
        now = time.time()
        return {s: v[0] for s, v in self._last.items() if len(v) > 2 and v[2] and now - v[1] < 0.3}

    # --- your hands, drawn by HandDeck (so they show on a stream / recording too) ------------------------
    # OpenVR hand skeleton: 1 wrist, 2-5 thumb, 6-10 index, 11-15 middle, 16-20 ring, 21-25 little finger
    # (the first bone of each finger sits at the wrist; the knuckles are 7, 12, 17, 22).
    FINGERS = ((2, 3, 4, 5), (7, 8, 9, 10), (12, 13, 14, 15), (17, 18, 19, 20), (22, 23, 24, 25))
    # finger thickness in metres, from the base to the tip (thumb first)
    THICK = ((0.024, 0.021, 0.018), (0.019, 0.017, 0.015), (0.020, 0.018, 0.015), (0.019, 0.017, 0.014), (0.017, 0.015, 0.013))
    HAND_RGB = (205, 228, 236)

    def _tex(self, a):
        raw = a.astype(np.uint8).tobytes()
        buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
        self._texbufs = getattr(self, "_texbufs", []) + [buf]
        return buf

    def set_tex(self, o, name, a):
        """Gives an overlay its picture through a PNG file (written once per name; SteamVR loads it itself), like
        the panel. Raw pixels only if the file can't be written: in 0.9.17 SteamVR refused raw pictures
        (RequestFailed) for the hands, the alert light and the controller ghost, while the panel's files always
        worked."""
        files = self.__dict__.setdefault("_tex_files", {})
        path = files.get(name)
        if path is None:
            try:
                from PIL import Image
                path = os.path.abspath(os.path.join(self.cfg["actions_dir"], "tex_%s.png" % name))
                Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGBA").save(path, compress_level=1)
                files[name] = path
            except (OSError, ValueError) as e:
                self.log("picture %s: can't write it (%r), sending it as pixels" % (name, e))
                path = None
        if path is not None:
            self.ov.setOverlayFromFile(o, path)
            return
        h, w = a.shape[:2]
        self.ov.setOverlayRaw(o, self._tex(a), w, h, 4)

    def _place(self, slot, m, width, u=None, right=False):
        """right: the part of the picture shown (u) ends at its right edge (a fingertip piece keeps its round end),
        else it is the middle part."""
        o = slot["o"]
        if u is not None and abs(u - slot["u"]) > 0.01:
            b = openvr.VRTextureBounds_t()
            if right:
                b.uMin, b.uMax = 1.0 - u, 1.0
            else:
                b.uMin, b.uMax = 0.5 - u / 2, 0.5 + u / 2
            b.vMin, b.vMax = 0.0, 1.0
            self.ov.setOverlayTextureBounds(o, b)
            slot["u"] = u
        if abs(width - slot["w"]) > 0.0005:
            self.ov.setOverlayWidthInMeters(o, width)
            slot["w"] = width
        dev = getattr(self, "attach_dev", None)
        dm = self.device_m(dev) if dev is not None else None
        if dm is not None:
            # held by the hand in SteamVR: it moves with the hand every frame even when HandDeck is late (the game
            # loading, a busy PC); HandDeck only says where on the hand it sits
            R, t = dm[:, :3], dm[:, 3]
            rel = np.zeros((3, 4))
            rel[:, :3] = R.T @ m[:, :3]
            rel[:, 3] = R.T @ (m[:, 3] - t)
            self.ov.setOverlayTransformTrackedDeviceRelative(o, dev, np_to_m34(rel))
        else:
            self.ov.setOverlayTransformAbsolute(o, openvr.TrackingUniverseStanding, np_to_m34(m))
        if not slot["shown"]:
            self.ov.showOverlay(o)
            slot["shown"] = True

    def _hide(self, slot):
        if slot["shown"]:
            self.ov.hideOverlay(slot["o"])
            slot["shown"] = False

    @staticmethod
    def _facing(x, at, head):
        """Axes with x along the bone and the face turned towards the eyes (around the bone)."""
        z = head - at
        z = z - x * float(z @ x)
        nz = float(np.linalg.norm(z))
        if nz < 1e-6:
            return None
        z = z / nz
        return x, np.cross(z, x), z

    # --- SHOW HANDS (0.9.18): each bare hand one picture (handpic: an outline, like a Quest's own hands but ours),
    # given to SteamVR as a DirectX texture every frame; files on two overlays in turn if DirectX can't be used ------
    HAND_HZ = 30.0           # new hand pictures a second (DirectX)
    HAND_FILE_HZ = 6.0       # ... through files (SteamVR needs a moment to load each one)
    HAND_FILE_SWAP_S = 0.09  # a file picture shows this long after it was handed over (it is loaded by then)

    def _hand_slot(self, side):
        """The overlay(s) of one hand's picture, made the first time it shows; False if they can't be made."""
        hs = self.__dict__.setdefault("_hand_pics", {})
        if side in hs:
            return hs[side]
        if getattr(self, "_d3d", None) is None and not getattr(self, "_d3d_failed", False):
            try:
                from handdeck import d3dtex
                self._d3d = d3dtex.Device(luid=self.sys.getOutputDevice(openvr.TextureType_DirectX),
                                          adapter=self.sys.getDXGIOutputInfo())
                self.log("SHOW HANDS: the hand pictures go to SteamVR as DirectX textures (%s, level %x)" % (
                    self._d3d.name, self._d3d.level))
            except Exception as e:
                self._d3d, self._d3d_failed = None, True
                self.log("SHOW HANDS: no DirectX texture (%r); the hand pictures go through files (slower)" % (e,))
        slot = False
        try:
            o = self.ov.createOverlay("shogy.handdeck.hand.%s" % side, "HandDeck hand")
            self.ov.setOverlayWidthInMeters(o, handpic.SIZE_M)
            self.ov.setOverlaySortOrder(o, 12)
            slot = {"o": o, "shown": False, "t": 0.0}
            if self._d3d is not None:
                slot["tex"] = self._d3d.texture(handpic.N, handpic.N)
                slot["vt"] = openvr.Texture_t()
                slot["vt"].handle = slot["tex"].value
                slot["vt"].eType = openvr.TextureType_DirectX
                slot["vt"].eColorSpace = openvr.ColorSpace_Auto
            else:
                o2 = self.ov.createOverlay("shogy.handdeck.hand.%s.2" % side, "HandDeck hand")
                self.ov.setOverlayWidthInMeters(o2, handpic.SIZE_M)
                self.ov.setOverlaySortOrder(o2, 12)
                slot.update({"o2": o2, "shown2": False, "front": 0, "swap": 0.0, "m_next": None, "flip": 0})
        except Exception as e:
            self.log("can't draw the %s hand (%r)" % (side, e))
            slot = False
        hs[side] = slot
        return slot

    def _hand_hide(self, slot):
        for k, sk in (("o", "shown"), ("o2", "shown2")):
            if slot.get(k) is not None and slot.get(sk):
                try:
                    self.ov.hideOverlay(slot[k])
                except openvr.OpenVRError:
                    pass
                slot[sk] = False

    def _hand_show(self, side, slot, pic, m, now):
        """Hands the new picture to SteamVR and puts it where the hand is."""
        if "tex" in slot:
            self._d3d.update(slot["tex"], pic)
            self.ov.setOverlayTexture(slot["o"], slot["vt"])
            self.ov.setOverlayTransformAbsolute(slot["o"], openvr.TrackingUniverseStanding, np_to_m34(m))
            if not slot["shown"]:
                self.ov.showOverlay(slot["o"])
                slot["shown"] = True
            return
        # files: the new picture loads into the hidden overlay, which takes over once it has had time to load
        keys = (("o", "shown"), ("o2", "shown2"))
        back_o, back_s = keys[1 - slot["front"]]
        front_o, front_s = keys[slot["front"]]
        slot["flip"] = 1 - slot["flip"]
        path = os.path.abspath(os.path.join(self.cfg["actions_dir"], "hand_%s_%d.png" % (side, slot["flip"])))
        from PIL import Image
        Image.fromarray(pic, "RGBA").save(path, compress_level=1)
        self.ov.setOverlayFromFile(slot[back_o], path)
        self.ov.setOverlayTransformAbsolute(slot[back_o], openvr.TrackingUniverseStanding, np_to_m34(m))
        slot["swap"] = now + self.HAND_FILE_SWAP_S
        slot["pending"] = (back_o, back_s, front_o, front_s)

    def _hand_swap(self, slot, now):
        p = slot.get("pending")
        if not p or now < slot["swap"]:
            return
        back_o, back_s, front_o, front_s = p
        self.ov.showOverlay(slot[back_o])
        slot[back_s] = True
        if slot[front_s]:
            self.ov.hideOverlay(slot[front_o])
            slot[front_s] = False
        slot["front"] = 1 - slot["front"]
        slot["pending"] = None

    def draw_hands(self, on):
        """SHOW HANDS: each bare hand as an outline (one picture, drawn from the hand's bones as your eyes see it and
        standing at the hand). Hidden without finger data, while a controller is in that hand (SteamVR draws it, or
        the CONTROLLER GHOST), or when SHOW HANDS is off."""
        now = time.time()
        hf = self._head_frame() if on else None
        bare = set(self._hand_devices(now).values()) if on else set()
        hs = self.__dict__.setdefault("_hand_pics", {})
        for side in ("left", "right"):
            hb = self.hand_bones.get(side)
            ok = on and hf is not None and hb is not None and now - hb[2] < 0.25 and hb[0] in bare
            dm = self.device_m(hb[0]) if ok else None
            if dm is None:
                if hs.get(side):
                    self._hand_hide(hs[side])
                    hs[side].pop("pending", None)
                continue
            slot = self._hand_slot(side)
            if not slot:
                continue
            try:
                if "tex" not in slot:
                    self._hand_swap(slot, now)
                    if slot.get("pending") or now - slot["t"] < 1.0 / self.HAND_FILE_HZ:
                        continue
                elif now - slot["t"] < 1.0 / self.HAND_HZ:
                    continue
                pts = (dm[:, :3] @ hb[1].T).T + dm[:, 3]
                r = handpic.render(pts, hf[0])
                slot["t"] = now
                if r is None:
                    self._hand_hide(slot)
                    continue
                self._hand_show(side, slot, r[0], r[1], now)
            except Exception as e:
                if not slot.get("err"):
                    slot["err"] = True
                    self.log("SHOW HANDS: the %s hand's picture was refused (%r)" % (side, e))

    def self_check(self):
        """SELF-CHECK (0.9.18): tries each way a picture goes to SteamVR on a hidden overlay, so a refusal shows in
        the log right at the start (in 0.9.17 the alert light had failed for days before anyone saw it).
        Returns [(what, ok, detail)]."""
        out = []
        o = None
        try:
            o = self.ov.createOverlay("shogy.handdeck.selfcheck", "HandDeck self-check")
        except Exception as e:
            return [("a test overlay", False, repr(e))]
        try:
            try:
                self.set_tex(o, "selfcheck", np.full((8, 8, 4), 255, np.uint8))
                out.append(("pictures through files", True, ""))
            except Exception as e:
                out.append(("pictures through files", False, repr(e)))
            try:
                self._edge_set_picture(o, None)
                out.append(("alert light picture", True, ""))
            except Exception as e:
                out.append(("alert light picture", False, repr(e)))
            try:
                if self._d3d is None and not getattr(self, "_d3d_failed", False):
                    from handdeck import d3dtex
                    self._d3d = d3dtex.Device(luid=self.sys.getOutputDevice(openvr.TextureType_DirectX),
                                              adapter=self.sys.getDXGIOutputInfo())
                if self._d3d is None:
                    raise RuntimeError("DirectX device not made")
                tex = self._d3d.texture(4, 4)
                self._d3d.update(tex, np.zeros((4, 4, 4), np.uint8))
                vt = openvr.Texture_t()
                vt.handle, vt.eType, vt.eColorSpace = tex.value, openvr.TextureType_DirectX, openvr.ColorSpace_Auto
                self.ov.setOverlayTexture(o, vt)
                out.append(("hand pictures (DirectX)", True, "%s, level %x" % (self._d3d.name, self._d3d.level)))
            except Exception as e:
                if self._d3d is not None:
                    try:
                        self._d3d.close()
                    except Exception:
                        pass
                self._d3d, self._d3d_failed = None, True
                out.append(("hand pictures (DirectX)", False, "%r; SHOW HANDS goes through files (slower)" % (e,)))
        finally:
            try:
                self.ov.destroyOverlay(o)
            except Exception:
                pass
        return out

    def quit_requested(self):
        ev = openvr.VREvent_t()
        while self.sys.pollNextEvent(ev):
            if ev.eventType == openvr.VREvent_Quit:
                return True
        return False

    @staticmethod
    def edge_picture(side=None, w=512, h=288):
        """The glow picture: all round (side None), or only one side (front = top, rear = bottom, left, right)."""
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        dl, dr = xx / (w * 0.16), (w - 1 - xx) / (w * 0.16)
        dt, db = yy / (h * 0.20), (h - 1 - yy) / (h * 0.20)
        d = {None: np.minimum(np.minimum(dl, dr), np.minimum(dt, db)), "front": dt * 0.8, "rear": db * 0.8,
             "left": dl * 0.8, "right": dr * 0.8}[side]
        a = np.clip(1 - d, 0, 1) ** 2
        img = np.zeros((h, w, 4), np.uint8)
        img[..., :3] = 255
        img[..., 3] = (a * 200).astype(np.uint8)
        return img

    def _edge_set_picture(self, o, side):
        """The glow picture goes to SteamVR as a file, like the panel: SteamVR refused it sent as raw pixels
        (512 x 288, RequestFailed every time), so the LIGHT alerts never showed. Raw (smaller) only if the file can't
        be written."""
        files = getattr(self, "_edge_files", None)
        if files is None:
            files = self._edge_files = {}
        path = files.get(side)
        if path is None:
            path = os.path.abspath(os.path.join(self.cfg["actions_dir"], "edge_%s.png" % (side or "all")))
            try:
                from PIL import Image
                Image.fromarray(self.edge_picture(side), "RGBA").save(path, compress_level=1)
                files[side] = path
            except OSError as ex:
                self.log("edge glow: can't write its picture (%r), sending it as pixels" % ex)
                path = None
        if path is not None:
            self.ov.setOverlayFromFile(o, path)
            return
        raw = self.edge_picture(side, 256, 144).tobytes()
        buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
        self.ov.setOverlayRaw(o, buf, 256, 144, 4)

    def edge_glow(self, k, rgb=None, side=None):
        """EDGE GLOW: a soft glow round the edge of your view (or on one side: a hit from that side), k 0..1; 0 hides
        it. Placed in front of the headset every frame (like the panel), so it doesn't depend on device-relative
        overlays. If SteamVR refuses a step, the step is logged and it tries again after 30 s."""
        e = getattr(self, "_edge", None)
        if k <= 0.01 or rgb is None:
            if e and e.get("o") is not None and e["shown"]:
                try:
                    self.ov.hideOverlay(e["o"])
                except openvr.OpenVRError:
                    pass
                e["shown"] = False
            return
        if e is not None and e.get("o") is None and time.time() < e.get("retry", 0):
            return
        step = "create"
        try:
            if e is None or e.get("o") is None:
                o = getattr(self, "_edge_o", None)
                if o is None:
                    o = self._edge_o = self.ov.createOverlay("shogy.handdeck.edge", "HandDeck alert glow")
                step = "size"
                self.ov.setOverlayWidthInMeters(o, 2.6)
                self.ov.setOverlaySortOrder(o, 20)
                e = self._edge = {"o": o, "shown": False, "side": "?"}
            if e.get("side") != side:
                step = "picture"
                self._edge_set_picture(e["o"], side)
                e["side"] = side
            hm = self.hmd_m()
            if hm is not None:                   # a metre in front of your eyes, filling your view
                step = "place"
                m = hm.copy()
                m[:, 3] = hm[:, 3] - hm[:, 2] * 1.0
                self.ov.setOverlayTransformAbsolute(e["o"], openvr.TrackingUniverseStanding, np_to_m34(m))
            step = "colour"
            self.ov.setOverlayColor(e["o"], rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0)
            self.ov.setOverlayAlpha(e["o"], float(max(0.0, min(1.0, k))) * 0.8)
            if not e["shown"]:
                step = "show"
                self.ov.showOverlay(e["o"])
                e["shown"] = True
        except openvr.OpenVRError as ex:
            self.log("can't draw the edge glow at step '%s' (%r); trying again in 30 s" % (step, ex))
            self._edge = {"o": None, "shown": False, "retry": time.time() + 30}

    def shutdown(self):
        try:
            if getattr(self, "_edge_o", None) is not None:
                self.ov.destroyOverlay(self._edge_o)
            for h in self._panels():
                self.ov.destroyOverlay(h)
            self.ov.destroyOverlay(self.dot)
            for slot in getattr(self, "_hand_pics", {}).values():
                if slot:
                    for k in ("o", "o2"):
                        if slot.get(k) is not None:
                            self.ov.destroyOverlay(slot[k])
            if getattr(self, "_d3d", None) is not None:
                self._d3d.close()
        except Exception:
            pass
        openvr.shutdown()
