"""Baidu Place v3, RouteMatrix v2 and DirectionLite transit, all in BD-09."""
import asyncio
import logging
import math
import re

import httpx


_API = 'https://api.map.baidu.com'


class BaiduRouteError(RuntimeError):
    """May be shown to users. Never include raw responses or request URLs."""


def _omit_map_urls(record):
    # HTTPX 默认的 INFO 请求日志包含完整查询参数（AK、酒店、坐标）。
    return _API not in record.getMessage()


def _region(value):
    value = value.strip() if isinstance(value, str) else ''
    if re.fullmatch(r'(云南省?)?西双版纳(州|傣族自治州)?', value):
        return '西双版纳傣族自治州'
    return value.removesuffix('市')


def _valid_position(lat, lng):
    return (type(lat) in (float, int) and type(lng) in (float, int)
            and 0 < lat <= 90 and 0 < lng <= 180)


def _leg(seconds, meters):
    # 无算路结果时百度返回 0。只有主对角线可以直接视为零耗时。
    if any(type(n) not in (int, float) or n <= 0 or not math.isfinite(n) for n in (seconds, meters)):
        return None
    return {'seconds': math.ceil(seconds), 'meters': math.ceil(meters)}


class BaiduRoutes:
    def __init__(self, client: httpx.AsyncClient, ak: str):
        self._client = client
        self._ak = ak
        logging.getLogger('httpx').addFilter(_omit_map_urls)

    async def _get(self, path, **params):
        try:
            response = await self._client.get(_API + path, params={**params, 'ak': self._ak, 'output': 'json'},
                                              follow_redirects=False)
            if response.status_code == 429:
                raise BaiduRouteError('百度地图并发超限，请稍后再试')
            response.raise_for_status()
            body = response.json()
        except httpx.TimeoutException:
            raise BaiduRouteError('百度地图请求超时，请稍后再试') from None
        except (httpx.HTTPError, ValueError):
            raise BaiduRouteError('百度地图请求失败，请稍后再试') from None
        if not isinstance(body, dict):
            raise BaiduRouteError('百度地图返回格式异常')
        status = str(body.get('status'))
        if status == '0':
            return body
        if status == '401':
            raise BaiduRouteError('百度地图并发超限，请稍后再试')
        if status == '302':
            raise BaiduRouteError('百度地图今日查询配额已用尽')
        if path == '/directionlite/v1/transit' and status in ('1001', '1002', '1003'):
            return {}
        raise BaiduRouteError('百度地图查询失败，请检查服务权限和参数')

    async def resolve(self, city: str, name: str) -> list[dict]:
        region = _region(city)
        if not region or not name.strip():
            return []
        data = await self._get('/place/v3/region', region=region, query=name.strip(),
                               region_limit='true', page_size=10)
        if data.get('result_type') in ('city_type', 'region_type'):
            return []
        results = data.get('results', [])
        if not isinstance(results, list):
            raise BaiduRouteError('百度地图地点数据格式异常')
        points = []
        for row in results[:10]:
            if not isinstance(row, dict) or row.get('status') in ('暂停营业', '可能已关闭', '已关闭'):
                continue
            place, location = row.get('name'), row.get('location')
            if not isinstance(place, str) or not place.strip() or not isinstance(location, dict):
                continue
            # 行政区划无法识别时接口可能返回全国候选，必须再次确认城市或所属区县。
            actual = _region(row.get('city'))
            if not actual or region not in (actual, _region(row.get('area'))):
                continue
            lat, lng = location.get('lat'), location.get('lng')
            if _valid_position(lat, lng):
                points.append({'name': place.strip(), 'address': str(row.get('address') or ''),
                               'city': row['city'], 'lat': float(lat), 'lng': float(lng), 'coordType': 'bd09ll'})
        return points

    async def _transit(self, origin, destination):
        data = await self._get('/directionlite/v1/transit', origin=origin, destination=destination,
                               coord_type='bd09ll', steps_info=0)
        result = data.get('result')
        routes = result.get('routes') if isinstance(result, dict) else None
        if not isinstance(routes, list):
            return None
        options = [_leg(route.get('duration'), route.get('distance')) for route in routes if isinstance(route, dict)]
        return min(filter(None, options), key=lambda leg: leg['seconds'], default=None)

    async def matrix(self, points: list[dict], mode: str) -> list[list[dict | None]]:
        size = len(points)
        if not 2 <= size <= 4 or mode not in ('driving', 'walking', 'transit'):
            raise ValueError('出行方式或地点数量无效')
        if any(p.get('coordType') != 'bd09ll' or not _valid_position(p.get('lat'), p.get('lng')) for p in points):
            raise ValueError('百度地图需要有效的 BD-09 经纬度')
        # 酒店与某一站重合时只查一次，按原始下标还原有向矩阵。
        raw = [f"{p['lat']:.6f},{p['lng']:.6f}" for p in points]
        coords = list(dict.fromkeys(raw))
        if len(coords) == 1:
            return [[{'seconds': 0, 'meters': 0} for _ in raw] for _ in raw]
        rows = await self._matrix(coords, mode)
        order = [coords.index(c) for c in raw]
        return [[rows[i][j] for j in order] for i in order]

    async def _matrix(self, coords, mode):
        size = len(coords)
        rows = [[{'seconds': 0, 'meters': 0} if i == j else None for j in range(size)] for i in range(size)]
        if mode == 'transit':
            # 公交只支持单对查询。同一组正反向同时查询，结束后才开始下一组。
            for i in range(size):
                for j in range(i + 1, size):
                    pair = await asyncio.gather(self._transit(coords[i], coords[j]),
                                                self._transit(coords[j], coords[i]), return_exceptions=True)
                    for leg in pair:
                        if isinstance(leg, BaseException):
                            raise leg
                    rows[i][j], rows[j][i] = pair
            return rows

        locations = '|'.join(coords)
        # 驾车采用考虑路况的常规路线。矩阵按起点优先的顺序展开。
        options = {'tactics': 11} if mode == 'driving' else {}
        data = await self._get('/routematrix/v2/' + mode, origins=locations, destinations=locations,
                               coord_type='bd09ll', **options)
        entries = data.get('result')
        if not isinstance(entries, list) or len(entries) != size * size:
            raise BaiduRouteError('百度地图路线矩阵不完整')
        for index, entry in enumerate(entries):
            i, j = divmod(index, size)
            if i == j or not isinstance(entry, dict):
                continue
            duration, distance = entry.get('duration'), entry.get('distance')
            if isinstance(duration, dict) and isinstance(distance, dict):
                rows[i][j] = _leg(duration.get('value'), distance.get('value'))
        return rows
