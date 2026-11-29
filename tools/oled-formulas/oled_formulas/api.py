"""Public entry points for existing formula controls and the registered owner."""
from .formula_only import control_pilot, enabled, run

from .owner import client_directory, status as owner_status
from .display_equations import OUTPUT
from .scope import oled_candidate

__all__ = ['control_pilot', 'enabled', 'run', 'oled_candidate', 'owner_status', 'desktop_queue_directory']


def desktop_queue_directory(material_folder):
    """Shared slot namespace for the configured desktop formula queue."""
    from pathlib import Path
    return client_directory(Path(material_folder)/OUTPUT)
