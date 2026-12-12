"""Desenho do HUD visual no estilo dark-fantasy do Path of Exile 2 (overlay transparente + bússola)."""

from __future__ import annotations

import math
from pathlib import Path

import cv2
import numpy as np

from .gestures import ControlSnapshot, GestureEngine, VirtualStickState
from .hand_tracker import HAND_CONNECTIONS, HandData
from .win_overlay import TRANSPARENT_KEY_BGR

# Paleta Path of Exile 2 (BGR)
POE_GOLD = (100, 178, 214)        # Ouro envelhecido (#d6b264)
POE_GOLD_DIM = (62, 118, 148)     # Bronze escuro (#94763e)
POE_PARCHMENT = (205, 224, 238)   # Pergaminho claro (#eee0cd)
POE_EMERALD = (110, 235, 130)     # Verde esmeralda (Combate / Movimento)
POE_CRIMSON = (55, 65, 235)       # Rubi carmesim (Mira / Habilidades)
POE_SAPPHIRE = (235, 195, 95)     # Safira arcana (Inventário / Mana)
POE_AMBER = (50, 170, 245)        # Âmbar (Pausado)

_ASSETS_DIR = Path(__file__).resolve().parents[2] / "assets"
_SPRITE_CACHE: dict[tuple[str, int, int], tuple[np.ndarray, np.ndarray] | None] = {}
_HUD_BASE_CACHE: dict[tuple[int, int, int], np.ndarray] = {}
_COMPASS_BASE_CACHE: dict[tuple[int, int, bool], np.ndarray] = {}


def _load_sprite_cached(filename: str, target_w: int, target_h: int) -> tuple[np.ndarray, np.ndarray] | None:
    """Carrega e faz cache de um sprite RGBA (bgr sanitizado + máscara booleana) para blitting 60+ FPS."""
    key = (filename, target_w, target_h)
    if key in _SPRITE_CACHE:
        return _SPRITE_CACHE[key]

    path = _ASSETS_DIR / filename
    if not path.exists():
        _SPRITE_CACHE[key] = None
        return None

    bgra = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if bgra is None or bgra.ndim != 3 or bgra.shape[2] != 4:
        _SPRITE_CACHE[key] = None
        return None

    interp = cv2.INTER_AREA if (target_w < bgra.shape[1] or target_h < bgra.shape[0]) else cv2.INTER_LINEAR
    resized = cv2.resize(bgra, (target_w, target_h), interpolation=interp)

    bgr = resized[:, :, :3].copy()
    mask = resized[:, :, 3] >= 128

    # Evita que algum pixel escuro do sprite coincida com TRANSPARENT_KEY_BGR (1, 1, 1)
    collision = mask & (bgr[:, :, 0] == 1) & (bgr[:, :, 1] == 1) & (bgr[:, :, 2] == 1)
    bgr[collision] = (2, 2, 2)

    result = (bgr, mask)
    _SPRITE_CACHE[key] = result
    return result


def _blit_sprite(canvas: np.ndarray, sprite: tuple[np.ndarray, np.ndarray], x: int, y: int) -> None:
    """Copia apenas os pixels opacos do sprite na posição (x, y) do canvas."""
    bgr, mask = sprite
    sh, sw = bgr.shape[:2]
    ch, cw = canvas.shape[:2]

    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(cw, x + sw), min(ch, y + sh)
    if x0 >= x1 or y0 >= y1:
        return

    sx0, sy0 = x0 - x, y0 - y
    sx1, sy1 = sx0 + (x1 - x0), sy0 + (y1 - y0)

    roi = canvas[y0:y1, x0:x1]
    m = mask[sy0:sy1, sx0:sx1]
    roi[m] = bgr[sy0:sy1, sx0:sx1][m]


def _put_outlined_text(
    canvas: np.ndarray,
    text: str,
    org: tuple[int, int],
    scale: float,
    color: tuple[int, int, int],
    thickness: int = 1,
    line_type: int = cv2.LINE_8,
) -> None:
    """Desenha texto com contorno preto puro (0, 0, 0) para leitura nítida sobre qualquer fundo."""
    cv2.putText(
        canvas,
        text,
        org,
        cv2.FONT_HERSHEY_SIMPLEX,
        scale,
        (0, 0, 0),
        thickness + 3,
        line_type,
    )
    cv2.putText(
        canvas,
        text,
        org,
        cv2.FONT_HERSHEY_SIMPLEX,
        scale,
        color,
        thickness,
        line_type,
    )


def _draw_hand_skeleton(
    frame: np.ndarray,
    hand: HandData,
    color: tuple[int, int, int],
    *,
    crisp: bool = False,
    region: tuple[int, int, int, int] | None = None,
) -> None:
    if region is None:
        ox, oy, rw, rh = 0, 0, frame.shape[1], frame.shape[0]
    else:
        ox, oy, rw, rh = region

    pts = [(ox + int(x * rw), oy + int(y * rh)) for x, y, _ in hand.landmarks]
    line_type = cv2.LINE_8 if crisp else cv2.LINE_AA

    for a, b in HAND_CONNECTIONS:
        cv2.line(frame, pts[a], pts[b], (0, 0, 0), 4, line_type)
    for a, b in HAND_CONNECTIONS:
        cv2.line(frame, pts[a], pts[b], color, 2, line_type)

    for px, py in pts:
        cv2.circle(frame, (px, py), 4, (0, 0, 0), -1, line_type)
        cv2.circle(frame, (px, py), 2, POE_PARCHMENT, -1, line_type)

    cx = ox + int(hand.palm_center[0] * rw)
    cy = oy + int(hand.palm_center[1] * rh)
    cv2.circle(frame, (cx, cy), 8, (0, 0, 0), -1, line_type)
    cv2.circle(frame, (cx, cy), 6, color, -1, line_type)
    cv2.putText(
        frame,
        hand.label[0],
        (cx - 4, cy + 4),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.42,
        (0, 0, 0),
        2,
        line_type,
    )


def _format_active_commands(snap: ControlSnapshot) -> str:
    active_list = sorted(snap.active_buttons)
    for trig, val in snap.triggers.items():
        if val > 0.5:
            active_list.append(trig)
    return ", ".join(active_list) if active_list else "-"


_GESTURE_PT: dict[str, str] = {
    "FIST": "Punho",
    "OPEN_PALM": "Aberta",
    "INDEX_UP": "1Dedo",
    "PEACE": "Paz",
    "THREE": "3Dedos",
    "ROCK": "Rock",
    "THUMB_UP": "Joia",
    "PINCH": "Pinca",
    "OK": "OK",
    "SHAKA": "Shaka",
    "MOVE_UP": "Sobe",
    "MOVE_DOWN": "Desce",
    "MOVE_LEFT": "Esq",
    "MOVE_RIGHT": "Dir",
}


def _draw_top_left_cheatsheet(
    canvas: np.ndarray,
    engine: GestureEngine | None,
    snap: ControlSnapshot,
    panel_width: int,
    banner_height: int,
) -> None:
    """Desenha os comandos grandes em colunas horizontais dentro da moldura gótica do PoE 2."""
    if engine is None or panel_width < 260:
        return

    mode_cfg = engine.combat_cfg if snap.mode == "COMBAT" else engine.inventory_cfg
    header = "REZAR = ABRIR INVENTARIO" if snap.mode == "COMBAT" else "REZAR = VOLTAR COMBATE"

    _put_outlined_text(canvas, header, (34, 42), 0.60, POE_GOLD, thickness=2)

    raw_sections: list[tuple[str, tuple[int, int, int], dict[str, str]]] = [
        ("ESQ GESTOS", POE_EMERALD, mode_cfg.get("left_hand", {})),
        ("ESQ MOVS", POE_EMERALD, mode_cfg.get("left_motions", {})),
        ("DIR GESTOS", POE_GOLD, mode_cfg.get("right_hand", {})),
        ("DIR MOVS", POE_GOLD, mode_cfg.get("right_motions", {})),
    ]
    sections = [s for s in raw_sections if s[2]]
    if not sections:
        return

    usable_w = panel_width - 54
    col_w = max(175, usable_w // len(sections))
    max_y = banner_height - 20

    for idx, (title, color, mapping) in enumerate(sections):
        cx = 34 + idx * col_w
        y = 74
        _put_outlined_text(canvas, title, (cx, y), 0.54, color, thickness=2)
        y += 24
        for gesture, btn in mapping.items():
            if y > max_y:
                break
            is_active = btn in snap.active_buttons or snap.triggers.get(btn, 0.0) > 0.5
            text_color = POE_EMERALD if is_active else POE_PARCHMENT
            label = f"{_GESTURE_PT.get(gesture, gesture)} -> {btn}"
            _put_outlined_text(canvas, label, (cx, y), 0.52, text_color, thickness=2 if is_active else 1)
            y += 22


def _get_hud_base_canvas(width: int, height: int, banner_h: int) -> np.ndarray:
    """Retorna uma cópia rápida (<0.3ms) do canvas transparente já com a moldura gótica pré-renderizada."""
    key = (width, height, banner_h)
    base = _HUD_BASE_CACHE.get(key)
    if base is None:
        base = np.full((height, width, 3), TRANSPARENT_KEY_BGR, dtype=np.uint8)
        hud_frame = _load_sprite_cached("poe2_hud_frame.png", width, banner_h)
        if hud_frame is not None:
            _blit_sprite(base, hud_frame, 0, 0)
        _HUD_BASE_CACHE[key] = base
    return base.copy()


def _get_compass_base_canvas(size: int, radius: int, show_ring: bool) -> np.ndarray:
    """Retorna uma cópia rápida (<0.1ms) do canvas da bússola já com o anel gótico pré-renderizado."""
    key = (size, radius, show_ring)
    base = _COMPASS_BASE_CACHE.get(key)
    if base is None:
        base = np.full((size, size, 3), TRANSPARENT_KEY_BGR, dtype=np.uint8)
        if show_ring:
            cx, cy = size // 2, size // 2
            ring_diam = min(size - 4, int(radius * 2.22))
            ring_sprite = _load_sprite_cached("poe2_compass_ring.png", ring_diam, ring_diam)
            if ring_sprite is not None:
                _blit_sprite(base, ring_sprite, cx - ring_diam // 2, cy - ring_diam // 2)
            else:
                cv2.circle(base, (cx, cy), radius, POE_GOLD, 2, cv2.LINE_8)
        _COMPASS_BASE_CACHE[key] = base
    return base.copy()


def render_transparent_overlay(
    width: int,
    height: int,
    hands: dict[str, HandData],
    snap: ControlSnapshot,
    fps: float,
    paused: bool,
    engine: GestureEngine | None = None,
    *,
    visible: bool = True,
    drag_mode: bool = False,
) -> np.ndarray:
    """Renderiza overlay compacto estilo PoE 2: moldura gótica (FPS + leitor) e esqueletos das mãos."""
    if (paused or not visible) and not drag_mode:
        return np.full((height, width, 3), TRANSPARENT_KEY_BGR, dtype=np.uint8)

    banner_h = min(168, max(140, int(height * 0.43)))
    canvas = _get_hud_base_canvas(width, height, banner_h)

    tx = 28
    if drag_mode:
        fps_color = POE_AMBER
        fps_label = "MODO MOVER (Arraste | F5 trava)"
    elif paused:
        fps_color = POE_AMBER
        fps_label = f"{fps:4.1f} FPS [PAUSADO]"
    elif snap.mode == "INVENTORY":
        fps_color = POE_SAPPHIRE
        fps_label = f"{fps:4.1f} FPS [INVENTARIO]"
    else:
        fps_color = POE_EMERALD
        fps_label = f"{fps:4.1f} FPS [COMBATE]"
    _put_outlined_text(canvas, fps_label, (tx, 42), 0.58 if drag_mode else 0.62, fps_color, thickness=2)

    cmd_str = _format_active_commands(snap)
    _put_outlined_text(
        canvas,
        f"CMD: {cmd_str}",
        (tx, 76),
        0.60,
        POE_GOLD if cmd_str != "-" else POE_PARCHMENT,
        thickness=2,
    )
    _put_outlined_text(
        canvas,
        f"Esq: {snap.left_gesture}  |  Dir: {snap.right_gesture}",
        (tx, 108),
        0.50,
        POE_PARCHMENT,
        thickness=1,
    )

    if snap.last_motion != "-":
        _put_outlined_text(
            canvas,
            f"MOV: {snap.last_motion}",
            (tx, 138),
            0.52,
            POE_SAPPHIRE,
            thickness=2,
        )
    else:
        lx, ly = snap.left_stick
        rx, ry = snap.right_stick
        _put_outlined_text(
            canvas,
            f"L({lx:+.1f},{ly:+.1f})  R({rx:+.1f},{ry:+.1f})",
            (tx, 138),
            0.48,
            POE_GOLD,
            thickness=1,
        )

    # Contorno dourado em toda a janela durante o modo mover para facilitar o posicionamento
    if drag_mode:
        cv2.rectangle(canvas, (2, 2), (width - 3, height - 3), POE_GOLD, 2, cv2.LINE_8)

    # Esqueletos das mãos na área transparente logo abaixo do painel gótico
    skel_y = banner_h - 6
    skel_h = max(140, height - skel_y)
    skel_region = (0, skel_y, width, skel_h)
    if "Left" in hands:
        _draw_hand_skeleton(canvas, hands["Left"], POE_EMERALD, crisp=True, region=skel_region)
    if "Right" in hands:
        _draw_hand_skeleton(canvas, hands["Right"], POE_CRIMSON, crisp=True, region=skel_region)

    return canvas


def _draw_orbit_arrow(
    canvas: np.ndarray,
    cx: int,
    cy: int,
    radius: int,
    angle: float,
    color: tuple[int, int, int],
    border_color: tuple[int, int, int] = POE_GOLD,
    length: int = 36,
    half_width: int = 18,
) -> None:
    """Desenha uma seta gótica (estilo ponta de lança PoE 2) orbitando o anel da bússola."""
    cos_a = math.cos(angle)
    sin_a = math.sin(angle)
    px = -sin_a
    py = cos_a

    # Ponta externa + asas laterais + entalhe interno (formato chevron/lança)
    tip = (
        int(round(cx + (radius + length) * cos_a)),
        int(round(cy + (radius + length) * sin_a)),
    )
    left_wing = (
        int(round(cx + (radius - 2) * cos_a + half_width * px)),
        int(round(cy + (radius - 2) * sin_a + half_width * py)),
    )
    notch = (
        int(round(cx + (radius + int(length * 0.28)) * cos_a)),
        int(round(cy + (radius + int(length * 0.28)) * sin_a)),
    )
    right_wing = (
        int(round(cx + (radius - 2) * cos_a - half_width * px)),
        int(round(cy + (radius - 2) * sin_a - half_width * py)),
    )

    pts = np.array([tip, left_wing, notch, right_wing], dtype=np.int32)
    cv2.fillPoly(canvas, [pts], color, lineType=cv2.LINE_8)
    cv2.polylines(canvas, [pts], isClosed=True, color=(0, 0, 0), thickness=4, lineType=cv2.LINE_8)
    cv2.polylines(canvas, [pts], isClosed=True, color=border_color, thickness=2, lineType=cv2.LINE_8)


def render_center_compass(
    size: int,
    radius: int,
    snap: ControlSnapshot,
    paused: bool,
    show_ring: bool = True,
    show_aim_arrow: bool = True,
    *,
    visible: bool = True,
    drag_mode: bool = False,
) -> np.ndarray:
    """Renderiza o anel gótico do PoE 2 e as setas giratórias do joystick sobre fundo transparente."""
    if not drag_mode and (paused or not visible or snap.mode != "COMBAT"):
        return np.full((size, size, 3), TRANSPARENT_KEY_BGR, dtype=np.uint8)

    canvas = _get_compass_base_canvas(size, radius, show_ring or drag_mode)
    cx = size // 2
    cy = size // 2

    if drag_mode:
        # Mira central + moldura dourada para alinhar exatamente sobre o personagem no modo janela
        cv2.rectangle(canvas, (2, 2), (size - 3, size - 3), POE_GOLD, 2, cv2.LINE_8)
        cv2.drawMarker(canvas, (cx, cy), POE_AMBER, cv2.MARKER_CROSS, 24, 2, cv2.LINE_8)
        _put_outlined_text(canvas, "ARRASTE (F5)", (cx - 56, 24), 0.50, POE_AMBER, thickness=2)
        return canvas

    lx, ly = snap.left_stick
    l_mag = math.hypot(lx, ly)
    rx, ry = snap.right_stick
    r_mag = math.hypot(rx, ry)

    # Seta principal (Movimento - Analógico Esquerdo, esmeralda com borda ouro envelhecido)
    if l_mag > 0.05:
        angle = math.atan2(-ly, lx)
        arrow_len = int(32 + 16 * min(l_mag, 1.0))
        _draw_orbit_arrow(
            canvas,
            cx,
            cy,
            radius,
            angle,
            color=POE_EMERALD,
            border_color=POE_GOLD,
            length=arrow_len,
            half_width=19,
        )

    # Seta das habilidades / mira (Analógico Direito, rubi carmesim com borda ouro)
    if show_aim_arrow and r_mag > 0.05:
        aim_angle = math.atan2(-ry, rx)
        _draw_orbit_arrow(
            canvas,
            cx,
            cy,
            radius,
            aim_angle,
            color=POE_CRIMSON,
            border_color=POE_GOLD,
            length=28,
            half_width=14,
        )

    return canvas


def _draw_virtual_stick_zone(
    frame: np.ndarray,
    stick: VirtualStickState,
    label: str,
    color: tuple[int, int, int],
) -> None:
    h, w = frame.shape[:2]
    cx = int(stick.center[0] * w)
    cy = int(stick.center[1] * h)
    r_dead = int(stick.deadzone * min(w, h))
    r_max = int(stick.radius * min(w, h))

    cv2.circle(frame, (cx, cy), r_max, color, 1, cv2.LINE_AA)
    cv2.circle(frame, (cx, cy), r_dead, (180, 180, 180), 1, cv2.LINE_AA)
    cv2.drawMarker(frame, (cx, cy), color, cv2.MARKER_CROSS, 10, 1)

    if stick.raw_pos is not None:
        px = int(stick.raw_pos[0] * w)
        py = int(stick.raw_pos[1] * h)
        cv2.line(frame, (cx, cy), (px, py), color, 2, cv2.LINE_AA)

    cv2.putText(
        frame,
        f"{label} ({stick.output[0]:+.2f}, {stick.output[1]:+.2f})",
        (max(8, cx - 75), max(22, cy - r_max - 8)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.45,
        color,
        1,
        cv2.LINE_AA,
    )


def render_hud(
    frame: np.ndarray,
    hands: dict[str, HandData],
    engine: GestureEngine,
    snap: ControlSnapshot,
    fps: float,
    paused: bool,
    controller_status: str,
) -> np.ndarray:
    """Renderiza modo debug completo com vídeo da webcam, zonas dos analógicos e atalhos."""
    out = frame.copy()
    h, w = out.shape[:2]

    _draw_virtual_stick_zone(out, engine.left_stick, "L-STICK (Move)", POE_EMERALD)
    _draw_virtual_stick_zone(out, engine.right_stick, "R-STICK (Aim)", POE_CRIMSON)

    if "Left" in hands:
        _draw_hand_skeleton(out, hands["Left"], POE_EMERALD)
    if "Right" in hands:
        _draw_hand_skeleton(out, hands["Right"], POE_CRIMSON)

    overlay = out.copy()
    cv2.rectangle(overlay, (0, 0), (w, 64), (18, 16, 14), -1)
    cv2.addWeighted(overlay, 0.78, out, 0.22, 0, out)

    status_color = POE_AMBER if paused else POE_EMERALD
    state_text = "PAUSADO" if paused else controller_status
    cv2.putText(
        out,
        f"PoE 2 Camera Control | {state_text} | {fps:4.1f} FPS",
        (12, 24),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        status_color,
        2,
        cv2.LINE_AA,
    )

    active_str = _format_active_commands(snap)
    cv2.putText(
        out,
        f"Esq: {snap.left_gesture:<9} | Dir: {snap.right_gesture:<9} | Xbox: {active_str}",
        (12, 50),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.50,
        POE_PARCHMENT,
        1,
        cv2.LINE_AA,
    )

    cv2.rectangle(out, (0, h - 26), (w, h), (18, 16, 14), -1)
    cv2.putText(
        out,
        "[F7] Modo   [C / F8] Calibrar   [P / F9] Pausar   [Q / F10] Sair",
        (12, h - 8),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.45,
        POE_GOLD,
        1,
        cv2.LINE_AA,
    )

    return out
