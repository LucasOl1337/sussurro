"""Hyprland (Omarchy): monitores e posicao do cursor pelo socket de controle.

No Wayland o Tk roda em XWayland e so enxerga uma "tela" unica que e a uniao de todos
os monitores; alem disso `winfo_pointerx` fica congelado quando o ponteiro esta sobre
janelas nativas. Por isso a barra de gravacao pergunta ao Hyprland onde o cursor esta e
qual e a area util do monitor que o contem. Sem Hyprland, tudo aqui devolve None e o
chamador cai no Tk.

Coordenadas: o Hyprland e o XWayland podem ordenar os monitores de forma diferente,
mesmo em escala 1. A API publica deste modulo devolve coordenadas X para o Tk;
a correspondencia com o cursor nativo usa o nome do conector, nunca a ordem.
"""

import json
import os
import re
import socket
import subprocess
import time
from pathlib import Path

_MON_TTL = 3.0  # s: cache da lista de monitores
_SKIP_PASTE_CLASSES = frozenset({"Sussurro", "SussurroBar"})


def _workspace_key(workspace) -> str | None:
    """Identificador estavel do workspace no IPC do Hyprland.

    No Hyprland 0.57+ (Omarchy 4.5), workspaces especiais como
    `special:scratchpad` nao trazem `id`, apenas `address`/`name`
    (vazios quando nenhum especial esta aberto). Em versoes anteriores,
    vinham com `id` negativo (e `0` quando fechado).
    """
    if not isinstance(workspace, dict):
        return None
    for field in ("address", "id", "name"):
        value = workspace.get(field)
        if value is None or isinstance(value, bool) or value == "" or value == 0:
            continue
        text = str(value)
        if text and text != "0":
            return text
    return None


def _socket_path() -> Path | None:
    run = os.environ.get("XDG_RUNTIME_DIR")
    if not run:
        return None
    sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
    if sig:
        p = Path(run) / "hypr" / sig / ".socket.sock"
        if p.exists():
            return p
    # app iniciado por um servico sem a variavel: pega a instancia mais recente
    cands = sorted(Path(run).glob("hypr/*/.socket.sock"), key=lambda p: p.stat().st_mtime)
    return cands[-1] if cands else None


def logical_size(m: dict) -> tuple[float, float]:
    """Largura e altura do monitor no layout do Hyprland.

    `width`/`height` do `j/monitors` vem do modo, sem rotacao: um monitor em
    retrato (transform 1/3/5/7) ocupa height x width no layout. Sem isto a barra
    caia fora da tela e o cursor nao era achado no monitor girado.
    """
    scale = m.get("scale", 1) or 1
    w, h = m["width"] / scale, m["height"] / scale
    if int(m.get("transform", 0) or 0) % 2 == 1:
        w, h = h, w
    return w, h


class Hypr:
    def __init__(self):
        self.sock = _socket_path()
        self.available = self.sock is not None
        if self.sock is not None and not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
            os.environ["HYPRLAND_INSTANCE_SIGNATURE"] = self.sock.parent.name
        self._mons = []
        self._native_mons = []
        self._placements = {}
        self._mons_at = 0.0

    def _query(self, cmd: str):
        """`j/<cmd>` pelo socket (rapido: sem processo); cai no hyprctl se falhar."""
        if not self.available:
            return None
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(0.5)
                s.connect(str(self.sock))
                s.sendall(f"j/{cmd}".encode())
                buf = b""
                while True:
                    chunk = s.recv(65536)
                    if not chunk:
                        break
                    buf += chunk
            return json.loads(buf.decode("utf-8", "replace"))
        except (OSError, ValueError):
            try:
                r = subprocess.run(["hyprctl", "-j", cmd], capture_output=True, text=True, timeout=1)
                return json.loads(r.stdout) if r.returncode == 0 else None
            except (OSError, ValueError, subprocess.TimeoutExpired):
                return None

    def _x_monitors(self):
        try:
            result = subprocess.run(["xrandr", "--query"], capture_output=True,
                                    text=True, timeout=1)
        except (OSError, subprocess.TimeoutExpired):
            return {}
        if result.returncode:
            return {}
        pattern = r"^(\S+) connected(?: primary)? (\d+)x(\d+)\+(-?\d+)\+(-?\d+)"
        return {m[1]: tuple(map(int, m.groups()[1:]))
                for m in re.finditer(pattern, result.stdout, re.MULTILINE)}

    def monitors(self) -> list:
        now = time.monotonic()
        if now - self._mons_at > _MON_TTL:
            mons = self._query("monitors")
            if isinstance(mons, list) and mons:
                self._native_mons = mons
                outputs = self._x_monitors()
                self._mons = []
                for m in mons:
                    w, h, x, y = outputs.get(m["name"], (m["width"], m["height"], m["x"], m["y"]))
                    lw, lh = logical_size(m)
                    sx, sy = w / lw, h / lh
                    reserved = m.get("reserved") or [0, 0, 0, 0]
                    self._mons.append({**m, "width": w, "height": h, "x": x, "y": y,
                                       "reserved": [round(v * (sx if i % 2 == 0 else sy))
                                                    for i, v in enumerate(reserved)]})
            self._mons_at = now
        return self._mons

    def cursorpos(self):
        pos = self._query("cursorpos")
        if isinstance(pos, dict) and "x" in pos:
            x, y = int(pos["x"]), int(pos["y"])
            mapped = {m["name"]: m for m in self.monitors()}
            for m in self._native_mons:
                width, height = logical_size(m)
                if m["x"] <= x < m["x"] + width and m["y"] <= y < m["y"] + height:
                    target = mapped[m["name"]]
                    return (round(target["x"] + (x - m["x"]) * target["width"] / width),
                            round(target["y"] + (y - m["y"]) * target["height"] / height))
            return x, y
        return None

    def monitor_at(self, x: int, y: int):
        mons = self.monitors()
        for m in mons:
            if m["x"] <= x < m["x"] + m["width"] and m["y"] <= y < m["y"] + m["height"]:
                return m
        return mons[0] if mons else None

    def work_area_at(self, x: int, y: int):
        """(left, top, right, bottom) do monitor que contem (x, y), sem a barra/reservas."""
        m = self.monitor_at(x, y)
        if not m:
            return None
        rl, rt, rr, rb = (m.get("reserved") or [0, 0, 0, 0])[:4]
        return (m["x"] + rl, m["y"] + rt, m["x"] + m["width"] - rr, m["y"] + m["height"] - rb)

    def activewindow(self):
        """Janela com foco, ou None se o Hyprland nao responder."""
        win = self._query("activewindow")
        return win if isinstance(win, dict) and win.get("class") else None

    def native_cursorpos(self):
        """Cursor nas coordenadas do compositor (as mesmas de `clients`)."""
        pos = self._query("cursorpos")
        if isinstance(pos, dict) and "x" in pos:
            return int(pos["x"]), int(pos["y"])
        return None

    def window_at(self, x: int, y: int, *, include_bar: bool = False):
        """Janela no ponto (x, y) do compositor, ignorando a barra do Sussurro.

        include_bar permite detectar a barra sobre o campo antes de um clique.
        Prefere janela flutuante, depois a menor area (widget/modal por cima do
        tile), depois a mais recentemente focada. Sem isso o Ctrl+V do wtype
        cai na janela com foco de teclado, que no multi-monitor costuma ser
        outra tela — e o ditado 'as vezes cola, as vezes nao'.
        """
        clients = self._query("clients")
        if not isinstance(clients, list):
            return None
        # `mapped`/`hidden` do not say whether a workspace is on screen:
        # inactive workspaces retain their windows' monitor coordinates.
        monitors = self._query("monitors")
        if not isinstance(monitors, list):
            return None
        monitor = next((m for m in monitors
                        if m["x"] <= x < m["x"] + logical_size(m)[0]
                        and m["y"] <= y < m["y"] + logical_size(m)[1]), None)
        if monitor is None:
            return None
        special = _workspace_key(monitor.get("specialWorkspace"))
        visible_workspace = special or _workspace_key(monitor.get("activeWorkspace"))
        hits = []
        for client in clients:
            if not client.get("mapped") or client.get("hidden"):
                continue
            client_workspace = _workspace_key(client.get("workspace"))
            if not client.get("pinned") and (
                    not visible_workspace or client_workspace != visible_workspace):
                continue
            cls = (client.get("class") or client.get("initialClass") or "")
            if cls in _SKIP_PASTE_CLASSES and not include_bar:
                continue
            at = client.get("at") or [0, 0]
            size = client.get("size") or [0, 0]
            if len(at) < 2 or len(size) < 2:
                continue
            x0, y0 = int(at[0]), int(at[1])
            width, height = int(size[0]), int(size[1])
            if width <= 0 or height <= 0:
                continue
            if x0 <= x < x0 + width and y0 <= y < y0 + height:
                hits.append((
                    -1 if cls in _SKIP_PASTE_CLASSES else (0 if client.get("floating") else 1),
                    width * height,
                    int(client["focusHistoryID"] if client.get("focusHistoryID") is not None else 10**6),
                    client,
                ))
        if not hits:
            return None
        hits.sort(key=lambda item: (item[0], item[1], item[2]))
        return hits[0][3]

    def focus_window(self, win) -> bool:
        if not win:
            return False
        addr = win.get("address") if isinstance(win, dict) else str(win)
        if not addr:
            return False
        target = addr if addr.startswith("address:") else f"address:{addr}"
        code = 'return hl.dispatch(hl.dsp.focus({window=' + json.dumps(target) + '})).ok'
        env = os.environ
        try:
            result = subprocess.run(
                ["hyprctl", "repl", code],
                capture_output=True, text=True, timeout=1, env=env,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        return result.returncode == 0 and result.stdout.strip() == "true"

    def focus_at_cursor(self, target=None):
        """Foca o address salvo, ou a janela sob o ponteiro se ela desapareceu."""
        win = None
        if target and target.get("address"):
            clients = self._query("clients")
            if not isinstance(clients, list):
                raise RuntimeError("Nao foi possivel verificar o destino do ditado; texto preservado no historico.")
            win = next((w for w in clients if w.get("address") == target["address"]
                        and w.get("mapped")), None)
        if win is None:
            pos = self.native_cursorpos()
            if not pos:
                return None
            win = self.window_at(*pos)
        if not win:
            return None
        if (win.get("class") or win.get("initialClass")) in _SKIP_PASTE_CLASSES:
            raise RuntimeError("O proprio Sussurro nao pode receber o ditado; texto preservado no historico.")
        active = self.activewindow()
        if not active or active.get("address") != win.get("address"):
            if not self.focus_window(win):
                raise RuntimeError("Nao foi possivel focar o destino do ditado; texto preservado no historico.")
            for _ in range(10):
                active = self.activewindow()
                if active and active.get("address") == win.get("address"):
                    break
                time.sleep(0.01)
            else:
                raise RuntimeError("O foco mudou antes da colagem; texto preservado no historico.")
        return win

    def place_bar(self, x: int, y: int, cls: str = "SussurroBar") -> bool:
        """Leva a janela `cls` deste processo ao ponto (x, y) em coordenadas X."""
        target = self.monitor_at(x, y)
        if target is None:
            return False
        native = next(m for m in self._native_mons if m["name"] == target["name"])
        lw, lh = logical_size(native)
        gx = round(native["x"] + (x - target["x"]) * lw / target["width"])
        gy = round(native["y"] + (y - target["y"]) * lh / target["height"])
        return self.place_native(cls, target["name"], gx, gy)

    def place_native(self, cls: str, monitor: str, gx: int, gy: int) -> bool:
        """Move a janela `cls` deste processo para (gx, gy) do layout, no monitor dado."""
        placement = (monitor, gx, gy)
        if self._placements.get(cls) == placement:
            return True
        code = ('for _,w in ipairs(hl.get_windows()) do '
                f'if w.pid=={os.getpid()} and w.class=={json.dumps(cls)} then '
                'local moved=hl.dispatch(hl.dsp.window.move({window=w,monitor='
                + json.dumps(monitor) + ',follow=false})); '
                f'local placed=hl.dispatch(hl.dsp.window.move({{window=w,x={gx},y={gy},relative=false}})); '
                'return moved.ok and placed.ok end end; return false')
        try:
            result = subprocess.run(["hyprctl", "repl", code], capture_output=True,
                                    text=True, timeout=1)
        except (OSError, subprocess.TimeoutExpired):
            return False
        if result.returncode == 0 and result.stdout.strip() == "true":
            self._placements[cls] = placement
            return True
        return False

    def own_window(self, cls: str):
        """Cliente do Hyprland da janela `cls` deste processo (address, at, size)."""
        clients = self._query("clients")
        if not isinstance(clients, list):
            return None
        pid = os.getpid()
        return next((c for c in clients if c.get("pid") == pid and c.get("class") == cls
                     and c.get("mapped", True)), None)

    def drag_to(self, address: str, gx: int, gy: int) -> bool:
        """Movimento barato durante o arraste: um dispatch pelo socket, sem processo."""
        if not self.available or not address:
            return False
        cmd = ("dispatch hl.dsp.window.move({window=" + json.dumps(f"address:{address}")
               + f",x={int(gx)},y={int(gy)},relative=false}})")
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(0.3)
                s.connect(str(self.sock))
                s.sendall(cmd.encode())
                return s.recv(256).decode("utf-8", "replace").strip() == "ok"
        except OSError:
            return False

    def native_monitor_at(self, gx: float, gy: float):
        """Monitor (j/monitors) que contem o ponto do layout; o mais proximo se nenhum."""
        mons = self._query("monitors")
        if not isinstance(mons, list) or not mons:
            return None
        def dist(m):
            w, h = logical_size(m)
            dx = max(m["x"] - gx, 0, gx - (m["x"] + w - 1))
            dy = max(m["y"] - gy, 0, gy - (m["y"] + h - 1))
            return dx * dx + dy * dy
        return min(mons, key=dist)

    def native_monitor(self, name: str):
        mons = self._query("monitors")
        if not isinstance(mons, list):
            return None
        return next((m for m in mons if m.get("name") == name), None)

    @staticmethod
    def native_work_area(m: dict):
        """(left, top, right, bottom) da area util do monitor no layout do Hyprland."""
        w, h = logical_size(m)
        rl, rt, rr, rb = (m.get("reserved") or [0, 0, 0, 0])[:4]
        return (m["x"] + rl, m["y"] + rt, m["x"] + w - rr, m["y"] + h - rb)

    def reset_bar_placement(self, cls: str = "SussurroBar"):
        self._placements.pop(cls, None)
