# pi-configuration-fe

This template should help get you started developing with Vue 3 in Vite.

## Recommended IDE Setup

[VS Code](https://code.visualstudio.com/) + [Vue (Official)](https://marketplace.visualstudio.com/items?itemName=Vue.volar) (and disable Vetur).

## Recommended Browser Setup

- Chromium-based browsers (Chrome, Edge, Brave, etc.):
  - [Vue.js devtools](https://chromewebstore.google.com/detail/vuejs-devtools/nhdogjmejiglipccpnnnanhbledajbpd)
  - [Turn on Custom Object Formatter in Chrome DevTools](http://bit.ly/object-formatters)
- Firefox:
  - [Vue.js devtools](https://addons.mozilla.org/en-US/firefox/addon/vue-js-devtools/)
  - [Turn on Custom Object Formatter in Firefox DevTools](https://fxdx.dev/firefox-devtools-custom-object-formatters/)

## Type Support for `.vue` Imports in TS

TypeScript cannot handle type information for `.vue` imports by default, so we replace the `tsc` CLI with `vue-tsc` for type checking. In editors, we need [Volar](https://marketplace.visualstudio.com/items?itemName=Vue.volar) to make the TypeScript language service aware of `.vue` types.

## Customize configuration

See [Vite Configuration Reference](https://vite.dev/config/).

## Project Setup

```sh
npm install
```

### Compile and Hot-Reload for Development

```sh
npm run dev
```

The development server automatically opens `/pi-website/` in your browser.

**Add Home Object** opens a name dialog without writing to the backend.
Enter a nonblank name and confirm to create it. The dialog stays open while
waiting for the response, blocks duplicate submissions/cancellation while
saving, and preserves the name with visible errors for retry. On success the
new object appears on the map.

The map renders only top-level home objects: any UUID referenced in another
object's `child_home_objects` is hidden, including nested and shared children.
Child records remain available for planter details and group membership.
Group details nest contained children under their contained parents, including
multiple levels. Shared children appear under each parent. A child with no parent
inside the group appears at the top level; outside objects are not included.

Home-object tags `device`, `plant tower`, and `plant` use mutually exclusive
radio buttons, plus **None** to clear all three. The saved tag initializes the
selection; legacy objects with multiple special tags select the first in their
stored array and keep only the selected one on save. They are excluded from
ordinary tag rows and suggestions; typing one selects its radio. Saving merges
the selected tag (if any) with ordinary tags into the existing API tags array.

**View definitions** beside the map creation buttons opens the definitions
manager. All definitions load once with the page; opening the modal reuses them.
Load failures are visible and can be retried in the modal. The left list selects
a definition; the right editor shows its description, descriptive image, URLs,
and map-symbol controls. **Add definition** opens a name dialog, creates it in
the backend with a blue square symbol (`#FF0D0DF2`) in the initial request,
and selects the returned definition. **Save definition** persists
metadata and square/circle/star ARGB or custom-image symbols. Custom images can
use an HTTP(S) URL or a validated upload (10 MiB maximum); uploads persist
immediately. Image and shape previews are exactly 32 by 32 pixels. Failed saves
retain drafts; controls lock while saving. On the home-object map,
square, circle, and star symbols use their ARGB color,
and images and shape symbols fit a centered 1-by-1-foot square, scaling
with map zoom. Objects without a symbol retain the blue marker. Image failures
show a map notification and the blue marker. Definition edits update map symbols.

In a home-object menu, **Associate Definition** opens a searchable list (name or
description). Confirming persists only `definition_id`, preserving unsaved
home-object fields; **None** removes the association. The associated definition's
name appears beneath the object name, alongside its descriptive image and links.
Once associated, **Change Definition** replaces the association button beside
the definition details. The object name is displayed at the top of the menu;
**Edit** reveals a field, and **Update** saves only the name. **Cancel** discards
the name draft. The separate **Save** button updates tags and user data.
The name/editor and **Close** button share the menu header. **General** contains
definition details, actions, and tags; **User Data** contains keys and multiline
value text boxes. Switching tabs preserves drafts. **Device Data** appears only
for the exact saved tag `device`, and loads Pi readings, IP/refresh controls, and
device configuration only when opened and a provisioned device is linked to that
home object. Unprovisioned objects show **Connect device**, with no Pi Data or
Refresh; the connection button disappears immediately after provisioning.
The IP address is read-only, with an Online/Offline icon determined by the HTTP
measurement request (Checking while pending). An HTTP error response still
means the device is reachable; network failures/timeouts mean Offline.
The address comes from the saved
`ip_address` user-data key, falling back to the previous `192.168.1.231` default.
Edit `ip_address` in User Data and save to change it. There is no standalone
Pi Data section on the dashboard.
**Delete home object** in General opens a confirmation dialog. Failures remain
visible for retry. Deletion recursively deletes all child home objects (including
shared children), disconnects their devices, and removes their tower layouts and
references from surviving objects/tower slots.
**View/edit definition** opens that record in the manager. Query parameters
`show-definitions=true&definition=<id>` restore the open manager and selected definition,
including on reload or browser Back/Forward. Closing removes those parameters
without changing unrelated query parameters. No extra definitions fetch occurs
when either modal opens.

**Delete definition** opens a confirmation dialog in the definitions manager.
Successful deletion removes it from the list and selects the next available
definition, or leaves an empty editor. Uploaded images are deleted too.
Definitions associated with home objects cannot be deleted: remove those
associations first. Errors remain visible in the confirmation dialog for retry.

Symbol colors use the shared planter palette plus Red, Blue, and Green
(HSL 90% saturation, 50% lightness, stored as opaque ARGB).
Descriptive images also support an HTTP(S) URL or a persisted file upload.
Links use **Add link** and per-link **Remove** controls, appear as hyperlinks,
and persist with **Save definition**. Invalid or duplicate links show an error.

**Connect device** is in the **Device Data** tab (available for objects tagged
`device`). **Delete** is beside the object name and still requires confirmation.

The plant tower's **Select multiple slots** mode lets you toggle pockets across
sections or **Select all slots in section**. Enter a plant name and use
**Add plant to selected slots** to create a distinct backend plant/home object
in each selected pocket. Existing plants are retained. Successfully saved slots
are deselected; failures show progress and leave unfinished slots selected for
retry. Selection is UI-only and clears when the tower layout is changed.
Adding a plant creates its home object first, then POSTs `/api/plants/` with
that object's ID and optional planted/expected-harvest dates (blank fields send
null, and both start blank). Only after
creation succeeds does the modal attach `{plant_id}` to the tower slot.
Retries reuse successfully created records while the modal remains open.
Bulk home-object names include section/slot suffixes to keep names distinct.
Removing a plant from a slot opens a confirmation modal with Cancel focused.
Cancel or Escape dismisses it without changes. Confirmation detaches the plant;
it does not delete the plant or home-object record.

### Graphs navigation

The main navigation separates **Map** (`/pi-website/`) from **Graphs**
(`/pi-website/graphs`). The graphs page loads provisioned devices and displays
their temperature/humidity chart; chart measurements are not fetched on the
map page. Both URLs support direct navigation and browser Back/Forward.

### BootstrapVueNext

Bootstrap and BootstrapVueNext are installed through npm. The app registers
`createBootstrap()` in `src/main.ts`. Bootstrap styling comes from the parent's
vendored `public/bootstrap.min.css` (Bootswatch Lux), followed by BootstrapVueNext
CSS and component styles. Preview and embedding use the same Lux typography,
colors and square buttons; no default Bootstrap stylesheet is stacked over Lux.
Vue starter body/font/link resets and the two-column `#app` layout are removed.
The remaining semantic color variables alias Bootstrap's color-mode variables
for existing dialogs and components.
Konva canvas text uses explicit Arial pixel sizes and inverse zoom scaling;
canvas letter/word spacing is reset to prevent Lux typography from spreading
individual characters. Object names, the origin, and axis labels remain readable
as the map zooms.

The production entry CSS is emitted at `/dist/assets/smart-home.css` and linked
by the parent F# page. Rebuild the frontend before deploying. Lazy-route CSS
keeps hashed filenames and is loaded by Vite as those routes open.

Import components directly where needed for tree-shaking:

```vue
<script setup lang="ts">
import { BButton } from 'bootstrap-vue-next'
</script>

<template>
  <BButton variant="primary">Confirm</BButton>
</template>
```

See the [BootstrapVueNext documentation](https://bootstrap-vue-next.github.io/bootstrap-vue-next/).

The map toolbar/detail editors, group naming controls, device connection form,
dashboard refresh/IP controls and Pi configuration panel use BootstrapVueNext buttons
and form controls. Bootstrap's
color mode follows the existing light/dark theme. Native dialog containers are
retained for their existing Escape, focus, and cancellation behavior; other
screens can be restyled incrementally.

The Pi configuration panel uses responsive General/Network/Logging sections,
Bootstrap form inputs and sensor/logging switches. Current sensor values are
shown without adding untouched settings to the partial-update request.

### Plant tower viewer

Navigation and the light/dark control live in the parent site's sidebar/header.
The Vue entry has no logo or About page. Direct Vite preview URLs remain
`/pi-website/` and `/pi-website/libraries`; preview follows the saved/system theme,
while embedding follows the parent's theme and `site-theme-change` notifications.
Production assets use `/dist/`, independently of the `/pi-website` route URLs.
The preview server maps those route URLs to the built SPA while serving assets
under `/dist/`; the Vite development server still serves assets from `/`.

Home-object details appear near the screen's right edge at 30% viewport width
(with a wider responsive panel on small screens and a 420px minimum on all screens). Tags and user-data fields use
inline editor rows with removal buttons on the right. Each user-data key and
value occupies its own line, with the removal button beside the key. Clicking outside details
closes them unless a save, boundary edit, or nested device/tower dialog is active.

In a home object's details, save the exact tag **plant tower** to enable
**View plant tower**. The native modal loads its tower from the existing
`GET /plant-towers/` and `GET /plant-towers/{id}` endpoints.
Click a section image to view its top-down image and its own plant slots.
The six numbered pockets in the image are selectable by mouse or keyboard.
The centered top-down image has plain black, centered plant names beside each
pocket, one plant per line, including pockets that are not currently selected.
The selected pocket shows its plants as chips using their home-object names,
loaded from `GET /home-objects/`, rather than UUIDs.
Enter a **Plant name** and click **Add plant** to create a plant home object in
that pocket through the tower's slot endpoint. Multiple plants can share a slot.
Chip **Edit** controls rename only the plant home object's name; **Remove**
requires confirmation and permanently deletes that plant home object.
Failures keep the chips and name draft available for retry.
Older sections with fewer than six configured slots are expanded to six empty
or existing slots before their first plant addition, preserving existing plants.
Sections alternate the 0/30-degree illustrations. The selected section's
**Section color** dropdown offers Teal (`#FF016372`), Terracotta (`#FFEDAB73`),
Sage (`#FF7F9A57`), Salmon (`#FFF16F86`), rich Purple (`#FF7828A8`),
Yellow (`#FFF2CC45`), and Stone (`#FFE4E0D6`). The four swatch colors are
sampled from the supplied reference and converted to sRGB; the names are
descriptive labels. It immediately saves that section's `#AARRGGBB` color
through PATCH, preserving its plants and other sections' colors. Side images
and the top-down planter rim show the saved color; soil stays unchanged.
Unassigned sections display teal; new sections are saved with teal.
Failed saves retain the previous color, and controls lock while saving.

Sections are displayed in stored array order, top to bottom. **Add section**
appends a section with six empty slots (maximum ten sections). If no tower exists,
the first add creates it via `POST /plant-towers/`; opening or closing the modal
alone creates nothing. Add, remove, and move operations immediately save the
complete sections array with `PATCH /plant-towers/{id}`. Selection follows a moved
section, and writes block duplicate actions and closing until they finish.
Removing a planted section requires confirmation because the backend permanently
deletes its plant home objects. Failed writes retain the last saved layout and
show an error. Closing an edited tower refreshes the map's home objects while
preserving unsaved detail fields.

### Libraries and documents

Open **Libraries** in the navigation (`/pi-website/libraries`) to view, add,
rename, or delete libraries and their documents. Document fields include name,
description, and OCR text. Save a document before selecting its image. Select a
file and rotation, click **Preview image** to inspect OCR without saving, then
use **Preview with EasyOCR + TrOCR**, **Preview with Apple Vision**, or
**Preview with EasyOCR + Apple Vision** inside
the modal to compare detection on the same image. Apple Vision requires a macOS
server with the optional `vision` dependencies. Polygons are selectable; the
**Whole text** section lists each region separately, and Apple results include
confidence for whole-image recognition. EasyOCR + Apple Vision uses EasyOCR
polygons and crop images with Apple-recognized text. All three options are also
available in the initial **Preview OCR engine** selector.
Failed comparisons keep the previous successful result visible.
Then click **Save image** to persist the image and the latest successful
preview's text (Tesseract for portable preview, Apple text for Apple preview).
Images can be viewed or
removed. Deleting a library requires confirmation and deletes its documents.
Requests use the same-origin `/api/` prefix, routed to data ingestion by nginx
in production and by Vite's proxy during development/preview; failed
requests display an error and keep your edits available for retry.

The backend owns the `/api` prefix. Both Vite proxies preserve the request path;
no prefix rewriting or Uvicorn `--root-path /api` is needed. Direct physical Pi
requests (`/measurement`, `/configuration`, `/relay`) retain the device's routes.

### Editing map objects

Select an object to edit its name, tags, and user data in the right-hand form.
Use **Add tag** or **Add user data** to add rows, and **Remove** to delete them.
Tag inputs suggest existing tags from `GET /home-objects/tags`, fetched once
when opening an object's details. Adding or focusing tags does not reload them.
Select a suggestion or type a custom tag; both save normally.
User data has separate key/value fields; keys must be nonempty and unique.
**Save** sends the edited fields to `POST /home-objects/{id}/update` on the
backend through `/api/`. Changes appear on the map only after a
successful save. Closing the panel or selecting another object discards unsaved edits.

Use **Connect device** in the home-object detail panel to select a registered
device and enter its MAC address. Confirming calls
`POST /devices/{name}/provision` with `mac_address` and the selected
`home_object_id`. Success updates the device list/chart and closes the modal.
An already provisioned device can be reconnected; its current MAC address is
prefilled and its previous home-object connection is replaced.
**Cancel** or Escape closes the modal without writing or discarding detail
edits. Loading/provisioning errors are displayed for retry. While a write is
in progress, confirmation and cancellation are disabled to avoid ambiguous
partial writes.

### Creating map groups

Trackpad pinch and mouse-wheel zoom use one-quarter of the original sensitivity.
Zoom buttons retain their normal step.

Map coordinates are feet: one unit equals one foot. At 100%, the 1000-by-800
canvas shows 50 by 40 feet (20 pixels per
foot). Zoom percentages are relative
to this default. On load and Reset view, the origin (0,0) is centered on the
canvas. Grid lines are ten feet apart, with
major lines every hundred feet. Object labels scale with map zoom.
Top and left axis legends label every hundred feet with coordinate values
(including negative coordinates); their text stays screen-sized during zoom.
Existing saved coordinates are not rescaled.

Use **Create group**, enter a group name, and confirm. A 10-by-10-foot
square appears under the cursor and follows it. Click or tap the map to save
its four `{x, y, z: 0}` corners to `POST /groups/{id}`. Moving alone does not
save. **Cancel placement** or Escape
discards the preview. Failed saves keep the preview for retry; saved groups are
shown on the map and loaded again from `GET /groups/` when the map opens.

Click a saved group to select it. Drag a corner to move that point, or an edge
to move both of its endpoints. The shape updates while dragging; dropping
saves the points to `POST /groups/{id}/update`. Failed saves restore the previous
boundaries and show an error in the shared details panel. The panel shows group
information or the home-object form depending on the selection. **Close**, Escape,
or clicking empty map space hides the panel and handles. Corner heights (`z`) are preserved.

Group details list home objects whose XY location is inside or on the group's
boundary (including concave groups). Crossing, touching nonadjacent, or overlapping
polygon edges are rejected; an invalid drop restores the previous boundaries
without saving. The backend validates the same rule on group creation and updates.

### Type-Check, Compile and Minify for Production

```sh
npm run build
```

### Run Unit Tests with [Vitest](https://vitest.dev/)

```sh
npm run test:unit
```

### Run End-to-End Tests with [Playwright](https://playwright.dev)

```sh
# Install browsers for the first run
npx playwright install

# When testing on CI, must build the project first
npm run build

# Runs the end-to-end tests
npm run test:e2e
# Runs the tests only on Chromium
npm run test:e2e -- --project=chromium
# Runs the tests of a specific file
npm run test:e2e -- tests/example.spec.ts
# Runs the tests in debug mode
npm run test:e2e -- --debug
```

### Lint with [ESLint](https://eslint.org/)

```sh
npm run lint
```
# Upload OCR inspection

After a successful library-document image preview, a modal displays the local source
image with EasyOCR region polygons. Select a polygon (mouse, Enter, or Space)
or use the region selector to inspect its PNG crop and TrOCR output. Combined
TrOCR text is available in an expandable section; saved document OCR text remains
the Tesseract result.

Choose image rotation before previewing; the server returns upright coordinates
and the modal displays the server's exact detection-source PNG to match.
Camera EXIF orientation is applied before manual rotation on the backend;
the modal does not rotate the returned PNG again. This prevents browser
orientation handling or image letterboxing from offsetting the overlays.
Upload controls remain
disabled until both OCR pipelines finish. Failed previews show an error without
opening the modal or replacing current document data. The preview uses POST
`/api/libraries/{library_id}/documents/{document_id}/image/preview`; **Save image**
uses PUT on the image endpoint without re-running OCR. Changing the file or
rotation invalidates the previous preview and disables saving until a new
preview succeeds. Local preview object URLs are released on reset/unmount.
