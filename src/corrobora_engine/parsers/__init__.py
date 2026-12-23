"""Parser catalogue. Parsers are listed explicitly; nothing is loaded dynamically."""

from __future__ import annotations

from corrobora_engine.parsers.base import ArtifactParser
from corrobora_engine.parsers.mft import MftParser
from corrobora_engine.parsers.synthetic_demo import SyntheticDemoParser
from corrobora_engine.utilities.errors import EngineError, ExitCode

PARSERS: dict[str, type[ArtifactParser]] = {
    MftParser.name: MftParser,
    SyntheticDemoParser.name: SyntheticDemoParser,
}


def get_parser(name: str) -> ArtifactParser:
    try:
        return PARSERS[name]()
    except KeyError:
        raise EngineError(
            "unknown_parser", "The requested parser does not exist.", ExitCode.USAGE
        ) from None


__all__ = ["PARSERS", "ArtifactParser", "get_parser"]
