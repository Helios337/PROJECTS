import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="desk-test-"))
os.environ["DB_PATH"] = str(_TMP / "test.db")
os.environ["EMBEDDER"] = "hash"
os.environ["RATE_LIMIT"] = "0"
os.environ["OPENROUTER_API_KEY"] = ""
