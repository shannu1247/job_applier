import os

# Tests never use the developer's real database or secrets. Env vars beat .env.
os.environ["ENVIRONMENT"] = "test"
os.environ["JWT_SECRET"] = "test-secret-" + "x" * 40
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://jobapplier:jobapplier@127.0.0.1:5432/jobapplier_test",
)

# Uploaded files go to a throwaway folder, never the real storage/.
import tempfile  # noqa: E402

os.environ["STORAGE_DIR"] = tempfile.mkdtemp(prefix="jobapplier-test-storage-")
