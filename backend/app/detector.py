"""Inventory item detector.

Wraps an Ultralytics model (YOLO, or YOLOE open-vocabulary) configured by
config/product_map.json. The detector counts items from the image alone: it is
never given the opening count, expected quantity or sales, so closing counts
are independent.

If the weights are missing or fail to load, the detector reports itself as
unavailable and analysis is refused. No counts are ever invented.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from .config import PROJECT_ROOT, settings

log = logging.getLogger("bakery.detector")


@dataclass
class ProductDef:
    product_id: str
    name: str
    model_class: str
    aliases: list[str] = field(default_factory=list)


@dataclass
class Detection:
    product_id: str
    confidence: float
    x1: float
    y1: float
    x2: float
    y2: float

    def as_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


@dataclass
class DetectConfig:
    """Inference options from the product map; defaults come from settings."""
    model_path: Path
    confidence: float
    low_confidence: float
    imgsz: int | None = None
    agnostic_nms: bool = False
    suppress_containers: bool = False
    # Head-count clean-up (see clean_detections)
    merge_overlap: float | None = None      # merge boxes that overlap this much (share of the smaller box)
    max_box_fraction: float | None = None   # ignore boxes larger than this share of the image (whole trays)
    ignore_edge: bool = False               # ignore items cut off by the photo border
    max_det: int = 300


def _slug(name: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", name.upper()).strip("_") or "PRODUCT"


def read_config(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def detect_config(config: dict[str, Any]) -> DetectConfig:
    model_path = settings.model_path
    if "model" in config and "BAKERY_MODEL_PATH" not in os.environ:
        candidate = Path(config["model"])
        model_path = candidate if candidate.is_absolute() else (PROJECT_ROOT / candidate).resolve()
    return DetectConfig(
        model_path=model_path,
        confidence=float(config.get("detect_confidence", settings.detect_confidence)),
        low_confidence=float(config.get("low_confidence", settings.low_confidence)),
        imgsz=config.get("imgsz"),
        agnostic_nms=bool(config.get("agnostic_nms", False)),
        suppress_containers=bool(config.get("suppress_containers", False)),
        merge_overlap=float(config["merge_overlap"]) if config.get("merge_overlap") else None,
        max_box_fraction=float(config["max_box_fraction"]) if config.get("max_box_fraction") else None,
        ignore_edge=bool(config.get("ignore_edge", False)),
        max_det=int(config.get("max_det", 300)),
    )


def load_product_map(class_names: list[str], config: dict[str, Any]) -> list[ProductDef]:
    """Map model class names to products.

      "classes": {"croissant": {"product_id": "BK-CRS", "name": "Croissant", "aliases": [...]}}
          one model class -> one product
      "groups": [{"product_id": "BAKERY-ITEMS", "name": "Bakery Items", "classes": ["bread", "muffin", ...]}]
          many model classes -> one product (head count)
      "only_mapped": true   ignore classes not listed
      "ignore": ["person"]
    Without any mapping, each model class becomes a product named after it.
    """
    mapped: dict[str, dict] = dict(config.get("classes", {}))
    for group in config.get("groups", []):
        for cls in group.get("classes", []):
            mapped[cls] = {k: v for k, v in group.items() if k != "classes"}
    ignore = set(config.get("ignore", []))
    only_mapped = bool(config.get("only_mapped", False))
    available = set(class_names)
    missing = [c for c in mapped if c not in available]
    if missing:
        log.warning("Product map lists classes the model does not have: %s", ", ".join(missing[:10]))
    products: list[ProductDef] = []
    for cls in class_names:
        if cls in ignore or (only_mapped and cls not in mapped):
            continue
        entry = mapped.get(cls, {})
        products.append(ProductDef(
            product_id=entry.get("product_id") or _slug(cls),
            name=entry.get("name") or cls.replace("_", " ").strip().title(),
            model_class=cls,
            aliases=list(entry.get("aliases", [])),
        ))
    return products


def _area(d: Detection) -> float:
    return max(0.0, d.x2 - d.x1) * max(0.0, d.y2 - d.y1)


def _intersection(a: Detection, b: Detection) -> float:
    return max(0.0, min(a.x2, b.x2) - max(a.x1, b.x1)) * max(0.0, min(a.y2, b.y2) - max(a.y1, b.y1))


def suppress_containers(dets: list[Detection], inside: float = 0.8) -> list[Detection]:
    """Drop boxes that contain 2+ other detections (each at least 80% inside):
    those are trays, plates or groups labelled as food, not individual items.
    Checking containment, not just centres, keeps tightly packed items whose
    boxes overlap their neighbours."""
    return [d for d in dets
            if sum(_intersection(d, o) >= inside * _area(o) for o in dets if o is not d) < 2]


def merge_duplicates(dets: list[Detection], overlap: float) -> list[Detection]:
    """One item, one count: a box that overlaps an already kept box by `overlap`
    of the smaller box is the same item seen twice. The most confident box wins."""
    kept: list[Detection] = []
    for d in sorted(dets, key=lambda x: -x.confidence):
        if all(_intersection(d, k) < overlap * min(_area(d), _area(k)) for k in kept):
            kept.append(d)
    return kept


def clean_detections(dets: list[Detection], width: int, height: int, cfg: "DetectConfig") -> list[Detection]:
    """Head-count clean-up, in order: drop whole-tray boxes and items cut off at the
    photo border, drop containers, then merge duplicate boxes of the same item."""
    if cfg.max_box_fraction:
        dets = [d for d in dets if _area(d) <= cfg.max_box_fraction * width * height]
    if cfg.ignore_edge:
        m = 2
        dets = [d for d in dets if d.x1 > m and d.y1 > m and d.x2 < width - m and d.y2 < height - m]
    if cfg.suppress_containers:
        dets = suppress_containers(dets)
    if cfg.merge_overlap:
        dets = merge_duplicates(dets, cfg.merge_overlap)
    return dets


class Detector:
    def __init__(self) -> None:
        self.state = "not_loaded"  # not_loaded | loading | ready | unavailable
        self.error: str | None = None
        self.model: Any = None
        self.model_name = ""
        self.model_sha256 = ""
        self.class_names: list[str] = []
        self.products: list[ProductDef] = []
        self.config = detect_config({})
        self._by_class: dict[str, ProductDef] = {}
        self._lock = threading.Lock()

    @property
    def low_confidence(self) -> float:
        return self.config.low_confidence

    # -- lifecycle -----------------------------------------------------
    def load(self) -> None:
        with self._lock:
            self.state, self.error = "loading", None
            raw = read_config(settings.product_map_path)
            cfg = detect_config(raw)
            self.config = cfg
            path = cfg.model_path
            if not path.exists():
                self.state, self.error = "unavailable", "Model weights not found"
                log.warning("Detection model not found at %s", path)
                return
            try:
                from ultralytics import YOLO, YOLOE  # heavy import, deferred

                model = YOLOE(str(path)) if "yoloe" in path.name.lower() else YOLO(str(path))
                names = model.names
                class_names = [names[i] for i in sorted(names)] if isinstance(names, dict) else list(names)
                products = load_product_map(class_names, raw)
                if not products:
                    raise RuntimeError("Product map leaves no products to detect")
                self.model = model
                self.class_names = class_names
                self.products = products
                self._by_class = {p.model_class: p for p in products}
                self.model_name = path.name
                self.model_sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
                self.state = "ready"
                log.info("Detection model ready: %s (%d products, %d classes mapped)", path.name,
                         len({p.product_id for p in products}), len(products))
            except Exception as exc:  # pragma: no cover - depends on local weights
                self.model, self.state, self.error = None, "unavailable", f"Model failed to load: {exc}"
                log.exception("Detection model failed to load")

    @property
    def ready(self) -> bool:
        return self.state == "ready"

    def status(self) -> dict[str, Any]:
        return {"state": self.state, "error": self.error, "model": self.model_name or None,
                "products": len({p.product_id for p in self.products})}

    # -- inference -----------------------------------------------------
    def detect(self, image_bgr: np.ndarray) -> list[Detection]:
        if not self.ready:
            raise RuntimeError(self.error or "Model is not ready")
        cfg = self.config
        kwargs: dict[str, Any] = {"conf": cfg.confidence, "agnostic_nms": cfg.agnostic_nms,
                                  "max_det": cfg.max_det, "verbose": False}
        if cfg.imgsz:
            kwargs["imgsz"] = cfg.imgsz
        result = self.model.predict(image_bgr, **kwargs)[0]
        detections: list[Detection] = []
        boxes = result.boxes
        if boxes is None:
            return detections
        for xyxy, conf, cls in zip(boxes.xyxy.tolist(), boxes.conf.tolist(), boxes.cls.tolist()):
            product = self._by_class.get(self.class_names[int(cls)])
            if product is None:
                continue
            x1, y1, x2, y2 = xyxy
            detections.append(Detection(product.product_id, float(conf), x1, y1, x2, y2))
        height, width = image_bgr.shape[:2]
        return clean_detections(detections, width, height, cfg)


detector = Detector()
