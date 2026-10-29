"""State management mixin for WFA strategies."""
from __future__ import annotations

import logging
from typing import Optional

log = logging.getLogger(__name__)


class StateMixin:
    """Manages strategy state: tranches, net quantities, spread direction, z-scores."""
    
    def _init_state(self) -> None:
        """Initialize state tracking variables."""
        self._tranches: list[dict] = []
        self._net_qty_a: float = 0.0
        self._net_qty_b: float = 0.0
        self._spread_dir: int = 0
        self._prev_z: float = 0.0
        self._prev_z_seeded: bool = False
        self._open_date = None
        
    @property
    def tranches(self) -> list[dict]:
        return self._tranches
    
    @property
    def net_qty_a(self) -> float:
        return self._net_qty_a
    
    @property
    def net_qty_b(self) -> float:
        return self._net_qty_b
    
    @property
    def spread_direction(self) -> int:
        return self._spread_dir
