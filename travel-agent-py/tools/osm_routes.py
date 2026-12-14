"""低频本地演示用 Photon 地点检索和 OSRM 道路耗时。公共实例不提供实时路况。"""
import asyncio
from collections import OrderedDict, defaultdict
import math
import os
import re
import time

import httpx


# 单进程预览中不同用户和请求共用每个来源的限流与短期缓存。
_locks = defaultdict(asyncio.Lock)
_next_request = {}
_cache = OrderedDict()
_stations = {'station', 'halt', 'tram_stop', 'bus_station', 'platform', 'subway_entrance',
             'stop', 'stop_position', 'bus_stop', 'train_station'}


def _local_name(value):
    # 部分中文地名后面还有傣文并列名。
    return re.split(r'\s+[\u1950-\u19df]', (value or '').strip(), 1)[0]


def _region(value):
    name = _local_name(value)
    if re.fullmatch(r'(云南省?)?西双版纳(州|傣族自治州)?', name):
        return '西双版纳'
    return name.removesuffix('市').removesuffix('县')


def _candidates(features, region, name):
    if not isinstance(features, list):
        raise RuntimeError('地点服务数据不完整')
    matches = []
    for item in features[:5]:
        props, geometry = item.get('properties') or {}, item.get('geometry') or {}
        coords = geometry.get('coordinates')
        if not props.get('name') or geometry.get('type') != 'Point' or not coords or len(coords) != 2:
            continue
        lng, lat = coords
        if not all(type(n) in (float, int) for n in coords) or not (-180 <= lng <= 180 and -90 <= lat <= 90):
            continue
        if props.get('osm_value') in _stations and '站' not in name:
            continue
        display_name = _local_name(props['name'])
        if region in ('西双版纳', '景洪') and name == '告庄星光夜市':
            # Photon 将“告庄西双景”标在街区字段，另有同名商铺和多个市场节点。
            if (display_name != '星光夜市' or props.get('osm_value') != 'attraction'
                    or _local_name(props.get('locality')) != '告庄西双景'):
                continue
            display_name = name
        areas = {_region(props.get(k)) for k in ('city', 'county', 'state', 'district')}
        if region not in areas and not (region == '西双版纳' and areas & {'景洪', '勐腊', '勐海'}):
            continue
        fields = ('state', 'county', 'city', 'district', 'locality', 'street', 'housenumber')
        parts = dict.fromkeys(_local_name(props.get(k)) for k in fields if props.get(k))
        matches.append({'name': display_name, 'address': ''.join(parts),
                        'city': _local_name(props.get('city')) or region,
                        'lat': lat, 'lng': lng, 'coordType': 'wgs84'})
    return matches


def _matrix(data, size):
    durations, distances = data.get('durations'), data.get('distances')
    if data.get('code') != 'Ok':
        raise RuntimeError('路线服务暂时无法计算该路段')
    for rows in (durations, distances):
        if not isinstance(rows, list) or len(rows) != size or any(
                not isinstance(row, list) or len(row) != size for row in rows):
            raise RuntimeError('路线服务数据不完整')
    matrix = []
    for i in range(size):
        row = []
        for j in range(size):
            t, d = durations[i][j], distances[i][j]
            if i == j:
                row.append({'seconds': 0, 'meters': 0})
            elif t is None or d is None:
                row.append(None)
            elif all(type(n) in (int, float) and math.isfinite(n) and n >= 0 for n in (t, d)):
                row.append({'seconds': math.ceil(t), 'meters': round(d)})
            else:
                raise RuntimeError('路线服务返回的时间或距离无效')
        matrix.append(row)
    return matrix


class OsmRoutes:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client
        self.photon = os.getenv('PHOTON_URL', 'https://photon.komoot.io').rstrip('/')
        self.profiles = {
            'driving': (os.getenv('OSRM_CAR_URL', 'https://routing.openstreetmap.de/routed-car'), 'driving'),
            'walking': (os.getenv('OSRM_FOOT_URL', 'https://routing.openstreetmap.de/routed-foot'), 'foot')
        }

    async def _get(self, url: httpx.URL, parse):
        origin = (url.scheme, url.host, url.port)
        async with _locks[origin]:
            now = time.monotonic()
            if url in _cache:
                expiry, data = _cache[url]
                if now < expiry:
                    return parse(data)
            delay = _next_request.get(origin, 0) - now
            if delay > 0:
                await asyncio.sleep(delay)
            _next_request[origin] = time.monotonic() + 1.05
            try:
                response = await self.client.get(url, headers={'User-Agent': 'TravelAssistant/1.0 (local preview)'})
                response.raise_for_status()
                data = response.json()
                result = parse(data)
            except httpx.TimeoutException:
                raise
            except (httpx.HTTPError, ValueError, AttributeError, TypeError, OverflowError):
                raise RuntimeError('地图服务暂不可用，请稍后重试') from None
            _cache[url] = (time.monotonic() + 900, data)
            _cache.move_to_end(url)
            if len(_cache) > 128:
                _cache.popitem(last=False)
            return result

    async def resolve(self, city: str, name: str) -> list[dict]:
        region = _region(city)
        if not region or not name.strip():
            return []
        query = '星光夜市' if region in ('西双版纳', '景洪') and name == '告庄星光夜市' else name.strip()
        url = httpx.URL(self.photon + '/api/', params={'q': f'{region} {query}', 'limit': 5})
        return await self._get(url, lambda data: _candidates(data.get('features'), region, name))

    async def matrix(self, points: list[dict], mode: str) -> list[list[dict | None]]:
        if mode not in self.profiles or not 2 <= len(points) <= 4:
            raise RuntimeError('道路算路支持 2 至 4 个地点的驾车或步行查询')
        server, profile = self.profiles[mode]
        coords = ';'.join(f"{p['lng']},{p['lat']}" for p in points)
        url = httpx.URL(f"{server.rstrip('/')}/table/v1/{profile}/{coords}?annotations=duration,distance")
        return await self._get(url, lambda data: _matrix(data, len(points)))
