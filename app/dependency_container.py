"""Tiny dependency-injection container."""
from __future__ import annotations

from typing import Any, Callable, TypeVar

T = TypeVar("T")


class DependencyContainer:
    def __init__(self) -> None:
        self._instances: dict[type, Any] = {}
        self._factories: dict[type, Callable[[], Any]] = {}

    def register_instance(self, key: type[T], instance: T) -> None:
        self._instances[key] = instance

    def register_factory(self, key: type[T], factory: Callable[[], T]) -> None:
        """Lazy singleton: factory runs on first resolve."""
        self._factories[key] = factory

    def resolve(self, key: type[T]) -> T:
        if key in self._instances:
            return self._instances[key]
        if key in self._factories:
            self._instances[key] = self._factories.pop(key)()
            return self._instances[key]
        raise KeyError(f"Nothing registered for {key.__name__}")

    def has(self, key: type) -> bool:
        return key in self._instances or key in self._factories
