"""Fast offline architecture gates. Run before GUI scripts or artifact builds."""

import ast
from pathlib import Path
import sys
import re

ROOT = Path(__file__).resolve().parents[1]


def main():
    errors = []
    count = 0
    for folder in ("app", "tests", "tools"):
        for path in (ROOT / folder).rglob("*.py"):
            count += 1
            try:
                tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
            except SyntaxError as exc:
                errors.append(str(exc))
                continue
            if folder != "app":
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    modules = [node.module or ""]
                else:
                    continue
                for module in modules:
                    if module.split(".")[0] == "mijiaAPI" and path != ROOT / "app/core/service.py":
                        errors.append(f"{path}:{node.lineno}: upstream import outside service adapter")
                    if path.is_relative_to(ROOT / "app/core") and module.startswith(("app.ui", "app.qmlbridge")):
                        errors.append(f"{path}:{node.lineno}: core depends on a frontend")
                    if module == "run":
                        errors.append(f"{path}:{node.lineno}: frontend imports executable entrypoint")
    package_version = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(encoding="utf-8"), re.M).group(1)
    version = next(node.value.value for node in ast.parse((ROOT / "app/__init__.py").read_text(encoding="utf-8")).body
                   if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__version__" for t in node.targets))
    if package_version != version:
        errors.append("package version differs from app.__version__")
    for text in errors:
        print(text, file=sys.stderr)
    print(f"Architecture/syntax gates: {count} Python files, {len(errors)} errors")
    return bool(errors)


if __name__ == "__main__":
    raise SystemExit(main())
