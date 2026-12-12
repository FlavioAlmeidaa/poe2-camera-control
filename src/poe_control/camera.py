"""Captura assíncrona da webcam em thread dedicada para minimizar latência."""

from __future__ import annotations

import threading
import time
from typing import Optional

import cv2
import numpy as np


class CameraStream:
    """Lê frames da webcam em background mantendo sempre apenas o frame mais recente."""

    def __init__(
        self,
        camera_index: int = 0,
        width: int = 640,
        height: int = 480,
        fps: int = 60,
        flip_horizontal: bool = True,
    ) -> None:
        self.camera_index = camera_index
        self.width = width
        self.height = height
        self.fps = fps
        self.flip_horizontal = flip_horizontal

        self._cap: Optional[cv2.VideoCapture] = None
        self._lock = threading.Lock()
        self._frame: Optional[np.ndarray] = None
        self._timestamp: float = 0.0
        self._running = False
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._running:
            return

        # CAP_DSHOW reduz significativamente a latência de inicialização e captura no Windows
        cap = cv2.VideoCapture(self.camera_index, cv2.CAP_DSHOW)
        if not cap.isOpened():
            cap = cv2.VideoCapture(self.camera_index)
        if not cap.isOpened():
            raise RuntimeError(
                f"Não foi possível abrir a câmera no índice {self.camera_index}. "
                "Verifique se a webcam está conectada e não está em uso por outro app."
            )

        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        cap.set(cv2.CAP_PROP_FPS, self.fps)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        real_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        real_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        real_fps = cap.get(cv2.CAP_PROP_FPS)
        print(f"[CAMERA] Negociado: {real_w}x{real_h} @ {real_fps:.1f} FPS (pedido: {self.fps} FPS)")

        self._cap = cap
        self._running = True
        self._thread = threading.Thread(target=self._reader_loop, daemon=True)
        self._thread.start()

    def _reader_loop(self) -> None:
        assert self._cap is not None
        while self._running:
            ok, frame = self._cap.read()
            if not ok:
                time.sleep(0.005)
                continue
            if self.flip_horizontal:
                frame = cv2.flip(frame, 1)
            now = time.perf_counter()
            with self._lock:
                self._frame = frame
                self._timestamp = now

    def read(self) -> tuple[Optional[np.ndarray], float]:
        """Retorna uma cópia do frame mais recente e seu timestamp."""
        with self._lock:
            if self._frame is None:
                return None, 0.0
            return self._frame.copy(), self._timestamp

    def stop(self) -> None:
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    def __enter__(self) -> "CameraStream":
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.stop()
