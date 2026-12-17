"""Resolve an offline goal into authorized, dependency-ordered agent tasks."""

from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from hashlib import sha256
import json

from pydantic import TypeAdapter, ValidationError

from agentnexus.agents.registry import AgentRegistry
from agentnexus.domain.errors import AgentNexusError
from agentnexus.domain.models import Identifier, Permission, REVIEWER_PERMISSIONS, WorkflowPlan, WorkflowTask
from agentnexus.harness.tools import ToolGateway
from agentnexus.orchestration.recipe import EditSpec, ReviewSpec, SkillEditSpec, VerifySpec, WorkflowRecipe, WorkflowStep
from agentnexus.orchestration.skills import ReadmeSectionSkill, append_section, load_skill
from agentnexus.workspace.git import GitWorkspace, STATE_DIRECTORY
from agentnexus.workspace.yaml import read_yaml


WORKFLOWS_DIRECTORY = f"{STATE_DIRECTORY}/workflows"
WORKFLOW_ID = TypeAdapter(Identifier)


@dataclass(frozen=True)
class AgentStage:
    spec: EditSpec | SkillEditSpec | ReviewSpec
    tools: ToolGateway
    skill: ReadmeSectionSkill | None = None

    def execute(self) -> str:
        if isinstance(self.spec, EditSpec):
            return _edit_file(self.spec, self.tools)
        if isinstance(self.spec, SkillEditSpec):
            assert self.skill is not None
            return append_section(self.skill, self.spec.content, self.tools)
        for check in self.spec.checks:
            if check.contains not in self.tools.read_text(check.path):
                raise AgentNexusError(f"Review check failed in '{check.path}'. Expected: {check.contains!r}.")
        paths = ", ".join(dict.fromkeys(check.path for check in self.spec.checks))
        return self.tools.report(f"Verified {len(self.spec.checks)} review check(s) in {paths}.")


@dataclass(frozen=True)
class PlannedWorkflow:
    plan: WorkflowPlan
    stages: tuple[AgentStage | VerifySpec, ...]


def load_workflow(
    workspace: GitWorkspace,
    goal: str,
    workflow_id: str | None,
    *,
    has_test_command: bool,
) -> PlannedWorkflow | None:
    recipe = _select_recipe(workspace, goal, workflow_id)
    if recipe is None:
        return None
    registry = AgentRegistry(workspace)
    registry.require(recipe.orchestrator, Permission.read, Permission.report)

    tasks = []
    stages: list[AgentStage | VerifySpec] = []
    skills: dict[str, ReadmeSectionSkill] = {}
    for step in _ordered_steps(recipe, has_test_command):
        writable_paths = []
        skill = None
        task_kind = step.kind
        if isinstance(step, VerifySpec):
            actor = "harness"
            stages.append(step)
        else:
            actor = step.agent
            if isinstance(step, (EditSpec, SkillEditSpec)):
                manifest = registry.require(actor, Permission.read, Permission.write)
                if isinstance(step, SkillEditSpec):
                    if step.skill not in manifest.skills:
                        raise AgentNexusError(f"Agent '{actor}' is not assigned skill '{step.skill}'.")
                    if step.skill not in skills:
                        skills[step.skill] = load_skill(workspace, step.skill)
                    skill = skills[step.skill]
                    path = skill.path
                    task_kind = "edit"
                else:
                    path = step.path
                if path not in step.writable_paths:
                    raise AgentNexusError(f"Edit '{step.id}' targets a file outside its assigned paths.")
                writable_paths = step.writable_paths
                permissions = manifest.permissions
            else:
                manifest = registry.require(actor, Permission.read, Permission.report)
                permissions = manifest.permissions & REVIEWER_PERMISSIONS
            tools = ToolGateway(workspace, actor, permissions=permissions, writable_paths=tuple(writable_paths))
            stages.append(AgentStage(step, tools, skill))
        tasks.append(WorkflowTask(
            id=step.id, actor=actor, kind=task_kind, depends_on=step.depends_on, writable_paths=writable_paths,
            skill=skill.id if skill is not None else None,
        ))

    recipe_data = recipe.model_dump_json()
    if skills:
        recipe_data += "\n" + json.dumps({key: skill.model_dump() for key, skill in skills.items()}, sort_keys=True)
    digest = sha256(recipe_data.encode("utf-8")).hexdigest()
    plan = WorkflowPlan(id=recipe.id, orchestrator=recipe.orchestrator, tasks=tasks, recipe_digest=digest)
    return PlannedWorkflow(plan=plan, stages=tuple(stages))


def _select_recipe(workspace: GitWorkspace, goal: str, workflow_id: str | None) -> WorkflowRecipe | None:
    if workflow_id is not None:
        try:
            WORKFLOW_ID.validate_python(workflow_id)
        except ValidationError as exc:
            raise AgentNexusError(f"Invalid workflow id '{workflow_id}'.") from exc
        try:
            return _read_recipe(workspace, workflow_id)
        except FileNotFoundError as exc:
            raise AgentNexusError(f"Unknown workflow '{workflow_id}'.") from exc

    wanted = _normalize_goal(goal)
    matches = [recipe for recipe in list_workflows(workspace)
               if wanted and any(wanted == _normalize_goal(alias) for alias in recipe.goals)]
    if len(matches) > 1:
        names = ", ".join(recipe.id for recipe in matches)
        raise AgentNexusError(f"Goal matches multiple workflows ({names}). Choose one with --workflow.")
    return matches[0] if matches else None


def list_workflows(workspace: GitWorkspace) -> list[WorkflowRecipe]:
    directory = workspace.managed_path(WORKFLOWS_DIRECTORY)
    if directory.exists() and not directory.is_dir():
        raise AgentNexusError(f"Expected a workflow directory at {directory}.")
    return [_read_recipe(workspace, entry.stem) for entry in sorted(directory.glob("*.yaml"))]


def _read_recipe(workspace: GitWorkspace, workflow_id: str) -> WorkflowRecipe:
    path = workspace.managed_path(f"{WORKFLOWS_DIRECTORY}/{workflow_id}.yaml")
    recipe = read_yaml(path, WorkflowRecipe)
    if recipe.id != workflow_id:
        raise AgentNexusError(f"Workflow id '{recipe.id}' must match filename '{path.name}'.")
    return recipe


def _normalize_goal(goal: str) -> str:
    return " ".join(goal.casefold().split())


def _ordered_steps(recipe: WorkflowRecipe, has_test_command: bool) -> list[WorkflowStep]:
    by_id = {step.id: step for step in recipe.steps}
    if len(by_id) != len(recipe.steps):
        raise AgentNexusError(f"Workflow '{recipe.id}' has duplicate task ids.")
    for step in recipe.steps:
        missing = set(step.depends_on) - by_id.keys()
        if missing:
            raise AgentNexusError(f"Task '{step.id}' has unknown dependencies: {', '.join(sorted(missing))}.")
    try:
        order = TopologicalSorter({step.id: step.depends_on for step in recipe.steps}).static_order()
        steps = [by_id[step_id] for step_id in order]
    except CycleError as exc:
        raise AgentNexusError(f"Workflow '{recipe.id}' has a dependency cycle.") from exc

    verified = False
    reviewing = False
    for step in steps:
        if isinstance(step, ReviewSpec):
            reviewing = True
        elif reviewing or verified:
            raise AgentNexusError("Workflow edits must precede test verification and review, with at most one test task.")
        elif isinstance(step, VerifySpec):
            if not has_test_command:
                raise AgentNexusError("This workflow needs a test command in .agentnexus/config.toml.")
            verified = True
    return steps


def _edit_file(step: EditSpec, tools: ToolGateway) -> str:
    try:
        before = tools.read_text(step.path)
    except FileNotFoundError as exc:
        if step.replace is not None:
            raise AgentNexusError(f"Cannot apply '{step.id}': '{step.path}' is missing.") from exc
        tools.write_text(step.path, step.content)
        return f"Created {step.path}."

    if step.replace is None:
        if before == step.content:
            return f"{step.path} already contains the proposed file."
        raise AgentNexusError(f"Cannot create '{step.path}': it already contains other work.")
    if before.count(step.content) == 1 and step.replace not in before.replace(step.content, "", 1):
        return f"{step.path} already contains the proposed edit."
    if before.count(step.replace) != 1 or step.content in before:
        raise AgentNexusError(f"Cannot apply '{step.id}': '{step.path}' does not have a unique matching block.")
    tools.write_text(step.path, before.replace(step.replace, step.content, 1))
    return f"Updated {step.path}."
