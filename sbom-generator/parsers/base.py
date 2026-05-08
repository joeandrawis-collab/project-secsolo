import xml.etree.ElementTree as ET

from abc import ABC, abstractmethod

from models import Package

class BaseParser(ABC):

    @abstractmethod
    def detect(self, directory: str) -> bool:
        """Return True if this parser applies to the given directory."""
        pass

    @abstractmethod
    def parse(self, directory: str) -> list[Package]:
        """Parse dependencies and return a list of Package objects."""
        pass