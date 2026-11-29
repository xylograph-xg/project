"""Read panel configuration using the host's path rules."""
import json
from core.api import catalog__load_config, paths__workspace_root, paths__WorkspacePath as Path


def panel_config(root):
    path = Path(root) / "config/first_round.json"
    if not path.is_file():
        return {}
    if path.resolve() == (paths__workspace_root() / "config/first_round.json").resolve():
        return catalog__load_config(path)
    # Other configured projects may provide only the fields displayed by the panel.
    try:
        config = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    if config.get("catalog_path"):
        config["catalog_path"] = str((path.parent / Path(config["catalog_path"]).expanduser()).resolve())
    return config
