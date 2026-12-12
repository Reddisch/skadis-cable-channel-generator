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
    X  Lochplatte durchsichtig → deckend → aus      Y  Verbinder + Abdeckung: ausbauen/einbauen (Verbinder drehen, dann herausziehen)
    Menü (links)  beenden
Meldungen an die Oberfläche auf stdout: "@READY <Laufzeit>", "@ERROR <Text>".

Mit --port <n> (aus der Anordnung gestartet) ist die Ansicht mit der Anordnung verbunden (vr_steuerung.py):
Laser am rechten Controller (Trigger = klicken/ziehen) und Menü über der linken Hand – Teile wählen,
verschieben, drehen, duplizieren, entfernen, neu anlegen und Kanäle auf die Platte zeichnen.
"""

import argparse
import json
import math
import os
import sys
import time

import numpy as np

import i18n
import vr_menue
from i18n import T

BG = (40, 43, 50)
FARBEN = {"unterteil": (77, 140, 217), "deckel": (235, 158, 64), "platte": (237, 232, 219),
          "verbinder": (51, 51, 56), "abdeckung": (204, 209, 214)}
UNTERTEILE = ("kanal", "winkel", "t_stueck", "kreuz", "gehaeuse")
FIT_SIZE = 0.35   # Anfangsgröße: Raumdiagonale des Teils in Metern
REAL = 0.001      # Originalgröße: 1 mm = 1 mm
DECKEL_AB = 40.0  # mm, Deckel abgehoben
ABD_AB = 70.0     # mm, Abdeckung ausgebaut
VERB_AB = 40.0    # mm, Verbinder herausgezogen
ANIM_S = 1.5      # Dauer einer Animation in Sekunden
OHNE_FOKUS_S = 10.0   # Sekunden „sichtbar, aber ohne Fokus“ (z. B. Systemmenü), danach VR beenden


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


def farben_setzen(farben):
    """Farbprofil aus der Oberfläche übernehmen (farben.py: Schlüssel -> [r, g, b] 0–255)."""
    global BG
    for k, c in (farben or {}).items():
        c = tuple(int(x) for x in c)[:3]
        if k == "hintergrund":
            BG = c
        else:
            FARBEN[k] = c


def anim_verbinder(u):
    """Verbinder ausbauen, u = 0..1: erstes Viertel 90° drehen, dann herausziehen."""
    return 90.0 * min(u / 0.25, 1.0), VERB_AB * max(0.0, (u - 0.25) / 0.75)


# ------------------------------------------------------------------ Daten
class Szene:
    def __init__(self, npz):
        with np.load(npz, allow_pickle=False) as z:
            d = {k: z[k] for k in z.files}
        self.meta = json.loads(str(d["meta"]))
        farben_setzen(self.meta.get("farben"))
        self.teile = {}
        for k in ("unterteil", "deckel", "platte", "verbinder", "abdeckung"):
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
    ap.add_argument("--port", type=int, default=0)       # mit der Anordnung verbunden (vr_steuerung.py)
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
    try:
        if a.port:
            VRAnordnung(AnordnungSzene(a.npz), runtime_name(a.runtime), a.port).run()
        else:
            VRApp(Szene(a.npz), runtime_name(a.runtime)).run()
    except (xr.FormFactorUnavailableError, xr.RuntimeUnavailableError, xr.RuntimeFailureError) as e:
        say(f"@NOHMD {type(e).__name__}")
        return NO_HMD
    except (xr.SessionLostError, xr.InstanceLostError, xr.SessionNotRunningError, xr.SessionNotFocused):
        return 0                                   # Brille abgesetzt / Laufzeit beendet: normal beenden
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
                              "--runtime", rt] + (["--port", str(a.port)] if a.port else []),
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
    fit_size = FIT_SIZE       # Anfangsgröße (Raumdiagonale in m)
    schraeg = -25.0           # Anfangsdrehung um die Hochachse (Grad) für räumlichen Eindruck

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
        self.war_fokus = False            # Sitzung hatte schon einmal den Fokus (Brille auf)
        self.ohne_fokus = None            # seit wann sichtbar ohne Fokus
        # Zustand der Teile: aktueller Wert und Ziel (Animation)
        self.platte = bool(m.get("platte", True)) and "platte" in szene.teile
        self.platte_deckend = bool(m.get("platte_deckend", False))   # sonst halbdurchsichtig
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
            self._beenden_beim_absetzen(xr, ctx)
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

    def _beenden_beim_absetzen(self, xr, ctx):
        """Brille abgesetzt -> VR-Ansicht beenden. Endet die Sitzung (STOPPING/IDLE …), liefert frame_loop keine
        Bilder mehr und würde endlos warten; deshalb die Schleife hier nach der Ereignisabfrage verlassen."""
        abfrage = ctx.poll_xr_events
        app = self

        def poll():
            abfrage()
            st = ctx.session_state
            if st == xr.SessionState.FOCUSED:
                app.war_fokus = True
            if app.war_fokus and st in (xr.SessionState.IDLE, xr.SessionState.STOPPING, xr.SessionState.EXITING,
                                        xr.SessionState.LOSS_PENDING):
                ctx.exit_render_loop = True
            elif app.quit and not ctx.session_is_running:
                ctx.exit_render_loop = True
        ctx.poll_xr_events = poll

    def _fokus_pruefen(self, xr):
        """Fokus verloren (Brille abgesetzt): nicht mehr sichtbar -> sofort beenden; nur sichtbar ohne Fokus
        (z. B. Systemmenü offen) -> nach OHNE_FOKUS_S beenden."""
        st = self.ctx.session_state
        if st == xr.SessionState.FOCUSED:
            self.war_fokus = True
            self.ohne_fokus = None
        elif self.war_fokus:
            if st == xr.SessionState.VISIBLE:
                jetzt = time.perf_counter()
                if self.ohne_fokus is None:
                    self.ohne_fokus = jetzt
                elif jetzt - self.ohne_fokus > OHNE_FOKUS_S:
                    self.quit = True
            else:
                self.quit = True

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
        self.a_aim = act("aim_pose", A.POSE_INPUT)            # Zeigerichtung (Laser)
        self.a_trigger = act("trigger", A.FLOAT_INPUT)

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
                 (self.a_btn["menu"], L + "menu/click"),
                 (self.a_aim, L + "aim/pose"), (self.a_aim, R + "aim/pose"),
                 (self.a_trigger, L + "trigger/value"), (self.a_trigger, R + "trigger/value")]
        suggest("/interaction_profiles/oculus/touch_controller", touch)
        suggest("/interaction_profiles/meta/touch_controller_plus", touch)
        suggest("/interaction_profiles/khr/simple_controller",
                [(self.a_pose, L + "grip/pose"), (self.a_pose, R + "grip/pose"),
                 (self.a_grab, L + "select/click"), (self.a_grab, R + "select/click"),
                 (self.a_btn["menu"], L + "menu/click"),
                 (self.a_aim, L + "aim/pose"), (self.a_aim, R + "aim/pose")])
        self.hand_spaces = [xr.create_action_space(ctx.session, xr.ActionSpaceCreateInfo(
            action=self.a_pose, subaction_path=p, pose_in_action_space=xr.Posef())) for p in self.hand_paths]
        self.aim_spaces = [xr.create_action_space(ctx.session, xr.ActionSpaceCreateInfo(
            action=self.a_aim, subaction_path=p, pose_in_action_space=xr.Posef())) for p in self.hand_paths]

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
        self._fokus_pruefen(xr)
        if ctx.session_state != xr.SessionState.FOCUSED:
            head = self._located(xr, self.view_space, t)
            if head is not None:
                self.head = head
            return
        try:
            xr.sync_actions(ctx.session, xr.ActionsSyncInfo(
                count_active_action_sets=1,
                active_action_sets=(xr.ActiveActionSet * 1)(xr.ActiveActionSet(ctx.default_action_set,
                                                                                 xr.NULL_PATH))))
        except xr.SessionNotFocused:              # Fokus gerade verloren (Brille abgesetzt)
            self.ohne_fokus = self.ohne_fokus or time.perf_counter()
            return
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
        if self._pressed(xr, self.a_btn["x"]):         # durchsichtig -> deckend -> aus -> durchsichtig
            if not self.platte:
                self.platte, self.platte_deckend = "platte" in self.d.teile, False
            elif not self.platte_deckend:
                self.platte_deckend = True
            else:
                self.platte = False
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
        s = REAL if self.real_size else self.fit_size / self.d.diam
        size = self.d.diam * s
        dist = max(0.55, size * 1.2)
        center = self.head[:3, 3] + f * dist - up * min(0.2, 0.15 + size * 0.1)
        R = rot_axis(up, math.radians(self.schraeg)) @ np.stack([right, up, -f], axis=1)
        self.W = mat_T(center) @ mat_L(R * s) @ mat_T(-self.d.center)
        self.placed = True
        self._start_grab()

    def toggle_real_size(self):
        self.real_size = not self.real_size
        target = REAL if self.real_size else self.fit_size / self.d.diam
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
        return self._bild_tex(GL, img)

    def _bild_tex(self, GL, img):
        """RGBA-Bild (Pillow) als Textur. Rückgabe (Textur, h/w, Breite in Pixeln)."""
        from PIL import Image
        width, h = img.size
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
                 "X: Lochplatte durchsichtig / deckend / aus",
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
            self._draw_platte(GL)
        GL.glPopMatrix()

    def _draw_platte(self, GL):
        """Lochplatte zuletzt zeichnen: deckend oder halbdurchsichtig (Umschalter im Menü bzw. Taste X)."""
        c = self._col(FARBEN["platte"])
        if self.platte_deckend:
            GL.glColor3f(*c)
            GL.glCallList(self.lists["platte"])
            return
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glDepthMask(GL.GL_FALSE)
        GL.glColor4f(c[0], c[1], c[2], 0.55)
        GL.glCallList(self.lists["platte"])
        GL.glDepthMask(GL.GL_TRUE)
        GL.glDisable(GL.GL_BLEND)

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


# ------------------------------------------------------------------ Sanduhr (3D, solange gerechnet wird)
UHR_RIESELN = 1.6        # s, bis der Sand unten ist
UHR_DREHEN = 0.5         # s für das Umdrehen
UHR_H = 0.036            # m, halbe Höhe des Glases
UHR_R = 0.022            # m, Radius der Kolben
UHR_HALS = 0.0025        # m, Radius am Hals


def _uhr_r(z):
    """Radius des Glases in der Höhe z (Kolben unten und oben, eng am Hals)."""
    u = min(1.0, abs(z) / UHR_H)
    return UHR_HALS + (UHR_R - UHR_HALS) * math.sin(math.pi / 2 * min(1.0, u * 1.25)) ** 0.8 * (1 - 0.25 * u ** 6)


def _rotation(profil, n=28):
    """Drehkörper um die Z-Achse aus einem Profil [(r, z), …] -> (Ecken, Normalen) als Dreiecke."""
    v, nn = [], []
    w = [2 * math.pi * k / n for k in range(n + 1)]
    for (r0, z0), (r1, z1) in zip(profil, profil[1:]):
        dr, dz = r1 - r0, z1 - z0
        lg = math.hypot(dr, dz) or 1.0
        nr, nz = dz / lg, -dr / lg                      # Normale des Profils (nach außen)
        for a, b in zip(w, w[1:]):
            ca, sa, cb, sb = math.cos(a), math.sin(a), math.cos(b), math.sin(b)
            p = [(r0 * ca, r0 * sa, z0), (r1 * ca, r1 * sa, z1), (r1 * cb, r1 * sb, z1), (r0 * cb, r0 * sb, z0)]
            q = [(nr * ca, nr * sa, nz), (nr * ca, nr * sa, nz), (nr * cb, nr * sb, nz), (nr * cb, nr * sb, nz)]
            for i in (0, 1, 2, 0, 2, 3):
                v.append(p[i])
                nn.append(q[i])
    return v, nn


def _zylinder(r, z0, z1, x=0.0, y=0.0, n=20):
    v, nn = _rotation([(0.0, z0), (r, z0), (r, z1), (0.0, z1)], n)
    return [(a + x, b + y, c) for a, b, c in v], nn


def sanduhr_netz(t):
    """Sanduhr zur Zeit t (s): [(Farbe, Deckkraft, Ecken, Normalen)] in Metern, Hochachse Z. Der Sand rieselt
    nach unten, dann dreht sich die Uhr um (seitlich, quer zur Blickrichtung) und dreht sich dabei langsam um sich selbst."""
    zyklus = UHR_RIESELN + UHR_DREHEN
    tz = t % zyklus
    if tz < UHR_RIESELN:
        anteil, flip = tz / UHR_RIESELN, 0.0
    else:
        anteil = 1.0
        flip = math.pi * (0.5 - 0.5 * math.cos(math.pi * (tz - UHR_RIESELN) / UHR_DREHEN))
    h = UHR_H
    teile = []
    # Sand oben: vom Hals bis zur sinkenden Oberfläche
    oben = h * 0.82 * (1 - anteil)
    if oben > 0.001:
        zs = [0.0005 + (oben - 0.0005) * k / 10 for k in range(11)]
        prof = [(0.0, zs[0])] + [(_uhr_r(z) * 0.93, z) for z in zs] + [(0.0, zs[-1])]
        teile.append(((240, 190, 90), 1.0) + _rotation(prof))
    # Sand unten: Haufen mit Spitze
    unten = h * 0.6 * anteil
    if unten > 0.001:
        zs = [-h + unten * k / 8 for k in range(9)]
        prof = [(0.0, -h)] + [(_uhr_r(z) * 0.93, z) for z in zs] + [(0.0, -h + unten + h * 0.35 * anteil)]
        teile.append(((240, 190, 90), 1.0) + _rotation(prof))
    if 0.0 < anteil < 1.0:                               # rieselnder Faden
        teile.append(((240, 190, 90), 1.0) + _zylinder(0.0007, -h + unten, 0.0, n=8))
    teile += _uhr_fest()
    # drehen: langsam um die Hochachse, beim Umdrehen seitlich (Y-Achse liegt quer zur Blickrichtung)
    R = rot_axis((0, 1, 0), flip) @ rot_axis((0, 0, 1), 0.6 * t)
    out = []
    for rgb, alpha, v, n in teile:
        out.append((rgb, alpha, np.ascontiguousarray(np.asarray(v, np.float32) @ R.T.astype(np.float32)),
                    np.ascontiguousarray(np.asarray(n, np.float32) @ R.T.astype(np.float32))))
    return out


_UHR_FEST = []


def _uhr_fest():
    """Teile der Sanduhr, die sich nicht ändern (Holzrahmen, Glas) – einmal berechnet."""
    if not _UHR_FEST:
        h = UHR_H
        holz = (150, 100, 60)
        teile = []
        for z0 in (-h - 0.005, h):
            teile.append((holz, 1.0) + _zylinder(UHR_R + 0.005, z0, z0 + 0.005))
        for k in range(3):
            a = 2 * math.pi * k / 3 + math.pi / 6
            teile.append((holz, 1.0) + _zylinder(0.0016, -h, h, (UHR_R + 0.0025) * math.cos(a),
                                                  (UHR_R + 0.0025) * math.sin(a), n=10))
        zs = [-h + 2 * h * k / 40 for k in range(41)]
        teile.append(((200, 225, 245), 0.28) + _rotation([(_uhr_r(z), z) for z in zs]))
        _UHR_FEST.extend((rgb, a, np.asarray(v, np.float32), np.asarray(n, np.float32)) for rgb, a, v, n in teile)
    return _UHR_FEST


# ------------------------------------------------------------------ Anordnung (verbunden mit anordnung.py)
FARBE_WAHL = (115, 199, 255)       # ausgewähltes Teil
DECKEL_WAHL = (255, 219, 115)
FARBE_WARN = (230, 82, 71)         # Überlappung / Warnung
ZEICHEN_FARBEN = {"kanal": (77, 140, 217), "winkel": (235, 160, 64), "t_stueck": (225, 120, 60),
                  "kreuz": (200, 90, 150), "gehaeuse": (90, 175, 120)}
MENUE_BREITE = 0.28                # m – Menü über der linken Hand
LASER_LANG = 1.5                   # m – Laser ins Leere


class AnordnungSzene:
    """Wie Szene, aber anfangs leer: Lochplatte, Teile und Zeichnung kommen über die Verbindung zur Anordnung."""

    def __init__(self, npz):
        with np.load(npz, allow_pickle=False) as z:
            self.meta = json.loads(str(z["meta"]))
        farben_setzen(self.meta.get("farben"))
        self.teile = {}
        self.pts = np.zeros((0, 2))
        self.box((0.0, 0.0, 560.0, 560.0))

    def box(self, b):
        x0, y0, x1, y1 = b
        self.center = np.array([(x0 + x1) / 2, (y0 + y1) / 2, 15.0])
        self.diam = float(math.hypot(x1 - x0, y1 - y0))


class VRAnordnung(VRApp):
    """VR-Ansicht der Anordnung mit Laser (rechte Hand, Trigger) und Menü über der linken Hand."""
    fit_size = 0.9            # Lochplatte anfangs etwa 0,7 m breit
    schraeg = 0.0             # gerade vor dem Betrachter – zum Arbeiten

    def __init__(self, szene, runtime, port):
        super().__init__(szene, runtime)
        import socket
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=10)
        self.sock.setblocking(False)
        self.puffer = b""
        self.var = {}                         # Varianten-id -> Display-Listen + Verbinderlagen
        self.szene_teile = []
        self.app_menue = {}
        self.zeichnung = None
        self.platte = bool(szene.meta.get("platte", True))
        self.sichtbar = dict(self.sichtbar)          # eigene Kopie: Deckel / Verbinder in VR ein- und ausblenden
        self.seite = "bearbeiten"
        self.neu = vr_menue.neu_standard()
        self.zeichnen_an = False
        self.radieren = False
        self.plan = None                      # Vorschau „Verlauf planen“ (von der Anordnung)
        self.planen_an = False
        self.plan_loeschen = False
        self.plan_zeige = None
        self.uhr_start = None                 # Sanduhr: seit wann gerechnet wird
        self.meldung = ("", 0.0)
        self.hover = None
        self.menue_key = None
        self.knoepfe = []
        self.menue_px = (1, 1)
        self.aim = [None, None]
        self.trig = False
        self.zug = None                       # gezogenes Teil
        self.malen = False
        self.zuletzt = None                   # zuletzt gesendeter Punkt beim Zeichnen / Ziehen
        self.zeige = None
        self.strahl = None                    # (Anfang, Ende, auf einem Knopf)
        self.title = T("VR-Anordnung (Spiegel, linkes Auge)") + f"  ·  {runtime}"

    # -------------------------------------------------------------- Verbindung
    def _senden(self, d):
        try:
            self.sock.setblocking(True)
            self.sock.sendall((json.dumps(d) + "\n").encode("utf-8"))
        except OSError:
            self.quit = True
        finally:
            try:
                self.sock.setblocking(False)
            except OSError:
                pass

    def _empfangen(self):
        while True:
            try:
                data = self.sock.recv(1 << 16)
            except (BlockingIOError, InterruptedError):
                break
            except OSError:
                self.quit = True
                return
            if not data:                      # Anordnung geschlossen
                self.quit = True
                return
            self.puffer += data
        while b"\n" in self.puffer:
            zeile, self.puffer = self.puffer.split(b"\n", 1)
            try:
                self._nachricht(json.loads(zeile.decode("utf-8")))
            except Exception:  # noqa: BLE001
                import traceback
                traceback.print_exc()

    def _liste_weg(self, *namen):
        for k in namen:
            lst = self.lists.pop(k, None)
            if lst is not None:
                self.GL.glDeleteLists(lst, 1)

    def _nachricht(self, m):
        GL = self.GL
        typ = m.get("typ")
        if typ == "platte":
            with np.load(m["datei"], allow_pickle=False) as z:
                d = {k: z[k] for k in z.files}
            self._liste_weg("platte", "platte_lines", "verbinder", "verbinder_lines", "abdeckung", "abdeckung_lines")
            v, t = d["platte_v"].astype(np.float64), d["platte_t"].astype(np.int64)
            self.lists["platte"] = self._tri_list(GL, v[t], None)
            v, t = d["verbinder_v"].astype(np.float64), d["verbinder_t"].astype(np.int64)
            self.lists["verbinder"] = self._tri_list(GL, v[t], None)          # Farbe beim Zeichnen
            self.lists["verbinder_lines"] = self._line_list(GL, rand_kanten(v, t), self._col((30, 32, 38)))
            if "abdeckung_v" in d:                      # eine Verriegelung, je Langloch verschoben gezeichnet
                v, t = d["abdeckung_v"].astype(np.float64), d["abdeckung_t"].astype(np.int64)
                self.lists["abdeckung"] = self._tri_list(GL, v[t], None)
                self.lists["abdeckung_lines"] = self._line_list(GL, rand_kanten(v, t), self._col((30, 32, 38)))
            self.d.teile["platte"] = None
            self.d.box(m["box"])
        elif typ == "variante":
            with np.load(m["datei"], allow_pickle=False) as z:
                d = {k: z[k] for k in z.files}
            eintrag = {"pts": d["pts"].astype(np.float64)}
            for k in ("u", "d", "a"):
                v, t = d[k + "_v"].astype(np.float64), d[k + "_t"].astype(np.int64)
                eintrag[k] = self._tri_list(GL, v[t], None)        # Farbe beim Zeichnen (Profil)
                eintrag[k + "_lines"] = self._line_list(GL, rand_kanten(v, t), self._col((30, 32, 38)))
            alt = self.var.pop(m["id"], None)
            if alt:
                for k, lst in alt.items():
                    if k != "pts":
                        GL.glDeleteLists(lst, 1)
            self.var[m["id"]] = eintrag
        elif typ == "szene":
            self.szene_teile = m.get("teile", [])
            self.app_menue = m.get("menue", {})
        elif typ == "zeichnung":
            self.zeichnung = m
        elif typ == "plan":
            self.plan = m
        elif typ == "farben":
            farben_setzen(m.get("farben"))
        elif typ == "meldung":
            self.meldung = (m.get("text", ""), time.perf_counter() + 8.0)

    # -------------------------------------------------------------- Eingaben
    def _update(self, xr, t):
        self._empfangen()
        super()._update(xr, t)
        if self.ctx.session_state != xr.SessionState.FOCUSED or not self.placed or self.ohne_fokus is not None:
            self.strahl = None
            return
        for h in (0, 1):
            self.aim[h] = self._located(xr, self.aim_spaces[h], t)
        v = xr.get_action_state_float(self.ctx.session, xr.ActionStateGetInfo(
            action=self.a_trigger, subaction_path=self.hand_paths[1])).current_state
        jetzt = v > (0.35 if self.trig else 0.6)            # Hysterese
        druck, los = jetzt and not self.trig, self.trig and not jetzt
        self.trig = jetzt
        self._laser(druck, los)

    def _ebene(self, o, d, z):
        """Laser (Welt) mit der Ebene Z = z des Modells schneiden -> (Abstand in m, x, y in mm) oder None."""
        Mi = np.linalg.inv(self.W)
        om = Mi @ np.append(o, 1.0)
        dm = Mi @ np.append(d, 0.0)
        if abs(dm[2]) < 1e-12:
            return None
        s = (z - om[2]) / dm[2]
        if s <= 0:
            return None
        p = om[:3] + s * dm[:3]
        return s, float(p[0]), float(p[1])

    def _teil_unter(self, o, d):
        """Nächstes Teil unter dem Laser (Vorderseite oder Rückwand) -> (id, Abstand) oder (None, None)."""
        best = (None, None)
        for t in self.szene_teile:
            for z in (t["tiefe"] + 2.0, 0.0):
                h = self._ebene(o, d, z)
                if h is None or (best[1] is not None and h[0] >= best[1]):
                    continue
                x, y = h[1] - t["x"], h[2] - t["y"]
                if any(r[0] <= x <= r[2] and r[1] <= y <= r[3] for r in t["rechteck"]):
                    best = (t["id"], h[0])
        return best

    def _laser(self, druck, los):
        R = self.aim[1]
        if R is None:
            self.strahl = None
            if los:
                self._loslassen()
            return
        o, d = R[:3, 3].copy(), -R[:3, 2]
        d = d / np.linalg.norm(d)
        menue = self._menue_treffer(o, d) if self.help and self.hands[0] is not None else None
        ebene = self._ebene(o, d, 0.0)
        teil_id, teil_ab = (None, None) if self.zeichnen_an or self.planen_an else self._teil_unter(o, d)
        auf_menue = menue is not None and (ebene is None or menue[0] < ebene[0]) and \
            (teil_ab is None or menue[0] < teil_ab)
        hover = menue[1] if auf_menue else None
        if hover != self.hover:
            self.hover = hover
        if auf_menue:
            ende = menue[0]
        elif teil_ab is not None:
            ende = teil_ab
        elif ebene is not None:
            ende = ebene[0]
        else:
            ende = LASER_LANG
        self.strahl = (o, o + d * min(ende, 5.0), hover is not None)

        if druck:
            if auf_menue:
                if hover:
                    self._menue_aktion(hover)
            elif self.planen_an:
                if ebene is not None:                    # ein Klick wie mit der Maus im Planfenster
                    self._senden({"cmd": "planen", "art": "klick", "x": ebene[1], "y": ebene[2],
                                  "loeschen": self.plan_loeschen})
            elif self.zeichnen_an:
                if ebene is not None:
                    self.malen = True
                    self.zuletzt = (ebene[1], ebene[2])
                    self._senden({"cmd": "zeichnen", "art": "start", "x": ebene[1], "y": ebene[2],
                                  "radieren": self.radieren})
            else:
                self._senden({"cmd": "waehlen", "id": teil_id})
                t = next((t for t in self.szene_teile if t["id"] == teil_id), None)
                if t is not None and ebene is not None:
                    self.zug = {"id": teil_id, "start": (ebene[1], ebene[2]), "t0": (t["x"], t["y"])}
                    self.zuletzt = None
                    self._senden({"cmd": "ziehen_start", "id": teil_id})
        elif self.trig and ebene is not None:
            x, y = ebene[1], ebene[2]
            if self.zug is not None:
                nx = self.zug["t0"][0] + x - self.zug["start"][0]
                ny = self.zug["t0"][1] + y - self.zug["start"][1]
                if self.zuletzt is None or math.hypot(nx - self.zuletzt[0], ny - self.zuletzt[1]) > 0.5:
                    self.zuletzt = (nx, ny)
                    self._senden({"cmd": "ziehen", "id": self.zug["id"], "x": nx, "y": ny})
            elif self.malen and math.hypot(x - self.zuletzt[0], y - self.zuletzt[1]) > 1.0:
                self.zuletzt = (x, y)
                self._senden({"cmd": "zeichnen", "art": "weiter", "x": x, "y": y, "radieren": self.radieren})
        if los:
            self._loslassen()
        if self.zeichnen_an and not self.trig:             # Block unter dem Laser anzeigen
            pos = (ebene[1], ebene[2]) if ebene is not None and not auf_menue else None
            if (pos is None) != (self.zeige is None) or (pos and math.hypot(pos[0] - self.zeige[0],
                                                                             pos[1] - self.zeige[1]) > 2.0):
                self.zeige = pos
                self._senden({"cmd": "zeichnen", "art": "zeige", "x": pos[0] if pos else None,
                              "y": pos[1] if pos else None})

        if self.planen_an and not self.trig:              # Vorschau der nächsten Strecke / Ecke
            pos = (ebene[1], ebene[2]) if ebene is not None and not auf_menue else None
            if (pos is None) != (self.plan_zeige is None) or (pos and math.hypot(
                    pos[0] - self.plan_zeige[0], pos[1] - self.plan_zeige[1]) > 2.0):
                self.plan_zeige = pos
                self._senden({"cmd": "planen", "art": "zeige", "x": pos[0] if pos else None,
                              "y": pos[1] if pos else None})

    def _loslassen(self):
        if self.zug is not None:
            self._senden({"cmd": "abgelegt", "id": self.zug["id"]})
            self.zug = None
        if self.malen:
            self._senden({"cmd": "zeichnen", "art": "ende"})
            self.malen = False

    # -------------------------------------------------------------- Menü
    def _menue_zustand(self):
        z = dict(self.app_menue)
        s = scale_of(self.W) / REAL
        text, bis = self.meldung
        z.update(seite=self.seite, neu=self.neu, zeichnen_an=self.zeichnen_an, radieren=self.radieren,
                 planen_an=self.planen_an, plan_loeschen=self.plan_loeschen,
                 deckel_ab=self.deckel[1] > 0, ausgebaut=self.montage[1] > 0, platte=self.platte,
                 platte_deckend=self.platte_deckend,
                 deckel_an=self.sichtbar.get("deckel", True), verbinder_an=self.sichtbar.get("verbinder", True),
                 echt=self.real_size,
                 # Maßstab nur auf der Seite „Ansicht“ – sonst würde das Menü beim Skalieren ständig neu gezeichnet
                 massstab=i18n.zahl(f"{s:.2f} : 1" if s >= 1 else f"1 : {1 / s:.2f}") if self.seite == "ansicht"
                 else "",
                 meldung=text if time.perf_counter() < bis else "")
        return z

    def _menue_tex(self):
        z = self._menue_zustand()
        key = json.dumps([z, self.hover], sort_keys=True, default=str)
        if key != self.menue_key or "menue" not in self.tex:
            img, self.knoepfe = vr_menue.zeichne(z, self.hover)
            if "menue" in self.tex:
                self.GL.glDeleteTextures([self.tex["menue"][0]])
            self.tex["menue"] = self._bild_tex(self.GL, img)
            self.menue_px = img.size
            self.menue_key = key
        return self.tex["menue"]

    def _menue_M(self, tex):
        """Menü über der linken Hand, immer zum Kopf gedreht (gut lesbar, egal wie die Hand gehalten wird)."""
        H = self.hands[0]
        h = MENUE_BREITE * tex[1]
        mitte = H[:3, 3] + np.array([0.0, 0.06 + h / 2, 0.0])
        z = self.head[:3, 3] - mitte
        z /= max(np.linalg.norm(z), 1e-6)
        x = np.cross([0.0, 1.0, 0.0], z)
        if np.linalg.norm(x) < 1e-3:
            x = np.array([1.0, 0.0, 0.0])
        x /= np.linalg.norm(x)
        y = np.cross(z, x)
        M = np.eye(4)
        M[:3, :3] = np.stack([x, y, z], axis=1) * MENUE_BREITE
        M[:3, 3] = mitte
        return M

    def _menue_treffer(self, o, d):
        """Laser auf dem Menü? -> (Abstand, Aktion oder None) oder None."""
        if "menue" not in self.tex:
            return None
        tex = self.tex["menue"]
        Mi = np.linalg.inv(self._menue_M(tex))
        om = Mi @ np.append(o, 1.0)
        dm = Mi @ np.append(d, 0.0)
        if abs(dm[2]) < 1e-12:
            return None
        s = -om[2] / dm[2]
        if s <= 0:
            return None
        lx, ly = om[0] + s * dm[0], om[1] + s * dm[1]
        if abs(lx) > 0.5 or abs(ly) > 0.5 * tex[1]:
            return None
        px = (lx + 0.5) * self.menue_px[0]
        py = (0.5 - ly / tex[1]) * self.menue_px[1]
        aktion = next((a for (x0, y0, x1, y1), a in self.knoepfe if x0 <= px <= x1 and y0 <= py <= y1), None)
        return s, aktion

    def _menue_aktion(self, aktion):
        teil = aktion.split(":")
        art = teil[0]
        if art == "seite":
            self.seite = teil[1]
        elif art == "app":
            self._senden({"cmd": "aktion", "name": teil[1]})
        elif art == "farbe":                             # Nummer statt Name: Profilnamen dürfen ":" enthalten
            profile = self.app_menue.get("farbprofile") or []
            i = int(teil[1])
            if 0 <= i < len(profile):
                self._senden({"cmd": "farbprofil", "name": profile[i]["name"]})
        elif art == "neu":
            if teil[1] == "setzen":
                self._senden({"cmd": "neu", "params": vr_menue.neu_params(self.neu)})
                self.seite = "bearbeiten"
            else:
                self.neu = vr_menue.neu_aendern(self.neu, teil[1], int(teil[2]))
        elif art == "zeichnen":
            n = teil[1]
            if n == "an":
                self.zeichnen_an = not self.zeichnen_an
                if self.zeichnen_an:
                    self._planen_aus()
                if not self.zeichnen_an:
                    self.zeige = None
                    self._senden({"cmd": "zeichnen", "art": "zeige", "x": None, "y": None})
            elif n in ("malen", "radieren"):
                self.radieren = n == "radieren"
            elif n == "breite":
                self._senden({"cmd": "zeichnen_aktion", "name": f"breite:{teil[2]}"})
            else:
                self._senden({"cmd": "zeichnen_aktion", "name": n})
        elif art == "planen":
            n = teil[1]
            if n == "an":
                if self.planen_an:
                    self._planen_aus()
                else:
                    self.planen_an = True
                    if self.zeichnen_an:                  # nur ein Werkzeug auf der Platte
                        self.zeichnen_an = False
                        self.zeige = None
                        self._senden({"cmd": "zeichnen", "art": "zeige", "x": None, "y": None})
            elif n in ("setzen", "loeschen"):
                self.plan_loeschen = n == "loeschen"
            else:
                self._senden({"cmd": "planen_aktion", "name": ":".join(teil[1:])})
        elif art == "ansicht":
            n = teil[1]
            if n == "deckel":
                self.deckel[1] = 0.0 if self.deckel[1] > 0 else DECKEL_AB
            elif n == "verbinder":
                self.montage[1] = 0.0 if self.montage[1] > 0 else 1.0
            elif n == "platte":
                self.platte = not self.platte
            elif n in ("deckend", "durchsichtig"):
                self.platte_deckend = n == "deckend"
                self._senden({"cmd": "platte_deckend", "an": self.platte_deckend})
            elif n == "zeige_deckel":
                self.sichtbar["deckel"] = not self.sichtbar.get("deckel", True)
            elif n == "zeige_verbinder":                  # Verbinder samt Verriegelung (wie am Bildschirm)
                an = not self.sichtbar.get("verbinder", True)
                self.sichtbar["verbinder"] = self.sichtbar["abdeckung"] = an
            elif n == "echt":
                self.toggle_real_size()
            elif n == "reset":
                self.real_size = False
                self.reset()
            elif n == "beenden":
                self.quit = True

    def _planen_aus(self):
        self.planen_an = False
        self.plan_zeige = None
        self._senden({"cmd": "planen", "art": "zeige", "x": None, "y": None})

    # -------------------------------------------------------------- Zeichnen (OpenGL)
    def _kanten(self, GL, lst):
        GL.glDisable(GL.GL_LIGHTING)
        GL.glLineWidth(1.0)
        GL.glCallList(lst)
        GL.glEnable(GL.GL_LIGHTING)

    def _draw_model(self, GL):
        sb = self.sichtbar
        GL.glPushMatrix()
        self._mult(GL, self.W)
        winkel, hub = anim_verbinder(self.montage[0])
        R = mat_L(rot_axis((0, 0, 1), math.radians(winkel)))
        for t in self.szene_teile:
            v = self.var.get(t["v"])
            if v is None:
                continue
            GL.glPushMatrix()
            self._mult(GL, mat_T((t["x"], t["y"], 0.0)))
            art = t.get("art")
            farbe = FARBE_WAHL if t["gewaehlt"] else FARBE_WARN if t["warn"] else (
                FARBEN.get(art if art in UNTERTEILE else "kanal", FARBEN["unterteil"]))
            GL.glColor3f(*self._col(farbe))
            GL.glCallList(v["u"])
            self._kanten(GL, v["u_lines"])
            if sb.get("deckel", True):
                GL.glPushMatrix()
                self._mult(GL, mat_T((0, 0, self.deckel[0])))
                GL.glColor3f(*self._col(DECKEL_WAHL if t["gewaehlt"] else FARBEN.get(
                    "gehaeuse_deckel" if art == "gehaeuse" else "deckel", FARBEN["deckel"])))
                GL.glCallList(v["d"])
                self._kanten(GL, v["d_lines"])
                GL.glPopMatrix()
            pts = t.get("pts", v["pts"])                # ohne Langlöcher auf Stoßkanten der Platten
            if sb.get("abdeckung", True) and "abdeckung" in self.lists:
                for x, y in pts:
                    GL.glColor3f(*self._col(FARBEN["abdeckung"]))
                    self._teil(GL, "abdeckung", mat_T((x, y, ABD_AB * self.montage[0])))
            elif sb.get("abdeckung", True):
                GL.glPushMatrix()
                self._mult(GL, mat_T((0, 0, ABD_AB * self.montage[0])))
                GL.glColor3f(*self._col(FARBEN["abdeckung"]))
                GL.glCallList(v["a"])
                self._kanten(GL, v["a_lines"])
                GL.glPopMatrix()
            if sb.get("verbinder", True) and "verbinder" in self.lists:
                for x, y in pts:
                    GL.glColor3f(*self._col(FARBEN["verbinder"]))
                    self._teil(GL, "verbinder", mat_T((x, y, hub)) @ R)
            GL.glPopMatrix()
        if self.platte and "platte" in self.lists:
            self._draw_platte(GL)
        self._draw_zeichnung(GL)                     # nach der Platte, sonst überdeckt sie die Vorschau
        self._draw_plan(GL)
        GL.glPopMatrix()

    def _draw_zeichnung(self, GL):
        """Vorschau des gezeichneten Kanals flach vor der Platte (Farben wie im Zeichenfenster)."""
        zg = self.zeichnung
        if not zg or not self.zeichnen_an and not zg.get("teile"):
            return
        GL.glDisable(GL.GL_LIGHTING)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glDepthMask(GL.GL_FALSE)
        z = 1.0
        for t in zg.get("teile", []):
            c = self._col((230, 80, 70) if t["rot"] else ZEICHEN_FARBEN.get(t["art"], (120, 120, 120)))
            GL.glColor4f(c[0], c[1], c[2], 0.75)
            GL.glBegin(GL.GL_QUADS)
            for x0, y0, x1, y1 in t["form"]:
                for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
                    GL.glVertex3f(x, y, z)
            GL.glEnd()
        pk = zg.get("punkte") or []
        if pk:
            c = self._col((30, 30, 35))
            GL.glColor4f(c[0], c[1], c[2], 0.8)
            GL.glPointSize(5.0)
            GL.glBegin(GL.GL_POINTS)
            for x, y in pk:
                GL.glVertex3f(x, y, z + 0.5)
            GL.glEnd()
        if zg.get("maus") and self.zeichnen_an:
            x0, y0, x1, y1 = zg["maus"]
            c = self._col((240, 170, 70) if self.radieren else (40, 120, 220))
            GL.glColor4f(c[0], c[1], c[2], 1.0)
            GL.glLineWidth(3.0)
            GL.glBegin(GL.GL_LINE_LOOP)
            for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
                GL.glVertex3f(x, y, z + 1.0)
            GL.glEnd()
        GL.glDepthMask(GL.GL_TRUE)
        GL.glDisable(GL.GL_BLEND)
        GL.glEnable(GL.GL_LIGHTING)

    def _draw_plan(self, GL):
        """Vorschau „Verlauf planen“ flach vor der Platte: Teile, Gehäuse (mit Platine), Mittellinien und die
        Strecke bzw. Kante, die der nächste Klick setzen würde."""
        pl = self.plan
        if not pl or not self.planen_an and not pl.get("teile"):
            return
        GL.glDisable(GL.GL_LIGHTING)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glDepthMask(GL.GL_FALSE)
        z = 1.2

        def farbe(rgb, a=1.0):
            c = self._col(rgb)
            GL.glColor4f(c[0], c[1], c[2], a)

        def linie(pts, rgb, breite, schleife=False, a=1.0):
            farbe(rgb, a)
            GL.glLineWidth(breite)
            GL.glBegin(GL.GL_LINE_LOOP if schleife else GL.GL_LINE_STRIP)
            for x, y in pts:
                GL.glVertex3f(x, y, z + 0.6)
            GL.glEnd()
        for t in pl.get("teile", []):
            rot = t.get("rot")
            farbe((230, 80, 70) if rot else ZEICHEN_FARBEN.get(t["art"], (120, 120, 120)), 0.7)
            if t["art"] == "gehaeuse":
                GL.glBegin(GL.GL_TRIANGLES)
                for tri in t["dreiecke"]:
                    for x, y in tri:
                        GL.glVertex3f(x, y, z)
                GL.glEnd()
                linie(t["umriss"], (150, 40, 35) if rot else (40, 100, 60), 2.5, schleife=True)
                if t.get("platine"):
                    x0, y0, x1, y1 = t["platine"]
                    linie([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], (20, 90, 50), 2.0, schleife=True)
                    farbe((20, 90, 50))
                    GL.glPointSize(7.0)
                    GL.glBegin(GL.GL_POINTS)
                    for x, y in t.get("bolzen", []):
                        GL.glVertex3f(x, y, z + 0.8)
                    GL.glEnd()
            else:
                GL.glBegin(GL.GL_QUADS)
                for x0, y0, x1, y1 in t["form"]:
                    for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
                        GL.glVertex3f(x, y, z)
                GL.glEnd()
        if pl.get("ersetzt"):                          # Mittellinien vorhandener Teile, die neu aufgeteilt werden
            GL.glEnable(GL.GL_LINE_STIPPLE)
            GL.glLineStipple(3, 0x00FF)
            for x0, y0, x1, y1 in pl["ersetzt"]:
                linie([(x0, y0), (x1, y1)], (60, 60, 70), 3.0)
            GL.glDisable(GL.GL_LINE_STIPPLE)
        for x0, y0, x1, y1 in pl.get("linien", []):
            linie([(x0, y0), (x1, y1)], (30, 30, 35), 4.0)
        if self.planen_an:
            blau = (240, 170, 70) if self.plan_loeschen else (40, 120, 220)
            umriss = pl.get("umriss") or []
            if len(umriss) >= 2:
                linie(umriss, (40, 120, 220), 4.0)
            anfang, ziel = pl.get("anfang"), pl.get("ziel")
            if anfang and ziel and not self.plan_loeschen:
                GL.glEnable(GL.GL_LINE_STIPPLE)
                GL.glLineStipple(2, 0x0F0F)
                linie([anfang, ziel], (40, 120, 220), 3.0)
                if pl.get("schliessen") and umriss:
                    linie([ziel, umriss[0]], (40, 120, 220), 1.5, a=0.5)
                GL.glDisable(GL.GL_LINE_STIPPLE)
            if umriss:
                farbe((40, 120, 220), 0.4)
                GL.glPointSize(16.0)
                GL.glBegin(GL.GL_POINTS)
                GL.glVertex3f(umriss[0][0], umriss[0][1], z + 0.8)        # Startpunkt: hier schließt der Umriss
                GL.glEnd()
            if ziel:
                farbe(blau)
                GL.glPointSize(9.0)
                GL.glBegin(GL.GL_POINTS)
                GL.glVertex3f(ziel[0], ziel[1], z + 1.0)
                GL.glEnd()
        GL.glDepthMask(GL.GL_TRUE)
        GL.glDisable(GL.GL_BLEND)
        GL.glEnable(GL.GL_LIGHTING)

    def _draw_sanduhr(self, GL):
        """Solange die Anordnung Teile berechnet: Sanduhr in 3D, rechts unten im Blickfeld."""
        if not self.app_menue.get("rechnet"):
            self.uhr_start = None
            return
        jetzt = time.perf_counter()
        if self.uhr_start is None:
            self.uhr_start = jetzt
        t = jetzt - self.uhr_start
        M = self.head @ mat_T((0.17, -0.11, -0.65)) @ mat_L(rot_axis((1, 0, 0), math.radians(-90.0)))
        GL.glPushMatrix()
        self._mult(GL, M)
        GL.glShadeModel(GL.GL_SMOOTH)
        tq = round(t * 45) / 45                           # Netz höchstens 45-mal je Sekunde neu (beide Augen gleich)
        if getattr(self, "_uhr_netz", (None,))[0] != tq:
            self._uhr_netz = (tq, sanduhr_netz(tq))
        teile = sorted(self._uhr_netz[1], key=lambda e: -e[1])    # durchsichtiges Glas zuletzt
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glEnableClientState(GL.GL_NORMAL_ARRAY)
        for rgb, alpha, v, n in teile:
            c = self._col(rgb)
            if alpha < 1.0:
                GL.glEnable(GL.GL_BLEND)
                GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
                GL.glDepthMask(GL.GL_FALSE)
            GL.glColor4f(c[0], c[1], c[2], alpha)
            GL.glVertexPointer(3, GL.GL_FLOAT, 0, v)
            GL.glNormalPointer(GL.GL_FLOAT, 0, n)
            GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(v))
            if alpha < 1.0:
                GL.glDepthMask(GL.GL_TRUE)
                GL.glDisable(GL.GL_BLEND)
        GL.glDisableClientState(GL.GL_NORMAL_ARRAY)
        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        GL.glShadeModel(GL.GL_FLAT)
        GL.glPopMatrix()

    def _draw_labels(self, GL):
        self._draw_sanduhr(GL)
        # erst das Menü, dann der Laser darüber – sonst verdeckt das Menü Strahl und Zielpunkt
        if self.help and self.hands[0] is not None:
            tex = self._menue_tex()
            GL.glDisable(GL.GL_DEPTH_TEST)            # Menü immer vorne
            self._quad(GL, tex, self._menue_M(tex))
            GL.glEnable(GL.GL_DEPTH_TEST)
        if self.strahl is not None:
            a, b, auf_knopf = self.strahl
            GL.glDisable(GL.GL_LIGHTING)
            GL.glDisable(GL.GL_TEXTURE_2D)
            GL.glDisable(GL.GL_DEPTH_TEST)            # Strahl endet am Treffer, darf über allem liegen
            GL.glColor3f(*self._col((240, 170, 70) if auf_knopf else (110, 185, 255)))
            GL.glLineWidth(3.0)
            GL.glBegin(GL.GL_LINES)
            GL.glVertex3f(*a)
            GL.glVertex3f(*b)
            GL.glEnd()
            # Zielpunkt: dunkler Rand + farbiger Kern, auf hellem Menü gut sichtbar
            GL.glPointSize(18.0)
            GL.glColor3f(0.05, 0.05, 0.08)
            GL.glBegin(GL.GL_POINTS)
            GL.glVertex3f(*b)
            GL.glEnd()
            GL.glPointSize(11.0)
            GL.glColor3f(*self._col((255, 140, 30) if auf_knopf else (90, 200, 255)))
            GL.glBegin(GL.GL_POINTS)
            GL.glVertex3f(*b)
            GL.glEnd()
            GL.glEnable(GL.GL_DEPTH_TEST)
            GL.glEnable(GL.GL_LIGHTING)


if __name__ == "__main__":
    sys.exit(main())
