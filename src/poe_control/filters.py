"""Filtros de suavização (One Euro Filter) e estabilização (Debounce) de gestos."""

from __future__ import annotations

import math
from dataclasses import dataclass, field


def _smoothing_factor(te: float, cutoff: float) -> float:
    r = 2.0 * math.pi * cutoff * te
    return r / (r + 1.0)


def _exponential_smoothing(a: float, x: float, x_prev: float) -> float:
    return a * x + (1.0 - a) * x_prev


class OneEuroFilter:
    """One Euro Filter para reduzir jitter em tracking de mão sem adicionar lag.

    Referência: Casiez et al. (CHI 2012) - "1€ Filter: A Simple Speed-based Low-pass Filter".
    """

    def __init__(
        self,
        min_cutoff: float = 1.5,
        beta: float = 0.08,
        d_cutoff: float = 1.0,
    ) -> None:
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self._x_prev: float | None = None
        self._dx_prev: float = 0.0
        self._t_prev: float | None = None

    def reset(self) -> None:
        self._x_prev = None
        self._dx_prev = 0.0
        self._t_prev = None

    def __call__(self, x: float, t: float) -> float:
        if self._t_prev is None or self._x_prev is None:
            self._x_prev = x
            self._dx_prev = 0.0
            self._t_prev = t
            return x

        te = max(t - self._t_prev, 1e-6)
        a_d = _smoothing_factor(te, self.d_cutoff)
        dx = (x - self._x_prev) / te
        dx_hat = _exponential_smoothing(a_d, dx, self._dx_prev)

        cutoff = self.min_cutoff + self.beta * abs(dx_hat)
        a = _smoothing_factor(te, cutoff)
        x_hat = _exponential_smoothing(a, x, self._x_prev)

        self._x_prev = x_hat
        self._dx_prev = dx_hat
        self._t_prev = t
        return x_hat


class OneEuroFilter2D:
    """Par de filtros One Euro para coordenadas (x, y)."""

    def __init__(
        self,
        min_cutoff: float = 1.5,
        beta: float = 0.08,
        d_cutoff: float = 1.0,
    ) -> None:
        self.fx = OneEuroFilter(min_cutoff=min_cutoff, beta=beta, d_cutoff=d_cutoff)
        self.fy = OneEuroFilter(min_cutoff=min_cutoff, beta=beta, d_cutoff=d_cutoff)

    def reset(self) -> None:
        self.fx.reset()
        self.fy.reset()

    def __call__(self, x: float, y: float, t: float) -> tuple[float, float]:
        return self.fx(x, t), self.fy(y, t)


@dataclass
class GestureDebouncer:
    """Estabiliza o reconhecimento de gestos exigindo N frames consistentes."""

    confirm_frames: int = 3
    release_frames: int = 2
    _stable: str = "NONE"
    _candidate: str = "NONE"
    _count: int = 0
    _none_count: int = 0

    @property
    def current(self) -> str:
        return self._stable

    def reset(self) -> None:
        self._stable = "NONE"
        self._candidate = "NONE"
        self._count = 0
        self._none_count = 0

    def update(self, raw_gesture: str) -> str:
        if raw_gesture == self._stable:
            self._candidate = raw_gesture
            self._count = 0
            self._none_count = 0
            return self._stable

        if raw_gesture == "NONE":
            self._none_count += 1
            if self._none_count >= self.release_frames:
                self._stable = "NONE"
                self._candidate = "NONE"
                self._count = 0
            return self._stable

        self._none_count = 0
        if raw_gesture == self._candidate:
            self._count += 1
        else:
            self._candidate = raw_gesture
            self._count = 1

        if self._count >= self.confirm_frames:
            self._stable = self._candidate
            self._count = 0

        return self._stable
