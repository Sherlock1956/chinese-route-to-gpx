# Driving direction API (lbs.amap.com/api/webservice/summary)

This page hosts a public demo form for every web service. Driving
the form sends a request through the page's logged-in session, so you don't
need an API key — you just need the user logged in (you already
verified this in the SKILL's prereqs).

Run one segment at a time. For each segment you fill the visible
driving form's origin/destination/waypoints inputs, click 运行, capture
the network request, and save the response body as the segment JSON.

## Page DOM

There are 14 forms on this page, one per service. Only one is visible
at a time, controlled by a `<select>` element at the top.

Key selectors:
- `select` (the only one on the page) — service chooser
- `input[name="origin"]` — multiple exist, one per form; use `offsetParent`
  to find the visible one
- `input[name="destination"]` — same pattern
- `input[name="waypoints"]` — pre-filled with a sample value; clear before filling
- `button` whose text includes `运行` — multiple exist; visible one corresponds to active form

## Step-by-step for one segment

### 1. Open the page (first segment only)

```bash
curl -s -X POST http://127.0.0.1:10086/command \
  -H 'Content-Type: application/json' \
  -d '{"action":"navigate","args":{"url":"https://lbs.amap.com/api/webservice/summary","newTab":true,"group_title":"route-driving"},"session":"route-driving"}'
sleep 3
```

For subsequent segments, reuse the same tab. The dropdown usually stays
set, but always re-run step 2 anyway — setting it to its current value
is a no-op, and you save yourself a debugging trip if it ever resets.

### 2. Switch to driving mode (every segment, idempotent)

```bash
curl -s -X POST http://127.0.0.1:10086/command \
  -H 'Content-Type: application/json' \
  -d '{"action":"evaluate","args":{"code":"(() => { const sel = document.querySelector(\"select\"); const setter = Object.getOwnPropertyDescriptor(window.HTMLSelectElement.prototype, \"value\").set; setter.call(sel, \"direction/driving\"); sel.dispatchEvent(new Event(\"change\", {bubbles:true})); return sel.value; })()"},"session":"route-driving"}'
sleep 1
```

The native setter trick again — direct `.value = ` doesn't work on
the reactive framework the page uses.

### 3. Fill origin / destination / waypoints

```bash
ORIGIN="116.068754,40.181897"
DEST="115.895065,40.145333"
WAYPOINTS="116.06332,40.182468;116.045406,40.180883;116.041479,40.183575"

curl -s -X POST http://127.0.0.1:10086/command \
  -H 'Content-Type: application/json' \
  -d "{\"action\":\"evaluate\",\"args\":{\"code\":\"(() => { const setVal = (el, val) => { const s = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set; s.call(el, val); el.dispatchEvent(new Event('input', {bubbles:true})); el.dispatchEvent(new Event('change', {bubbles:true})); }; const fv = name => Array.from(document.querySelectorAll('input[name=' + name + ']')).find(el => el.offsetParent !== null); setVal(fv('origin'), '${ORIGIN}'); setVal(fv('destination'), '${DEST}'); setVal(fv('waypoints'), '${WAYPOINTS}'); return {origin: fv('origin').value, destination: fv('destination').value, waypoints: fv('waypoints').value}; })()\"},\"session\":\"route-driving\"}"
```

Notes:
- `origin` / `destination`: GCJ-02 `lon,lat` (the same coord system the
  picker returned).
- `waypoints`: semicolon-separated `lon,lat` pairs. Max 16. Empty string
  if no waypoints.
- The default `waypoints` field has a sample value that MUST be cleared
  (set to empty or to your waypoints) — otherwise the route goes
  through the page's hardcoded demo points.

### 4. Start network capture

```bash
curl -s -X POST http://127.0.0.1:10086/command \
  -H 'Content-Type: application/json' \
  -d '{"action":"network","args":{"cmd":"stop"},"session":"route-driving"}'

curl -s -X POST http://127.0.0.1:10086/command \
  -H 'Content-Type: application/json' \
  -d '{"action":"network","args":{"cmd":"start","filter":"restapi"},"session":"route-driving"}'
```

The first `stop` is a safety reset — if you're on segment 2+, stale
captures from earlier could be in the list. The `filter` parameter is
a substring match — `restapi` matches the page's `/service/api/restapi`
endpoint, which is the proxy the demo page uses to call the real API.

### 5. Click 运行

```bash
curl -s -X POST http://127.0.0.1:10086/command \
  -H 'Content-Type: application/json' \
  -d '{"action":"evaluate","args":{"code":"(() => { const v = Array.from(document.querySelectorAll(\"button\")).filter(b => b.textContent.includes(\"运行\") && b.offsetParent !== null); if (!v.length) return false; v[0].click(); return true; })()"},"session":"route-driving"}'
sleep 5
```

The 5-second sleep gives the API request time to land. Driving requests
with ~10 waypoints usually resolve in 1-3 s, but allow margin.

### 6. Find the captured request

```bash
curl -s -X POST http://127.0.0.1:10086/command \
  -H 'Content-Type: application/json' \
  -d '{"action":"network","args":{"cmd":"list","filter":"restapi"},"session":"route-driving"}'
```

You'll see a list of requests, e.g.:
```json
{
  "requests": [
    {
      "requestId": "12345.67",
      "url": ".../service/api/restapi?origin=116.07%2C40.18&destination=115.89%2C40.14&...",
      "method": "POST",
      "status": 200
    }
  ]
}
```

Pick the latest one whose URL contains `origin=`. Note its
`requestId`.

### 7. Get the response body and save

```bash
REQ_ID="12345.67"

curl -s -X POST http://127.0.0.1:10086/command \
  -H 'Content-Type: application/json' \
  -d "{\"action\":\"network\",\"args\":{\"cmd\":\"detail\",\"requestId\":\"${REQ_ID}\"},\"session\":\"route-driving\"}" \
  | python3 -c "
import json, sys
d = json.load(sys.stdin)
body = d['data']['body']
if body.get('status') != '1':
    raise SystemExit(f'API failed: status={body.get(\"status\")} info={body.get(\"info\")}')
path = body['route']['paths'][0]
print(f'distance: {int(path[\"distance\"])/1000:.2f} km, duration: {int(path[\"duration\"])/60:.1f} min, steps: {len(path[\"steps\"])}', file=sys.stderr)
with open('/tmp/seg1.json', 'w') as f:
    json.dump(body, f, ensure_ascii=False, indent=2)
"
```

Adjust `/tmp/seg1.json` to `seg2.json` etc. for subsequent segments.

### 8. Validate the response

Before saving, check `body.status == "1"`. Common failures:

- `status: "0", info: "INVALID_PARAMS"` — usually too many waypoints,
  or a malformed coordinate. Verify the waypoints string has ≤16 pairs
  and no extra whitespace.
- `status: "0", info: "OUT_OF_SERVICE"` — origin/dest outside the
  service area (mainland China only).
- Empty `paths` array — couldn't route between the points (e.g.
  origin too far from any road).

If validation fails, surface to the user; don't try to "fix" by mangling
the data.

## After all segments are captured

You'll have `/tmp/seg1.json`, `/tmp/seg2.json`, etc. Hand them to
`scripts/route_to_gpx.py` to merge.

## Closing the driving session

Keep `route-driving` open across all iterations (re-running a segment
reuses the same form), but **close it before the final delivery
cleanup**. While iterating you may also have `gpx-verify` open at the
same time — that's fine, they're different domains. But if `route-picker`
is still open from earlier, close that first.

```bash
curl -s -X POST http://127.0.0.1:10086/command -d '{"action":"close_session","args":{},"session":"route-driving"}'
```
