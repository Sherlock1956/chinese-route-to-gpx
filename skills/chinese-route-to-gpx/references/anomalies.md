# Identifying and fixing anomalies

After you load the GPX into gpx.studio and screenshot the result, you
look at it and decide whether the route is clean. This page is the
guide for reading those screenshots.

The TL;DR rule: **clean route = the line never passes the same place twice**
(except at the natural start/end if it's a loop). Any visible "loop within
a loop," "lollipop," "U-turn," or "out-and-back finger" is a problem.

## What clean looks like

A clean route in gpx.studio:
- A continuous line that follows roads on the OSM basemap (faint gray
  road lines — track should overlap them, not cut across green areas)
- The path never crosses itself except at obvious legitimate places
  (figure-eight routes, or starting and ending at the same point)
- Tight corners only at real intersections — no spurious U-turns mid-road
- Total distance roughly matches the expected — if the official race is
  57 km and the GPX shows 90 km, something is dragging the route around

## Anomaly patterns

For each, the visual cue, the cause, and the fix.

### Pattern A · Tight triangle / lollipop around a single village

**Shape**: The route enters and exits a village from nearly the same
direction, forming a small triangle or teardrop. Looks like a "side trip."

```
  main route -----.
                  \
                   * village
                  /
  main route <----'
```

**Cause**: A waypoint coordinate is offset from the natural road. The
router visits the waypoint, then has to backtrack to the road.

**Fix**: Delete that village's waypoint. The next/prev waypoints will
still pull the route past it naturally; you just don't need to anchor
the visit.

How to identify which waypoint: it's the one whose name matches the
village inside the loop. If you have multiple waypoints inside or near
the triangle, drop the one whose picker coord is furthest from the
loop's centroid.

### Pattern B · Long out-and-back finger

**Shape**: The route extends far away from the main loop, then comes
back along the same road.

```
main loop -----.
                \---------.    extension
                /---------'
main loop -----'
```

**Cause**: A waypoint's picker coordinate is at the far terminal of a
road, forcing the router to drive all the way out and all the way back.

**Fix**: Delete that waypoint. Check which user-listed waypoint sits
near the tip of the finger — that's the culprit.

How to confirm: the finger's tip should be one of your picker
coordinates. Use the `evaluate` tool to read trackpoints around the tip,
match coordinates against your waypoint list.

### Pattern C · Spurious U-turn mid-road

**Shape**: The route is going one direction, briefly reverses, then
continues. Look for sharp angle changes that don't match a real
intersection on the basemap.

```
====>====>====
         \
          \--->  brief U-turn
         /
====>====>====
```

**Cause**: A road-road intersection picker returned a point on the
wrong end of one of the roads. The route turns onto that road's wrong
end, U-turns, continues.

**Fix**: Delete the intersection waypoint. The router will use the
natural connecting road.

### Pattern D · Path crosses itself (figure-eight where shouldn't be)

**Shape**: The track passes over itself, often with one branch much
longer than the other.

**Cause**: Two waypoints are out of order with respect to the actual
road network. The router visits them in the listed order, which creates
the cross.

**Fix**: Look at the two adjacent waypoints that bracket the cross. Drop
whichever one is geographically out of order (sits much further from
the route's centroid than its neighbors).

### Pattern F · Same road appears N times → router zigzags through one picker point

**Shape**: When the user's input lists the same road multiple times
(e.g. `高芹路` appearing 3 times because the rider stays on it through
two villages), all instances share ONE picker coord. The router treats
each instance as a separate "must visit this point" — so the route
goes to the picker point, away to the next village, back to the picker
point, away to the next village, back. Visible as a zigzag spike at
that one coordinate.

**Cause**: Repeated waypoint with identical coord pulls the route
back to the same spot multiple times.

**Fix**: Keep only the FIRST occurrence of the duplicate. Drop the
2nd, 3rd, etc. The router will use the road naturally for the
in-between stretches without anchoring.

### Pattern E · Whole segment routed on the wrong road

**Shape**: A long stretch of the route follows a different road than
expected — e.g., goes around a mountain on the highway instead of taking
the small mountain road, or visits a different village.

**Cause**: A waypoint is missing for that part of the route (router
took the shortest path), or a waypoint in that area has a coord that
pulls the route onto the wrong road.

**Fix**: Harder. Either:
- Add a waypoint on the desired road (re-pick using a place near the
  road, or a road-road intersection), OR
- Inspect existing waypoints for that area and replace the one pulling
  the route off course

This is the case where you might need to interact more with the picker
to find a better anchor.

## Identifying the culprit waypoint

For each visible anomaly, you need to figure out which waypoint to
delete. Use these strategies:

1. **Geographic match**: Read approximate coords from the screenshot
   (rough lat/lon based on visible landmarks). Match against your
   waypoint list — the one closest to the anomaly is the suspect.

2. **Trackpoint analysis**: If unsure, find which waypoint the route
   passes more than once. **Critical**: the GPX file is in WGS-84
   (post-conversion) but your picker coordinates are GCJ-02 — they
   differ by 300–600 m. Either compare against the raw GCJ-02 polyline
   in `/tmp/segN.json` (no conversion needed), or convert the picker
   coord to WGS-84 first using the helper from route_to_gpx.py:

   ```bash
   python3 <<'EOF'
   import sys, math, json
   sys.path.insert(0, '/Users/moonshot/Downloads/work/amazing_tools/skills/chinese-route-to-gpx/scripts')
   from route_to_gpx import gcj02_to_wgs84, _haversine

   # Suspect waypoints in GCJ-02 (what the picker returned):
   suspects = [
       ('candidateA', 115.997, 40.135),
       ('candidateB', 115.940, 40.147),
   ]
   # Convert to WGS-84 so we can compare against GPX trkpts:
   suspects_wgs = [(name, *gcj02_to_wgs84(lon, lat)) for name, lon, lat in suspects]

   import xml.etree.ElementTree as ET
   ns = '{http://www.topografix.com/GPX/1/1}'
   pts = [(float(t.get('lon')), float(t.get('lat')))
          for t in ET.parse('/tmp/route_attempt.gpx').iter(ns + 'trkpt')]

   for name, lon, lat in suspects_wgs:
       near = [i for i, p in enumerate(pts) if _haversine(p, (lon, lat)) < 150]
       print(name, '— near trkpts:', near[:30], '...' if len(near) > 30 else '')
   EOF
   ```

   The waypoint with multiple non-contiguous "near" runs (e.g., trkpts
   100–110 AND 200–210) is the duplicate culprit — the route passed
   its area twice.

3. **Duplicate name rule**: If a road or place appears multiple times
   in the user's input list AND multiple times near the anomaly, the
   later occurrence is usually the spurious one. Drop it first.

4. **Centroid distance**: Compute the centroid of all waypoints in the
   affected segment. The waypoint furthest from the centroid is
   statistically the most likely culprit (outlier coords cause detours).

5. **Common sense**: If you see a road waypoint and its picker coord
   is at one end of the road while the actual route is at the other
   end, that's the one.

## After picking the culprit

1. Remove it from your in-memory waypoint list for the relevant segment.
2. Re-run JUST that segment (see `references/driving.md`) — you don't
   need to re-run unaffected segments.
3. Re-merge with `scripts/route_to_gpx.py`.
4. Re-verify with the gpx.studio drop + screenshot.

## When stuck

After 2-3 iterations on the same anomaly with no progress:

- **Try removing a different waypoint.** If you've been removing W1
  but the anomaly keeps coming back, maybe W2 (its neighbor) was the
  real cause and W1 was a coincidental match.

- **Check if the picker gave you a wrong coord.** Re-pick the
  suspect's name with a region prefix and see if the new coord
  changes anything.

- **Check duplicates.** If your route has a road appearing 3 times
  with the same picker coord (e.g. `高芹路` repeated), the router
  may treat all 3 instances as the same physical waypoint to visit
  three times. Drop all but the first occurrence.

- **Accept it.** If the remaining anomaly is small (the loop is < 200 m
  across, the extension < 800 m long), it's probably a real road-network
  feature — entry/exit ramps, residential block layout — that no
  waypoint tweaking can fix. Move on.

- **Six iterations max.** Past that, further changes usually trade one
  problem for another. Deliver the best-of-six even if it's not perfect.

## The single most important heuristic

**When in doubt, delete a waypoint, don't add one.**

Counterintuitive but consistently right. The picker gives you imperfect
coordinates; the router faithfully visits them; bad coordinates create
backtracks. Adding "corrective" waypoints with picker coords just adds
more potential bad coordinates. Removing the bad anchor lets the router
pick the natural road that the user actually meant when they listed
the named road in their text.
