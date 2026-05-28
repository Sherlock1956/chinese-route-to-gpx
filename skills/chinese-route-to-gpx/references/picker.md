# Picker — coordinate lookup page (lbs.amap.com/tools/picker)

This is where you turn "place / road" names into GCJ-02 coordinates. The
picker page has a search box, a search button, and a coordinate result
field. You drive the page through webbridge, batch many queries in one
JS loop on the page, then read the results.

## The page DOM (stable for years)

- `<input id="txtSearch">` — keyword input
- `<input id="txtCoordinate">` — result field, format `"lon,lat"` (GCJ-02)
- `<a class="picker-btn btn-search">` — the search trigger (note: it's
  an `<a>`, not a `<button>`)
- `#mapContainer` — the map; result shows as a red marker

## Step-by-step

### 1. Open the picker

```bash
curl -s -X POST http://127.0.0.1:10086/command \
  -H 'Content-Type: application/json' \
  -d '{"action":"navigate","args":{"url":"https://lbs.amap.com/tools/picker","newTab":true,"group_title":"route-picker"},"session":"route-picker"}'
sleep 3
```

Use the session name `route-picker` consistently so all picker calls reuse
the same tab. Sleep ~3 s for the page to finish binding event handlers.

### 2. Batch-search every query in one round-trip

The picker is slow per query (1–3 s each). Run them all in a single JS
loop on the page so you only pay the webbridge round-trip once:

```bash
QUERIES_JSON='["流村镇安居苑小区南门","北复路,西拓路","西拓路,李流路","高崖口村","高芹路,禾子涧路"]'

curl -s -X POST http://127.0.0.1:10086/command \
  -H 'Content-Type: application/json' \
  -d "{\"action\":\"evaluate\",\"args\":{\"code\":\"(async () => { const sleep = ms => new Promise(r => setTimeout(r, ms)); const setVal = (el, val) => { const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set; setter.call(el, val); el.dispatchEvent(new Event('input', {bubbles:true})); el.dispatchEvent(new Event('change', {bubbles:true})); }; const names = ${QUERIES_JSON}; const out = {}; const search = document.getElementById('txtSearch'); const coord = document.getElementById('txtCoordinate'); const btn = document.querySelector('.picker-btn.btn-search'); for (const n of names) { coord.value = ''; setVal(search, n); btn.click(); let tries = 0; while (tries < 40) { await sleep(300); if (coord.value) break; tries++; } out[n] = coord.value; await sleep(250); } return out; })()\"},\"session\":\"route-picker\"}"
```

The trick with `Object.getOwnPropertyDescriptor(...).set.call(el, val)`
is needed because the picker page uses a reactive framework — assigning
`.value` directly doesn't fire its internal handlers. The native setter
plus a dispatched `input` event does.

Save the response in JSON form to use later. You'll get something like:
```json
{
  "流村镇安居苑小区南门": "116.068754,40.181897",
  "北复路,西拓路": "116.06332,40.182468",
  "西拓路,李流路": "116.045406,40.180883",
  ...
}
```

### 3. Validate the results

For each returned coord, sanity-check:
- Does it look like it's in the expected region? Compute a rough centroid
  of all returned coords. Any point > 30 km from the centroid is likely
  wrong (name collision — `雁峰路` exists in Hunan, Beijing, and elsewhere).
- Is it empty `""`? That means picker found nothing — see step 5 below.

### 4. If a coord looks wrong, retry with a region prefix

Many Chinese road and small village names repeat across provinces. The
picker can't disambiguate without context. Re-pick those queries with
a region prefix that constrains the search — same batch JS as step 2,
just prepend the region to each query name:

```bash
QUERIES_JSON='["昌平区流村镇 雁峰路","昌平区流村镇 西新路"]'
# ...same curl + JS loop as step 2, just with prefixed names in QUERIES_JSON
```

Then in your local mapping, strip the prefix back off (`"昌平区流村镇 雁峰路"` → `"雁峰路"`) so the rest of the workflow uses the original name.

Common prefixes to try, in order of specificity (more specific first):
- `<district>镇 <village or area>` — e.g. `流村镇`
- `<district>区` — e.g. `昌平区`
- `<city>市<district>区` — e.g. `北京市昌平区`

The picker rejects very long prefixes but `昌平区流村镇` is fine.

After re-pick, replace the bad coord in your map and re-validate. If
it's still wrong after prefix, see step 5.

### 5. If a query stubbornly returns junk

Some intersection queries (`雁峰路,南雁路`) don't resolve to a real POI in
the service — picker falls back to keyword matching and returns one of the
single roads (or worse, a random hit). Symptom: the query returns the
same coord as one of the single-road queries, or a coord far from the
expected area.

**Drop the query**. It's not a bug — that intersection just isn't in
the service's POI database for routing purposes. The driving router will pick
the natural connecting road when you don't anchor that transition. The
anomaly detector in step 9 will tell you if dropping was wrong.

### 6. Visual spot-check (recommended for the first 2-3 queries)

For unfamiliar areas, screenshot the picker after one or two searches
to confirm the red marker is in the right village:

```bash
curl -s -X POST http://127.0.0.1:10086/command \
  -H 'Content-Type: application/json' \
  -d '{"action":"evaluate","args":{"code":"(() => { const setVal = (el, v) => { const s = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, \"value\").set; s.call(el, v); el.dispatchEvent(new Event(\"input\", {bubbles:true})); }; setVal(document.getElementById(\"txtSearch\"), \"流村镇安居苑小区南门\"); document.querySelector(\".picker-btn.btn-search\").click();})()"},"session":"route-picker"}'
sleep 2
bash ~/.claude/skills/kimi-webbridge/scripts/screenshot.sh -s route-picker -f jpeg -q 60 -o /tmp/picker_check.jpg
```

Then `Read` the screenshot. If the red marker is in a totally different
neighborhood, retry with a prefix. Delete `/tmp/picker_check.jpg` after.

## The road-intersection comma syntax

This is the most important trick in this skill. When two adjacent points
in the user's route are both roads (e.g. `北复路 → 西拓路`), search the
intersection `北复路,西拓路` instead of either road alone.

Why: a single road name picker returns one point on that road — often
a terminal that's miles from where the route actually uses it. The
intersection picker returns the actual cross, which is exactly the
transition the rider would take.

Comma format: `road1,road2` — no spaces, in the order you'd write the
transition. Reverse order (`road2,road1`) returns the same physical
point. If the same intersection appears later in the route in reverse,
reuse the already-picked coord.

When `road,road` falls back to one of the road's pickers (you'll see
it return the same coord as a separate single-road query), that
intersection isn't in the service's POI DB — drop it from your waypoints.

## Place-road intersection (`place,road` or `road,place`)

Sometimes useful, often not. The picker usually returns:
- The place's coord if it can't find a real intersection (`高芹路,北齐岭观景台`
  returned 北齐岭's coord — useless extra waypoint).
- A nearby point on the road, occasionally — only worth trying when you
  have a stubborn waypoint you can't pin down otherwise.

When uncertain, prefer the place alone. Don't add waypoints that don't
help.

## Closing the picker session

**Close the picker as soon as you're done with all coordinate picking
(including any region-prefix re-picks)** — before you move on to the
driving API. Leaving the picker tab open while you switch to driving
can cause webbridge session state to bleed between tabs.

```bash
curl -s -X POST http://127.0.0.1:10086/command -d '{"action":"close_session","args":{},"session":"route-picker"}'
```

Same for the visual spot-check session if you opened a separate
`route-picker-check`: close immediately after the screenshot.
