"""Utilitários Win32 para overlay transparente, always-on-top, click-through e hotkeys globais."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import sys

# Cor chroma-key (BGR = (1, 1, 1)) que o Windows tornará 100% transparente.
# Usamos (1, 1, 1) em vez de (0, 0, 0) para que preto puro possa ser usado em contornos de texto.
TRANSPARENT_KEY_BGR: tuple[int, int, int] = (1, 1, 1)
TRANSPARENT_KEY_COLORREF: int = 0x00010101  # 0x00BBGGRR

# Constantes Win32
GWL_STYLE = -16
GWL_EXSTYLE = -20

WS_POPUP = 0x80000000
WS_VISIBLE = 0x10000000

WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000

LWA_COLORKEY = 0x00000001
LWA_ALPHA = 0x00000002

HWND_TOPMOST = wintypes.HWND(-1)
SWP_SHOWWINDOW = 0x0040
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SW_HIDE = 0
SW_SHOWNOACTIVATE = 4

SM_CXSCREEN = 0
SM_CYSCREEN = 1

# Códigos de teclas virtuais para hotkeys globais
VK_LBUTTON = 0x01  # Botão esquerdo do mouse (para arrastar HUD)
VK_F5 = 0x74       # Ativar/Desativar modo mover HUD livremente
VK_F6 = 0x75       # Alternar fases de visibilidade da HUD (1..4)
VK_F7 = 0x76       # Alternar modo Combate/Inventário (sem enviar botão ao jogo)
VK_F8 = 0x77       # Calibrar
VK_F9 = 0x78       # Pausar / Retomar
VK_F10 = 0x79      # Sair


def _get_user32():
    if sys.platform != "win32":
        return None
    user32 = ctypes.windll.user32
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND

    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = wintypes.LONG

    user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
    user32.SetWindowLongW.restype = wintypes.LONG

    user32.SetLayeredWindowAttributes.argtypes = [
        wintypes.HWND,
        wintypes.COLORREF,
        wintypes.BYTE,
        wintypes.DWORD,
    ]
    user32.SetLayeredWindowAttributes.restype = wintypes.BOOL

    user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    user32.SetWindowPos.restype = wintypes.BOOL

    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int

    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = wintypes.SHORT

    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.GetCursorPos.restype = wintypes.BOOL

    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    return user32


def get_cursor_pos() -> tuple[int, int]:
    """Retorna a posição global (x, y) do cursor do mouse na tela."""
    user32 = _get_user32()
    if user32 is None:
        return 0, 0
    pt = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return int(pt.x), int(pt.y)


def is_key_down(vk_code: int) -> bool:
    """Retorna True enquanto a tecla/botão virtual estiver pressionado."""
    user32 = _get_user32()
    if user32 is None:
        return False
    return bool(user32.GetAsyncKeyState(vk_code) & 0x8000)


def get_screen_size() -> tuple[int, int]:
    """Retorna (largura, altura) do monitor principal."""
    user32 = _get_user32()
    if user32 is None:
        return 1920, 1080
    return int(user32.GetSystemMetrics(SM_CXSCREEN)), int(user32.GetSystemMetrics(SM_CYSCREEN))


def compute_overlay_rect(
    position: str,
    width: int,
    height: int,
    margin: int = 16,
) -> tuple[int, int, int, int]:
    """Calcula (x, y, w, h) da janela do overlay na tela."""
    sw, sh = get_screen_size()
    pos = position.lower().strip()

    if pos == "fullscreen":
        return 0, 0, sw, sh

    width = min(width, max(320, sw - 2 * margin))
    height = min(height, max(240, sh - 2 * margin))
    if pos == "top-left":
        return margin, margin, width, height
    if pos == "bottom-left":
        return margin, max(0, sh - height - margin), width, height
    if pos == "bottom-right":
        return max(0, sw - width - margin), max(0, sh - height - margin), width, height
    # Padrão: top-right
    return max(0, sw - width - margin), margin, width, height


def apply_transparent_overlay_style(
    window_name: str,
    x: int,
    y: int,
    width: int,
    height: int,
    click_through: bool = True,
    alpha: int = 255,
) -> bool:
    """Transforma uma janela OpenCV em overlay transparente, sem bordas e always-on-top."""
    user32 = _get_user32()
    if user32 is None:
        return False

    hwnd = user32.FindWindowW(None, window_name)
    if not hwnd:
        return False

    # Remove barra de título e bordas
    user32.SetWindowLongW(hwnd, GWL_STYLE, WS_POPUP | WS_VISIBLE)

    # Aplica transparência por cor-chave + opacidade opcional + always-on-top + click-through
    ex_style = WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
    if click_through:
        ex_style |= WS_EX_TRANSPARENT

    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex_style)
    clamped_alpha = max(1, min(255, int(alpha)))
    flags = LWA_COLORKEY | LWA_ALPHA if clamped_alpha < 255 else LWA_COLORKEY
    user32.SetLayeredWindowAttributes(hwnd, TRANSPARENT_KEY_COLORREF, clamped_alpha, flags)

    user32.SetWindowPos(
        hwnd,
        HWND_TOPMOST,
        x,
        y,
        width,
        height,
        SWP_SHOWWINDOW | SWP_NOACTIVATE | SWP_FRAMECHANGED,
    )
    return True


def set_window_visible(
    window_name: str,
    visible: bool,
    x: int,
    y: int,
    width: int,
    height: int,
) -> None:
    """Esconde ou reexibe a janela do overlay via Win32 ShowWindow sem roubar foco."""
    user32 = _get_user32()
    if user32 is None:
        return
    hwnd = user32.FindWindowW(None, window_name)
    if not hwnd:
        return
    if visible:
        user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE)
        user32.SetWindowPos(
            hwnd,
            HWND_TOPMOST,
            x,
            y,
            width,
            height,
            SWP_SHOWWINDOW | SWP_NOACTIVATE,
        )
    else:
        user32.ShowWindow(hwnd, SW_HIDE)


def keep_window_topmost(window_name: str, x: int, y: int, width: int, height: int) -> None:
    """Reforça o estado HWND_TOPMOST sem roubar foco do jogo."""
    user32 = _get_user32()
    if user32 is None:
        return
    hwnd = user32.FindWindowW(None, window_name)
    if hwnd:
        user32.SetWindowPos(
            hwnd,
            HWND_TOPMOST,
            x,
            y,
            width,
            height,
            SWP_NOACTIVATE,
        )


ERROR_ALREADY_EXISTS = 183


class SingleInstanceLock:
    """Garante que apenas uma instância do PoE Control rode por vez no Windows."""

    def __init__(self, name: str = "Local\\PoE2CameraControl_SingleInstance") -> None:
        self.name = name
        self._handle = None
        self.acquired = True

    def acquire(self) -> bool:
        if sys.platform != "win32":
            return True
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        kernel32.GetLastError.restype = wintypes.DWORD

        handle = kernel32.CreateMutexW(None, False, self.name)
        last_err = kernel32.GetLastError()
        if not handle or last_err == ERROR_ALREADY_EXISTS:
            if handle:
                kernel32.CloseHandle(handle)
            self.acquired = False
            return False
        self._handle = handle
        self.acquired = True
        return True

    def release(self) -> None:
        if sys.platform == "win32" and self._handle:
            ctypes.windll.kernel32.CloseHandle(self._handle)
            self._handle = None


class HighResTimer:
    """Ativa resolução de timer de 1ms no Windows para evitar travamentos de 15ms no loop."""

    def __enter__(self) -> "HighResTimer":
        if sys.platform == "win32":
            try:
                ctypes.windll.winmm.timeBeginPeriod(1)
            except Exception:
                pass
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if sys.platform == "win32":
            try:
                ctypes.windll.winmm.timeEndPeriod(1)
            except Exception:
                pass


class GlobalHotkeys:
    """Detecta pressionamento de teclas globais (mesmo com o jogo em foco)."""

    def __init__(self) -> None:
        self._user32 = _get_user32()
        self._was_down: dict[int, bool] = {}

    def is_just_pressed(self, vk_code: int) -> bool:
        if self._user32 is None:
            return False
        down = bool(self._user32.GetAsyncKeyState(vk_code) & 0x8000)
        prev = self._was_down.get(vk_code, False)
        self._was_down[vk_code] = down
        return down and not prev
