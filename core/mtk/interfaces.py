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
        """Return facts actually reported by the device (e.g. hw_code). Never invent values."""


class DAInterface(ABC):
    """Download Agent handling; must verify the DA/AUTH is accepted by the connected chipset."""

    @abstractmethod
    def load(self, da_file: Path, auth_file: Path | None) -> None: ...


class FlashOperationInterface(ABC):
    @abstractmethod
    def write_partition(self, name: str, image: Path, on_bytes: Callable[[int], None]) -> None: ...

    @abstractmethod
    def verify_partition(self, name: str, image: Path) -> bool: ...
