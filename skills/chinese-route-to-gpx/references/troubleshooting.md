# Troubleshooting

A field guide for the failure modes you may hit. Each entry is symptom →
cause → fix.

## Daemon / browser

### `kimi-webbridge status` shows `running: false` or `extension_connected: false`

The daemon or extension isn't healthy. Tell the user to check
~/.kimi-webbridge/ for the daemon, or to open the Kimi WebBridge
extension in their browser and reconnect. Do not proceed.

### `curl` requests to webbridge time out

The daemon process is alive but unresponsive. Kill and restart:

```bash
~/.kimi-webbridge/bin/kimi-webbridge restart
```

Then re-run the status check.

### Commands seem to hit the wrong tab / a stale page reappears

**Symptom**: you `navigate` a session to a new URL but the next
`evaluate` reads DOM from a different page. Or a network capture lists
requests that don't belong to the URL you're currently working on. Or
a screenshot shows yesterday's tab.

**Cause**: too many webbridge sessions open at once. The extension's
per-tab state can interfere — especially when multiple sessions point
at the same domain (e.g., `route-picker` and `route-driving` both on
the same host).

**Fix**: close sessions you're not actively using. The expected lifetime
is one session per skill phase — picker → close → driving → close →
verify → close. Never leave all four sessions open simultaneously.

```bash
# List what's open in the daemon
curl -s -X POST http://127.0.0.1:10086/command -d '{"action":"list_tabs","args":{}}'

# Close anything you're done with
curl -s -X POST http://127.0.0.1:10086/command -d '{"action":"close_session","args":{},"session":"<name>"}'
```

After cleanup, redo the affected step.

### Mapping page says "请登录"

The user isn't logged in to the mapping service in the active browser. Tell
them to log in (any method — account, scan code, etc.) and resume.
Don't try to drive a login flow programmatically.

## Picker problems

### A coordinate is wildly out of region

**Symptom**: query for `雁峰路` returns `(112.61, 26.88)` when the route
is in Beijing (`~40.18`).

**Cause**: Name collision. Many Chinese road / village names repeat
across provinces.

**Fix**: Re-pick with a region prefix: `昌平区流村镇 雁峰路`. If still
out-of-region after prefix, drop that query from your waypoints.

### Picker returns the same coord for an intersection as for a single road

**Symptom**: `雁峰路,南雁路` returns the same coord as `南雁路` alone.

**Cause**: The service doesn't have that intersection as a POI. Picker falls
back to keyword search, one keyword wins.

**Fix**: Drop that intersection waypoint. The driving router will use
the natural connecting road between the surrounding anchors.

### Picker returns empty string

**Cause**: Picker couldn't find anything within its timeout window.

**Fix**: Retry with a region prefix. If still empty, drop the query.

### Search isn't responding (results never appear)

**Cause**: Page lost its event bindings. Sometimes the search button
becomes inert after many rapid queries.

**Fix**: Reload the picker page:

```bash
curl -s -X POST http://127.0.0.1:10086/command \
  -H 'Content-Type: application/json' \
  -d '{"action":"evaluate","args":{"code":"location.reload()"},"session":"route-picker"}'
sleep 3
```

Then retry the queries.

## Driving API problems

### "No request captured" / empty `network list`

**Cause**: The 运行 click didn't actually fire the request. Could be
because the dropdown wasn't on driving, or the visible button wasn't
located.

**Fix**:
1. Verify the dropdown is still on `direction/driving` (sometimes it
   resets on reload). Switch it again before retrying.
2. Verify a visible 运行 button exists with `offsetParent !== null`. If
   not, the form isn't visible — check the dropdown.
3. Reload the page and retry from scratch if it's stuck.

### Response `status: "0", info: "INVALID_PARAMS"`

**Cause**: Most often, > 16 waypoints, or a malformed coord (extra
spaces, wrong separator).

**Fix**: Count your waypoints (split on `;`); make sure each is exactly
`lon,lat` with no whitespace; make sure the count is ≤16. If you need
more, split into another segment.

### Response `status: "0", info: "OUT_OF_SERVICE"`

**Cause**: Origin or destination outside mainland China.

**Fix**: This skill only works for mainland Chinese routes. Tell the
user.

### Response `status: "1"` but `paths` is empty

**Cause**: The router couldn't connect the points — origin or dest is
too far from any road, or the route is impossible.

**Fix**: Move origin/dest by a few hundred meters using the picker
(maybe pick a closer landmark). If repeatable, the road network might
genuinely lack a connection.

## GPX conversion

### Resulting GPX is offset 500 m from where it should be

**Cause**: `--no-convert` was passed to `route_to_gpx.py`, so the
GCJ-02 coords weren't converted to WGS-84.

**Fix**: Re-run without `--no-convert` (it's the default). Re-merge.

### Track has gaps or strange jumps

**Cause**: Two consecutive segments' endpoints don't match exactly
(the boundary points have slightly different coords from picker
imprecision).

**Fix**: This is rare and usually invisible on the map. If it's
visible, ensure the segment boundaries use the EXACT same coord —
copy-paste from one segment's destination to the next segment's
origin.

## gpx.studio problems

### After drag-drop, distance is still 0 km

**Cause**: Either the drop didn't reach gpx.studio's listener, or
persisted state from a previous session is showing instead.

**Fix**:
1. Make sure you wiped both `localStorage` AND `indexedDB.databases()`
   before reloading.
2. Wait longer after reload (5 s minimum).
3. Verify you're dropping on `.maplibregl-canvas`, not `document.body`.
4. As a last resort, manually click "File → Open..." in the browser
   tab and tell the user to drag the file in themselves.

### Screenshot returns base64-encoded data, not a file path

You're calling the screenshot API directly. Use the helper script
instead:

```bash
bash ~/.claude/skills/kimi-webbridge/scripts/screenshot.sh -s gpx-verify -f jpeg -q 75 -o /tmp/verify.jpg
```

The direct API floods your context with base64. The script writes to
disk and returns just a path.

## Anomaly iteration

### Same anomaly persists after deleting the suspected waypoint

**Cause**: You deleted the wrong waypoint. The picker for another
waypoint nearby is the real cause.

**Fix**: Restore the original list, try removing a different waypoint.
See `references/anomalies.md` § "When stuck."

### Removing waypoint X fixes anomaly A but creates anomaly B

**Cause**: X was anchoring the route past a tricky junction; without
it, the router takes a wrong fork.

**Fix**: Keep X but try removing a NEIGHBORING waypoint that's pulling
the route off in another direction. Sometimes the cause and the visible
loop are at different waypoints.

### The loop runs 6 iterations and still has anomalies

**Cause**: Some routes genuinely can't be perfectly reconstructed —
real roads have one-ways and small detours that the router faithfully
follows.

**Fix**: Deliver the best version you've achieved. Small residual
anomalies (< 200 m loops) are usually unavoidable. Tell the user honestly:
"X anomalies remained after iterating; route is otherwise clean."

## Output

### User got more than one file

**Cause**: You forgot to clean up `/tmp/`.

**Fix**: Before declaring done:
```bash
rm -f /tmp/seg*.json /tmp/route_attempt*.gpx /tmp/verify*.jpg /tmp/picker_*.jpg
```

The only file the user should end up with is the final GPX in their
working directory.
