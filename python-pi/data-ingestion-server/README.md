# PostgreSQL storage

Install the project's dependencies and set `POSTGRES_DSN` to a connection string
for an existing PostgreSQL database, such as
`postgresql://USER:PASSWORD@localhost:5432/home`. The server must be running.
On application startup, the service creates the `home_objects`, `groups`, `devices`,
and `envelopes` tables and the sensor lookup index if they do not already exist.
Initialization runs an ordered series of migration functions:
`migration_version_0` creates the sensor/device schema, and `migration_version_1`
adds libraries and documents. A `versions` table records each applied migration in its
`version` integer primary key; version 0 inserts its own record after creating
the initial schema. Already-recorded migrations are skipped. Schema changes and
version records commit together, or roll back together on failure. Existing
unversioned databases retain their tables/data and are recorded as version 0.
Missing configuration or database failures are surfaced as errors.

Deployment scripts install this directory as the `data_ingestion_server` Python
package. Run it with `python -m uvicorn data_ingestion_server.main:app`, using
`--host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips 127.0.0.1`
behind nginx. All routes have a native `/api` prefix; nginx and Vite forward it
unchanged. Do not set `--root-path /api`. Documentation is at `/api/docs` and
`/api/redoc`, the schema at `/api/openapi.json`, and health at `/api/`.
Generated image URLs include the native prefix. The service reads
`POSTGRES_DSN` from `/etc/website/data-ingestion.env`. Database provisioning is
manual; see the repository's deployment instructions.

All home-object, device, environment-sensor, and heartbeat routes now use
PostgreSQL exclusively. Writes are committed before the API responds. Existing
Response shapes are unchanged; all API URLs now start with `/api`:

- `/api/groups/` lists groups and creates one with a generated ID. A group has a
  `name` and a `points` array of `{x, y, z}` points (the home-object location
  type). `/api/groups/{id}` reads (`GET`), creates with that ID (`POST`), or
  deletes (`DELETE`) a group; `/api/groups/{id}/update` replaces any provided
  `name`/`points`. Missing groups return HTTP 404.
- `/api/devices/` lists devices; `/api/devices/{name}` reads or creates a device.
- Duplicate home-object names on creation or update return HTTP 422 with
  `detail: "Home object name already exists: <name>"`; other database errors
  are not suppressed.
- `DELETE /home-objects/{id}` permanently deletes one home object and returns
  HTTP 204 (404 if missing, 422 for an invalid UUID). In the same transaction it
  recursively deletes all descendants, including children shared with other
  parents, disconnects their provisioned devices, removes their tower layouts,
  and clears their IDs from surviving tower slots and parent child lists.
  Stored sensor history and reusable definitions are kept.
- `/api/devices/{name}/provision` updates the existing device, retaining its ID and
  creation date, and requires an existing home object.
- `/api/data-ingestion/` reads all sensor and heartbeat envelopes.
- `/api/data-ingestion/{mac_address}` reads environment-sensor envelopes only,
  filtering by server recording time (not sensor source time). The inclusive
  `min_hours_ago` / `max_hours_ago` window defaults to 0 through 72 hours; negative,
  reversed, or wider-than-72-hour windows return HTTP 400.
- `/api/data-ingestion/environment-sensor` and `/api/data-ingestion/heartbeat` accept
  the existing payloads, including Unix seconds or datetime source dates.
- `DELETE /data-ingestion/` retains its existing behavior: delete envelopes
  recorded strictly before `2027-01-01T00:00:00Z`.

Timestamps are stored in UTC; datetime inputs without an offset are treated as
UTC. Lists are ordered by creation/recording date and ID. This switches storage;
it does not copy historical InfluxDB records. Back up or migrate those separately
if needed. InfluxDB is no longer required.

## Home object definitions

Migration 9 adds `home_object_definitions` and a nullable, indexed `definition_id`
foreign key to `home_objects`. Existing objects retain their data and default to
no definition. Definitions are reusable; multiple home objects can reference one.

| Method | Path | Operation |
| --- | --- | --- |
| GET / POST | `/api/home-object-definitions/` | List / create definition |
| GET / PATCH / DELETE | `/api/home-object-definitions/{definition_id}` | Read / update / delete definition |

Only `name` is required; it is trimmed and must not be blank. Optional fields:

- `descriptive_image`: HTTP(S) image URL, or `null`.
- `urls`: unique HTTP(S) URLs, defaulting to `[]`. URLs are normalized before
  duplicate validation.
- `description`: text, or `null`.
- `symbol`: map symbol, or `null`. A shape is
  `{"type": "square", "color": "#FF7F9A57"}` (also `circle` or `star`).
  Its color must be eight-digit hexadecimal ARGB, alpha first.
  A custom image is
  `{"type": "image", "image": "https://example.com/symbol.png"}`.
  Image symbols do not accept a shape/color, and shapes do not accept images.

Descriptive images and external symbol images are URL references. The server
stores external URLs without fetching them.

`PUT /home-object-definitions/{definition_id}/symbol-image` accepts multipart
field `image` (up to 10 MiB, validated with Pillow), stores bytes in PostgreSQL,
and switches the symbol to an image using the corresponding
`GET /home-object-definitions/{definition_id}/symbol-image` URL. Upload returns
updated definition metadata. GET returns original bytes and the detected media
type; missing images return 404. Replacing the symbol through PATCH clears the
uploaded bytes; metadata-only updates preserve them. Migration 10 adds these
image columns. Definition list/detail responses never include binary bytes.
The frontend manager previews symbols at 32 by 32 pixels.
Migration 11 adds descriptive-image upload storage. PUT/GET
`/api/home-object-definitions/{definition_id}/descriptive-image` uses the same
validated multipart `image` upload and download workflow. Upload sets the
descriptive URL without changing the symbol or links. PATCH replacement/clearing
of `descriptive_image` clears uploaded bytes; omitted fields preserve uploads.

```json
{
  "name": "Planter tower",
  "descriptive_image": "https://example.com/planter.png",
  "urls": ["https://example.com/product", "https://example.com/manual"],
  "description": "A six-pocket planter tower",
  "symbol": {"type": "star", "color": "#FF7F9A57"}
}
```

Create returns HTTP 201; GET/PATCH return 200, including a generated UUID and
standard `metadata` timestamps. Lists are ordered by creation date and ID.
PATCH preserves omitted fields; explicit `null` clears `description`,
`descriptive_image`, or `symbol`; `[]` clears URLs. Null `name`/`urls`, unknown
fields, malformed UUIDs/URLs, and invalid symbols return 422. PATCH replaces the
whole symbol. No-op updates preserve timestamps. Missing definitions return 404.
Successful DELETE returns 204.

Home-object create endpoints and `/api/home-objects/{id}/update` accept an optional
`definition_id` UUID. Omitting it on update preserves the reference; explicit
`null` clears it. Home-object responses expose the UUID, not an embedded
definition. Plants access definitions through their referenced home object.
Missing referenced definitions return HTTP 422 without writing anything.
Deleting an in-use definition returns 409; clear or replace all references first.
Foreign keys and transaction locks prevent dangling references during concurrent
creation/deletion. Home-object composition, tags, and other existing fields keep
their previous behavior.

## Plants

Migration 12 adds a separate `plants` table and `Plant` dataclass. Plants have
their own generated UUID and standard `metadata` timestamps. Multiple plants may
reference the same home object. Definitions are referenced only through the home
object, not directly on the plant.

| Method | Path | Operation |
| --- | --- | --- |
| GET / POST | `/api/plants/` | List / create plant |
| GET / PATCH / DELETE | `/api/plants/{plant_id}` | Read / update / delete plant |

Example creation body:

```json
{
  "home_object_id": "e1a2e66c-931f-47b6-a034-13438cb33742",
  "planted_date": "2026-03-01",
  "expected_harvest_date": "2026-06-15",
  "notes": "Water weekly"
}
```

The home-object reference is required. Both dates are optional (omitted or null).
Dates, when supplied, are calendar dates (`YYYY-MM-DD`),
stored as PostgreSQL `DATE`, without timezone conversion. `notes` is optional
text, defaulting to `null`. PATCH preserves omitted fields; `notes: null` clears
notes. Explicit null clears either date; omitted date fields remain unchanged.
References cannot be cleared. Migration 13 makes the existing date columns nullable.
Invalid fields, dates, UUIDs, or
nonexistent referenced records return 422 without changing persisted data.
POST returns 201, GET/PATCH return 200, and DELETE returns 204 with no body.
Missing plants return 404. Lists are ordered by creation date and ID; no-op
updates preserve metadata timestamps.

Deleting a plant does not delete its home object. Deleting a home
object (including recursive child deletion) also deletes its plant records.
Definition deletion follows the home object's existing reference rules.
Foreign keys prevent dangling home-object references.

Tower slots reference these independent plant records. No plant records are inferred from existing
tags or slots because planting dates are not known.

## Plant towers

Migration 8 adds `plant_towers`, with a unique `parent_home_object` UUID referencing
an existing home object, a JSONB `sections` property, and the standard `metadata`
timestamps. A tower has 0-10 sections; each section has 0-6 `plant_slots`.
Each slot's `plants` array can contain any number of existing Plant UUIDs, not home-object UUIDs. Capacity
and duplicate-plant validation also apply at the database level.
Each section also has an optional `color` string in `#AARRGGBB` hexadecimal ARGB
format (for example `"#FFB86B45"` for opaque terracotta). Exactly eight hex digits
are required, with alpha first; uppercase and lowercase are accepted.
Surrounding whitespace is trimmed. Names, RGB-only values, and other formats
return HTTP 422. Omitted or explicit `null` means
unassigned. Create, PATCH, list, and detail endpoints include this field.
Older stored sections without a color return `null`; no schema migration is
needed because sections are stored as JSONB. PATCH replaces each section in full,
so include its color when retaining it. Plant add/remove operations preserve colors.

| Method | Path | Operation |
| --- | --- | --- |
| GET / POST | `/api/plant-towers/` | List / create tower |
| GET / PATCH / DELETE | `/api/plant-towers/{tower_id}` | Read / replace sections / delete tower |
| POST | `/api/plant-towers/{tower_id}/sections/{section_index}/slots/{slot_index}/plants` | Associate an existing plant with the slot |
| DELETE | `/api/plant-towers/{tower_id}/sections/{section_index}/slots/{slot_index}/plants/{plant_id}` | Remove only the slot association |

Create a tower using an existing parent and empty slots (or existing plant IDs):

```json
{
  "parent_home_object": "00000000-0000-0000-0000-000000000001",
  "sections": [{"color": "#FFB86B45", "plant_slots": [{"plants": []}, {"plants": []}]}]
}
```

Section and slot indexes are zero-based. Adding a plant accepts
`{"plant_id": "<existing plant UUID>"}` and returns that Plant (HTTP 201).
Create, PATCH, and slot additions validate all supplied IDs against `plants`;
home-object IDs and missing plants return 422. Duplicate IDs within a tower
also return 422. Tower responses expose plant UUIDs; use `/api/plants/` for CRUD.

PATCH replaces `sections`, permitting resizing, adding, and moving existing
plants. Omitted sections leave the tower unchanged; `null` is invalid.
Removing plants or sections and deleting a tower never deletes Plant records
or home objects. Tower associations do not change home-object child lists.
Plants can be associated with another tower after removal.

Deleting a Plant explicitly through its CRUD endpoint clears its references in
all surviving tower slots. Home-object deletion similarly clears references to
Plant records deleted with that home object. These operations are transactional
and serialize with association writes to prevent dangling IDs.
Duplicate parent towers return 409; missing towers/sections/slots/associations
return 404. Existing stored home-object slot IDs must be replaced with actual
Plant IDs; they are not automatically converted.

## Libraries and documents

Libraries are named collections of documents. A document requires a nonblank
`name` and optionally contains `description`, `ocr_text`, and one uploaded image.
Names need not be unique. IDs are server-generated UUIDs; creation timestamps
are UTC. Library and document metadata are persisted in PostgreSQL, and image
bytes are stored in the document's `BYTEA` column, not in application upload files.
Deleting a library also deletes its documents and images.

| Method | Path | Operation |
| --- | --- | --- |
| GET / POST | `/api/libraries/` | List libraries / create with `{"name": "Receipts"}` |
| GET | `/api/libraries/{library_id}` | Read library, including its `documents` |
| PATCH / DELETE | `/api/libraries/{library_id}` | Update name / delete library |
| GET / POST | `/api/libraries/{library_id}/documents/` | List / create documents |
| GET / PATCH / DELETE | `/api/libraries/{library_id}/documents/{document_id}` | Read / update / delete document |
| PUT | `/api/libraries/{library_id}/documents/{document_id}/image` | Upload or replace image using multipart field `image` |
| GET / DELETE | `/api/libraries/{library_id}/documents/{document_id}/image` | Download original image / clear image |
| POST | `/api/libraries/{library_id}/documents/{document_id}/image/preview` | Preview Tesseract / EasyOCR + TrOCR |
| POST | `/api/libraries/{library_id}/documents/{document_id}/image/preview/apple` | Preview whole-image Apple Vision (macOS only) |
| POST | `/api/libraries/{library_id}/documents/{document_id}/image/preview/apple/easyocr` | Preview EasyOCR regions recognized by Apple Vision (macOS only) |

Creation returns HTTP 201 with generated metadata; updates return HTTP 200
with metadata; deletes return HTTP 204. Metadata responses include `has_image`
instead of binary image data. `GET /libraries/` returns library metadata without
documents; the individual library and document-list endpoints include documents.
PATCH preserves omitted fields; explicit `null` clears `description` or `ocr_text`
but is invalid for `name`. Empty PATCH bodies are no-ops. Unknown fields,
blank/null names, and malformed IDs/bodies return HTTP 422. Missing resources
return HTTP 404, including documents accessed through the wrong library and
images that have not been uploaded. Clearing an already-empty image succeeds
if the document exists.

Library/document DTOs and response types are standard-library dataclasses,
like the other domain types. Pydantic annotations/configuration retain HTTP
validation. The document PATCH route passes the provided field names separately
to storage so omitted fields remain unchanged while explicit nulls clear values.

Example document creation body:

```json
{"name": "November receipt", "description": "Office supplies", "ocr_text": null}
```

Images are optional: create metadata first, then PUT an image when needed.
Uploads require `python-multipart`, are limited to 10 MiB (HTTP 413 above that),
and are validated with Pillow (HTTP 422 for invalid/unsupported images). The
download media type is derived from the actual image, not the client filename or
content-type. FastAPI may spool multipart uploads to temporary files; the
application reads bytes and performs validation in a worker thread.
OCR is separate from saving. POST an image to
`/api/libraries/{library_id}/documents/{document_id}/image/preview` using multipart
field `image` to run Tesseract, EasyOCR detection, and TrOCR without writing
anything to the database or replacing the saved image. The response has
`ocr_text` (Tesseract output) and a `detection` JSON object with `rotation`, `width`, `height`,
`sections` (polygon, base64 PNG crop, crop dimensions, and recognized `text`),
and combined `text`, using the schema in the EasyOCR section below.
The optional multipart `rotation` field accepts `-90`, `0` (default), `90`, or
`180` counterclockwise degrees, applied to both OCR engines. Original image
bytes remain unchanged. Both pipelines run in worker threads. Preview requires
an existing document, Tesseract/English data, and EasyOCR/TrOCR model weights.
Missing Tesseract returns HTTP 503; other OCR/model failures return HTTP 500.
The first preview may download weights, and a full page can take a minute or
more on CPU. OCR uses the first image frame and preserves output whitespace.

After reviewing the preview, PUT the same image to the image endpoint with the
optional multipart `ocr_text` field set to the preview's Tesseract output.
PUT only validates and saves the image and supplied text in one database update:
it does not run OCR or return detection sections. Omitting `ocr_text` preserves
existing text; explicitly passing `""` clears it to an empty string.
The caller is responsible for matching the preview text to the saved image.
TrOCR sections are not persisted. Deleting an image retains OCR text.
Preview/save failures leave the previous image and text unchanged.

Preview results also include `detection.source_image`, a base64 PNG with the
same image schema as section crops. This is the exact page used for detection:
camera EXIF orientation is normalized first, then the requested rotation is
applied. Page dimensions, polygons, and crops all use that coordinate system.
The frontend displays this returned image rather than reinterpreting the
original file's orientation. Original saved bytes remain unchanged.

For Apple Vision detection, POST the same `image` and optional `rotation` to
`/api/libraries/{library_id}/documents/{document_id}/image/preview/apple`. It uses
whole-image Vision OCR, without EasyOCR, TrOCR, or Tesseract. The response uses the
same `ImagePreviewResult` shape, with `ocr_text` set to the joined Apple text.
Each detection section includes `text`, `confidence`, a rectangular four-point
pixel `polygon`, and a base64 PNG crop; `source_image` is the exact upright page.
Recognition runs in a worker thread and never writes to storage. Upload limits,
image/rotation validation, and document existence checks match portable preview.
Non-macOS servers or missing optional Vision dependencies return HTTP 503 with
an explanatory detail; recognition failures return HTTP 500.

The frontend preview modal can rerun either backend on the selected file and
rotation. It shows individual selectable text sections and preserves the last
successful preview if comparison fails. Saving persists the latest successful
preview's `ocr_text`: Apple text for Apple preview, Tesseract text for portable
preview. Detection sections/confidence are not persisted.

POST `image` and optional `rotation` to
`/api/libraries/{library_id}/documents/{document_id}/image/preview/apple/easyocr`
to detect regions with EasyOCR and send each perspective-corrected crop to
Apple Vision. It returns the same preview shape. Each section uses the
**EasyOCR page-coordinate polygon** and exact crop image, with Apple lines joined
by newlines in `text`. Regions without recognized text are retained as empty
sections; multiple Apple lines stay in their parent EasyOCR section. Section
confidence is omitted because no single Apple observation represents the whole
region. `ocr_text` joins the section texts. Validation, worker-thread processing,
error responses, and non-persistence match the whole-image Apple endpoint.
This endpoint requires both EasyOCR detector weights and macOS Vision dependencies.
Select **EasyOCR + Apple Vision** in the frontend's preview engine selector or
use **Preview with EasyOCR + Apple Vision** inside the modal to try this endpoint.

## In-memory OCR

Install the project's Python dependencies (including `Pillow` and `pytesseract`)
and the separate Tesseract executable, available on `PATH`:

```sh
# Debian / Raspberry Pi OS (includes English language data)
sudo apt-get install tesseract-ocr tesseract-ocr-eng
# macOS
brew install tesseract
```

The `ocr` module exposes synchronous library functions used by document image
previews:

```python
from .ocr import extract_text, extract_text_from_bytes

text = extract_text(pillow_image)
text = extract_text_from_bytes(uploaded_image_bytes, lang="eng", timeout=30)
```

`extract_text` accepts a Pillow image without modifying or closing it.
`extract_text_from_bytes` accepts encoded image bytes (for example PNG, JPEG,
or TIFF), decodes them with Pillow in memory, and closes its own resources.
Multi-frame images use only the first frame. Both return Tesseract's text
unchanged, including whitespace; an image with no recognized text returns `""`.
Both accept keyword-only `lang`, `config` (for example `"--psm 6"`), and `timeout`
in seconds, defaulting to `"eng"`, `""`, and 30. Additional OCR languages need
their Tesseract language-data packages installed.

For sideways or small text, both helpers also accept `rotation` (counterclockwise
degrees, default 0) and integer `scale` (default 1, must be positive). These
options rotate with an expanded canvas and upscale using Lanczos resampling,
without altering the original image. For the sideways seed inventory photo:

```python
text = extract_text_from_bytes(
    uploaded_image_bytes, rotation=-90, scale=2, config="--oem 3 --psm 6"
)
```

These options are opt-in; image-upload endpoints retain their existing defaults.
Tesseract is not reliable for the supplied handwritten inventory. The fixture
`tests/fixtures/handwritten_seed_inventory.png` has an exact first-line regression
expectation of `"Georgia rattlesnake"` from the upright photo's first column,
marked `expectedFailure` until actual
recognition meets it. This is a known limitation, not a passing accuracy test;
no dictionary substitution or hard-coded text correction is applied.
The same text rendered in print has a passing real-OCR test covering rotation
and scaling. OCR regression tests require native Tesseract and English data.

Invalid image data, missing Tesseract/language data, and OCR failures/timeouts
raise their original Pillow/pytesseract exceptions for callers to handle.
There are no application-managed upload files or required input paths, but
pytesseract internally uses temporary files to communicate with Tesseract;
this is not a disk-free OCR engine. Async HTTP endpoints must read upload
bytes asynchronously and run these blocking helpers in a worker thread (as
the document image preview does with Starlette's `run_in_threadpool`), not on
the event loop.

## Composable home objects

Home objects use `tags` for classification; there is no separate `kind` field.
`GET /home-objects/tags` returns a sorted, distinct array of tags currently used
by any home object (or `[]` if none). PostgreSQL extracts and deduplicates the
JSONB tags in one query without fetching full home-object records.
Migration version 7 copies previously saved non-`general` kinds into tags
(without duplicates), then removes the kind column. Historical migrations 5
and 6 remain in place for existing databases.

Home-object responses expose `child_home_objects` as an array of child UUIDs, not
nested records. Create requests may include it (default `[]`); updates replace
it when provided, `[]` clears it, and omitted/null values preserve it. Shared
children and multiple levels are supported. Child references must exist and be
unique; self-links and indirect cycles return HTTP 422 without changing data.
Validation and writes use one transaction with a table-level write lock to
prevent concurrent graph changes from introducing cycles. Migration version 3
adds the UUID-array column and initializes existing objects with no children.
Migration version 4 renames that column to `child_home_objects`, preserving
existing links. The API uses only the new field name.

## Record metadata

Home objects, groups, devices, ingestion envelopes, libraries (including library
details), and documents include a shared `metadata` object with `created_date`
and `last_updated_date`, serialized as UTC timestamps. Existing `creation_date`
and envelope `date` fields are retained for compatibility. Input DTOs and nested
value types (vectors, quaternions, device statuses, sensor payloads) are unchanged.

Migration version 2 runs automatically at startup under the existing migration
lock and transaction. It adds both timestamp columns to all seven tables,
including `versions`. Existing records are backfilled from `creation_date` or
`recorded_at`; version records use the migration timestamp because their historic
dates are unknown. Creation dates are immutable; database triggers maintain last
updated dates on actual changes, including upserts and document image/OCR writes.
No-op updates and reads do not change metadata.

## TrOCR handwriting recognition

### Automatic EasyOCR preprocessing

`text_detection.detect_lines` uses EasyOCR's CPU detector with its recognizer
disabled. It returns grouped `TextRegion` polygons for an upright Pillow image;
`region.crop(image)` produces an owned RGB crop, perspective-correcting slanted
regions. Detection is cached and serialized, and failures propagate.

CRAFT detection uses 2x magnification and stricter text/link scores to reduce
neighboring handwriting lines merging. Horizontally adjacent fragments with
compatible vertical centers/heights are grouped into a row, without bridging
large column gaps. Small crop padding preserves character edges. Detection
still uses the original pixels for the returned crops, not thresholded images.
These settings favor separate handwritten rows but can miss faint strokes.

The original-photo regression verifies six distinct regions covering the first
three annotated lines in each column: Georgia Rattlesnake, Golden Midget,
Homs Landrace, Cali poppy, Caraway, and Catnip. A separate recognition regression
requires each line to reach 80% normalized character similarity and is marked
as an expected failure: separate regions do not yet mean accurate recognition.
TrOCR's base handwriting model remains unchanged because experiments with the
larger model, beam search, and binary/illumination preprocessing did not
reliably improve those six names.

The TrOCR module also exposes an automatic page pipeline:

```python
text = trocr.extract_page_text_from_bytes(uploaded_image_bytes, rotation=-90)
# Or: trocr.extract_page_text(pillow_image, rotation=-90)
```

For inspectable results, `trocr.extract_page_json_from_bytes(bytes, rotation=-90)`
and `trocr.extract_page_json(pillow_image, rotation=-90)` return a JSON string:

```json
{
  "rotation": -90,
  "width": 768,
  "height": 1024,
  "sections": [{
    "polygon": [[72, 27], [280, 27], [280, 70], [72, 70]],
    "image": {
      "media_type": "image/png",
      "encoding": "base64",
      "data": "<base64-encoded PNG crop>",
      "width": 208,
      "height": 43
    },
    "text": "<recognized text>"
  }],
  "text": "<all section text joined by newlines>"
}
```

The example coordinates are illustrative. Each section includes the exact
image slice sent to TrOCR, encoded losslessly as PNG (perspective-corrected for
slanted regions), and its unmodified recognition output. Polygons and page
dimensions refer to the upright, rotated image, not the original orientation.
Sections retain detection order. Empty detection returns `sections: []` and
`text: ""`. Plain-text helpers remain unchanged and do not encode image slices.
These are library methods, not new HTTP endpoints; JSON includes base64 image
data and can be substantially larger than plain-text output.

This rotates the page, detects text regions, crops each, and runs TrOCR on each
crop. Results are joined with newlines in top-to-bottom order (left-to-right
for equal top coordinates), not column-major reading order. No detected regions
returns `""`. EasyOCR may split lines into words or merge neighboring lines;
this is region-based preprocessing, not guaranteed complete line segmentation.

On the original notebook photo, detection finds regions in both columns, but
the automatic pipeline does **not** reliably recognize `"Georgia rattlesnake"`.
Its real-photo accuracy regression is marked as an expected failure; the manual
TrOCR first-line crop below still passes. Upload endpoints remain unchanged.

EasyOCR downloads its CRAFT detection weights into its standard cache on first
use; images stay local. Both detector and TrOCR must be run off the event loop.
If Python cannot verify the model download's TLS certificate, configure
`SSL_CERT_FILE` with a trusted CA bundle; do not disable certificate verification.

```sh
RUN_TROCR_INTEGRATION=1 python -B -m unittest discover \
  -s python-pi/data-ingestion-server/tests -p 'test_text_detection.py' -v
```

### Single-line TrOCR

The separate `trocr` module uses `transformers` and PyTorch with
`microsoft/trocr-base-handwritten`. It does not change the Tesseract-backed
image-upload endpoint. It recognizes **one text line**, not full notebook pages;
callers must segment pages into lines. Both Pillow images and encoded bytes
are supported, without application-managed input/output files:

```python
from . import trocr

text = trocr.extract_text_from_bytes(
    uploaded_image_bytes, rotation=-90, crop=(72, 27, 280, 70)
)
```

Crop coordinates refer to the image after rotation and must fit inside it.
These coordinates isolate the first handwritten line in the original seed
inventory fixture; they are not general-purpose page segmentation. The measured
output is `"Georgia Rattlesnake ."`; the library preserves the extra punctuation.
Recognition is sensitive to crop boundaries.

The first call downloads model weights from Hugging Face (roughly 1.3 GB) into
its standard cache. Subsequent calls reuse the cached processor/model. Inference
runs locally on CPU in evaluation/inference mode; image data is not uploaded.
Model loading and inference are blocking and serialized; async callers should
use a worker thread. Model/download/decoding errors propagate to callers.

Unit tests mock model loading, while the original-photo regression runs actual
TrOCR when explicitly enabled:

```sh
RUN_TROCR_INTEGRATION=1 python -B -m unittest discover \
  -s python-pi/data-ingestion-server/tests -p 'test_trocr.py' -v
```

The real test reads the original photo fixture, rotates/crops its first line,
and asserts the measured output and normalized `"Georgia rattlesnake"` text.

## Optional macOS Vision OCR

`apple_vision` uses Apple's local `VNRecognizeTextRequest` in accurate mode
with English language correction. It is a separate benchmark/library backend,
available through its own preview endpoint, not a replacement for the portable
OCR engines. `extract_page_result_from_bytes(image_bytes, rotation=0)` returns
the image-inclusive page result used by that endpoint.

Install its optional dependencies on macOS:

```sh
python -m pip install './python-pi/data-ingestion-server[vision]'
```

`recognize_lines(pillow_image, rotation=0)` and
`recognize_lines_from_bytes(image_bytes, rotation=0)` return dataclass lines
with `text`, `confidence`, and pixel-coordinate `polygon`. Coordinates refer
to the EXIF-normalized, manually rotated image; Vision's bottom-left normalized
bounds are converted to top-left pixel coordinates. Lines are sorted by top
position then left position. `extract_text_from_bytes` joins their text with
newlines. Processing stays local and in memory; async callers need a worker
thread. Platform, dependency, decoding, and Vision errors propagate.

Measured on the supplied highlighted crop, Vision returned:
`Nigella-Odessa Market Odaco seo`. On the original full notebook, it recognized
`Homs Landrace` exactly but still misread or omitted other lines. Apple's
exposed Vision API does not guarantee identical results to the Live Text UI.

Vision can handle the entire page directly; it does not require line crops.
For comparison, `recognize_detected_regions(pillow_image, rotation=0)` runs the
existing EasyOCR detector on the upright page and sends every detected crop to
Vision. It returns regions with page-coordinate `polygon`, crop `width`/`height`,
and `lines`. Each line's polygon is **local to the crop**, including for
perspective-corrected crops, not a page-coordinate overlay. Regions preserve
detector order, can contain multiple lines, and can have no recognized text.
EasyOCR is imported only for this preprocessing path.

On the original notebook (`rotation=-90`), the comparison produced:

| Target | Whole-image Vision | EasyOCR crop + Vision |
| --- | --- | --- |
| Georgia Rattlesnake | - Georata Rattlesnake | Geerata Rattesnake |
| Golden Midget | odden Midaes | Adden Midaes |
| Homs Landrace | Homs Landrace | tums landrace |
| Cali poppy | - Cali popp | Cari Poppy |
| Caraway | Carapay | arawa |
| Catnip | Not recognized | Not recognized |

Whole-image recognition took approximately 1.1 seconds (78 lines), versus 14.8
seconds for detection plus crop recognition (101 regions, 97 recognized lines),
including detector initialization. More output lines do not imply better
accuracy: whole-image Vision scored better on five targets and tied on the
unrecognized sixth. These timings and outputs are machine/OS dependent.
Neither approach meets all six target transcriptions; the existing HTTP preview
pipeline remains available alongside the new Apple preview endpoint.

The integration test below runs both approaches, verifies distinct regions for
the six annotated lines, and prints full outputs and per-target normalized
similarities. Crop results use the region containing each annotated center;
whole-image candidates are constrained to the same column and within 15 pixels
of the annotated row, then selected by similarity. The comparison measures
accuracy without asserting that preprocessing improves it.

```sh
RUN_VISION_INTEGRATION=1 python -B -m unittest discover \
  -s python-pi/data-ingestion-server/tests -p 'test_apple_vision.py' -v
```

The real-image tests require 85% normalized similarity to the supplied Nigella
transcription, exact `Homs Landrace` on the original photo, and valid pixel
regions/confidence values. Neither test substitutes expected words into output.
The optional dependencies are restricted to macOS; importing the module does
not require PyObjC on Linux, but calling its native recognition method does.

## Server tests

Group creation and point updates reject self-intersecting polygons, nonadjacent
edges that touch, overlapping edges, and nonfinite XY coordinates with HTTP 422
before writing to PostgreSQL. Edges are interpreted in the XY plane.

From the repository root, using the project's Python environment:

```sh
python -B -m unittest discover -s python-pi/data-ingestion-server/tests -v
```

Set `TEST_POSTGRES_DSN` to also run real PostgreSQL integration tests. These
create and drop an isolated test schema in that database, not existing tables.
The test database user needs permission to create schemas. Each test starts
with an empty schema and drops it during cleanup, including on failure.

```sh
TEST_POSTGRES_DSN='postgresql://USER:PASSWORD@localhost:5432/home_test' \
  python -B -m unittest discover -s python-pi/data-ingestion-server/tests -v
```

The API suites send HTTP requests through FastAPI's ASGI transport, including
application startup and real PostgreSQL persistence, rather than calling route
functions or mocking storage:

- `test_home_objects_api.py`: generated/explicit IDs, read-back, field-by-field
  updates, omitted/null fields, clearing collections, duplicate/missing objects,
  and invalid bodies that must not alter stored data.
- `test_groups_api.py`: group create/read/update/delete, partial updates,
  duplicate/missing groups, and invalid points or IDs.
- `test_devices_api.py`: create/list/read, provisioning and reprovisioning,
  identity preservation, invalid provisioning, and literal name lookups.
- `test_ingestion_api.py`: sensor/heartbeat serialization, timestamp conversion,
  optional/zero values, MAC/event/recording-time filters, invalid input, and
  strict deletion cutoff/idempotence without deleting devices or home objects.
- `test_app_api.py`: root/item endpoints, OpenAPI route inventory, CORS,
  unknown routes, and unsupported methods. These checks do not need PostgreSQL.

Without `TEST_POSTGRES_DSN`, database-backed suites are explicitly skipped.
The existing route/storage regression tests remain part of the same command.
Camera routes are not registered in the application and require Raspberry Pi
hardware, so camera behavior is outside this suite. There is no API
authentication configured; authentication flows are therefore not exercised.

Type-check the server with the optional `tooling` dependencies installed:

```sh
cd python-pi/data-ingestion-server
.venv/bin/pyright --pythonpath .venv/bin/python postgres_data.py library_data.py main.py ocr.py routers/devices.py routers/data_ingestion.py routers/home_objects.py routers/groups.py routers/libraries.py domain tests
```

The server uses CPython's standard-library types. Keep MicroPython hardware stubs
on the editor's extra search path rather than overriding the workspace typeshed.

Run only the OCR tests with:

```sh
python -B -m unittest discover -s python-pi/data-ingestion-server/tests -p 'test_ocr.py' -v
```

OCR unit tests do not require the Tesseract executable. A generated-image
integration test also checks real text recognition when Tesseract is on `PATH`;
otherwise it is explicitly skipped.

`test_libraries_api.py` covers library/document CRUD, nullable metadata updates,
image upload/replacement/download/removal, invalid input, library isolation,
and cascading deletion. Contract tests with mocked storage run without
PostgreSQL; persistence tests use `TEST_POSTGRES_DSN` and the same isolated
schema setup as the other database-backed API suites.
