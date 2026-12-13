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
    except ValidationError as exc:
        details = []
        for issue in exc.errors(include_input=False, include_context=False, include_url=False):
            location = ".".join(map(str, issue["loc"])) or "document"
            details.append(f"{location} ({issue['msg']})")
        raise AgentNexusError(f"Invalid YAML document {path}\n" + "\n".join(details)) from None
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        location = f" at line {mark.line + 1}, column {mark.column + 1}" if mark else ""
        raise AgentNexusError(f"Invalid YAML syntax in {path}{location}.") from None
    except UnicodeError:
        raise AgentNexusError(f"YAML document {path} must be UTF-8.") from None
