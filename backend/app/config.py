"""Runtime configuration, read from environment variables.

Every value has a safe default so the server starts without extra setup. The
detection model is never bundled: point BAKERY_MODEL_PATH at trained weights.

BAKERY_TEST_MODE=1 starts an isolated POC test environment: its own database and
image folder (data/poc_test by default), historical business dates, repeated
analysis of the same photo. It is a server setting; no request can switch it on.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _path(name: str, default: Path) -> Path:
    value = os.environ.get(name)
    return Path(value).expanduser().resolve() if value else default


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def _flag(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    return default if value is None else value.strip().lower() in ("1", "true", "yes", "on")


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    model_path: Path
    product_map_path: Path
    frontend_dist: Path
    # Detection thresholds
    detect_confidence: float
    low_confidence: float
    # Image quality gates
    min_width: int
    min_height: int
    blur_threshold: float
    dark_threshold: float
    bright_threshold: float
    near_duplicate_distance: int
    max_upload_bytes: int
    # Development POC: allow file uploads in addition to camera capture
    allow_upload: bool
    store_id: str
    cabinet_id: str
    operator_name: str
    # Business dates are calculated in the store's timezone; timestamps are stored in UTC.
    timezone: str
    # Isolated POC test environment (server-controlled)
    test_mode: bool
    # Model testing: the logo clears today's audit so new photos can be tried (BAKERY_ALLOW_RESET=0 to disable)
    allow_reset: bool

    @property
    def environment(self) -> str:
        return "test" if self.test_mode else "production"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "bakery_inventory.sqlite3"

    @property
    def image_dir(self) -> Path:
        return self.data_dir / "images"


def load_settings() -> Settings:
    test_mode = _flag("BAKERY_TEST_MODE")
    data_dir = _path("BAKERY_DATA_DIR", PROJECT_ROOT / "data" / ("poc_test" if test_mode else ""))
    return Settings(
        data_dir=data_dir,
        model_path=_path("BAKERY_MODEL_PATH", PROJECT_ROOT / "models" / "bakery.pt"),
        product_map_path=_path("BAKERY_PRODUCT_MAP", PROJECT_ROOT / "config" / "product_map.json"),
        frontend_dist=_path("BAKERY_FRONTEND_DIST", PROJECT_ROOT / "frontend" / "dist"),
        detect_confidence=_float("BAKERY_DETECT_CONFIDENCE", 0.35),
        low_confidence=_float("BAKERY_LOW_CONFIDENCE", 0.55),
        min_width=_int("BAKERY_MIN_WIDTH", 640),
        min_height=_int("BAKERY_MIN_HEIGHT", 480),
        blur_threshold=_float("BAKERY_BLUR_THRESHOLD", 60.0),
        dark_threshold=_float("BAKERY_DARK_THRESHOLD", 35.0),
        bright_threshold=_float("BAKERY_BRIGHT_THRESHOLD", 235.0),
        near_duplicate_distance=_int("BAKERY_NEAR_DUPLICATE_DISTANCE", 3),
        max_upload_bytes=_int("BAKERY_MAX_UPLOAD_MB", 15) * 1024 * 1024,
        allow_upload=os.environ.get("BAKERY_ALLOW_UPLOAD", "1") not in ("0", "false", "False"),
        store_id=os.environ.get("BAKERY_STORE_ID", "ST001"),
        cabinet_id=os.environ.get("BAKERY_CABINET_ID", "CAB1"),
        operator_name=os.environ.get("BAKERY_OPERATOR_NAME", "Store Operator"),
        timezone=os.environ.get("BAKERY_TIMEZONE", "Asia/Kolkata"),
        test_mode=test_mode,
        allow_reset=_flag("BAKERY_ALLOW_RESET", True),
    )


settings = load_settings()
