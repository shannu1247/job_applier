import os

# Tests must never read the developer's real .env secrets by accident.
os.environ.setdefault("ENVIRONMENT", "test")
