#!/usr/bin/env python3
"""Import the configured native client before loading a model (Python >=3.8)."""
import importlib.util
from pathlib import Path
import sys


def load_client(path):
    path = Path(path).absolute()
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location("robolab_libero_client_check", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    if not callable(getattr(module, "Args", None)) or not callable(getattr(module, "eval_libero", None)):
        raise RuntimeError("客户端需要提供 Args 和 eval_libero")
    return module


def main():
    load_client(sys.argv[1])
    print("LIBERO client ready; Python: " + sys.executable, flush=True)


if __name__ == "__main__":
    main()
