"""Compatibility entry for already installed TaskPanel applications."""
if __name__ == "__main__":
    import os
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    env = dict(os.environ, PAPER_WORKSPACE_ROOT=str(root))
    paths = [str(root / "infrastructure/bootstrap"), str(root)]
    if env.get("PYTHONPATH"):
        paths.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(paths)
    python = root / "infrastructure/environments/web/bin/python"
    os.execve(python, [str(python), "-m", "desktop_widget.snapshot"], env)
