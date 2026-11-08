"""Minimal pytest-compatible runner (no pytest needed). Supports plain `test_*` functions, the
`tmp_path` fixture and `pytest.raises` via tests/_compat.py. With pytest installed, run
`pytest tests` instead; the tests are the same.

    <python> -I scripts/run_tests.py [-k substring]
"""
import importlib.util
import inspect
import os
import shutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP_BASE = ROOT / ".test_tmp"          # on the project drive, never the system temp


def main():
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "tests"))
    tempfile.tempdir = str(TMP_BASE)    # anything using tempfile in tests stays off C:
    TMP_BASE.mkdir(exist_ok=True)
    k = sys.argv[sys.argv.index("-k") + 1] if "-k" in sys.argv else ""
    passed, failed = 0, []
    t0 = time.perf_counter()
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        spec = importlib.util.spec_from_file_location(path.stem, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        for name, fn in sorted(vars(mod).items()):
            if not name.startswith("test_") or not callable(fn) or (k and k not in f"{path.stem}::{name}"):
                continue
            kwargs = {}
            tmp = None
            if "tmp_path" in inspect.signature(fn).parameters:
                tmp = Path(tempfile.mkdtemp(prefix=name[:30] + "-", dir=TMP_BASE))
                kwargs["tmp_path"] = tmp
            try:
                fn(**kwargs)
                passed += 1
            except Exception:
                failed.append((f"{path.stem}::{name}", traceback.format_exc()))
            finally:
                if tmp is not None:
                    shutil.rmtree(tmp, ignore_errors=True)
    for name, tb in failed:
        print(f"FAIL {name}\n{tb}")
    print(f"{passed} passed, {len(failed)} failed in {time.perf_counter() - t0:.1f}s")
    shutil.rmtree(TMP_BASE, ignore_errors=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
