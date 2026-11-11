"""Plan data: subtasks wired by capability tags, scheduled into waves.

A subtask declares what it `provides` and `requires` as abstract tags; the
scheduler matches requires against provides across the whole plan to build the
dependency edges, then topo-sorts into waves. This is leerie's soundest idea,
kept: the model proposes the decomposition, the program owns the graph.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class Subtask:
    id: str
    domain: str
    action: str
    summary: str
    provides: tuple[str, ...] = ()
    requires: tuple[str, ...] = ()
    files: tuple[str, ...] = ()
    band: str = "small"
    covers: tuple[int, ...] = ()  # indexes into Plan.checklist


@dataclass
class Plan:
    task: str
    subtasks: list[Subtask]
    waves: list[list[str]]
    plan_hash: str
    checklist: list[str] = field(default_factory=list)

    def to_json(self) -> dict:
        return {
            "task": self.task,
            "subtasks": [asdict(s) for s in self.subtasks],
            "waves": self.waves,
            "plan_hash": self.plan_hash,
            "checklist": self.checklist,
        }

    @staticmethod
    def from_json(data: dict) -> "Plan":
        subs = [Subtask(**{**s, "provides": tuple(s.get("provides", [])),
                           "requires": tuple(s.get("requires", [])),
                           "files": tuple(s.get("files", [])),
                           "covers": tuple(s.get("covers", []))})
                for s in data["subtasks"]]
        return Plan(task=data["task"], subtasks=subs, waves=data["waves"],
                    plan_hash=data["plan_hash"], checklist=list(data.get("checklist", [])))
