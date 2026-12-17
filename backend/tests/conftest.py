import os
import tempfile
import uuid
from pathlib import Path

db_path = Path(tempfile.gettempdir()) / f"dealmind_{uuid.uuid4().hex}.db"
os.environ["DATABASE_URL"] = "sqlite:///" + db_path.as_posix()
os.environ["HINDSIGHT_BASE_URL"] = ""
os.environ["QDRANT_URL"] = ""
os.environ["LLM_API_KEY"] = ""
os.environ["LLM_BASE_URL"] = ""
