"""Import the same policy in a standalone teacher folder and a container."""
from pathlib import Path
import sys

try:
    from shared.kbridge_privacy import mask_user_text
except ModuleNotFoundError:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from shared.kbridge_privacy import mask_user_text
