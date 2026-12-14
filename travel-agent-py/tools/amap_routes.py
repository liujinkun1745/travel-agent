"""One live AMap v5 comparison per adjacent pair. No persistent POI or route data."""
import asyncio
import logging
import math
import os
import re
import time
from collections import defaultdict

import httpx

from tools.route_planner import _activity, _lookup_name, _match


_API = 'https://restapi.amap.com/v5/'
_INTERVAL = 0.55
_locks = defaultdict(asyncio.Lock)
_last = {}


class _Unavailable(Exception):
    """Only local messages are displayed to the user."""


def _omit_urls(record):
    return 'restapi.amap.com' not in record.getMessage()


async def _get(client, key, path, **params):
    # Only the endpoint name survives a request. Limit each service independently.
    async with _locks[path]:
        wait = _last.get(path, 0) + _INTERVAL - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        _last[path] = time.monotonic()
        try:
            response = await client.get(_API + path, params={**params, 'key': key}, follow_redirects=False)
            if response.status_code == 429:
                raise _Unavailable('高德查询过于频繁，请稍后重试')
            response.raise_for_status()
            body = response.json()
        except httpx.TimeoutException:
            raise _Unavailable('高德请求超时，请稍后重试') from None
        except (httpx.HTTPError, ValueError):
            raise _Unavailable('暂时无法连接高德，请稍后重试') from None
    if not isinstance(body, dict):
        raise _Unavailable('高德返回数据异常')
    if str(body.get('status')) == '1':
        return body
    code = str(body.get('infocode'))
    if code in ('10004', '10014', '10015', '10019', '10020', '10021', '10029'):
        raise _Unavailable('高德查询过于频繁，请稍后重试')
    if code in ('10003', '10044', '10046'):
        raise _Unavailable('高德查询配额已用尽')
    if code == '10005':
        raise _Unavailable('请在高德控制台核对服务器出口 IP 白名单')
    if code in ('10001', '10002', '10007', '10009', '10012', '10013', '10041'):
        raise _Unavailable('请检查高德 Web 服务密钥和权限')
    raise _Unavailable('高德未能完成查询，请检查地点或稍后重试')


def _text(value):
    return value.strip()[:120] if isinstance(value, str) else ''


def _rows(value):
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def _field(obj, field):
    return obj.get(field) if isinstance(obj, dict) else None


def _number(value):
    if type(value) not in (str, int, float):
        return None
    try:
        n = float(value)
        return n if math.isfinite(n) and n >= 0 else None
    except (ValueError, OverflowError):
        return None


def _coord(value):
    parts = _text(value).split(',')
    if len(parts) == 2:
        lng, lat = map(_number, parts)
        if lng and lat and lng <= 180 and lat <= 90:
            return [lng, lat]
    return None


def _region(name):
    name = _text(name)
    if re.fullmatch(r'(云南省?)?西双版纳(州|傣族自治州)?', name):
        return '西双版纳傣族自治州'
    return name.removesuffix('市')


async def _resolve(client, key, city, name, alternatives):
    query = _lookup_name(city, name)
    region = _region(city)
    if region in ('西双版纳傣族自治州', '景洪') and name in ('曼听公园', '曼听御花园'):
        query = '曼听御花园景区'
    data = await _get(client, key, 'place/text', keywords=query, region=region, city_limit='true', page_size=10)
    candidates, area_labels = [], []
    for row in _rows(data.get('pois'))[:10]:
        coord = _coord(row.get('location'))
        if not coord or region not in (_region(row.get('cityname')), _region(row.get('adname'))):
            continue
        actual = _text(row.get('name'))
        station = re.search('公交车?站|地铁站|地铁出入口', _text(row.get('type')))
        if not actual or (station and '站' not in query):
            continue
        point = dict(name=actual, lng=coord[0], lat=coord[1], coordType='gcj02',
                     citycode=_text(row.get('citycode')), id=_text(row.get('id')))
        # A generic map label and the actual attraction can share a name (e.g. 什刹海).
        category = _text(row.get('typecode'))
        if category == '190700':
            area_labels.append(point)
        else:
            candidates.append(point)
        if (category == '140100' and actual.startswith(query) and actual != query
                and len(actual) <= 100 and actual not in alternatives):
            alternatives.append(actual)
    point, reason = _match(city, query, candidates)
    if not point and area_labels:
        point, reason = _match(city, query, candidates + area_labels)
    if not point:
        if alternatives:
            raise _Unavailable(f'请选择「{name}」的具体场馆，再查看路线')
        raise _Unavailable(f'「{name}」{reason}，请填写明确的地点全名')
    return point


def _duration(data):
    return _number(_field(data.get('cost'), 'duration') or data.get('duration'))


def _option(path, mode):
    distance, seconds = _number(path.get('distance')), _duration(path)
    if not distance or not seconds:
        return None
    return dict(mode=mode, meters=math.ceil(distance), seconds=math.ceil(seconds), steps=[])


def _add_line(option, pieces):
    # Skip incomplete geometry instead of connecting missing segments as straight lines.
    coords = []
    for piece in pieces:
        if isinstance(piece, dict):
            piece = piece.get('polyline')
        if not isinstance(piece, str) or not piece:
            return
        for raw in piece.strip(';').split(';'):
            pair = _coord(raw)
            if not pair:
                return
            if not coords or coords[-1] != pair:
                coords.append(pair)
    if len(coords) >= 2:
        if len(coords) > 450:
            coords = [coords[round(i * (len(coords) - 1) / 449)] for i in range(450)]
        option['polyline'] = coords


def _road(path, mode):
    option = _option(path, mode)
    if not option:
        return None
    steps = _rows(path.get('steps'))
    roads = list(dict.fromkeys(_text(s.get('road_name')) for s in steps if _text(s.get('road_name'))))
    option['title'] = '经' + '、'.join(roads[:3]) if roads else ('步行路线' if mode == 'walking' else '驾车路线')
    option['steps'] = [text for s in steps if (text := _text(s.get('instruction')))][:60]
    if len(steps) > 60:
        option['steps'].append('仅显示前 60 步，请在地图中查看完整导航。')
    _add_line(option, [s.get('polyline') for s in steps])
    return option


def _transit(path):
    option = _option(path, 'transit')
    parts = path.get('segments')
    if not option or not isinstance(parts, list) or not 1 <= len(parts) <= 24:
        return None
    names, lines, walks, times, fares = [], [], [], [], []
    steps = option['steps']
    for part in parts:
        # This view describes public transit; never hide a necessary taxi or train leg.
        if not isinstance(part, dict) or part.get('taxi') or part.get('railway'):
            return None
        walk = part.get('walking')
        if isinstance(walk, dict) and walk:
            meters, seconds = _number(walk.get('distance')), _duration(walk)
            walks.append(meters)
            times.append(seconds)
            if meters:
                summary = f'步行 {round(meters)} 米'
                if seconds:
                    summary += f'，约 {math.ceil(seconds/60)} 分钟'
                steps.append(summary)
                lines.extend([s.get('polyline') for s in _rows(walk.get('steps'))] or [walk.get('polyline')])
        entrance = _text(_field(part.get('entrance'), 'name'))
        if entrance:
            steps.append(f'从{entrance}进站')
        buses = _rows(_field(part.get('bus'), 'buslines'))
        if not buses and (part.get('bus') or not isinstance(walk, dict) or not walk):
            return None
        if buses:
            bus = buses[0]  # Other lines in one segment serve the same ride, not extra transfers.
            name = _text(bus.get('name'))
            if not name:
                return None
            names.append(re.split('[（(]', name)[0])
            fares.append(_number(_field(part.get('cost'), 'transit_fee')))
            start = _text(_field(bus.get('departure_stop'), 'name'))
            end = _text(_field(bus.get('arrival_stop'), 'name'))
            via = _number(bus.get('via_num'))
            ride = [start and start + '上车', '乘' + name, f'乘坐 {int(via) + 1} 站' if via is not None else '',
                    end and end + '下车']
            steps.append('，'.join(filter(None, ride)))
            lines.append(bus.get('polyline'))
        exit_name = _text(_field(part.get('exit'), 'name'))
        if exit_name:
            steps.append(f'从{exit_name}出站')
    if not names:
        return None
    option.update(title=' → '.join(names), transfers=len(names) - 1)
    distance = _number(path.get('walking_distance'))
    if distance is not None:
        option['walkMeters'] = round(distance)
    elif walks and None not in walks:
        option['walkMeters'] = round(sum(walks))
    if times and None not in times:
        option['walkSeconds'] = math.ceil(sum(times))
    fare = _number(_field(path.get('cost'), 'transit_fee'))
    if fare is None and None not in fares:
        fare = round(sum(fares), 2)
    if fare is not None:
        option['cost'] = fare
    _add_line(option, lines)
    return option


def _taxi_price(route):
    # v5 puts its whole-trip taxi estimate in different fields for each mode.
    paths = _rows(_field(route, 'paths'))
    cost = _field(route, 'cost')
    first = paths[0].get('cost') if paths else None
    return (_number(_field(route, 'taxi_cost')) or _number(_field(cost, 'taxi_fee'))
            or _number(_field(cost, 'taxi')) or _number(_field(first, 'taxi')))


def _recommend(options):
    def arduous(o):
        return o['transfers'] >= 2 or o.get('walkMeters', 0) >= 1500

    walk = min((o for o in options if o['mode'] == 'walking'), key=lambda o: o['seconds'], default=None)
    taxi = next((o for o in options if o['mode'] == 'taxi'), None)
    if walk and walk['meters'] <= 900 and walk['seconds'] <= 900:
        return walk, '距离较近，步行可直达'
    buses = sorted((o for o in options if o['mode'] == 'transit'), key=lambda o: o['seconds'])
    if buses:
        # Accept up to ten extra minutes to avoid a long walk or repeated transfers.
        bus = next((o for o in buses if o['seconds'] <= buses[0]['seconds'] + 600 and not arduous(o)), buses[0])
        if taxi:
            saved = (bus['seconds'] - taxi['seconds']) // 60
            if saved >= 30 or (arduous(bus) and saved >= 15):
                return taxi, f'预计比推荐公交省 {saved} 分钟'
        return bus, '公交优先，综合用时、换乘和步行距离'
    if walk and (not taxi or walk['seconds'] <= 1200):
        return walk, '本次未查到可用公交方案，可考虑步行'
    return taxi, '本次未查到可用公交方案，可考虑打车'


async def _compare(client, key, city, result):
    for i, name in enumerate(result['stops']):
        alternatives = []
        try:
            result['points'][i] = await _resolve(client, key, city, name, alternatives)
        except _Unavailable:
            if alternatives:
                result['placeChoices'] = {'index': i, 'names': alternatives[:5]}
            raise
    a, b = result['points']
    params = dict(origin=f"{a['lng']:.6f},{a['lat']:.6f}", destination=f"{b['lng']:.6f},{b['lat']:.6f}",
                  show_fields='cost,polyline')
    if params['origin'] == params['destination']:
        raise _Unavailable('两个地点位置重合，请确认具体出入口')
    roads = dict(params)
    transit = dict(params, city1=a['citycode'], city2=b['citycode'], strategy=0, AlternativeRoute=5)
    if a['id'] and b['id']:
        roads.update(origin_id=a['id'], destination_id=b['id'])
        transit.update(originpoi=a['id'], destinationpoi=b['id'])

    async def query(mode, query_params):
        if mode == 'transit' and not (a['citycode'] and b['citycode']):
            return [], '高德未返回城市编码，暂时无法查询公交', None
        path = 'transit/integrated' if mode == 'transit' else mode
        try:
            data = await _get(client, key, 'direction/' + path, **query_params)
        except _Unavailable as error:
            return [], str(error), None
        route = data.get('route')
        if mode == 'transit':
            choices = [_transit(item) for item in _rows(_field(route, 'transits'))[:5]]
        else:
            choices = [_road(item, mode) for item in _rows(_field(route, 'paths'))[:3]]
        choices = list(filter(None, choices))
        if mode == 'driving' and choices:
            taxi = dict(choices[0], mode='taxi')
            if taxi['title'] == '驾车路线':
                taxi['title'] = '打车路线'
            choices.insert(0, taxi)
        return choices, '' if choices else '未查到可用路线', _taxi_price(route)

    responses = await asyncio.gather(query('transit', transit), query('walking', dict(roads, alternative_route=3)),
                                     query('driving', dict(roads, strategy=32)))
    options = result['options']
    quotes = {}
    for label, (choices, issue, quote) in zip(('公交', '步行', '驾车'), responses):
        options.extend(choices)
        quotes[label] = quote
        if issue:
            result['issues'].append(f'{label} · {issue}')
    if options:
        price = quotes['驾车'] or quotes['公交'] or quotes['步行']
        for option in options:
            if option['mode'] == 'taxi' and price:
                option['cost'] = price
        best, reason = _recommend(options)
        result.update(status='partial' if result['issues'] else 'ok', recommended=options.index(best), reason=reason)


async def segment(city: str, origin: str, destination: str) -> dict:
    result = dict(provider='amap', mode='auto', stops=[origin, destination], status='unavailable', issues=[],
                  points=[None, None], options=[], recommended=None, reason='')
    key = os.getenv('AMAP_WEB_SERVICE_KEY', '').strip()
    if not key:
        result['issues'].append('高德 Web 服务尚未配置')
    elif not city.strip() or origin.strip() == destination.strip() or any(
            not name.strip() or len(name) > 100 or _activity(name.strip()) or name.lower() in ('null', 'undefined')
            for name in result['stops']):
        result['issues'].append('请填写同城、不同的具体起点和终点')
    else:
        logging.getLogger('httpx').addFilter(_omit_urls)
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                await asyncio.wait_for(_compare(client, key, city, result), timeout=22)
        except _Unavailable as error:
            result['issues'].append(str(error))
        except asyncio.TimeoutError:
            result['issues'].append('高德查询超时，请稍后重试')
    for point in result['points']:
        if point:
            point.pop('id')
            point.pop('citycode')
    return result
