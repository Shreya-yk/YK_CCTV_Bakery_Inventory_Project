import os
import sys
import tempfile
from pathlib import Path

# Isolated data dir and no real model for the test run. Must be set before app import.
_tmp = tempfile.mkdtemp(prefix="bakery_test_")
os.environ["BAKERY_DATA_DIR"] = _tmp
os.environ["BAKERY_MODEL_PATH"] = str(Path(_tmp) / "no_model.pt")
os.environ["BAKERY_PRODUCT_MAP"] = str(Path(_tmp) / "no_map.json")
os.environ["BAKERY_FRONTEND_DIST"] = str(Path(_tmp) / "no_dist")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
