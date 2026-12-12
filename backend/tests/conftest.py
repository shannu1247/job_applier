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

# Gmail (Phase 8): fake client credentials and a throwaway encryption key. Google itself
# is always mocked in tests; nothing here can reach a real account.
os.environ["GOOGLE_CLIENT_ID"] = "test-client.apps.googleusercontent.com"
os.environ["GOOGLE_CLIENT_SECRET"] = "test-client-secret"
os.environ["GOOGLE_REDIRECT_URI"] = "http://localhost:8000/api/v1/integrations/google/callback"
os.environ["FRONTEND_URL"] = "http://localhost:5173"
os.environ["TOKEN_ENCRYPTION_KEY"] = "kS0n3m5xqXJ0bXo0YmZ0b2tlbi1rZXktZm9yLXRlc3Q="
os.environ["RATE_LIMIT_ENABLED"] = "false"  # rate-limit tests switch it on with a fake store
