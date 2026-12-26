# Yatrikart Inventory Tracker

Image-based bakery inventory counting and daily reconciliation (POC).

- `backend/` is FastAPI + SQLite (stdlib `sqlite3`) + an Ultralytics YOLO detector.
- `frontend/` is React + TypeScript + Tailwind CSS + Lucide, with Plotly for the one chart.

## Setup

```bash
# Backend
pip install -r backend/requirements.txt

# Frontend
cd frontend && npm install && npm run build
```

### 1. Detection model

`config/product_map.json` chooses the model and how its detections become products.

**Current setup: head count with a generic model.** The app uses Ultralytics
**YOLOE-11L prompt-free** (`models/yoloe-11l-seg-pf.pt`), a pretrained model
with about 4,500 object names. 54 bakery and food names (bread, croissant,
muffin, donut, cake, pie, pastry, …) are grouped into a single product,
**Bakery Items**, so the app counts *how many items* are in the cabinet.

How each photo is counted:

1. **Find items.** Detections labelled with any of the 60 food names count, at confidence 0.10 or higher.
   The model often uses unexpected names: buns come out as "moon cake", pizzas as
   "comfort food", and garlic bread as "lasagne". These names are in the list for that reason.
2. **Drop non-items.** Boxes larger than 15% of the photo (a whole shelf) are dropped,
   and so are items cut off at the photo border (outside the cabinet).
3. **Drop trays.** A box that contains two or more other items is a tray or a group, not an item.
4. **One item, one count.** When two boxes overlap by 80% or more of the smaller box,
   they are the same item, and only the more confident box is counted.

Detections below 0.25 confidence are still counted, but shown in amber and marked as uncertain.
Use **Request Correction** to fix any count the model gets wrong.

Results on the stored test photos, compared with a manual count:

| Photo | Before | Now | Manual count |
|---|---|---|---|
| Opening (samosas, puffs, sandwiches, buns, rolls, pizzas) | 35 | 46 | about 47 |
| Closing (puffs, buns, pizzas) | 3 | 8 | 8 |

All of these settings are in `config/product_map.json`: `merge_overlap`,
`max_box_fraction`, `ignore_edge`, `detect_confidence`, and the class list.
Tiled (zoomed) analysis was tested too. It was only slightly more accurate and
about 5 times slower, so it is not used.

The model does **not** reliably tell product types apart (croissants are often
labelled "donut" or "biscuit"), which is why it is used for head count only.
Each analysis takes about 10–30 s on a CPU.

For the best counts, photograph the cabinet front-on and close, with the items
not piled up. Keep printed packaging out of frame, because pictures of food can
be counted too.

**Per-product counts need a trained model.** Train a YOLO model on your own
cabinet photos, set `"model"` to its weights, and map each class with
`"classes"` (see `config/product_map.example.json`). No code changes are needed.

If the model is missing, the app shows **Model unavailable** and refuses to
analyse images. It never makes up counts.

### 2. Store and cabinet

There is no sign-in. The app runs as one built-in operator for a single store
and cabinet, which the header shows automatically. Set them with environment
variables (defaults shown):

```bash
BAKERY_STORE_ID=ST001  BAKERY_CABINET_ID=CAB1  BAKERY_OPERATOR_NAME="Store Operator"
```

Anyone who can open the app can approve adjustments and corrections and resolve
alerts. Every change is still timestamped and written to the audit log.

### Business date

The server decides the business date: the calendar date in `BAKERY_TIMEZONE`
(default `Asia/Kolkata`). Timestamps are stored in UTC. The browser's clock is
never used. An audit left open overnight reloads into the new day by itself.

- **Upload and Analyse Image** work on any open audit. They create no official record.
- **Confirm Inventory** and **stock adjustments** are official records. In
  production they are accepted only on the audit's own business date.
- Billing timestamps with an offset (for example `...Z`) are converted to store
  time before the date is checked.

### Clear today's audit (click the logo)

For model testing, there is still one audit per day. Click the **Yatrikart logo**,
then **Clear and Start Again**. This deletes today's photos, counts, adjustments,
sales, reconciliation and alerts, and the day starts empty, ready for new photos
and billing data. The same photos and CSV can be used again.

Other days are not affected, and the audit log keeps a record of each clear.
Turn the feature off with `BAKERY_ALLOW_RESET=0` before real store use.

### POC test mode

```bash
BAKERY_TEST_MODE=1 uvicorn app.main:app --port 8001   # from backend/
```

Test mode is a server setting, and no request can turn it on. It uses its own
database and images in `data/poc_test/` (or `BAKERY_DATA_DIR`). The header shows
**Test mode** and a date picker, so you can replay historical dates, analyse the
same photo repeatedly, import synthetic billing CSVs, and run complete
reconciliations. CSV exports are named `POC_TEST_…` and marked as test data.

Each database is stamped `production` or `test`. The server refuses to start
when the stamp does not match the mode, so test runs can never write to
operational records. Analysis still needs the real model.

### 3. Run

```bash
cd backend
uvicorn app.main:app --host 0.0.0.0 --port 8000     # serves frontend/dist too
```

To develop the frontend with hot reload, run `cd frontend && npm run dev`,
which proxies `/api` to port 8000.

The in-app camera needs a secure context: HTTPS or `localhost`. Over plain
HTTP on a LAN, phones use the native camera picker instead.

## Sales CSV format

The file needs a header row. Column names are not case-sensitive, and common
aliases are accepted.

| Column | Aliases |
|---|---|
| `transaction_id` | `bill_no`, `invoice_no`, `txn_id`, `receipt_no` |
| `timestamp` | `datetime`, `sold_at`, `bill_time` (ISO or `YYYY-MM-DD HH:MM`) |
| `product_id` **or** `product_name` | `sku`, `item_code` / `product`, `item` |
| `quantity` | `qty`, `units` |
| `store_id` (optional) | must match the session store |

A file is accepted whole or rejected whole. The import rejects a file when it has:

- an unknown product
- a quantity that is not a positive whole number
- a sale dated on a different business date
- the same transaction and product twice in one file, or a transaction already imported
- the same file imported twice

A CSV with only the header row is accepted as an explicit "no sales" record.

## Reconciliation rules

For each product:

- `expected = opening + approved additions − recorded sales − approved wastage`
- `difference = actual closing − expected`

Products are reconciled one by one, so a shortage in one product never cancels
out an excess in another.

| Status | Meaning |
|---|---|
| Matched | The difference is 0. |
| Shortage | The difference is below 0. |
| Excess | The difference is above 0. |
| Verification Required | The difference is not 0, and the count involved low-confidence detections, a pending correction, or a near-duplicate photo. |
| Incomplete | Some inputs are missing. Shown before reconciliation only. |

Reconciliation is refused until all of these hold. Missing inputs are never treated as zero.

- Opening inventory is confirmed.
- Closing inventory is confirmed.
- At least one sales import exists.
- No adjustments or corrections are pending.

## Integrity controls (backend)

- **Daily sessions:** one per store, cabinet and date. Timestamps come from the server, in UTC.
- **Original images:** stored untouched and named by SHA-256. Annotations are drawn on a copy.
- **Duplicate photos:** an exact copy (same SHA-256) is rejected. A near-duplicate (perceptual dHash) is accepted but flagged and raises an alert.
- **Image quality:** images that are too small, too dark, too bright or blurry are rejected with short messages.
- **Independent closing count:** the detector receives only the image, never the opening or expected counts.
- **Locked counts:** confirmed counts are locked by database triggers. Changes go through a correction request that a manager approves, and the original AI count is kept.
- **Adjustments:** each one needs a photo and an approval step. Adjustments are only allowed between the opening and closing counts.
- **Audit log:** every write is recorded in an append-only log, enforced by a trigger. Alerts keep their full history.
- **Store scoping:** the app only reads and writes the configured store's data.

## Tests

```bash
cd backend && python -m pytest tests -q
```

The tests use a scripted test double for the detector so that the counts are
known in advance. It exists only in `tests/`.

## Known limitations

- The image source (camera or upload) is reported by the client and cannot be proven. Set `BAKERY_ALLOW_UPLOAD=0` to hide uploads outside development.
- "Cabinet not fully visible" is not detected, because that needs a cabinet-boundary model.
- A sales import cannot be voided after it is accepted. A wrong file must be dealt with at the database level.
