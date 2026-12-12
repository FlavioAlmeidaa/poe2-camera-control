"""Emulador de controle Xbox 360 via vgamepad (ViGEmBus) com fallback seguro."""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path
from typing import Optional

from .gestures import ControlSnapshot


def get_bundled_vigembus_msi() -> Optional[Path]:
    """Localiza o instalador oficial do ViGEmBus sem importar o driver."""
    spec = importlib.util.find_spec("vgamepad")
    if spec is None or spec.origin is None:
        return None
    pkg_dir = Path(spec.origin).resolve().parent
    msi = pkg_dir / "win" / "vigem" / "install" / "x64" / "ViGEmBusSetup_x64.msi"
    return msi if msi.exists() else None


def is_vigembus_installed() -> bool:
    """Verifica no registro do Windows se o driver ViGEmBus já está instalado."""
    try:
        out = subprocess.check_output(
            ["reg", "query", r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", "/s"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).lower()
        return "nefarius virtual gamepad emulation bus driver" in out
    except Exception:
        return False


def launch_vigembus_installer() -> int:
    """Abre o instalador do driver ViGEmBus (requer aprovação UAC do Windows)."""
    msi = get_bundled_vigembus_msi()
    if msi is None:
        print("[ERRO] Instalador ViGEmBus não encontrado no pacote vgamepad.")
        print("Baixe manualmente em: https://github.com/nefarius/ViGEmBus/releases")
        return 1
    print(f"[INFO] Abrindo instalador do ViGEmBus: {msi}")
    print("[INFO] Aprove o aviso de administrador (UAC) e conclua o assistente.")
    return subprocess.call(["msiexec", "/i", str(msi)])


class VirtualXboxController:
    """Controla um gamepad Xbox 360 virtual ou opera em modo dry-run (simulação)."""

    def __init__(self, dry_run: bool = False) -> None:
        self.dry_run = dry_run
        self.status_message = "MODO SIMULACAO (dry-run)"
        self._gamepad = None
        self._pressed: set[str] = set()
        self._button_map: dict[str, int] = {}

        if dry_run:
            return

        try:
            import vgamepad as vg

            self._gamepad = vg.VX360Gamepad()
            self._button_map = {
                "A": vg.XUSB_BUTTON.XUSB_GAMEPAD_A,
                "B": vg.XUSB_BUTTON.XUSB_GAMEPAD_B,
                "X": vg.XUSB_BUTTON.XUSB_GAMEPAD_X,
                "Y": vg.XUSB_BUTTON.XUSB_GAMEPAD_Y,
                "LB": vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_SHOULDER,
                "RB": vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_SHOULDER,
                "BACK": vg.XUSB_BUTTON.XUSB_GAMEPAD_BACK,
                "START": vg.XUSB_BUTTON.XUSB_GAMEPAD_START,
                "L3": vg.XUSB_BUTTON.XUSB_GAMEPAD_LEFT_THUMB,
                "R3": vg.XUSB_BUTTON.XUSB_GAMEPAD_RIGHT_THUMB,
                "DPAD_UP": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_UP,
                "DPAD_DOWN": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_DOWN,
                "DPAD_LEFT": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_LEFT,
                "DPAD_RIGHT": vg.XUSB_BUTTON.XUSB_GAMEPAD_DPAD_RIGHT,
            }
            self.status_message = "XBOX 360 VIRTUAL ATIVO"
        except Exception as exc:
            self.dry_run = True
            self._gamepad = None
            self.status_message = "ViGEmBus ausente -> MODO SIMULACAO"
            print("\n[AVISO] Não foi possível iniciar o controle virtual Xbox 360.")
            print(f"        Detalhes: {exc}")
            print("        O driver ViGEmBus precisa ser instalado uma única vez no Windows.")
            print("        Rode:  uv run poe-control --install-driver")
            print("        Continuando em MODO SIMULAÇÃO para você testar a câmera e gestos!\n")

    def apply(self, snap: ControlSnapshot) -> None:
        if self.dry_run or self._gamepad is None:
            self._pressed = set(snap.active_buttons)
            return

        # Analógicos
        self._gamepad.left_joystick_float(
            x_value_float=max(-1.0, min(1.0, snap.left_stick[0])),
            y_value_float=max(-1.0, min(1.0, snap.left_stick[1])),
        )
        self._gamepad.right_joystick_float(
            x_value_float=max(-1.0, min(1.0, snap.right_stick[0])),
            y_value_float=max(-1.0, min(1.0, snap.right_stick[1])),
        )

        # Gatilhos
        self._gamepad.left_trigger_float(value_float=snap.triggers.get("LT", 0.0))
        self._gamepad.right_trigger_float(value_float=snap.triggers.get("RT", 0.0))

        # Botões (pressiona novos, solta os que saíram)
        to_release = self._pressed - snap.active_buttons
        to_press = snap.active_buttons - self._pressed

        for name in to_release:
            code = self._button_map.get(name)
            if code is not None:
                self._gamepad.release_button(button=code)

        for name in to_press:
            code = self._button_map.get(name)
            if code is not None:
                self._gamepad.press_button(button=code)

        self._pressed = set(snap.active_buttons)
        self._gamepad.update()

    def reset_neutral(self) -> None:
        """Zera todos os botões e analógicos (usado ao pausar ou sair)."""
        if self.dry_run or self._gamepad is None:
            self._pressed.clear()
            return
        self._gamepad.reset()
        self._gamepad.update()
        self._pressed.clear()

    def close(self) -> None:
        self.reset_neutral()
        self._gamepad = None
