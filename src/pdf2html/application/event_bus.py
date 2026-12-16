"""Thread-safe Observer / EventBus implementation."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
import logging
import threading
from typing import Any

from pdf2html.domain.events import DomainEvent
from pdf2html.domain.interfaces import EventT, IEventBus

logger = logging.getLogger(__name__)


class EventBus(IEventBus):
    """Decoupled synchronous pub-sub bus safe for multi-threaded publishers."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._subscribers: dict[type[DomainEvent], list[Callable[[Any], None]]] = (
            defaultdict(list)
        )

    def subscribe(
        self, event_type: type[EventT], handler: Callable[[EventT], None]
    ) -> Callable[[], None]:
        with self._lock:
            handlers = self._subscribers[event_type]
            if handler not in handlers:
                handlers.append(handler)

        def unsubscribe() -> None:
            with self._lock:
                handlers_list = self._subscribers.get(event_type)
                if handlers_list and handler in handlers_list:
                    handlers_list.remove(handler)

        return unsubscribe

    def publish(self, event: DomainEvent) -> None:
        with self._lock:
            # Copy listener snapshots so handlers can subscribe/unsubscribe safely
            targets: list[Callable[[Any], None]] = []
            for subscribed_type, handlers in self._subscribers.items():
                if isinstance(event, subscribed_type):
                    targets.extend(handlers)

        for handler in targets:
            try:
                handler(event)
            except Exception:
                logger.exception(
                    "Unhandled exception in event subscriber %r for %s",
                    handler,
                    type(event).__name__,
                )
