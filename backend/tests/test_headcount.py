"""Head-count mode: many model classes -> one product, container suppression, wildcard sales."""
import json
import sqlite3
from datetime import date

from app import sales
from app.db import SCHEMA
from app.detector import Detection, load_product_map, suppress_containers


def test_group_maps_many_classes_to_one_product():
    config = {"only_mapped": True, "groups": [
        {"product_id": "BAKERY-ITEMS", "name": "Bakery Items", "classes": ["bread", "muffin", "donut"]}]}
    products = load_product_map(["person", "bread", "muffin", "donut", "chair"], config)
    assert [p.model_class for p in products] == ["bread", "muffin", "donut"]
    assert {p.product_id for p in products} == {"BAKERY-ITEMS"}


def test_container_boxes_are_dropped():
    items = [Detection("X", 0.5, 10 + i * 30, 10, 35 + i * 30, 35) for i in range(3)]
    tray = Detection("X", 0.4, 0, 0, 200, 100)
    lone_overlap = Detection("X", 0.3, 12, 12, 36, 36)  # overlaps one item only: kept
    kept = suppress_containers(items + [tray, lone_overlap])
    assert tray not in kept and len(kept) == 4


def test_wildcard_sales_aggregate_per_transaction():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.execute("INSERT INTO products (product_id, name, aliases, created_at) VALUES (?,?,?,?)",
                 ("BAKERY-ITEMS", "Bakery Items", json.dumps(["*"]), "now"))
    d = date.today().isoformat()
    csv = (f"transaction_id,timestamp,product_name,quantity\n"
           f"T1,{d} 09:00,Croissant,2\nT1,{d} 09:00,Muffin,1\nT2,{d} 10:00,Donut,3\n").encode()
    lines = sales.parse(conn, csv, "ST001", d)
    assert sorted((l.transaction_id, l.product_id, l.quantity) for l in lines) == [
        ("T1", "BAKERY-ITEMS", 3), ("T2", "BAKERY-ITEMS", 3)]
    dup = (f"transaction_id,timestamp,product_name,quantity\n"
           f"T9,{d} 09:00,Croissant,2\nT9,{d} 09:00,Croissant,1\n").encode()
    try:
        sales.parse(conn, dup, "ST001", d)
        raise AssertionError("duplicate line accepted")
    except sales.SalesRejected as exc:
        assert "duplicate" in exc.errors[0]


def test_clean_up_counts_each_item_once():
    from pathlib import Path
    from app.detector import DetectConfig, clean_detections
    cfg = DetectConfig(Path("x"), 0.1, 0.25, suppress_containers=True, merge_overlap=0.8,
                       max_box_fraction=0.15, ignore_edge=True)
    W, H = 1000, 800
    bun = Detection("B", 0.55, 100, 100, 220, 200)
    same_bun = Detection("B", 0.20, 110, 105, 215, 195)        # second, tighter box on the same bun
    neighbour = Detection("B", 0.60, 180, 110, 300, 210)       # packed next to it, overlapping: a real item
    tray = Detection("B", 0.32, 90, 90, 320, 230)              # group box around both buns
    whole_shelf = Detection("B", 0.30, 0, 300, 900, 600)       # too large to be one item
    cut_off = Detection("B", 0.40, 970, 400, 1000, 460)        # outside the cabinet, at the photo border
    kept = clean_detections([bun, same_bun, neighbour, tray, whole_shelf, cut_off], W, H, cfg)
    assert sorted(kept, key=lambda d: d.x1) == [bun, neighbour]
