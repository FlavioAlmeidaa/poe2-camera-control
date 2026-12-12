"""Rastreamento assíncrono de mãos em tempo real usando MediaPipe Tasks (LIVE_STREAM)."""

from __future__ import annotations

import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

HAND_LANDMARKER_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/1/hand_landmarker.task"
)


def ensure_hand_landmarker_model(model_path: str | Path) -> Path:
    """Garante que o modelo hand_landmarker.task exista localmente, baixando se necessário."""
    model_file = Path(model_path)
    if model_file.exists() and model_file.stat().st_size > 1_000_000:
        return model_file
    model_file.parent.mkdir(parents=True, exist_ok=True)
    print(f"[MODELO] Baixando hand_landmarker.task (~7.8 MB) para {model_file}...")
    urllib.request.urlretrieve(HAND_LANDMARKER_URL, str(model_file))
    print("[MODELO] Download concluído!")
    return model_file

# Conexões dos 21 landmarks da mão para desenho no HUD
HAND_CONNECTIONS: tuple[tuple[int, int], ...] = (
    (0, 1), (1, 2), (2, 3), (3, 4),          # Polegar
    (0, 5), (5, 6), (6, 7), (7, 8),          # Indicador
    (5, 9), (9, 10), (10, 11), (11, 12),     # Médio
    (9, 13), (13, 14), (14, 15), (15, 16),   # Anelar
    (13, 17), (0, 17), (17, 18), (18, 19), (19, 20),  # Mindinho e palma
)


@dataclass
class HandData:
    """Representa uma mão detectada no frame."""

    label: str  # "Left" ou "Right" (sempre na perspectiva real do usuário)
    score: float
    landmarks: list[tuple[float, float, float]]  # 21 pontos normalizados (x, y, z)
    palm_center: tuple[float, float]  # Centro da palma (x, y) em [0, 1]


class HandTracker:
    """Wrapper assíncrono (LIVE_STREAM) para MediaPipe HandLandmarker.

    A inferência roda em paralelo no pool C++ do MediaPipe sem travar o loop
    do overlay nem o envio ao controle virtual.
    """

    def __init__(
        self,
        model_path: str | Path,
        max_hands: int = 2,
        min_detection_confidence: float = 0.5,
        min_presence_confidence: float = 0.4,
        min_tracking_confidence: float = 0.3,
        mirrored: bool = True,
        infer_width: int = 320,
        infer_height: int = 240,
    ) -> None:
        model_file = ensure_hand_landmarker_model(model_path)

        self.mirrored = mirrored
        self.infer_width = infer_width
        self.infer_height = infer_height
        self._last_ts_ms = -1

        self._lock = threading.Lock()
        self._latest_hands: dict[str, HandData] = {}

        options = vision.HandLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=str(model_file)),
            running_mode=vision.RunningMode.LIVE_STREAM,
            num_hands=max_hands,
            min_hand_detection_confidence=min_detection_confidence,
            min_hand_presence_confidence=min_presence_confidence,
            min_tracking_confidence=min_tracking_confidence,
            result_callback=self._on_result,
        )
        self._landmarker = vision.HandLandmarker.create_from_options(options)

    def _on_result(
        self,
        result: vision.HandLandmarkerResult,
        _output_image: mp.Image,
        _timestamp_ms: int,
    ) -> None:
        hands: dict[str, HandData] = {}
        if result.hand_landmarks and result.handedness:
            for lm_list, handedness_list in zip(result.hand_landmarks, result.handedness):
                raw_label = handedness_list[0].category_name  # "Left" ou "Right"
                score = float(handedness_list[0].score)

                if self.mirrored:
                    label = "Left" if raw_label == "Right" else "Right"
                else:
                    label = raw_label

                pts = [(float(p.x), float(p.y), float(p.z)) for p in lm_list]
                palm_indices = (0, 5, 9, 13, 17)
                cx = sum(pts[i][0] for i in palm_indices) / len(palm_indices)
                cy = sum(pts[i][1] for i in palm_indices) / len(palm_indices)

                if label not in hands or score > hands[label].score:
                    hands[label] = HandData(
                        label=label,
                        score=score,
                        landmarks=pts,
                        palm_center=(cx, cy),
                    )

        with self._lock:
            self._latest_hands = hands

    def submit(self, frame_bgr: np.ndarray, timestamp_s: float) -> None:
        """Envia o frame para inferência assíncrona sem bloquear o loop principal."""
        ts_ms = int(timestamp_s * 1000)
        if ts_ms <= self._last_ts_ms:
            ts_ms = self._last_ts_ms + 1
        self._last_ts_ms = ts_ms

        if self.infer_width > 0 and self.infer_height > 0:
            h, w = frame_bgr.shape[:2]
            if w > self.infer_width or h > self.infer_height:
                frame_bgr = cv2.resize(
                    frame_bgr,
                    (self.infer_width, self.infer_height),
                    interpolation=cv2.INTER_LINEAR,
                )

        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        self._landmarker.detect_async(mp_image, ts_ms)

    def get_latest(self) -> dict[str, HandData]:
        """Retorna o resultado mais recente produzido em background."""
        with self._lock:
            return dict(self._latest_hands)

    def detect(self, frame_bgr: np.ndarray, timestamp_s: float) -> dict[str, HandData]:
        """Envia o frame atual para inferência assíncrona e retorna o último estado pronto."""
        self.submit(frame_bgr, timestamp_s)
        return self.get_latest()

    def close(self) -> None:
        self._landmarker.close()

    def __enter__(self) -> "HandTracker":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
