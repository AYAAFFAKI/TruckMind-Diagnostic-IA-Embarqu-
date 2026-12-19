"""TruckMind v6 — WSGI entry point."""
import sys
from pathlib import Path

MAIN_DIR = Path(__file__).resolve().parent
if str(MAIN_DIR) not in sys.path:
    sys.path.insert(0, str(MAIN_DIR))

from app import create_app

app = create_app()

if __name__ == "__main__":
    import os
    host = os.environ.get("TRUCKMIND_HOST", "0.0.0.0")
    port = int(os.environ.get("TRUCKMIND_PORT", 5000))
    app.run(host=host, port=port, debug=False)
