"""Abstractions a real MediaTek backend must implement (documented integration contract)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Callable


class TransportInterface(ABC):
    """Raw byte transport to the device (USB / serial)."""

    @abstractmethod
    def open(self) -> None: ...

    @abstractmethod
    def close(self) -> None: ...

    @abstractmethod
    def is_connected(self) -> bool: ...


class DeviceInterface(ABC):
    """A connected MediaTek device in BROM/preloader mode."""

    @abstractmethod
    def identify(self) -> dict[str, str]:
        """Return facts actually reported by the device. Never invent values.

        The key ``"chipset"`` (e.g. ``"MT6765"``) is REQUIRED for flashing: the engine refuses to write when it is
        missing, unknown, or different from the scatter platform. Other keys (hw_code, port, ...) are informational."""


class DAInterface(ABC):
    """Download Agent handling; must verify the DA/AUTH is accepted by the connected chipset."""

    @abstractmethod
    def load(self, da_file: Path, auth_file: Path | None) -> None: ...


class FlashOperationInterface(ABC):
    @abstractmethod
    def write_partition(self, name: str, image: Path, on_bytes: Callable[[int], None]) -> None:
        """Write ``image`` to partition ``name``.

        ``on_bytes(n)`` must be called with the number of bytes written SINCE THE PREVIOUS CALL (a delta, not a
        running total). The engine uses it for progress and cancellation: it raises from ``on_bytes`` to abort, so an
        implementation must let that exception propagate (never swallow it) and must not report success afterwards."""

    @abstractmethod
    def verify_partition(self, name: str, image: Path) -> bool:
        """Return True only if the data on the device was read back and equals ``image``. Never return True
        because a write call did not raise."""
