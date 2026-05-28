# Visual verification on gpx.studio

After merging segments to a GPX, you upload it to https://gpx.studio/app
and screenshot the rendered route. Reading the screenshot is how you
detect anomalies — the programmatic geometry checks I considered earlier
miss things like "this whole segment is on the wrong road." Your eyes
are better at this than code.

## Why drag-drop and not the File menu

gpx.studio uses the `bits-ui` menubar library. Synthetic clicks
(`.click()` from JS) fail `isTrusted=false` checks, so the File menu
won't open programmatically. The only reliable load method is
constructing a `File` object and dispatching a `drop` event on the map
canvas — that bypasses the menu entirely.

## Step-by-step

### 1. Open gpx.studio

```bash
curl -s -X POST http://127.0.0.1:10086/command \
  -H 'Content-Type: application/json' \
  -d '{"action":"navigate","args":{"url":"https://gpx.studio/app","newTab":true,"group_title":"gpx-verify"},"session":"gpx-verify"}'
sleep 3
```

### 2. Wipe persisted state

gpx.studio remembers loaded tracks across reloads in **both**
localStorage AND IndexedDB. If you skip this, you'll see whatever was
loaded last time — confusing and easy to mistake for the current GPX.

```bash
curl -s -X POST http://127.0.0.1:10086/command \
  -H 'Content-Type: application/json' \
  -d '{"action":"evaluate","args":{"code":"(async () => { try { localStorage.clear(); } catch(e){} try { const dbs = await indexedDB.databases(); for (const d of dbs) indexedDB.deleteDatabase(d.name); } catch(e){} return true; })()"},"session":"gpx-verify"}'

curl -s -X POST http://127.0.0.1:10086/command \
  -H 'Content-Type: application/json' \
  -d '{"action":"evaluate","args":{"code":"location.reload()"},"session":"gpx-verify"}'

sleep 5
```

After reload, the app should be blank (no track shown). You can verify
by reading `document.body.textContent.match(/(\d+\.\d+)\s*km/g)` — it
should be `["0.00 km"]` or empty.

### 3. Read GPX file and base64-encode it

The drop event needs the file content. Encode it once:

```bash
GPX=/tmp/route_attempt.gpx
B64=$(base64 < "$GPX" | tr -d '\n')
```

### 4. Construct File + drop on the canvas

```bash
FNAME=$(basename "$GPX")

PAYLOAD=$(python3 -c "
import json
b64 = '''$B64'''
fname = '''$FNAME'''
code = f'''
(async () => {{
  const bin = atob({json.dumps(b64)});
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  const file = new File([bytes], {json.dumps(fname)}, {{type: 'application/gpx+xml'}});
  const dt = new DataTransfer();
  dt.items.add(file);
  const canvas = document.querySelector('.maplibregl-canvas') || document.querySelector('canvas') || document.body;
  const rect = canvas.getBoundingClientRect();
  const opts = {{bubbles: true, cancelable: true,
                 clientX: rect.left + rect.width / 2,
                 clientY: rect.top + rect.height / 2,
                 dataTransfer: dt}};
  canvas.dispatchEvent(new DragEvent('dragenter', opts));
  await new Promise(r => setTimeout(r, 200));
  canvas.dispatchEvent(new DragEvent('dragover', opts));
  await new Promise(r => setTimeout(r, 200));
  canvas.dispatchEvent(new DragEvent('drop', opts));
  return {{target: canvas.tagName, cls: canvas.className, size: file.size}};
}})()
'''
print(json.dumps({'action':'evaluate','args':{'code':code},'session':'gpx-verify'}))
")

curl -s -X POST http://127.0.0.1:10086/command \
  -H 'Content-Type: application/json' \
  -d "$PAYLOAD"

sleep 5
```

Why `.maplibregl-canvas` and not `document.body`: dropping on the body
triggers the browser's default File menu (it thinks you're trying to
open a file in the browser) but doesn't actually load the GPX. Dropping
on the map canvas is what gpx.studio's listener catches.

### 5. Confirm the load actually took

Check that the displayed distance is non-zero:

```bash
curl -s -X POST http://127.0.0.1:10086/command \
  -H 'Content-Type: application/json' \
  -d '{"action":"evaluate","args":{"code":"(() => { const t = document.body.textContent; return t.match(/(\\d+\\.\\d+)\\s*km/g) || []; })()"},"session":"gpx-verify"}'
```

Should return something like `["57.71 km", "41.06 km/h"]`. If both are
`"0.00 km"`, the drop didn't take — re-do steps 2-4 (the IndexedDB
might not have cleared in time; longer sleep helps).

### 6. Take a screenshot

Use the kimi-webbridge helper script — it writes a JPEG to disk
directly, avoiding base64 in the response (which would flood your
context):

```bash
bash ~/.claude/skills/kimi-webbridge/scripts/screenshot.sh \
  -s gpx-verify -f jpeg -q 75 -o /tmp/verify.jpg
```

### 7. Read the screenshot

Use the `Read` tool on `/tmp/verify.jpg` immediately after taking it.
Look at the route. See `references/anomalies.md` for the visual
patterns and the steps to identify the culprit.

If you're iterating, name screenshots `/tmp/verify_iter1.jpg`,
`/tmp/verify_iter2.jpg` etc. so you can compare. Sometimes a fix
introduces a new problem that's smaller than the old one — comparing
"before" and "after" screenshots side by side makes this obvious.

### 8. Before delivering, delete all screenshots

The user wanted only one .gpx file out. Clean up all verification
screenshots at the end:

```bash
rm -f /tmp/verify*.jpg /tmp/picker_check.jpg
```

## Reading the stats area

gpx.studio shows in the lower-left corner:
- Total distance (e.g. `57.71 km`)
- Elevation gain / loss (`0 m ↗ 0 m ↘` — usually 0 because our GPX has
  no `<ele>` tags)
- Avg speed
- Total duration

The distance is your "did this load right" check. If it matches what
`route_to_gpx.py` reported (within 1 km), you're looking at the right
track.

## Closing

Keep `gpx-verify` open across iterations (you re-drop the new GPX each
time onto the same tab — same wipe-IndexedDB + reload + drop sequence).
**Close at final delivery** once you're satisfied:

```bash
curl -s -X POST http://127.0.0.1:10086/command -d '{"action":"close_session","args":{},"session":"gpx-verify"}'
```

If the page state ever looks corrupted (drop doesn't take, stats stay
at 0 km after multiple tries), close and re-open the session — a
fresh tab clears whatever stuck state was in the way:

```bash
curl -s -X POST http://127.0.0.1:10086/command -d '{"action":"close_session","args":{},"session":"gpx-verify"}'
# then navigate again with the same session name
```
