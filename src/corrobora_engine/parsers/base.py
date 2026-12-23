"""The interface every parser implements."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, ClassVar

from corrobora_engine.models import ParseOutcome
from corrobora_engine.provenance import SourceFile
from corrobora_engine.utilities.limits import Limits
from corrobora_engine.utilities.options import Options


class ArtifactParser(ABC):
    """Parses one source file into records with provenance.

    Parsers report problems as issues in the outcome. They never repair the
    source, and never drop a malformed record without saying so.
    """

    name: ClassVar[str]
    version: ClassVar[str]
    artifact_type: ClassVar[str]
    description: ClassVar[str]
    file_patterns: ClassVar[tuple[str, ...]]
    synthetic: ClassVar[bool]
    limitations: ClassVar[tuple[str, ...]]
    uses_options: ClassVar[bool] = False

    @abstractmethod
    def matches(self, source: SourceFile) -> bool:
        """Whether the content (not the file name) has this parser's format."""

    @abstractmethod
    def parse(self, source: SourceFile, limits: Limits, options: Options) -> ParseOutcome:
        """Parse the source within the given limits. Options only matter if it uses them."""

    @classmethod
    def describe(cls) -> dict[str, Any]:
        return {
            "name": cls.name,
            "version": cls.version,
            "artifact_type": cls.artifact_type,
            "synthetic": cls.synthetic,
        }
