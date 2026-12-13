"""Read repository-owned YAML as data and validate it against a contract."""

from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel, ValidationError
import yaml

from agentnexus.domain.errors import AgentNexusError


Document = TypeVar("Document", bound=BaseModel)


def read_yaml(path: Path, contract: type[Document]) -> Document:
    try:
        with path.open(encoding="utf-8") as stream:
            return contract.model_validate(yaml.safe_load(stream))
    except (yaml.YAMLError, ValidationError, UnicodeError) as exc:
        raise AgentNexusError(f"Invalid YAML document {path}: {exc}") from exc
