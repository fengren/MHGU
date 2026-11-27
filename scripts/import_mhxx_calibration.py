"""Extract calibration tables from the pinned mhxx-rng notebook without executing it."""

import argparse
import ast
import json
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "pc" / "data"


def extract(notebook: dict) -> dict:
    functions = {}
    for cell in notebook["cells"]:
        if cell["cell_type"] == "code":
            functions.update({node.name: node for node in ast.parse("".join(cell["source"])).body
                              if isinstance(node, ast.FunctionDef)})

    def literals(function, *names):
        return {node.targets[0].id: ast.literal_eval(node.value) for node in functions[function].body
                if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id in names}

    languages = [literals("set_" + lang, "skill")["skill"] for lang in ("zh", "en", "ja")]
    skills = [[name.strip() for name in names] for names in zip(*languages, strict=True)]
    skills[44][1] = "Reload Spd"  # Typo in the English list.
    kinds = {}
    for name, color in (("weathered", "blue"), ("timeworn", "red"),
                        ("shining", "yellow"), ("mystery", "white")):
        table = literals("set_" + color, "skill1", "sp1", "skill2", "sp2", "slotvalue", "th")
        kinds[name] = {
            "first": [[skill, *bounds] for skill, bounds in zip(table["skill1"], table["sp1"], strict=True)],
            "second": [[skill, maximum] for skill, (_, maximum) in
                       zip(table["skill2"], table["sp2"], strict=True)],
            "slots": table["slotvalue"], "second_threshold": table["th"],
        }
    return {"skills": skills, "kinds": kinds}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("notebook", type=Path)
    args = parser.parse_args()
    tables = extract(json.loads(args.notebook.read_text(encoding="utf-8")))
    skills = ",\n".join("    " + json.dumps(skill, ensure_ascii=False) for skill in tables["skills"])
    kinds = ",\n".join("    " + json.dumps(name) + ": " + json.dumps(table)
                       for name, table in tables["kinds"].items())
    (DATA / "mhxx-calibration.json").write_text(
        '{\n  "skills": [\n' + skills + '\n  ],\n  "kinds": {\n' + kinds + '\n  }\n}\n', encoding="utf-8",
    )


if __name__ == "__main__":
    main()
