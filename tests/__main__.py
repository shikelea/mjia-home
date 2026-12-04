# SPDX-License-Identifier: GPL-3.0-or-later
"""Run GUI regression scripts in separate processes.

Most suites create a QApplication at module import time, so collecting them
together in one pytest process violates Qt's single-application constraint.
"""

from __future__ import annotations

import subprocess
import sys
import os
import tempfile
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    # Scratch regressions kept locally use the `_tmp_` prefix.  They are not
    # part of the maintained suite and can encode obsolete expectations.
    suites = sorted(path.stem for path in Path(__file__).parent.glob("*_test.py")
                    if not path.stem.startswith("_tmp_"))
    failures: list[tuple[str, int]] = []
    for suite in suites:
        print(f"\n=== {suite} ===", flush=True)
        try:
            with tempfile.TemporaryDirectory(prefix="mihome-suite-") as isolated:
                env = dict(os.environ, MIHOME_DATA_DIR=isolated,
                           MIHOME_AUTH_PATH=str(Path(isolated) / "auth.json"),
                           MIHOME_OFFLINE="1")
                result = subprocess.run(
                    [sys.executable, "-X", "utf8", "-m", f"tests.{suite}"],
                    cwd=root, check=False, env=env, timeout=180)
        except subprocess.TimeoutExpired:
            failures.append((suite, -1))
            print(f"TIMEOUT: {suite} (180s)", flush=True)
            continue
        if result.returncode:
            failures.append((suite, result.returncode))

    passed = len(suites) - len(failures)
    if failures:
        print(f"\nREGRESSION SCRIPTS: {passed}/{len(suites)} passed", flush=True)
        for suite, returncode in failures:
            print(f"FAILED: tests.{suite} (exit {returncode})", file=sys.stderr)
        return 1

    print(f"\nALL REGRESSION SCRIPTS PASSED ({passed})", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
