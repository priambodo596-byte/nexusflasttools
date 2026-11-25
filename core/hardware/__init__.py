"""Hardware abstraction layer: simulator and real adapter share the same interface.

Simulators are for offline development and testing only. They never talk to a
physical device and every result carries the ``SIMULATED`` status so they are
never mistaken for real hardware validation.
"""
from __future__ import annotations
