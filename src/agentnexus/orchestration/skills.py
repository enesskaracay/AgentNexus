"""Load and apply repository-owned README skills as declarative data."""

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from agentnexus.domain.errors import AgentNexusError
from agentnexus.domain.models import Identifier
from agentnexus.harness.tools import ToolGateway
from agentnexus.workspace.git import GitWorkspace, STATE_DIRECTORY
from agentnexus.workspace.yaml import read_yaml


class ReadmeSectionSkill(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Identifier
    kind: Literal["append_readme_section"]
    path: Literal["README.md"]
    heading: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[^\r\n]+$")]


def load_skill(workspace: GitWorkspace, skill_id: str) -> ReadmeSectionSkill:
    path = workspace.managed_path(f"{STATE_DIRECTORY}/skills/{skill_id}.yaml")
    try:
        skill = read_yaml(path, ReadmeSectionSkill)
    except FileNotFoundError as exc:
        raise AgentNexusError(f"Missing skill '{skill_id}'.") from exc
    if skill.id != skill_id:
        raise AgentNexusError(f"Skill id '{skill.id}' must match filename '{path.name}'.")
    return skill


def append_section(skill: ReadmeSectionSkill, content: str, tools: ToolGateway) -> str:
    before = tools.read_text(skill.path, preserve_newlines=True)
    normalized = before.replace("\r\n", "\n").replace("\r", "\n")
    body = content.replace("\r\n", "\n").replace("\r", "\n")
    section = f"## {skill.heading}\n\n{body}\n"
    heading = re.compile(rf"(?m)^ {{0,3}}##[ \t]+{re.escape(skill.heading)}(?:[ \t]+#+)?[ \t]*$")
    matches = list(heading.finditer(normalized))
    if matches:
        if len(matches) == 1 and normalized[matches[0].start():].startswith(section):
            return f"{skill.path} already contains the proposed section."
        raise AgentNexusError(f"Cannot add the section: {skill.path} already contains that heading.")

    first_break = re.search(r"\r\n|\n|\r", before)
    newline = first_break.group() if first_break else "\n"
    separator = ""
    if before and not normalized.endswith("\n\n"):
        separator = newline if normalized.endswith("\n") else newline * 2
    tools.write_text(skill.path, before + separator + section.replace("\n", newline))
    return f"Added the usage section to {skill.path}."
