"""Ícone na bandeja do Windows (System Tray), atalho clicável e opção 'Iniciar com o Windows'."""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Callable

from PIL import Image, ImageDraw
import pystray

AUTHOR_NAME = "Flavio Aparecido"
AUTHOR_LINKS: tuple[tuple[str, str], ...] = (
    ("X / Twitter (@sum1000o)", "https://x.com/sum1000o"),
    ("GitHub (FlavioAlmeidaa)", "https://github.com/FlavioAlmeidaa"),
    ("LinkedIn (Flavio Aparecido)", "https://www.linkedin.com/in/flavio-aparecido-a4a3b2208/"),
)
OTHER_PROJECTS_LINKS: tuple[tuple[str, str], ...] = (
    ("PoE.cafe (poe.cafe)", "https://poe.cafe"),
)


def project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def icon_file_path() -> Path:
    return project_root() / "assets" / "poe_control.ico"


def startup_shortcut_path() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "PoE Control.lnk"
    return Path.home() / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "PoE Control.lnk"


def make_tray_image(color: tuple[int, int, int] = (80, 235, 120), size: int = 64) -> Image.Image:
    """Desenha um ícone nítido de círculo + seta direcional para a bandeja e arquivo .ico."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Fundo circular escuro com borda colorida
    pad = 4
    draw.ellipse((pad, pad, size - pad, size - pad), fill=(20, 24, 30, 255), outline=color + (255,), width=5)

    # Seta apontando para cima-direita representando controle direcional
    cx, cy = size // 2, size // 2
    pts = [
        (cx, pad + 11),
        (size - pad - 13, cy + 12),
        (cx, cy + 4),
        (pad + 13, cy + 12),
    ]
    draw.polygon(pts, fill=color + (255,))
    return img


def ensure_ico_file() -> Path:
    """Gera o arquivo assets/poe_control.ico se ainda não existir."""
    ico = icon_file_path()
    ico.parent.mkdir(parents=True, exist_ok=True)
    if not ico.exists():
        img = make_tray_image(color=(80, 235, 120), size=256)
        img.save(ico, format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return ico


def create_windows_shortcut(
    shortcut_path: Path,
    *,
    start_paused: bool = False,
) -> Path:
    """Cria um atalho .lnk que executa o PoE Control silenciosamente via pythonw.exe."""
    root = project_root()
    pythonw = root / ".venv" / "Scripts" / "pythonw.exe"
    if not pythonw.exists():
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        if not pythonw.exists():
            pythonw = Path(sys.executable)

    ico = ensure_ico_file()
    args = "-m poe_control.main --start-paused" if start_paused else "-m poe_control.main"

    shortcut_path.parent.mkdir(parents=True, exist_ok=True)

    # Usa WScript.Shell via PowerShell sem abrir janela
    ps_script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$sc = $ws.CreateShortcut('{str(shortcut_path).replace(chr(39), chr(39)*2)}'); "
        f"$sc.TargetPath = '{str(pythonw).replace(chr(39), chr(39)*2)}'; "
        f"$sc.Arguments = '{args}'; "
        f"$sc.WorkingDirectory = '{str(root).replace(chr(39), chr(39)*2)}'; "
        f"$sc.IconLocation = '{str(ico).replace(chr(39), chr(39)*2)},0'; "
        "$sc.Description = 'PoE 2 Camera Control (Controle Virtual por Gestos)'; "
        "$sc.Save()"
    )
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.run(
        ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
        check=True,
        creationflags=creationflags,
    )
    return shortcut_path


def is_startup_enabled() -> bool:
    return startup_shortcut_path().exists()


def set_startup_enabled(enabled: bool) -> bool:
    lnk = startup_shortcut_path()
    if enabled:
        create_windows_shortcut(lnk, start_paused=True)
        return True
    if lnk.exists():
        lnk.unlink()
    return False


HUD_PHASE_NAMES: dict[int, str] = {
    1: "1 - Tudo",
    2: "2 - Só Bússola",
    3: "3 - Só Mãos + FPS",
    4: "4 - Oculto",
}


class TrayController:
    """Gerencia o ícone na bandeja do Windows em thread separada."""

    def __init__(
        self,
        config_path: Path,
        get_state: Callable[[], tuple[bool, str, int, bool]],
    ) -> None:
        self.config_path = config_path
        self.get_state = get_state
        self.actions: queue.SimpleQueue[str] = queue.SimpleQueue()
        self._icon: pystray.Icon | None = None
        self._thread: threading.Thread | None = None
        self._last_visual_state: tuple[bool, str] | None = None

        self._img_combat = make_tray_image((80, 235, 120))
        self._img_inventory = make_tray_image((0, 220, 255))
        self._img_paused = make_tray_image((255, 160, 40))

    def _on_toggle_pause(self, _icon, _item) -> None:
        self.actions.put("toggle_pause")

    def _on_cycle_hud(self, _icon, _item) -> None:
        self.actions.put("cycle_hud")

    def _on_toggle_drag(self, _icon, _item) -> None:
        self.actions.put("toggle_drag")

    def _on_calibrate(self, _icon, _item) -> None:
        self.actions.put("calibrate")

    def _on_toggle_mode(self, _icon, _item) -> None:
        self.actions.put("toggle_mode")

    def _on_open_config(self, _icon, _item) -> None:
        try:
            os.startfile(str(self.config_path))
        except Exception as exc:
            print(f"[TRAY] Erro ao abrir config: {exc}")

    def _on_toggle_startup(self, _icon, _item) -> None:
        try:
            new_state = not is_startup_enabled()
            set_startup_enabled(new_state)
            print(f"[TRAY] Iniciar com o Windows: {'ATIVADO' if new_state else 'DESATIVADO'}")
        except Exception as exc:
            print(f"[TRAY] Erro ao configurar inicialização com o Windows: {exc}")

    def _on_quit(self, _icon, _item) -> None:
        self.actions.put("quit")

    @staticmethod
    def _make_url_handler(url: str):
        def _open(_icon, _item) -> None:
            try:
                webbrowser.open(url)
            except Exception as exc:
                print(f"[TRAY] Erro ao abrir link {url}: {exc}")

        return _open

    def start(self) -> None:
        if self._icon is not None:
            return

        about_menu = pystray.Menu(
            pystray.MenuItem(f"Criado por {AUTHOR_NAME}", lambda _i, _m: None, enabled=False),
            pystray.Menu.SEPARATOR,
            *[
                pystray.MenuItem(label, self._make_url_handler(url))
                for label, url in AUTHOR_LINKS
            ],
        )

        other_projects_menu = pystray.Menu(
            *[
                pystray.MenuItem(label, self._make_url_handler(url))
                for label, url in OTHER_PROJECTS_LINKS
            ],
        )

        menu = pystray.Menu(
            pystray.MenuItem(
                lambda _item: "Retomar Controle (F9)" if self.get_state()[0] else "Pausar Controle (F9)",
                self._on_toggle_pause,
                default=True,
            ),
            pystray.MenuItem(
                lambda _item: f"HUD: {HUD_PHASE_NAMES.get(self.get_state()[2], '1')} (F6)",
                self._on_cycle_hud,
            ),
            pystray.MenuItem(
                lambda _item: "Travar Posição da HUD (F5)" if self.get_state()[3] else "Mover HUD Livremente (F5)",
                self._on_toggle_drag,
                checked=lambda _item: self.get_state()[3],
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Calibrar Centro das Mãos (F8)", self._on_calibrate),
            pystray.MenuItem(
                lambda _item: f"Alternar Modo ({self.get_state()[1]}) (F7)",
                self._on_toggle_mode,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Abrir Configuração (poe2_profile.yaml)", self._on_open_config),
            pystray.MenuItem(
                "Iniciar com o Windows (pausado)",
                self._on_toggle_startup,
                checked=lambda _item: is_startup_enabled(),
            ),
            pystray.MenuItem("Sobre o Autor", about_menu),
            pystray.MenuItem("Outros Projetos", other_projects_menu),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Sair (F10)", self._on_quit),
        )

        self._icon = pystray.Icon(
            "poe_control",
            self._img_combat,
            "PoE 2 Camera Control",
            menu,
        )
        self._thread = threading.Thread(target=self._icon.run, daemon=True)
        self._thread.start()

    def sync_visual(self, paused: bool, mode: str) -> None:
        """Atualiza cor e tooltip do ícone na bandeja quando o estado muda."""
        if self._icon is None:
            return
        state = (paused, mode)
        if state == self._last_visual_state:
            return
        self._last_visual_state = state

        if paused:
            self._icon.icon = self._img_paused
            self._icon.title = "PoE 2 Control — PAUSADO (F9 para ativar)"
        elif mode == "INVENTORY":
            self._icon.icon = self._img_inventory
            self._icon.title = "PoE 2 Control — MODO INVENTÁRIO"
        else:
            self._icon.icon = self._img_combat
            self._icon.title = "PoE 2 Control — ATIVO (COMBATE)"

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                pass
            self._icon = None
