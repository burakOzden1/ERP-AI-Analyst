"""Consistency checks for the Power BI project files (no Power BI needed)."""

import json
import re
from pathlib import Path

import pytest

PBI = Path(__file__).resolve().parents[1] / "powerbi"
MODEL = PBI / "ERPAnalyst.SemanticModel" / "definition"
REPORT = PBI / "ERPAnalyst.Report" / "definition"
SQL = Path(__file__).resolve().parents[1] / "sql" / "03_views_powerbi.sql"


def _unquote(name: str) -> str:
    name = name.strip()
    return name[1:-1].replace("''", "'") if name.startswith("'") else name


def _model_objects() -> dict[str, dict[str, set[str]]]:
    """table -> {"measure": {...}, "column": {...}} parsed from the TMDL files."""
    objects: dict[str, dict[str, set[str]]] = {}
    for path in (MODEL / "tables").glob("*.tmdl"):
        text = path.read_text(encoding="utf-8")
        table = _unquote(re.search(r"^table (.+)$", text, re.M).group(1))
        objects[table] = {
            kind: {_unquote(m) for m in re.findall(rf"^\t{kind} ('(?:[^']|'')+'|[^\s=]+)", text, re.M)}
            for kind in ("measure", "column")
        }
    return objects


def _fields(node, aliases: dict[str, str] | None = None):
    """Yield (kind, table, property) for every Measure/Column reference in a visual.

    Filters refer to tables through aliases declared in a "From" list.
    """
    aliases = dict(aliases or {})
    if isinstance(node, dict):
        aliases.update({f["Name"]: f["Entity"] for f in node.get("From", [])})
        for kind in ("Measure", "Column"):
            if kind in node and "Property" in node[kind]:
                ref = node[kind]["Expression"]["SourceRef"]
                yield kind.lower(), ref.get("Entity") or aliases[ref["Source"]], node[kind]["Property"]
        for value in node.values():
            yield from _fields(value, aliases)
    elif isinstance(node, list):
        for value in node:
            yield from _fields(value, aliases)


@pytest.fixture(scope="module")
def model() -> dict[str, dict[str, set[str]]]:
    return _model_objects()


def test_every_visual_field_exists_in_the_model(model) -> None:
    visuals = list(REPORT.glob("pages/*/visuals/*/visual.json"))
    assert visuals
    for path in visuals:
        for kind, table, prop in _fields(json.loads(path.read_text(encoding="utf-8"))):
            assert table in model, f"{path.parent.name}: unknown table {table}"
            assert prop in model[table][kind], f"{path.parent.name}: unknown {kind} {table}[{prop}]"


def test_visual_folders_match_names_and_pages_are_listed() -> None:
    pages = json.loads((REPORT / "pages" / "pages.json").read_text(encoding="utf-8"))
    on_disk = {p.name for p in (REPORT / "pages").iterdir() if p.is_dir()}
    assert set(pages["pageOrder"]) == on_disk
    for path in REPORT.glob("pages/*/visuals/*/visual.json"):
        assert json.loads(path.read_text(encoding="utf-8"))["name"] == path.parent.name


def test_measure_names_are_unique(model) -> None:
    names = [m for t in model.values() for m in t["measure"]]
    assert len(names) == len(set(names))


def test_measures_do_not_share_a_name_with_a_column_of_their_table(model) -> None:
    """Desktop refuses to open the model otherwise (names are case-insensitive)."""
    for table, objects in model.items():
        clash = {m.lower() for m in objects["measure"]} & {c.lower() for c in objects["column"]}
        assert not clash, f"{table}: {clash}"


def test_dax_references_resolve(model) -> None:
    """Every [Measure] and 'Table'[Column] used in DAX exists."""
    measures = {m for t in model.values() for m in t["measure"]}
    for path in (MODEL / "tables").glob("*.tmdl"):
        # Drop M (Power Query) lines: their record syntax {[...]} is not DAX.
        text = "\n".join(
            line for line in path.read_text(encoding="utf-8").splitlines()
            if "Schema=" not in line and "Sql.Database" not in line and "sourceColumn:" not in line
        )
        for table, column in re.findall(r"('(?:[^']|'')+'|\b[A-Za-z]\w*)\[([^\]]+)\]", text):
            table = _unquote(table)
            if table in model:
                assert column in model[table]["column"], f"{path.name}: {table}[{column}]"
        for ref in re.findall(r"(?<![\w'\]])\[([^\]]+)\]", text):
            assert ref in measures, f"{path.name}: unknown measure [{ref}]"


def test_every_partition_reads_an_existing_view() -> None:
    """Import tables read a pbi view; calculated tables (DAX) are the only exception."""
    views = set(re.findall(r"VIEW pbi\.(\w+)", SQL.read_text(encoding="utf-8")))
    for path in (MODEL / "tables").glob("*.tmdl"):
        text = path.read_text(encoding="utf-8")
        if re.search(r"^\tpartition .+ = calculated$", text, re.M):
            continue
        used = re.findall(r'Item="(\w+)"', text)
        assert used and set(used) <= views, path.name


def test_relationships_point_to_existing_columns(model) -> None:
    text = (MODEL / "relationships.tmdl").read_text(encoding="utf-8")
    ends = re.findall(r"(?:from|to)Column: ('(?:[^']|'')+'|\w+)\.('(?:[^']|'')+'|\w+)", text)
    assert len(ends) == 18
    for table, column in ends:
        assert _unquote(column) in model[_unquote(table)]["column"]
