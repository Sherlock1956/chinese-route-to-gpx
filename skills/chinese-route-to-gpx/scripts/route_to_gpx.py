#!/usr/bin/env python3
"""
驾车路线 JSON → GPX 轨迹

输入: direction/driving 接口返回的 JSON (GCJ-02 坐标)
输出: 标准 GPX 1.1 (WGS-84 坐标)
"""
import datetime
import json
import math
import sys


A = 6378245.0
EE = 0.00669342162296594323


def _out_of_china(lon, lat):
    return not (73.66 < lon < 135.05 and 3.86 < lat < 53.55)


def _transform_lat(x, y):
    ret = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * math.pi) + 20.0 * math.sin(2.0 * x * math.pi)) * 2.0 / 3.0
    ret += (20.0 * math.sin(y * math.pi) + 40.0 * math.sin(y / 3.0 * math.pi)) * 2.0 / 3.0
    ret += (160.0 * math.sin(y / 12.0 * math.pi) + 320.0 * math.sin(y * math.pi / 30.0)) * 2.0 / 3.0
    return ret


def _transform_lon(x, y):
    ret = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * math.sqrt(abs(x))
    ret += (20.0 * math.sin(6.0 * x * math.pi) + 20.0 * math.sin(2.0 * x * math.pi)) * 2.0 / 3.0
    ret += (20.0 * math.sin(x * math.pi) + 40.0 * math.sin(x / 3.0 * math.pi)) * 2.0 / 3.0
    ret += (150.0 * math.sin(x / 12.0 * math.pi) + 300.0 * math.sin(x / 30.0 * math.pi)) * 2.0 / 3.0
    return ret


def gcj02_to_wgs84(lon, lat):
    """国测局 GCJ-02 坐标 → GPS 用的 WGS-84 坐标。"""
    if _out_of_china(lon, lat):
        return lon, lat
    dlat = _transform_lat(lon - 105.0, lat - 35.0)
    dlon = _transform_lon(lon - 105.0, lat - 35.0)
    radlat = lat / 180.0 * math.pi
    magic = 1 - EE * math.sin(radlat) ** 2
    sqrtmagic = math.sqrt(magic)
    dlat = (dlat * 180.0) / ((A * (1 - EE)) / (magic * sqrtmagic) * math.pi)
    dlon = (dlon * 180.0) / (A / sqrtmagic * math.cos(radlat) * math.pi)
    mglat = lat + dlat
    mglon = lon + dlon
    return lon * 2 - mglon, lat * 2 - mglat


def extract_route(api_json):
    """从响应中提取 (距离, 时长, [(lon,lat),...]) — 已拼接 + 去重。"""
    if api_json.get("status") != "1":
        raise RuntimeError(f"接口返回错误: {api_json.get('info')} ({api_json.get('infocode')})")
    route = api_json["route"]
    path = route["paths"][0]
    coords = []
    for step in path["steps"]:
        for pair in step["polyline"].split(";"):
            lon, lat = pair.split(",")
            pt = (float(lon), float(lat))
            if not coords or coords[-1] != pt:
                coords.append(pt)
    return {
        "origin": route["origin"],
        "destination": route["destination"],
        "distance": float(path["distance"]),
        "duration": float(path["duration"]),
        "coordinates_gcj02": coords,
    }


def merge_routes(routes):
    """按顺序拼接多段路径,边界去重。"""
    if not routes:
        raise ValueError("至少需要一段路径")
    coords = []
    for r in routes:
        for pt in r["coordinates_gcj02"]:
            if not coords or coords[-1] != pt:
                coords.append(pt)
    return {
        "origin": routes[0]["origin"],
        "destination": routes[-1]["destination"],
        "distance": sum(r["distance"] for r in routes),
        "duration": sum(r["duration"] for r in routes),
        "coordinates_gcj02": coords,
    }


def _haversine(a, b):
    radius = 6371000.0
    (lon1, lat1), (lon2, lat2) = a, b
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    x = (math.sin(dphi / 2) ** 2
         + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlmb / 2) ** 2)
    return 2 * radius * math.asin(math.sqrt(x))


def _esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_gpx(route_info, track_name="Driving route", start_time=None, convert=True):
    if convert:
        coords_wgs = [gcj02_to_wgs84(lon, lat) for lon, lat in route_info["coordinates_gcj02"]]
    else:
        coords_wgs = list(route_info["coordinates_gcj02"])
    duration_s = route_info["duration"]
    start = start_time or datetime.datetime.now(datetime.timezone.utc)

    cum = [0.0]
    for i in range(1, len(coords_wgs)):
        cum.append(cum[-1] + _haversine(coords_wgs[i - 1], coords_wgs[i]))
    total = cum[-1] or 1.0

    def ts(i):
        t = start + datetime.timedelta(seconds=duration_s * cum[i] / total)
        return t.strftime("%Y-%m-%dT%H:%M:%SZ")

    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<gpx version="1.1" creator="route_to_gpx.py"',
        '     xmlns="http://www.topografix.com/GPX/1/1"',
        '     xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"',
        '     xsi:schemaLocation="http://www.topografix.com/GPX/1/1'
        ' http://www.topografix.com/GPX/1/1/gpx.xsd">',
        "  <metadata>",
        f"    <name>{_esc(track_name)}</name>",
        f'    <time>{start.strftime("%Y-%m-%dT%H:%M:%SZ")}</time>',
        "  </metadata>",
    ]

    o_raw = tuple(map(float, route_info["origin"].split(",")))
    d_raw = tuple(map(float, route_info["destination"].split(",")))
    o_lon, o_lat = gcj02_to_wgs84(*o_raw) if convert else o_raw
    d_lon, d_lat = gcj02_to_wgs84(*d_raw) if convert else d_raw
    out.append(f'  <wpt lat="{o_lat:.7f}" lon="{o_lon:.7f}"><name>origin</name></wpt>')
    out.append(f'  <wpt lat="{d_lat:.7f}" lon="{d_lon:.7f}"><name>destination</name></wpt>')

    out.append("  <trk>")
    out.append(f"    <name>{_esc(track_name)}</name>")
    out.append("    <trkseg>")
    for i, (lon, lat) in enumerate(coords_wgs):
        out.append(f'      <trkpt lat="{lat:.7f}" lon="{lon:.7f}"><time>{ts(i)}</time></trkpt>')
    out.append("    </trkseg>")
    out.append("  </trk>")
    out.append("</gpx>")
    return "\n".join(out) + "\n"


def main():
    convert = "--no-convert" not in sys.argv
    rest = [a for a in sys.argv[1:] if a != "--no-convert"]
    out_flag = None
    if "-o" in rest:
        idx = rest.index("-o")
        out_flag = rest[idx + 1]
        del rest[idx:idx + 2]
    if not rest:
        print(f"用法: python {sys.argv[0]} [--no-convert] [-o 输出.gpx] <response.json> [more.json ...]",
              file=sys.stderr)
        sys.exit(1)

    routes = []
    for p in rest:
        with open(p, encoding="utf-8") as fh:
            routes.append(extract_route(json.load(fh)))
        print(f"段 {len(routes)}: {p} — "
              f"{routes[-1]['distance']/1000:.2f} km / "
              f"{routes[-1]['duration']/60:.1f} min / "
              f"{len(routes[-1]['coordinates_gcj02'])} 点")

    info = merge_routes(routes)
    output_gpx = out_flag or ("route_merged.gpx" if convert else "route_merged_gcj02.gpx")
    print(f"合计: {info['distance']/1000:.2f} km / "
          f"{info['duration']/60:.1f} min / "
          f"{len(info['coordinates_gcj02'])} 点 (合并去重后)")
    print(f"坐标转换: {'GCJ-02 → WGS-84' if convert else '保持原始 GCJ-02'}")

    gpx = build_gpx(info, convert=convert)
    with open(output_gpx, "w", encoding="utf-8") as fh:
        fh.write(gpx)
    print(f"已写出: {output_gpx}")


if __name__ == "__main__":
    main()
