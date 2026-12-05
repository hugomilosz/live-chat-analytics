from __future__ import annotations

from dataclasses import dataclass, field
from threading import Lock


@dataclass
class ProcessingMetrics:
    messages_processed: int = 0
    messages_retried: int = 0
    messages_dead_lettered: int = 0
    duplicates_skipped: int = 0
    processing_failures: int = 0
    processing_seconds_total: float = 0.0
    _lock: Lock = field(default_factory=Lock, repr=False)

    def increment(self, name: str, amount: int = 1) -> None:
        with self._lock:
            setattr(self, name, getattr(self, name) + amount)

    def add_processing_time(self, seconds: float) -> None:
        with self._lock:
            self.processing_seconds_total += seconds

    def prometheus_text(self) -> str:
        with self._lock:
            lines = [
                "# TYPE chat_messages_processed_total counter",
                f"chat_messages_processed_total {self.messages_processed}",
                "# TYPE chat_messages_retried_total counter",
                f"chat_messages_retried_total {self.messages_retried}",
                "# TYPE chat_messages_dead_lettered_total counter",
                f"chat_messages_dead_lettered_total {self.messages_dead_lettered}",
                "# TYPE chat_message_duplicates_skipped_total counter",
                f"chat_message_duplicates_skipped_total {self.duplicates_skipped}",
                "# TYPE chat_processing_failures_total counter",
                f"chat_processing_failures_total {self.processing_failures}",
                "# TYPE chat_processing_seconds_total counter",
                f"chat_processing_seconds_total {self.processing_seconds_total:.6f}",
            ]
        return "\n".join(lines) + "\n"


metrics = ProcessingMetrics()
