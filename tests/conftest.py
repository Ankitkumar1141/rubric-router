import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# app.main creates a default app during import, before fixtures run.
os.environ["JUDGE_BACKEND"] = "heuristic"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
