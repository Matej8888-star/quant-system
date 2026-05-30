"""Abstract notifier interface."""
from abc import ABC, abstractmethod


class AbstractNotifier(ABC):

    @abstractmethod
    def send(self, title: str, content: str, **kwargs) -> bool:
        """Send notification. Returns True on success."""
