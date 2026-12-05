"""
VR-Ansicht für den Skadis-Generator (OpenXR, z. B. Quest 3 über Virtual Desktop / SteamVR).
Aufbau und Laufzeitwahl wie vr_view.py im Projekt „Converter von STL - Step“.

Wird von der Oberfläche (skadis_gui.py) als eigener Prozess gestartet:
    python vr_ansicht.py szene.npz
Die npz enthält die Dreiecksnetze der Vorschau (Unterteil, Deckel, Verbinder, Abdeckung, Lochplatte).

Bedienung mit den Controllern:
    Greiftaste            greifen: drehen und verschieben
    beide Greiftasten     zusätzlich vergrößern/verkleinern
    Stick rechts hoch/runter   Größe · Stick rechts drücken: Originalgröße 1:1
    Stick links links/rechts   um die Hochachse drehen · Stick links drücken: Hilfe an/aus
    A  Deckel ab/auf            B  zurücksetzen
    X  Lochplatte ein/aus       Y  Verbinder + Abdeckung: ausbauen/einbauen (Verbinder drehen, dann herausziehen)
    Menü (links)  beenden
Meldungen an die Oberfläche auf stdout: "@READY <Laufzeit>", "@ERROR <Text>".
"""

import argparse
import json
import math
import os
import sys
import time

import numpy as np

import i18n
from i18n import T

BG = (40, 43, 50)
FARBEN = {"unterteil": (77, 140, 217), "deckel": (235, 158, 64), "platte": (237, 232, 219),
          "verbinder": (51, 51, 56), "abdeckung": (204, 209, 214)}
FIT_SIZE = 0.35   # Anfangsgröße: Raumdiagonale des Teils in Metern
REAL = 0.001      # Originalgröße: 1 mm = 1 mm
DECKEL_AB = 40.0  # mm, Deckel abgehoben
ABD_AB = 70.0     # mm, Abdeckung ausgebaut
VERB_AB = 40.0    # mm, Verbinder herausgezogen
ANIM_S = 1.5      # Dauer einer Animation in Sekunden


def say(msg):
    try:
        print(msg, flush=True)
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ Mathematik (4x4, Spaltenvektoren)
def mat_T(t):
    M = np.eye(4)
    M[:3, 3] = t
    return M


def mat_L(L):
    M = np.eye(4)
    M[:3, :3] = L
    return M


def pose_mat(p):
    x, y, z, w = p.orientation.x, p.orientation.y, p.orientation.z, p.orientation.w
    M = np.eye(4)
    M[:3, :3] = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                 [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                 [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
    M[:3, 3] = (p.position.x, p.position.y, p.position.z)
    return M


def projection(fov, near=0.01, far=100.0):
    l, r = math.tan(fov.angle_left), math.tan(fov.angle_right)
    u, d = math.tan(fov.angle_up), math.tan(fov.angle_down)
    return np.array([[2 / (r - l), 0, (r + l) / (r - l), 0],
                     [0, 2 / (u - d), (u + d) / (u - d), 0],
                     [0, 0, -(far + near) / (far - near), -2 * far * near / (far - near)],
                     [0, 0, -1, 0]])


def rot_axis(axis, a):
    axis = np.asarray(axis, float) / np.linalg.norm(axis)
    x, y, z = axis
    c, s, C = math.cos(a), math.sin(a), 1 - math.cos(a)
    return np.array([[c + x * x * C, x * y * C - z * s, x * z * C + y * s],
                     [y * x * C + z * s, c + y * y * C, y * z * C - x * s],
                     [z * x * C - y * s, z * y * C + x * s, c + z * z * C]])


def scale_of(W):
    return abs(np.linalg.det(W[:3, :3])) ** (1 / 3)


def two_hand_frame(H1, H2):
    """Bezugsrahmen aus zwei Händen: Ursprung Mitte, x entlang der Verbindung, Maßstab = Abstand."""
    p1, p2 = H1[:3, 3], H2[:3, 3]
    v = p2 - p1
    d = max(np.linalg.norm(v), 1e-4)
    x = v / d
    u = H1[:3, 1] + H2[:3, 1]
    y = u - (u @ x) * x
    if np.linalg.norm(y) < 1e-3:
        y = np.array([0.0, 1.0, 0.0]) - x[1] * x
        if np.linalg.norm(y) < 1e-3:
            y = np.array([0.0, 0.0, 1.0]) - x[2] * x
    y /= np.linalg.norm(y)
    z = np.cross(x, y)
    F = np.eye(4)
    F[:3, :3] = np.stack([x, y, z], axis=1) * d
    F[:3, 3] = (p1 + p2) / 2
    return F


def rand_kanten(v, t):
    """Kanten, die nur zu einem Dreieck gehören. Die Netze aus OpenCascade teilen Punkte nur innerhalb einer
    Fläche -> das sind genau die Flächenkanten des Volumenmodells (wie die Kantenlinien in der Vorschau)."""
    if len(t) == 0:
        return np.zeros((0, 2, 3))
    e = np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
    u, n = np.unique(e, axis=0, return_counts=True)
    return v[u[n == 1]]


def anim_verbinder(u):
    """Verbinder ausbauen, u = 0..1: erstes Viertel 90° drehen, dann herausziehen."""
    return 90.0 * min(u / 0.25, 1.0), VERB_AB * max(0.0, (u - 0.25) / 0.75)


# ------------------------------------------------------------------ Daten
class Szene:
    def __init__(self, npz):
        with np.load(npz, allow_pickle=False) as z:
            d = {k: z[k] for k in z.files}
        self.meta = json.loads(str(d["meta"]))
        self.teile = {}
        for k in FARBEN:
            if k + "_v" in d:
                v, t = d[k + "_v"].astype(np.float64), d[k + "_t"].astype(np.int64)
                self.teile[k] = (v[t], rand_kanten(v, t) if k != "platte" else np.zeros((0, 2, 3)))
        self.pts = d["pts"].astype(np.float64) if "pts" in d else np.zeros((0, 2))
        v, t = d["unterteil_v"], d["unterteil_t"]
        lo, hi = v[np.unique(t)].min(0), v[np.unique(t)].max(0)
        hi = hi + np.array([0, 0, 2.0])   # Deckel
        self.center = (lo + hi) / 2
        self.diam = max(float(np.linalg.norm(hi - lo)), 1e-6)


# ------------------------------------------------------------------ Hauptprogramm
def main():
    try:  # Meldungen immer als UTF-8 (die Oberfläche und der Elternprozess lesen UTF-8)
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("npz")
    ap.add_argument("--lang", default="auto")
    ap.add_argument("--runtime", default="", help=argparse.SUPPRESS)  # intern: Pfad zur Laufzeit-JSON
    a = ap.parse_args()
    i18n.set_language(a.lang)
    if not a.runtime:
        return run_with_runtimes(a)
    if a.runtime != "default":
        os.environ["XR_RUNTIME_JSON"] = a.runtime  # vor dem Laden des OpenXR-Loaders setzen
    try:
        import glfw  # noqa: F401
        import xr  # noqa: F401
        from OpenGL import GL  # noqa: F401
    except ImportError as e:
        say("@ERROR " + T("VR-Ansicht braucht das Paket pyopenxr: .venv\\Scripts\\python -m pip install pyopenxr ({e})")
            .format(e=e))
        return 1
    import xr
    szene = Szene(a.npz)
    try:
        VRApp(szene, runtime_name(a.runtime)).run()
    except (xr.FormFactorUnavailableError, xr.RuntimeUnavailableError, xr.RuntimeFailureError) as e:
        say(f"@NOHMD {type(e).__name__}")
        return NO_HMD
    except Exception as e:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        say("@ERROR " + T("VR-Ansicht fehlgeschlagen: {e}").format(e=f"{type(e).__name__}: {e}"))
        return 1
    return 0


# ------------------------------------------------------------------ OpenXR-Laufzeit wählen
NO_HMD = 3  # Rückgabewert: diese Laufzeit hat keine Brille -> nächste probieren


def _process_running(exe):
    import subprocess
    try:
        r = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {exe}", "/NH"], capture_output=True, text=True,
                           encoding="oem", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=10)
        return exe.lower() in r.stdout.lower()
    except Exception:  # noqa: BLE001
        return False


def _steamvr_json():
    """steamxr_win64.json in den Steam-Bibliotheken suchen."""
    import re
    import winreg
    roots = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            roots.append(winreg.QueryValueEx(k, "SteamPath")[0])
    except OSError:
        pass
    for root in list(roots):
        try:
            vdf = open(os.path.join(root, "steamapps", "libraryfolders.vdf"), encoding="utf-8").read()
            roots += [p.replace("\\\\", "\\") for p in re.findall(r'"path"\s+"([^"]+)"', vdf)]
        except OSError:
            pass
    for root in roots:
        p = os.path.normpath(os.path.join(root, "steamapps", "common", "SteamVR", "steamxr_win64.json"))
        if os.path.exists(p):
            return p
    return None


def runtime_name(path):
    if path in ("", "default"):
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Khronos\OpenXR\1") as k:
                path = os.environ.get("XR_RUNTIME_JSON") or winreg.QueryValueEx(k, "ActiveRuntime")[0]
        except OSError:
            return "OpenXR"
    try:
        name = json.load(open(path, encoding="utf-8")).get("runtime", {}).get("name", "")
    except Exception:  # noqa: BLE001
        name = ""
    low = (name + path).lower()
    if "steamvr" in low or "steamxr" in low:
        return "SteamVR"
    if "virtualdesktop" in low or "virtual desktop" in low:
        return "Virtual Desktop"
    if "oculus" in low or "meta" in low:
        return "Meta Quest Link"
    return name or os.path.basename(path)


def run_with_runtimes(a):
    """Laufzeiten der Reihe nach probieren, jede in einem eigenen Prozess (der OpenXR-Loader wählt die
    Laufzeit nur einmal je Prozess): läuft SteamVR, zuerst SteamVR, dann die in Windows aktive Laufzeit."""
    import subprocess
    cands = []
    steam = _steamvr_json()
    if steam and _process_running("vrserver.exe"):
        cands.append(steam)
    cands.append("default")
    tried = []
    for rt in cands:
        name = runtime_name(rt)
        if name in tried:
            continue
        tried.append(name)
        # Ausgabe ausdrücklich weiterreichen: unter Windows erbt der Unterprozess die Pipe sonst nicht
        p = subprocess.Popen([sys.executable, "-u", os.path.abspath(__file__), a.npz, "--lang", i18n.LANG,
                              "--runtime", rt],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                             errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for line in p.stdout:
            say(line.rstrip("\n"))
        code = p.wait()
        if code != NO_HMD:
            return code
    say("@ERROR " + T("Keine VR-Brille gefunden (probiert: {rt}) – Brille verbinden: Virtual Desktop oder SteamVR "
                      "starten").format(rt=", ".join(tried)))
    return 1


class VRApp:
    def __init__(self, szene, runtime="OpenXR"):
        self.d = szene
        m = szene.meta
        self.runtime = runtime
        self.srgb = False
        self.help = True
        self.real_size = False
        self.W = np.eye(4)                # Modell (mm) -> Welt (m)
        self.placed = False
        self.head = np.eye(4)
        self.hands = [None, None]
        self.grip = [False, False]
        self.grab = None
        self.msaa = {}
        self.lists = {}
        self.tex = {}
        self.help_key = None
        self.last_t = None
        self.ready = False
        self.has_floor = True
        self.mirrored = False
        self.quit = False
        # Zustand der Teile: aktueller Wert und Ziel (Animation)
        self.platte = bool(m.get("platte", True)) and "platte" in szene.teile
        self.deckel = [float(m.get("deckel_z", 0.0))] * 2
        self.montage = [float(m.get("ausbau", 0.0))] * 2       # 0 = eingebaut, 1 = ausgebaut
        self.sichtbar = m.get("sichtbar", {})
        self.title = T("VR-Ansicht (Spiegel, linkes Auge) – {name}").format(name=m.get("name", "Skadis")) + \
            f"  ·  {runtime}"

    # -------------------------------------------------------------- OpenXR
    def run(self):
        import glfw
        import xr
        from OpenGL import GL
        from xr.utils import GraphicsContextProvider
        from xr.utils.gl import ContextObject, OpenGLGraphics

        app = self

        class Ctx(GraphicsContextProvider):
            def __init__(self):
                if not glfw.init():
                    raise RuntimeError("GLFW konnte nicht gestartet werden")
                glfw.window_hint(glfw.VISIBLE, glfw.FALSE)
                glfw.window_hint(glfw.DOUBLEBUFFER, glfw.TRUE)
                self.win = glfw.create_window(960, 540, app.title, None, None)
                if not self.win:
                    glfw.terminate()
                    raise RuntimeError("OpenGL-Kontext konnte nicht erzeugt werden")
                glfw.make_context_current(self.win)
                glfw.swap_interval(0)

            def make_current(self):
                glfw.make_context_current(self.win)

            def done_current(self):
                glfw.make_context_current(None)

            def destroy(self):
                if self.win:
                    glfw.destroy_window(self.win)
                    glfw.terminate()
                    self.win = None

        def pick_format(fmts):
            for f in (GL.GL_SRGB8_ALPHA8, GL.GL_RGBA8):
                if f in fmts:
                    app.srgb = f == GL.GL_SRGB8_ALPHA8
                    return f
            return pick_format.orig(fmts)
        pick_format.orig = OpenGLGraphics.select_color_swapchain_format
        OpenGLGraphics.select_color_swapchain_format = staticmethod(pick_format)

        for space_type in (xr.ReferenceSpaceType.STAGE, xr.ReferenceSpaceType.LOCAL):
            ctx = ContextObject(
                context_provider=Ctx(),
                instance_create_info=xr.InstanceCreateInfo(
                    enabled_extension_names=[xr.KHR_OPENGL_ENABLE_EXTENSION_NAME],
                    application_info=xr.ApplicationInfo(application_name="Skadis VR", application_version=1,
                                                         engine_name="pyopenxr", engine_version=1)),
                session_create_info=xr.SessionCreateInfo(),  # nie den geteilten Standardwert verwenden
                reference_space_create_info=xr.ReferenceSpaceCreateInfo(reference_space_type=space_type))
            try:
                ctx.__enter__()
                self.has_floor = space_type == xr.ReferenceSpaceType.STAGE
                break
            except (xr.FormFactorUnavailableError, xr.RuntimeUnavailableError):
                self._abort(xr, ctx)
                raise
            except xr.XrException:
                self._abort(xr, ctx)
                if space_type == xr.ReferenceSpaceType.LOCAL:
                    raise
        try:
            self.ctx = ctx
            self._setup_actions(xr)
            self.view_space = xr.create_reference_space(ctx.session, xr.ReferenceSpaceCreateInfo(
                reference_space_type=xr.ReferenceSpaceType.VIEW))
            self._setup_gl(GL)
            self._show_mirror(glfw, GL)
            for frame_state in ctx.frame_loop():
                t = frame_state.predicted_display_time
                self._update(xr, t)
                if self.quit:
                    try:
                        xr.request_exit_session(ctx.session)
                    except Exception:  # noqa: BLE001
                        break
                    self.quit = False
                for i, view in enumerate(ctx.view_loop(frame_state)):
                    sc = ctx.swapchains[i]
                    self._render(GL, view, sc.width, sc.height, mirror=i == 0)
                if self.mirrored:
                    glfw.swap_buffers(self.win)
                    self.mirrored = False
                glfw.poll_events()
                if glfw.window_should_close(self.win):  # Spiegelfenster geschlossen -> VR beenden
                    glfw.set_window_should_close(self.win, False)
                    self.quit = True
                if frame_state.should_render and not self.ready:
                    self.ready = True
                    say("@READY " + self.runtime)
        finally:
            ctx.__exit__(None, None, None)

    def _show_mirror(self, glfw, GL):
        self.win = self.ctx.context_provider.win
        self.mirrored = False
        glfw.show_window(self.win)
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, 0)
        bg = np.asarray(BG) / 255
        GL.glClearColor(bg[0], bg[1], bg[2], 1)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT)
        glfw.swap_buffers(self.win)

    def _mirror(self, GL, src_fbo, w, h):
        """Bild des linken Auges ins Desktop-Fenster kopieren (mittig zugeschnitten)."""
        import glfw
        ww, wh = glfw.get_framebuffer_size(self.win)
        if ww <= 0 or wh <= 0:
            return
        sw, sh = w, int(w * wh / ww)
        if sh > h:
            sw, sh = int(h * ww / wh), h
        x0, y0 = (w - sw) // 2, (h - sh) // 2
        GL.glBindFramebuffer(GL.GL_READ_FRAMEBUFFER, src_fbo)
        GL.glBindFramebuffer(GL.GL_DRAW_FRAMEBUFFER, 0)
        GL.glBlitFramebuffer(x0, y0, x0 + sw, y0 + sh, 0, 0, ww, wh, GL.GL_COLOR_BUFFER_BIT, GL.GL_LINEAR)
        self.mirrored = True

    @staticmethod
    def _abort(xr, ctx):
        """Aufräumen nach einem Fehler mitten in ContextObject.__enter__."""
        for name, fn in (("space", xr.destroy_space), ("session", xr.destroy_session)):
            h = getattr(ctx, name, None)
            if h is not None:
                try:
                    fn(h)
                except Exception:  # noqa: BLE001
                    pass
        if getattr(ctx, "instance", None) is not None:
            try:
                xr.destroy_instance(ctx.instance)
            except Exception:  # noqa: BLE001
                pass
        ctx.context_provider.destroy()

    def _setup_actions(self, xr):
        ctx = self.ctx
        inst, aset = ctx.instance, ctx.default_action_set
        path = lambda s: xr.string_to_path(inst, s)  # noqa: E731
        self.hand_paths = [path("/user/hand/left"), path("/user/hand/right")]
        hp = (xr.Path * 2)(*self.hand_paths)

        def act(name, typ, hands=True):
            return xr.create_action(aset, xr.ActionCreateInfo(
                action_type=typ, action_name=name, localized_action_name=name,
                count_subaction_paths=2 if hands else 0, subaction_paths=hp if hands else None))
        A = xr.ActionType
        self.a_pose = act("grip_pose", A.POSE_INPUT)
        self.a_grab = act("grab", A.FLOAT_INPUT)
        self.a_stick = act("stick", A.VECTOR2F_INPUT)
        self.a_click = act("stick_click", A.BOOLEAN_INPUT)
        self.a_btn = {k: act("button_" + k, A.BOOLEAN_INPUT, False) for k in ("a", "b", "x", "y", "menu")}

        def suggest(profile, pairs):
            b = [xr.ActionSuggestedBinding(action=ac, binding=path(p)) for ac, p in pairs]
            try:
                xr.suggest_interaction_profile_bindings(inst, xr.InteractionProfileSuggestedBinding(
                    interaction_profile=path(profile), count_suggested_bindings=len(b),
                    suggested_bindings=(xr.ActionSuggestedBinding * len(b))(*b)))
            except xr.XrException:
                pass
        L, R = "/user/hand/left/input/", "/user/hand/right/input/"
        touch = [(self.a_pose, L + "grip/pose"), (self.a_pose, R + "grip/pose"),
                 (self.a_grab, L + "squeeze/value"), (self.a_grab, R + "squeeze/value"),
                 (self.a_stick, L + "thumbstick"), (self.a_stick, R + "thumbstick"),
                 (self.a_click, L + "thumbstick/click"), (self.a_click, R + "thumbstick/click"),
                 (self.a_btn["a"], R + "a/click"), (self.a_btn["b"], R + "b/click"),
                 (self.a_btn["x"], L + "x/click"), (self.a_btn["y"], L + "y/click"),
                 (self.a_btn["menu"], L + "menu/click")]
        suggest("/interaction_profiles/oculus/touch_controller", touch)
        suggest("/interaction_profiles/meta/touch_controller_plus", touch)
        suggest("/interaction_profiles/khr/simple_controller",
                [(self.a_pose, L + "grip/pose"), (self.a_pose, R + "grip/pose"),
                 (self.a_grab, L + "select/click"), (self.a_grab, R + "select/click"),
                 (self.a_btn["menu"], L + "menu/click")])
        self.hand_spaces = [xr.create_action_space(ctx.session, xr.ActionSpaceCreateInfo(
            action=self.a_pose, subaction_path=p, pose_in_action_space=xr.Posef())) for p in self.hand_paths]

    def _located(self, xr, space, t):
        loc = xr.locate_space(space, self.ctx.space, t)
        f = int(loc.location_flags)
        ok = f & xr.SPACE_LOCATION_POSITION_VALID_BIT and f & xr.SPACE_LOCATION_ORIENTATION_VALID_BIT
        return pose_mat(loc.pose) if ok else None

    def _pressed(self, xr, action, sub=None):
        s = xr.get_action_state_boolean(self.ctx.session, xr.ActionStateGetInfo(
            action=action, subaction_path=sub if sub is not None else xr.NULL_PATH))
        return bool(s.is_active and s.current_state and s.changed_since_last_sync)

    # -------------------------------------------------------------- Eingaben
    def _update(self, xr, t):
        ctx = self.ctx
        now = time.perf_counter()
        dt = 0.0 if self.last_t is None else min(now - self.last_t, 0.1)
        self.last_t = now
        self._animieren(dt)
        if ctx.session_state != xr.SessionState.FOCUSED:
            head = self._located(xr, self.view_space, t)
            if head is not None:
                self.head = head
            return
        xr.sync_actions(ctx.session, xr.ActionsSyncInfo(
            count_active_action_sets=1,
            active_action_sets=(xr.ActiveActionSet * 1)(xr.ActiveActionSet(ctx.default_action_set, xr.NULL_PATH))))
        head = self._located(xr, self.view_space, t)
        if head is not None:
            self.head = head
            if not self.placed:
                self.reset()
        if not self.placed:
            return
        changed = False
        for h in (0, 1):
            self.hands[h] = self._located(xr, self.hand_spaces[h], t)
            g = xr.get_action_state_float(ctx.session, xr.ActionStateGetInfo(
                action=self.a_grab, subaction_path=self.hand_paths[h])).current_state
            want = g > (0.35 if self.grip[h] else 0.6)  # Hysterese
            if self.hands[h] is None:
                want = False
            if want != self.grip[h]:
                self.grip[h] = want
                changed = True
        if changed:
            self._start_grab()
        self._apply_grab()

        if self._pressed(xr, self.a_btn["menu"]):
            self.quit = True
        if self._pressed(xr, self.a_btn["a"]):
            self.deckel[1] = 0.0 if self.deckel[1] > 0 else DECKEL_AB
        if self._pressed(xr, self.a_btn["b"]):
            self.real_size = False
            self.reset()
        if self._pressed(xr, self.a_btn["x"]):
            self.platte = not self.platte and "platte" in self.d.teile
        if self._pressed(xr, self.a_btn["y"]):
            self.montage[1] = 0.0 if self.montage[1] > 0 else 1.0
        if self._pressed(xr, self.a_click, self.hand_paths[0]):
            self.help = not self.help
        if self._pressed(xr, self.a_click, self.hand_paths[1]):
            self.toggle_real_size()

        sticks = [xr.get_action_state_vector2f(ctx.session, xr.ActionStateGetInfo(
            action=self.a_stick, subaction_path=p)).current_state for p in self.hand_paths]
        lx, ry = sticks[0].x, sticks[1].y
        if abs(lx) > 0.2 and self.grab is None:
            ang = -(lx - math.copysign(0.2, lx)) / 0.8 * 2.0 * dt
            self._transform(mat_L(rot_axis((0, 1, 0), ang)))
        if abs(ry) > 0.2 and self.grab is None:
            f = math.exp((ry - math.copysign(0.2, ry)) / 0.8 * 1.5 * dt)
            s = scale_of(self.W)
            f = min(max(f, 2e-5 / s), 0.05 / s)
            self._transform(mat_L(np.eye(3) * f))

    def _animieren(self, dt):
        """Deckel und Verbinder/Abdeckung gleichmäßig auf ihr Ziel fahren."""
        schritt = dt / ANIM_S
        d = self.deckel[1] - self.deckel[0]
        self.deckel[0] += max(-DECKEL_AB * schritt, min(DECKEL_AB * schritt, d))
        d = self.montage[1] - self.montage[0]
        self.montage[0] += max(-schritt, min(schritt, d))

    def _center(self):
        return (self.W @ np.append(self.d.center, 1.0))[:3]

    def _transform(self, L4):
        """Um den eigenen Mittelpunkt drehen/skalieren."""
        c = self._center()
        self.W = mat_T(c) @ L4 @ mat_T(-c) @ self.W

    def _start_grab(self):
        hands = [h for h in (0, 1) if self.grip[h] and self.hands[h] is not None]
        self.grab = {"hands": hands, "F": self._frame(hands), "W": self.W.copy()} if hands else None

    def _frame(self, hs):
        if len(hs) == 1:
            return self.hands[hs[0]].copy()
        return two_hand_frame(self.hands[hs[0]], self.hands[hs[1]])

    def _apply_grab(self):
        g = self.grab
        if g is None or any(self.hands[h] is None for h in g["hands"]):
            return
        delta = self._frame(g["hands"]) @ np.linalg.inv(g["F"])
        s_new = scale_of(delta @ g["W"])
        if 2e-5 <= s_new <= 0.05:
            self.W = delta @ g["W"]

    # -------------------------------------------------------------- Anordnung
    def _frame_axes(self):
        f = -self.head[:3, 2].copy()
        f[1] = 0
        if np.linalg.norm(f) < 1e-3:
            f = np.array([0.0, 0.0, -1.0])
        f /= np.linalg.norm(f)
        up = np.array([0.0, 1.0, 0.0])
        return f, np.cross(f, up), up

    def reset(self):
        """Teil vor den Betrachter stellen: Lochplatte senkrecht (Modell y oben), Vorderseite (Modell +z) zum
        Betrachter, leicht schräg gedreht für räumlichen Eindruck."""
        f, right, up = self._frame_axes()
        s = REAL if self.real_size else FIT_SIZE / self.d.diam
        size = self.d.diam * s
        dist = max(0.55, size * 1.2)
        center = self.head[:3, 3] + f * dist - up * min(0.2, 0.15 + size * 0.1)
        R = rot_axis(up, math.radians(-25)) @ np.stack([right, up, -f], axis=1)
        self.W = mat_T(center) @ mat_L(R * s) @ mat_T(-self.d.center)
        self.placed = True
        self._start_grab()

    def toggle_real_size(self):
        self.real_size = not self.real_size
        target = REAL if self.real_size else FIT_SIZE / self.d.diam
        self._transform(mat_L(np.eye(3) * (target / scale_of(self.W))))
        self._start_grab()

    # -------------------------------------------------------------- OpenGL
    def _col(self, rgb):
        c = np.asarray(rgb, float) / 255.0
        return c ** 2.2 if self.srgb else c

    def _setup_gl(self, GL):
        self.GL = GL
        for k, (tris, lines) in self.d.teile.items():
            # Lochplatte ohne feste Farbe in der Liste: wird halbdurchsichtig mit glColor4f gezeichnet
            self.lists[k] = self._tri_list(GL, tris, None if k == "platte" else self._col(FARBEN[k]))
            self.lists[k + "_lines"] = self._line_list(GL, lines, self._col((30, 32, 38)))
        self.lists["box"] = self._box_list(GL)
        self.samples = max(1, min(4, int(GL.glGetIntegerv(GL.GL_MAX_SAMPLES))))
        m = self.d.meta
        self.tex["label"] = self._text_tex(GL, [m.get("titel", "Skadis"), m.get("info", "")], size=46)

    def _tri_list(self, GL, tris, col):
        P = np.ascontiguousarray(tris.reshape(-1, 3), dtype=np.float32)
        a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
        n = np.cross(b - a, c - a)
        ln = np.linalg.norm(n, axis=1)
        ln[ln == 0] = 1
        N = np.ascontiguousarray(np.repeat(n / ln[:, None], 3, axis=0), dtype=np.float32)
        lst = GL.glGenLists(1)
        GL.glNewList(lst, GL.GL_COMPILE)
        if col is not None:
            GL.glColor3f(*col)
        if len(P):
            GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
            GL.glEnableClientState(GL.GL_NORMAL_ARRAY)
            GL.glVertexPointer(3, GL.GL_FLOAT, 0, P)
            GL.glNormalPointer(GL.GL_FLOAT, 0, N)
            GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(P))
            GL.glDisableClientState(GL.GL_NORMAL_ARRAY)
            GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        GL.glEndList()
        return lst

    def _line_list(self, GL, segs, col):
        P = np.ascontiguousarray(segs.reshape(-1, 3), dtype=np.float32)
        lst = GL.glGenLists(1)
        GL.glNewList(lst, GL.GL_COMPILE)
        GL.glColor3f(*col)
        if len(P):
            GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
            GL.glVertexPointer(3, GL.GL_FLOAT, 0, P)
            GL.glDrawArrays(GL.GL_LINES, 0, len(P))
            GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        GL.glEndList()
        return lst

    def _box_list(self, GL):
        """Einheitswürfel -0.5..0.5 (für die Controller)."""
        lst = GL.glGenLists(1)
        GL.glNewList(lst, GL.GL_COMPILE)
        GL.glBegin(GL.GL_QUADS)
        for ax in range(3):
            for sgn in (-1, 1):
                n = [0, 0, 0]
                n[ax] = sgn
                GL.glNormal3f(*n)
                u, v = [(1, 2), (2, 0), (0, 1)][ax]
                for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)) if sgn > 0 else ((-1, -1), (-1, 1), (1, 1), (1, -1)):
                    p = [0.0, 0.0, 0.0]
                    p[ax], p[u], p[v] = 0.5 * sgn, 0.5 * a, 0.5 * b
                    GL.glVertex3f(*p)
        GL.glEnd()
        GL.glEndList()
        return lst

    def _text_tex(self, GL, lines, size=40):
        """Text als Textur (Pillow). Rückgabe (Textur, h/w, Breite in Pixeln)."""
        from PIL import Image, ImageDraw, ImageFont
        lines = [t for t in lines if t]
        try:
            font = ImageFont.truetype("segoeui.ttf", size)
            bold = ImageFont.truetype("segoeuib.ttf", size)
        except OSError:
            font = bold = ImageFont.load_default()
        pad, lh = int(size * 0.6), int(size * 1.35)
        h = pad * 2 + lh * len(lines)
        meas = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
        tw = [meas.textlength(t, font=bold if i == 0 else font) for i, t in enumerate(lines)]
        width = int(max(tw) + 2 * pad)
        img = Image.new("RGBA", (width, h), (0, 0, 0, 0))
        dr = ImageDraw.Draw(img)
        dr.rounded_rectangle((0, 0, width - 1, h - 1), radius=int(size * 0.5), fill=(22, 24, 30, 215))
        y = pad
        for i, line in enumerate(lines):
            dr.text((pad, y), line, font=bold if i == 0 else font, fill=(240, 242, 246, 255))
            y += lh
        raw = img.transpose(Image.FLIP_TOP_BOTTOM).tobytes()
        tex = GL.glGenTextures(1)
        GL.glBindTexture(GL.GL_TEXTURE_2D, tex)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR_MIPMAP_LINEAR)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE)
        fmt = GL.GL_SRGB8_ALPHA8 if self.srgb else GL.GL_RGBA8
        GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, fmt, width, h, 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, raw)
        GL.glGenerateMipmap(GL.GL_TEXTURE_2D)
        GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
        return tex, h / width, width

    def _help_tex(self, GL):
        s = scale_of(self.W) / REAL
        scale = i18n.zahl(f"{s:.2f} : 1" if s >= 1 else f"1 : {1 / s:.2f}")
        if scale == self.help_key:
            return self.tex["help"]
        if "help" in self.tex:
            GL.glDeleteTextures([self.tex["help"][0]])
        lines = [T("Maßstab {scale}").format(scale=scale)] + [T(t) for t in (
                 "Greiftaste: greifen – drehen und verschieben",
                 "Beide Greiftasten: zusätzlich vergrößern / verkleinern",
                 "Stick rechts ↑↓: Größe   ·   drücken: Originalgröße 1:1",
                 "Stick links ←→: drehen   ·   drücken: Hilfe aus",
                 "A: Deckel ab / auf   ·   B: zurücksetzen",
                 "X: Lochplatte ein / aus",
                 "Y: Verbinder + Abdeckung aus- / einbauen",
                 "Menütaste: beenden")]
        self.tex["help"] = self._text_tex(GL, lines, size=38)
        self.help_key = scale
        return self.tex["help"]

    def _fbo(self, GL, w, h):
        if (w, h) in self.msaa:
            return self.msaa[(w, h)]
        fbo = GL.glGenFramebuffers(1)
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, fbo)
        cb, db = GL.glGenRenderbuffers(2)
        GL.glBindRenderbuffer(GL.GL_RENDERBUFFER, cb)
        GL.glRenderbufferStorageMultisample(GL.GL_RENDERBUFFER, self.samples,
                                            GL.GL_SRGB8_ALPHA8 if self.srgb else GL.GL_RGBA8, w, h)
        GL.glFramebufferRenderbuffer(GL.GL_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0, GL.GL_RENDERBUFFER, cb)
        GL.glBindRenderbuffer(GL.GL_RENDERBUFFER, db)
        GL.glRenderbufferStorageMultisample(GL.GL_RENDERBUFFER, self.samples, GL.GL_DEPTH_COMPONENT24, w, h)
        GL.glFramebufferRenderbuffer(GL.GL_FRAMEBUFFER, GL.GL_DEPTH_ATTACHMENT, GL.GL_RENDERBUFFER, db)
        GL.glBindRenderbuffer(GL.GL_RENDERBUFFER, 0)
        self.msaa[(w, h)] = fbo
        return fbo

    def _render(self, GL, view, w, h, mirror=False, target=None):
        if target is None:
            target = self.ctx.graphics.swapchain_framebuffer  # an die Swapchain-Textur gebunden
        fbo = self._fbo(GL, w, h)
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, fbo)
        GL.glViewport(0, 0, w, h)
        if self.srgb:
            GL.glEnable(GL.GL_FRAMEBUFFER_SRGB)
        bg = self._col(BG)
        GL.glClearColor(bg[0], bg[1], bg[2], 1)
        GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
        GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glDepthFunc(GL.GL_LEQUAL)
        GL.glEnable(GL.GL_MULTISAMPLE)
        GL.glMatrixMode(GL.GL_PROJECTION)
        GL.glLoadMatrixf(projection(view.fov).T.astype(np.float32))
        GL.glMatrixMode(GL.GL_MODELVIEW)
        GL.glLoadMatrixf(np.linalg.inv(pose_mat(view.pose)).T.astype(np.float32))

        GL.glEnable(GL.GL_LIGHTING)
        GL.glEnable(GL.GL_LIGHT0)
        GL.glEnable(GL.GL_NORMALIZE)
        GL.glEnable(GL.GL_COLOR_MATERIAL)
        GL.glColorMaterial(GL.GL_FRONT_AND_BACK, GL.GL_AMBIENT_AND_DIFFUSE)
        GL.glLightModelfv(GL.GL_LIGHT_MODEL_AMBIENT, (0, 0, 0, 1))
        GL.glLightModeli(GL.GL_LIGHT_MODEL_TWO_SIDE, 1)
        amb, dif = (0.22, 0.78) if self.srgb else (0.30, 0.70)
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_AMBIENT, (amb, amb, amb, 1))
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_DIFFUSE, (dif, dif, dif, 1))
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_SPECULAR, (0, 0, 0, 1))
        ld = np.array([0.0, 1.0, 0.0]) + (self.head[:3, 3] - self._center()) * 1.2
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_POSITION, (float(ld[0]), float(ld[1]), float(ld[2]), 0.0))
        GL.glShadeModel(GL.GL_FLAT)
        GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
        GL.glPolygonOffset(1.0, 1.0)

        if self.has_floor:
            self._draw_floor(GL)
        if self.placed:
            self._draw_model(GL)
            self._draw_hands(GL)
            self._draw_labels(GL)

        GL.glBindFramebuffer(GL.GL_READ_FRAMEBUFFER, fbo)
        GL.glBindFramebuffer(GL.GL_DRAW_FRAMEBUFFER, target)
        GL.glBlitFramebuffer(0, 0, w, h, 0, 0, w, h, GL.GL_COLOR_BUFFER_BIT, GL.GL_NEAREST)
        if self.srgb:
            GL.glDisable(GL.GL_FRAMEBUFFER_SRGB)
        if mirror:
            self._mirror(GL, target, w, h)
        GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, target)

    def _mult(self, GL, M):
        GL.glMultMatrixf(np.ascontiguousarray(M.T, dtype=np.float32))

    def _draw_floor(self, GL):
        GL.glDisable(GL.GL_LIGHTING)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        c = self._col((120, 126, 140))
        GL.glColor4f(c[0], c[1], c[2], 0.5)
        GL.glLineWidth(1.0)
        GL.glBegin(GL.GL_LINES)
        for i in range(-6, 7):
            v = i * 0.5
            GL.glVertex3f(v, 0, -3)
            GL.glVertex3f(v, 0, 3)
            GL.glVertex3f(-3, 0, v)
            GL.glVertex3f(3, 0, v)
        GL.glEnd()
        GL.glDisable(GL.GL_BLEND)
        GL.glEnable(GL.GL_LIGHTING)

    def _teil(self, GL, k, M=None, kanten=True):
        if k not in self.lists:
            return
        GL.glPushMatrix()
        if M is not None:
            self._mult(GL, M)
        GL.glCallList(self.lists[k])
        if kanten:
            GL.glDisable(GL.GL_LIGHTING)
            GL.glLineWidth(1.0)
            GL.glCallList(self.lists[k + "_lines"])
            GL.glEnable(GL.GL_LIGHTING)
        GL.glPopMatrix()

    def _draw_model(self, GL):
        sb = self.sichtbar
        GL.glPushMatrix()
        self._mult(GL, self.W)
        self._teil(GL, "unterteil")
        if sb.get("deckel", True):
            self._teil(GL, "deckel", mat_T((0, 0, self.deckel[0])))
        winkel, hub = anim_verbinder(self.montage[0])
        if sb.get("abdeckung", True):
            self._teil(GL, "abdeckung", mat_T((0, 0, ABD_AB * self.montage[0])))
        if sb.get("verbinder", True):
            R = mat_L(rot_axis((0, 0, 1), math.radians(winkel)))
            for x, y in self.d.pts:
                self._teil(GL, "verbinder", mat_T((x, y, hub)) @ R)
        if self.platte:
            # Lochplatte halbdurchsichtig, zuletzt
            GL.glEnable(GL.GL_BLEND)
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
            GL.glDepthMask(GL.GL_FALSE)
            c = self._col(FARBEN["platte"])
            GL.glPushMatrix()
            GL.glColor4f(c[0], c[1], c[2], 0.55)
            GL.glCallList(self.lists["platte"])
            GL.glPopMatrix()
            GL.glDepthMask(GL.GL_TRUE)
            GL.glDisable(GL.GL_BLEND)
        GL.glPopMatrix()

    def _draw_hands(self, GL):
        for h in (0, 1):
            H = self.hands[h]
            if H is None:
                continue
            GL.glColor3f(*self._col((236, 150, 64) if self.grip[h] else (200, 204, 212)))
            GL.glPushMatrix()
            self._mult(GL, H @ mat_T((0, 0, 0.02)) @ mat_L(np.diag([0.03, 0.03, 0.10])))
            GL.glCallList(self.lists["box"])
            GL.glPopMatrix()
            GL.glPushMatrix()
            self._mult(GL, H @ mat_T((0, 0, -0.06)) @ mat_L(np.diag([0.008, 0.008, 0.06])))
            GL.glCallList(self.lists["box"])
            GL.glPopMatrix()

    def _quad(self, GL, tex, M):
        t, aspect = tex[0], tex[1]
        GL.glDisable(GL.GL_LIGHTING)
        GL.glEnable(GL.GL_TEXTURE_2D)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glDepthMask(GL.GL_FALSE)
        GL.glBindTexture(GL.GL_TEXTURE_2D, t)
        GL.glColor4f(1, 1, 1, 1)
        GL.glPushMatrix()
        self._mult(GL, M)
        GL.glBegin(GL.GL_QUADS)
        for u, v in ((0, 0), (1, 0), (1, 1), (0, 1)):
            GL.glTexCoord2f(u, v)
            GL.glVertex3f(u - 0.5, (v - 0.5) * aspect, 0)
        GL.glEnd()
        GL.glPopMatrix()
        GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
        GL.glDepthMask(GL.GL_TRUE)
        GL.glDisable(GL.GL_BLEND)
        GL.glDisable(GL.GL_TEXTURE_2D)
        GL.glEnable(GL.GL_LIGHTING)

    def _billboard(self, pos, width):
        z = self.head[:3, 3] - pos
        z[1] = 0
        if np.linalg.norm(z) < 1e-4:
            z = np.array([0.0, 0.0, 1.0])
        z /= np.linalg.norm(z)
        y = np.array([0.0, 1.0, 0.0])
        x = np.cross(y, z)
        M = np.eye(4)
        M[:3, :3] = np.stack([x, y, z], axis=1) * width
        M[:3, 3] = pos
        return M

    def _draw_labels(self, GL):
        r = 0.5 * self.d.diam * scale_of(self.W)
        tex = self.tex["label"]
        width = tex[2] * 0.00022  # Meter je Pixel
        pos = self._center() + np.array([0.0, r + 0.03 + width * tex[1] / 2, 0.0])
        self._quad(GL, tex, self._billboard(pos, width))
        H = self.hands[0]
        if self.help and H is not None:
            tex = self._help_tex(GL)
            M = H @ mat_T((0, 0.075, 0.04)) @ mat_L(rot_axis((1, 0, 0), math.radians(-45)) * tex[2] * 0.00018)
            self._quad(GL, tex, M)


if __name__ == "__main__":
    sys.exit(main())
