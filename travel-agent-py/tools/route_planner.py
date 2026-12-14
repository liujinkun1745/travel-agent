"""Compare one day's three stops using directed road costs from one map provider."""
import asyncio
import os
import re
import unicodedata
from datetime import datetime, timezone
from itertools import permutations

import httpx
from tools.baidu_routes import BaiduRoutes, BaiduRouteError
from tools.osm_routes import OsmRoutes


def provider_for(client):
    key = os.getenv('BAIDU_MAP_AK', '').strip()
    source = os.getenv('TRAVEL_MAP_PROVIDER', '').strip().lower() or ('baidu' if key else 'osm')
    if source == 'baidu' and key:
        return source, BaiduRoutes(client, key)
    if source == 'osm':
        return source, OsmRoutes(client)
    return source, None


def fixed_slots(stops):
    return [i for i, text in enumerate(stops) if re.search(
        r'夜市|夜游|夜景|灯光秀|日出|日落|夕阳|晚餐|早餐|早市|预约|演出|航班|返程|火车站|机场|\d{1,2}[:：]\d{2}', text)]


def _activity(name):
    return re.fullmatch(r'自由活动|自由安排|待定|返程|休息|午餐|晚餐|回程|'
                        r'(?:返回|回到?|入住|前往)?(?:.{0,8}市区|市中心|住宿地|酒店|住处|民宿)(?:休整|修整|休息|入住|自由活动|用餐)?',
                        name)


def _lookup_name(city, name):
    if city in ('北京', '北京市') and name == '故宫':
        return '故宫博物院'
    if '西双版纳' in city or city in ('景洪', '景洪市'):
        if re.fullmatch(r'澜沧江夜市\s*[（(]\s*告庄星光夜市\s*[）)]', name):
            return '告庄星光夜市'
    return name


def _match(city, name, candidates):
    # Do not select the first similarly named business or pick between namesakes.
    def normalize(text):
        text = re.sub(r'\s+[\u1980-\u19df].*$', '', text.strip())
        text = re.sub(r'\s+', '', unicodedata.normalize('NFKC', text)).casefold()
        for prefix in (city.removesuffix('市') + '市', city.removesuffix('市')):
            if len(prefix) >= 2 and text.startswith(prefix) and len(text) > len(prefix) + 1:
                return text[len(prefix):]
        return text
    names = {normalize(name)}
    if name == '曼听公园' and ('西双版纳' in city or city in ('景洪', '景洪市')):
        names.add('曼听御花园')
    exact = [p for p in candidates if normalize(p['name']) in names]
    if len(exact) == 1:
        return exact[0], ''
    return None, '有多个同名地点' if exact else '未找到同城同名地点'


def _path(order, table, with_base):
    indices = [3, *order, 3] if with_base else order
    legs = [table[a][b] for a, b in zip(indices, indices[1:])]
    return dict(order=list(order), legs=legs,
                seconds=sum(leg['seconds'] for leg in legs) if all(legs) else None,
                meters=sum(leg['meters'] for leg in legs) if all(legs) else None)


async def _compare(api, city, names, result):
    points, issues = result['points'], result['issues']
    for i, name in enumerate(names):
        if _activity(name) or len(name) > 100:
            issues.append(f'「{name[:32]}」请补充具体地点')
            continue
        query = _lookup_name(city, name)
        point, reason = _match(city, query, await api.resolve(city, query))
        if point is None:
            issues.append(f'「{name}」{reason}，请调整为更具体的名称')
        elif i < 3 and any(p and (p['lng'], p['lat']) == (point['lng'], point['lat']) for p in points[:i]):
            issues.append(f'「{name}」与其他站点位置重复，园内行程请按现场指引')
        else:
            points[i] = point
    found = [i for i, point in enumerate(points) if point]
    table = [[None] * len(names) for _ in names]
    if len(found) >= 2:
        matrix = await api.matrix([points[i] for i in found], result['mode'])
        for a, start in enumerate(found):
            for b, end in enumerate(found):
                table[start][end] = matrix[a][b]
    default = (0, 1, 2)
    original = _path(default, table, len(names) == 4)
    result['original'] = original
    result['status'] = 'partial' if original['seconds'] is None else 'ok'
    if len(found) != len(names):
        return
    # At most 3! possibilities. Keep the existing order on ties and skip disconnected paths.
    best = original
    for order in permutations(default):
        if any(order[i] != i for i in result['locked']):
            continue
        path = _path(order, table, len(names) == 4)
        if path['seconds'] is None:
            continue
        result['compared'] += 1
        if best['seconds'] is None or path['seconds'] < best['seconds']:
            best = path
    if original['seconds'] is None:
        if best['seconds'] is None:
            issues.append('部分路段没有可用方案，请切换交通方式或核对出入口')
        else:
            issues.append('原顺序有路段未查到，无法比较节省的时间。')
            result['suggestion'] = best
        return
    saving = original['seconds'] - best['seconds']
    # A tiny difference between estimates does not justify moving an activity.
    if saving >= 180:
        result['suggestion'] = best
    elif saving > 0:
        result['minorSaving'] = saving


async def review_route(city, stops, mode, base=None, locked=(), timeout=24):
    names = [*stops, base] if base else list(stops)
    result = dict(mode=mode, stops=stops, base=base or '', status='unavailable', points=[None] * len(names),
                  locked=sorted(set(locked).union(fixed_slots(stops))), compared=0, issues=[],
                  checkedAt=datetime.now(timezone.utc).isoformat(timespec='seconds'))
    async with httpx.AsyncClient(timeout=11.0, headers={'User-Agent': 'TravelAssistantLocalPreview/1.0'}) as client:
        source, api = provider_for(client)
        result['provider'] = source
        if api is None:
            result['issues'].append('地图服务未配置，请使用单段查路线')
        elif source == 'osm' and mode == 'transit':
            result['issues'].append('免密钥模式支持步行和驾车。公交可逐段打开百度地图，或配置服务端百度 AK。')
        else:
            try:
                await asyncio.wait_for(_compare(api, city, names, result), timeout=timeout)
            except (asyncio.TimeoutError, httpx.TimeoutException):
                result['issues'].append('地图查询超时，保留原安排，请稍后重试')
            except BaiduRouteError as exc:
                result['issues'].append(str(exc))
            except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, RuntimeError):
                result['issues'].append('地图服务暂时不可用，请稍后重试或检查服务配额')
    return result
