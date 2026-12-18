import os
from pathlib import Path


def _load_backend_dotenv() -> None:
    """Populate unset environment variables from backend/.env if the file exists."""
    env_path = Path(__file__).resolve().parents[1] / '.env'
    if not env_path.is_file():
        return
    try:
        for raw_line in env_path.read_text(encoding='utf-8').splitlines():
            line = raw_line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, val = line.split('=', 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key:
                os.environ.setdefault(key, val)
    except Exception:
        pass


_load_backend_dotenv()
