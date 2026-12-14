"""Expose the executable registry in the global marketplace."""
from .engine import AGENTS, OUTPUT


def market_entry(skill: dict, *, details: bool = False) -> dict:
    schema = skill["schema"]
    entry = {
        "id": skill["id"], "name": skill["title"], "kind": "Skill", "source": "quality",
        "description": skill["description"], "category": AGENTS[skill["agent"]],
        "version": skill["version"], "calls": None,
        "params": [{"name": name, "type": field.get("type", ""),
                    "required": name in schema.get("required", []), "desc": field.get("description", "")}
                   for name, field in schema["properties"].items()],
    }
    if details:
        entry.update(prompt=skill["guide"], contract={
            "tool": skill["tool"], "input": schema, "output": OUTPUT, "examples": skill["examples"],
        })
    return entry
