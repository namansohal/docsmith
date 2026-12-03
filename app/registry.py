"""Central tool registry. Every tool module registers itself here with @tool(...).

The web UI builds its whole interface (tool grid, option forms) from this registry,
so adding a tool = writing one decorated function. Nothing else to wire up.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

CATEGORIES = [
    ("organize", "Organize"),
    ("optimize", "Optimize"),
    ("to_pdf", "Convert to PDF"),
    ("from_pdf", "Convert from PDF"),
    ("edit", "Edit"),
    ("security", "Security"),
]


@dataclass
class Ctx:
    """What a tool handler receives."""
    inputs: list[Path]            # uploaded main files, in the order the user arranged them
    opts: dict                    # option values (already type-converted)
    files: dict[str, Path]        # extra uploads from options of type "file"
    outdir: Path                  # write results here

    def out(self, name: str) -> Path:
        return self.outdir / name


@dataclass
class Tool:
    id: str
    name: str
    category: str
    desc: str
    handler: Callable[[Ctx], list[Path]]
    icon: str = "file"
    accept: list[str] = field(default_factory=lambda: [".pdf"])
    multi: bool = False           # all files go into ONE run (e.g. merge)
    min_files: int = 1
    max_files: int | None = None
    chain: bool = False           # 1 PDF in -> 1 PDF out; usable inside workflows
    options: list[dict] = field(default_factory=list)
    requires: list[str] = field(default_factory=list)   # external programs, see externals.py
    ui: str | None = None         # special UI: "organizer", "fields"
    premium: bool = False         # a feature iLovePDF keeps behind its paywall

    def meta(self, available: dict[str, bool]) -> dict:
        missing = [r for r in self.requires if not available.get(r)]
        return {
            "id": self.id, "name": self.name, "category": self.category, "desc": self.desc,
            "icon": self.icon, "accept": self.accept, "multi": self.multi,
            "min_files": self.min_files, "max_files": self.max_files, "chain": self.chain,
            "options": self.options, "ui": self.ui, "premium": self.premium,
            "requires": self.requires, "missing": missing,
        }


TOOLS: dict[str, Tool] = {}


def tool(id: str, name: str, category: str, desc: str, **kw):
    def deco(fn):
        TOOLS[id] = Tool(id=id, name=name, category=category, desc=desc, handler=fn, **kw)
        return fn
    return deco


# ---- option helpers (keep tool definitions short) ----
def opt(name, label, type="text", default=None, **kw):
    return {"name": name, "label": label, "type": type, "default": default, **kw}


def pages_opt(name="pages", label="Pages", default="all", help=None):
    return opt(name, label, "text", default,
               help=help or "e.g. 1-3, 5, 8-  ·  all  ·  odd  ·  even  ·  last")


def choice(name, label, choices, default=None, **kw):
    """choices: list of (value, label)"""
    return opt(name, label, "select", default if default is not None else choices[0][0],
               choices=[{"value": v, "label": l} for v, l in choices], **kw)
