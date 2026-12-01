"""Build a Windows workbench ZIP without local data, Python or firmware binaries."""

import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
WORKBENCH_FILES = (
    "start-windows.cmd",
    "requirements.txt",
    "README.md",
    "CHANGELOG.md",
    ".agents/skills/mhgu-control/SKILL.md",
    ".agents/skills/mhgu-control/agents/openai.yaml",
    "docs/windows-workbench.md",
    "docs/mhxx-route.md",
    "docs/controller-development.md",
    "docs/gameplay-guide.md",
    "docs/images/ingame-checklist.svg",
    "docs/images/workbench-start.webp",
    "docs/images/workbench-record.webp",
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "mhgu-workbench-windows.zip")
    args = parser.parse_args()
    files = {ROOT / name for name in WORKBENCH_FILES}
    for pattern in ("pc/*.py", "pc/data/*", "pc/web/*"):
        files.update(path for path in ROOT.glob(pattern) if path.is_file() and not path.name.startswith("."))

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(args.output, "w", compression=ZIP_DEFLATED) as archive:
        for path in sorted(files):
            name = (Path("mhgu-workbench") / path.relative_to(ROOT)).as_posix()
            if path.suffix == ".cmd":
                script = path.read_bytes().replace(b"\r\n", b"\n")
                archive.writestr(name, script.replace(b"\n", b"\r\n"))
            else:
                archive.write(path, name)
    print(args.output.resolve())


if __name__ == "__main__":
    main()
