"""Make the integration's pure-Python modules importable without Home Assistant.

The package __init__ imports Home Assistant; register an empty package object
instead so protocol.py and schedule.py can be imported on their own.
"""

from pathlib import Path
import sys
import types

PACKAGE_DIR = Path(__file__).parents[1] / "custom_components" / "flamco_logotronic"

if "flamco_logotronic" not in sys.modules:
    package = types.ModuleType("flamco_logotronic")
    package.__path__ = [str(PACKAGE_DIR)]
    sys.modules["flamco_logotronic"] = package
