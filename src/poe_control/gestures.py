"""Reconhecimento de símbolos, movimentos rápidos (swipes), gesto de rezar e modos Combate/Inventário."""

from __future__ import annotations

from collections import deque
import math
from dataclasses import dataclass, field
from typing import Any

from .filters import GestureDebouncer, OneEuroFilter2D
from .hand_tracker import HandData


def _dist2d(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def is_pray_gesture(hands: dict[str, HandData], max_dist: float = 0.13) -> bool:
    """Detecta o gesto de rezar: as duas mãos juntas na vertical (dedos apontando para cima)."""
    if "Left" not in hands or "Right" not in hands:
        return False

    left = hands["Left"]
    right = hands["Right"]

    # Centros das palmas próximos e pontas dos dedos médios próximas
    palm_dist = math.hypot(
        left.palm_center[0] - right.palm_center[0],
        left.palm_center[1] - right.palm_center[1],
    )
    mid_tip_dist = _dist2d(left.landmarks[12], right.landmarks[12])
    wrist_dist = _dist2d(left.landmarks[0], right.landmarks[0])

    # Dedos médios acima dos pulsos (mãos apontando para cima em posição de oração)
    left_upright = left.landmarks[12][1] < left.landmarks[0][1] - 0.04
    right_upright = right.landmarks[12][1] < right.landmarks[0][1] - 0.04

    return (
        palm_dist <= max_dist
        and mid_tip_dist <= max_dist * 1.15
        and wrist_dist <= max_dist * 1.25
        and left_upright
        and right_upright
    )


def classify_hand_symbol(hand: HandData) -> str:
    """Classifica símbolos estáticos da mão usando geometria invariante à escala."""
    lm = hand.landmarks
    wrist = lm[0]
    palm_scale = max(_dist2d(wrist, lm[9]), 1e-4)

    pinch_dist = _dist2d(lm[4], lm[8]) / palm_scale

    def is_finger_extended(tip_idx: int, pip_idx: int, margin: float = 1.12) -> bool:
        return _dist2d(lm[tip_idx], wrist) > _dist2d(lm[pip_idx], wrist) * margin

    index_up = is_finger_extended(8, 6)
    middle_up = is_finger_extended(12, 10)
    ring_up = is_finger_extended(16, 14)
    pinky_up = is_finger_extended(20, 18)
    thumb_up = _dist2d(lm[4], lm[17]) > _dist2d(lm[3], lm[17]) * 1.15

    # Gesto de OK (mergulhador 👌): polegar + indicador unidos e os outros 3 dedos levantados
    if pinch_dist < 0.38 and middle_up and ring_up and pinky_up:
        return "OK"

    # Pinça: polegar + indicador próximos sem os 3 dedos todos esticados
    if pinch_dist < 0.32 and (middle_up or ring_up or pinky_up):
        return "PINCH"

    fingers = (index_up, middle_up, ring_up, pinky_up)

    if fingers == (False, False, False, False):
        # Joinha rigoroso: polegar bem esticado para cima, acima da base do indicador e afastado
        thumb_clearly_up = (
            thumb_up
            and lm[4][1] < lm[3][1] - 0.025
            and lm[4][1] < lm[5][1] - 0.045
            and (_dist2d(lm[4], lm[6]) / palm_scale) > 0.55
        )
        if thumb_clearly_up:
            return "THUMB_UP"
        return "FIST"

    if fingers == (True, False, False, False):
        return "INDEX_UP"

    if fingers == (True, True, False, False):
        return "PEACE"

    if fingers == (True, True, True, False):
        return "THREE"

    if fingers == (True, False, False, True):
        return "ROCK"

    if fingers == (False, False, False, True) and thumb_up:
        return "SHAKA"

    if all(fingers):
        return "OPEN_PALM"

    return "NONE"


class MotionDetector:
    """Detecta movimentos rápidos direcionais (MOVE_LEFT/RIGHT/UP/DOWN) da palma."""

    def __init__(
        self,
        window_seconds: float = 0.14,
        threshold: float = 0.13,
        cooldown_seconds: float = 0.35,
    ) -> None:
        self.window_seconds = window_seconds
        self.threshold = threshold
        self.cooldown_seconds = cooldown_seconds
        self._history: deque[tuple[float, float, float]] = deque()
        self._last_trigger_ts: float = -10.0

    def reset(self) -> None:
        self._history.clear()

    def update(self, pos: tuple[float, float], timestamp_s: float) -> str | None:
        self._history.append((timestamp_s, pos[0], pos[1]))

        cutoff = timestamp_s - self.window_seconds
        while len(self._history) > 2 and self._history[0][0] < cutoff:
            self._history.popleft()

        if timestamp_s - self._last_trigger_ts < self.cooldown_seconds:
            return None

        if len(self._history) < 2:
            return None

        t0, x0, y0 = self._history[0]
        if timestamp_s - t0 < 0.03:
            return None

        dx = pos[0] - x0
        dy = pos[1] - y0
        dist = math.hypot(dx, dy)
        if dist < self.threshold:
            return None

        self._last_trigger_ts = timestamp_s
        self._history.clear()

        if abs(dx) >= abs(dy):
            return "MOVE_RIGHT" if dx > 0 else "MOVE_LEFT"
        return "MOVE_DOWN" if dy > 0 else "MOVE_UP"


@dataclass
class VirtualStickState:
    """Estado de um analógico virtual (centro calibrado, filtro e saída [-1, 1])."""

    center: tuple[float, float]
    deadzone: float = 0.045
    radius: float = 0.16
    invert_y: bool = True
    filter2d: OneEuroFilter2D = field(default_factory=lambda: OneEuroFilter2D(1.4, 0.12))
    raw_pos: tuple[float, float] | None = None
    output: tuple[float, float] = (0.0, 0.0)

    def calibrate(self, pos: tuple[float, float]) -> None:
        self.center = pos
        self.filter2d.reset()

    def reset_output(self) -> None:
        self.raw_pos = None
        self.output = (0.0, 0.0)
        self.filter2d.reset()

    def update(self, pos: tuple[float, float], timestamp_s: float) -> tuple[float, float]:
        sx, sy = self.filter2d(pos[0], pos[1], timestamp_s)
        self.raw_pos = (sx, sy)

        dx = sx - self.center[0]
        dy = sy - self.center[1]
        if self.invert_y:
            dy = -dy

        mag = math.hypot(dx, dy)
        if mag <= self.deadzone:
            self.output = (0.0, 0.0)
            return self.output

        effective_span = max(self.radius - self.deadzone, 1e-4)
        norm_mag = min((mag - self.deadzone) / effective_span, 1.0)
        ux = (dx / mag) * norm_mag
        uy = (dy / mag) * norm_mag
        self.output = (ux, uy)
        return self.output


@dataclass
class ControlSnapshot:
    """Resultado processado de um frame pronto para enviar ao controle virtual."""

    mode: str = "COMBAT"  # "COMBAT" ou "INVENTORY"
    left_stick: tuple[float, float] = (0.0, 0.0)
    right_stick: tuple[float, float] = (0.0, 0.0)
    left_gesture: str = "NONE"
    right_gesture: str = "NONE"
    last_motion: str = "-"
    active_buttons: set[str] = field(default_factory=set)
    triggers: dict[str, float] = field(default_factory=lambda: {"LT": 0.0, "RT": 0.0})


class GestureEngine:
    """Orquestra filtros, calibração, movimentos rápidos, gesto de rezar e modos Combate/Inventário."""

    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config
        self.mode: str = "COMBAT"

        stick_cfg = config.get("sticks", {})
        debounce_cfg = config.get("debounce", {})
        motion_cfg = config.get("motions", {})
        pray_cfg = config.get("pray", {})

        left_cfg = stick_cfg.get("left", {})
        right_cfg = stick_cfg.get("right", {})
        smooth_cfg = stick_cfg.get("smoothing", {})
        min_cutoff = float(smooth_cfg.get("min_cutoff", 3.5))
        beta = float(smooth_cfg.get("beta", 1.8))

        self.left_stick = VirtualStickState(
            center=tuple(left_cfg.get("default_center", [0.28, 0.58])),
            deadzone=float(left_cfg.get("deadzone", 0.045)),
            radius=float(left_cfg.get("radius", 0.16)),
            filter2d=OneEuroFilter2D(min_cutoff=min_cutoff, beta=beta),
        )
        self.right_stick = VirtualStickState(
            center=tuple(right_cfg.get("default_center", [0.72, 0.58])),
            deadzone=float(right_cfg.get("deadzone", 0.05)),
            radius=float(right_cfg.get("radius", 0.17)),
            filter2d=OneEuroFilter2D(min_cutoff=min_cutoff, beta=beta),
        )

        confirm = int(debounce_cfg.get("confirm_frames", 3))
        release = int(debounce_cfg.get("release_frames", 2))
        self.left_debouncer = GestureDebouncer(confirm_frames=confirm, release_frames=release)
        self.right_debouncer = GestureDebouncer(confirm_frames=confirm, release_frames=release)
        self.inv_right_debouncer = GestureDebouncer(confirm_frames=max(confirm + 3, 6), release_frames=3)
        self._prev_inv_right_gesture: str = "NONE"

        # Detectores de movimento rápido (swipes)
        win_s = float(motion_cfg.get("window_seconds", 0.14))
        thresh = float(motion_cfg.get("threshold", 0.13))
        cooldown = float(motion_cfg.get("cooldown_seconds", 0.35))
        self.pulse_duration = float(motion_cfg.get("pulse_duration_seconds", 0.12))
        self.left_motion = MotionDetector(window_seconds=win_s, threshold=thresh, cooldown_seconds=cooldown)
        self.right_motion = MotionDetector(window_seconds=win_s, threshold=thresh, cooldown_seconds=cooldown)

        # Gesto de rezar (alterna Combate <-> Inventário)
        self.pray_max_dist = float(pray_cfg.get("max_distance", 0.13))
        self.pray_hold_seconds = float(pray_cfg.get("hold_seconds", 0.35))
        self.pray_cooldown_seconds = float(pray_cfg.get("cooldown_seconds", 1.2))
        self.pray_open_button = str(pray_cfg.get("open_button", "BACK"))
        self.pray_close_button = str(pray_cfg.get("close_button", "B"))
        self._pray_start_ts: float | None = None
        self._last_pray_ts: float = -10.0

        # Pulsos temporizados ativos: botao -> timestamp de expiração
        self._active_pulses: dict[str, float] = {}
        self._last_motion_label: str = "-"
        self._last_motion_label_until: float = 0.0

        # Mapeamentos por modo (com fallback para formato antigo se necessário)
        modes_cfg = config.get("modes", {})
        self.combat_cfg = modes_cfg.get("combat", {})
        self.inventory_cfg = modes_cfg.get("inventory", {})

    def _trigger_pulse(self, action: str, timestamp_s: float, label: str, duration: float | None = None) -> None:
        dur = self.pulse_duration if duration is None else duration
        self._active_pulses[action] = max(self._active_pulses.get(action, 0.0), timestamp_s + dur)
        self._last_motion_label = label
        self._last_motion_label_until = timestamp_s + 0.65

    def calibrate_from_hands(self, hands: dict[str, HandData]) -> bool:
        calibrated = False
        if "Left" in hands:
            self.left_stick.calibrate(hands["Left"].palm_center)
            calibrated = True
        if "Right" in hands:
            self.right_stick.calibrate(hands["Right"].palm_center)
            calibrated = True
        return calibrated

    def toggle_mode_silent(self) -> str:
        """Alterna COMBAT <-> INVENTORY sem enviar botão ao jogo (para ressincronizar)."""
        self.mode = "INVENTORY" if self.mode == "COMBAT" else "COMBAT"
        self.reset()
        return self.mode

    def reset(self) -> None:
        self.left_stick.reset_output()
        self.right_stick.reset_output()
        self.left_debouncer.reset()
        self.right_debouncer.reset()
        self.inv_right_debouncer.reset()
        self._prev_inv_right_gesture = "NONE"
        self.left_motion.reset()
        self.right_motion.reset()
        self._pray_start_ts = None
        self._active_pulses.clear()

    def _apply_action(self, snap: ControlSnapshot, action: str | None) -> None:
        if not action:
            return
        if action in ("LT", "RT"):
            snap.triggers[action] = 1.0
        else:
            snap.active_buttons.add(action)

    def process(self, hands: dict[str, HandData], timestamp_s: float) -> ControlSnapshot:
        snap = ControlSnapshot(mode=self.mode)

        # 1. Verifica gesto de rezar (PRAY) para abrir/fechar inventário
        praying = is_pray_gesture(hands, max_dist=self.pray_max_dist)
        if praying:
            if self._pray_start_ts is None:
                self._pray_start_ts = timestamp_s
            held = timestamp_s - self._pray_start_ts
            if held >= self.pray_hold_seconds and (timestamp_s - self._last_pray_ts) >= self.pray_cooldown_seconds:
                self._last_pray_ts = timestamp_s
                self._pray_start_ts = None
                if self.mode == "COMBAT":
                    self.mode = "INVENTORY"
                    self._trigger_pulse(self.pray_open_button, timestamp_s, "PRAY -> INVENTARIO", duration=0.14)
                    print("[MODO] Inventário ABERTO (gesto de rezar)")
                else:
                    self.mode = "COMBAT"
                    self._trigger_pulse(self.pray_close_button, timestamp_s, "PRAY -> COMBATE", duration=0.14)
                    print("[MODO] Voltando ao COMBATE (gesto de rezar)")
                self.left_motion.reset()
                self.right_motion.reset()
        else:
            self._pray_start_ts = None

        snap.mode = self.mode
        mode_cfg = self.combat_cfg if self.mode == "COMBAT" else self.inventory_cfg
        use_left_stick = bool(mode_cfg.get("use_left_stick", self.mode == "COMBAT"))
        use_right_stick = bool(mode_cfg.get("use_right_stick", self.mode == "COMBAT"))

        left_static_map: dict[str, str] = mode_cfg.get("left_hand", {})
        right_static_map: dict[str, str] = mode_cfg.get("right_hand", {})
        left_motion_map: dict[str, str] = mode_cfg.get("left_motions", {})
        right_motion_map: dict[str, str] = mode_cfg.get("right_motions", {})

        # 2. Processa Mão Esquerda (evita disparar ações enquanto está rezando)
        if "Left" in hands and not praying:
            left_hand = hands["Left"]
            if use_left_stick:
                snap.left_stick = self.left_stick.update(left_hand.palm_center, timestamp_s)
            else:
                self.left_stick.reset_output()

            raw_left = classify_hand_symbol(left_hand)
            snap.left_gesture = self.left_debouncer.update(raw_left)

            l_mot = self.left_motion.update(left_hand.palm_center, timestamp_s)
            if l_mot and l_mot in left_motion_map:
                self._trigger_pulse(left_motion_map[l_mot], timestamp_s, f"L:{l_mot}")
        else:
            self.left_stick.reset_output()
            self.left_motion.reset()
            snap.left_gesture = "PRAY" if praying else self.left_debouncer.update("NONE")

        # 3. Processa Mão Direita
        if "Right" in hands and not praying:
            right_hand = hands["Right"]
            if use_right_stick:
                snap.right_stick = self.right_stick.update(right_hand.palm_center, timestamp_s)
            else:
                self.right_stick.reset_output()

            raw_right = classify_hand_symbol(right_hand)
            if self.mode == "INVENTORY":
                snap.right_gesture = self.inv_right_debouncer.update(raw_right)
            else:
                snap.right_gesture = self.right_debouncer.update(raw_right)

            r_mot = self.right_motion.update(right_hand.palm_center, timestamp_s)
            if r_mot and r_mot in right_motion_map:
                self._trigger_pulse(right_motion_map[r_mot], timestamp_s, f"R:{r_mot}")
        else:
            self.right_stick.reset_output()
            self.right_motion.reset()
            if praying:
                snap.right_gesture = "PRAY"
            elif self.mode == "INVENTORY":
                snap.right_gesture = self.inv_right_debouncer.update("NONE")
            else:
                snap.right_gesture = self.right_debouncer.update("NONE")

        # 4. Aplica símbolos estáticos ativos (se não estiver rezando)
        if not praying:
            if self.mode == "COMBAT":
                self._apply_action(snap, left_static_map.get(snap.left_gesture))
                self._apply_action(snap, right_static_map.get(snap.right_gesture))
                self._prev_inv_right_gesture = "NONE"
            else:
                # No inventário, dispara como pulso único (1 clique por gesto) para evitar fechar telas sem querer
                if snap.right_gesture != self._prev_inv_right_gesture:
                    action = right_static_map.get(snap.right_gesture)
                    if action:
                        self._trigger_pulse(action, timestamp_s, f"INV:{snap.right_gesture}->{action}")
                    self._prev_inv_right_gesture = snap.right_gesture

        # 5. Aplica pulsos de movimentos/gesto de rezar ainda ativos
        expired = [act for act, exp in self._active_pulses.items() if timestamp_s >= exp]
        for act in expired:
            del self._active_pulses[act]
        for act in self._active_pulses:
            self._apply_action(snap, act)

        snap.last_motion = self._last_motion_label if timestamp_s < self._last_motion_label_until else "-"
        return snap
