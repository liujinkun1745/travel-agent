"""根据行程明细核算全团费用。预算上限只用于比较，不参与定价。"""
import re
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from tools.travel_tools import budget_rates


class BudgetModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


class BudgetOptions(BudgetModel):
    people: int = Field(default=1, strict=True, ge=1, le=20)
    rooms: int = Field(default=1, strict=True, ge=1, le=20)
    tier: Literal['economy', 'comfort', 'premium'] = 'comfort'

    @model_validator(mode='after')
    def check_rooms(self):
        if self.rooms > self.people:
            raise ValueError('房间数不能超过出行人数')
        return self


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Money = Annotated[Decimal, Field(ge=0, le=1_000_000, decimal_places=2, allow_inf_nan=False)]


class BudgetStop(BudgetModel):
    spot: Text
    ticket: Text


class BudgetLeg(BudgetModel):
    mode: Literal['walking', 'transit', 'taxi', 'driving']
    cost: Money | None = None


class BudgetDay(BudgetModel):
    stops: list[BudgetStop] = Field(min_length=3, max_length=3)
    legs: list[BudgetLeg | None] = Field(min_length=2, max_length=2)


class BudgetRequest(BudgetModel):
    city: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    budget: Money = Field(ge=100)
    budgetOptions: BudgetOptions
    days: list[BudgetDay] = Field(min_length=1, max_length=30)


_PRICE = r'([0-9]{1,6}(?:\.[0-9]{1,2})?)'
_SEASONS = rf'(旺季|淡季){_PRICE}元[，,、/；;]?(旺季|淡季){_PRICE}元'
_RANGE = rf'{_PRICE}元?[-~～—–至]{_PRICE}元'
_TIERS = {'economy': '经济', 'comfort': '舒适', 'premium': '品质'}
_MODES = {'walking': '步行', 'transit': '公交', 'taxi': '打车', 'driving': '驾车'}


def _ticket(text):
    """仅识别完整、明确的人均票价表达，避免将年龄、索道等其他数字当成门票。"""
    if re.search(r'[0-9]\s+[0-9]', text):
        return None, False
    text = re.sub(r'\s+', '', text)
    text = re.sub(r'[（(，,](?:需(?:提前|实名)?预约|以官方(?:公告)?为准)[）)]?$', '', text)
    text = re.sub(r'^(?:成人票|门票|全天票)[：:]?', '', text)
    if text in {'免费', '免票', '免门票', '无需门票', '免费入园', '免费开放'}:
        return Decimal(0), False
    text = re.sub(r'^(?:参考价?[：:]?)?(?:约|按)?', '', text)
    text = re.sub(r'(?:/人|每人|预留|左右)$', '', text)
    seasons = re.fullmatch(_SEASONS, text)
    if seasons and seasons[1] != seasons[3]:
        return max(Decimal(seasons[2]), Decimal(seasons[4])), True
    interval = re.fullmatch(_RANGE, text)
    if interval and Decimal(interval[1]) <= Decimal(interval[2]):
        return Decimal(interval[2]), True
    exact = re.fullmatch(_PRICE + '元', text) or re.fullmatch('[¥￥]' + _PRICE + '元?', text)
    return (Decimal(exact[1]), False) if exact else (None, False)


def _tickets(day, number, people):
    # 同日同名景区只计一次。若多个时段给出了互相矛盾的票价，保留待核实状态。
    venues = {}
    for stop in day.stops:
        prices = venues.setdefault(stop.spot, {})
        price, upper = _ticket(stop.ticket)
        if price is not None:
            prices[price] = upper or prices.get(price, False)
    for name, prices in venues.items():
        label = f'第{number}天 {name}'
        if len(prices) != 1:
            yield {'label': label + ' · 票价待核实', 'amount': None}
            continue
        price, upper = next(iter(prices.items()))
        basis = f'{price}元 × {people}人' if price else '免费'
        if upper:
            basis += '（按上限）'
        yield {'label': label + ' · ' + basis, 'amount': price * people}


def _transport(day, number, people):
    for index, leg in enumerate(day.legs):
        start, end = day.stops[index].spot, day.stops[index + 1].spot
        if start == end:
            continue
        label = f'第{number}天 {start} → {end}'
        amount = None
        if leg is None:
            label += ' · 待查路线'
        elif leg.mode == 'walking':
            label += ' · 步行'
            amount = Decimal(0)
        elif leg.mode == 'driving':
            label += ' · 驾车油费及路费待核实'
        elif leg.cost is None:
            label += f' · {_MODES[leg.mode]}费用待核实'
        elif leg.mode == 'transit':
            label += f' · 公交 {leg.cost}元 × {people}人'
            amount = leg.cost * people
        else:
            cars = (people + 3) // 4
            label += f' · 打车 {leg.cost}元 × {cars}辆（每车最多4人）'
            amount = leg.cost * cars
        yield {'label': label, 'amount': amount}


def estimate_budget(request: BudgetRequest) -> dict:
    options = request.budgetOptions
    people, rooms, tier = options.people, options.rooms, options.tier
    days = len(request.days)
    nightly, meals, reserve = budget_rates(request.city, tier)
    room_nights, person_days = rooms * (days - 1), people * days
    items = {
        'accommodation': [{'label': f'{nightly}元 × {rooms}间 × {days - 1}晚' if room_nights else '一日游无需过夜',
                           'amount': Decimal(nightly * room_nights)}],
        'food': [{'label': f'{meals}元 × {people}人 × {days}天', 'amount': Decimal(meals * person_days)}],
        'transportation': [],
        'tickets': [],
        'other': [{'label': f'备用金 {reserve}元 × {people}人 × {days}天', 'amount': Decimal(reserve * person_days)}],
    }
    for number, day in enumerate(request.days, 1):
        items['tickets'].extend(_tickets(day, number, people))
        items['transportation'].extend(_transport(day, number, people))

    breakdown = {key: sum((row['amount'] for row in rows if row['amount'] is not None), Decimal(0))
                 for key, rows in items.items()}
    total = sum(breakdown.values())
    pending = sum(row['amount'] is None for rows in items.values() for row in rows)
    suggestions = []
    if total > request.budget:
        for lower in ('comfort', 'economy'):
            room, meal, _ = budget_rates(request.city, lower)
            saving = (nightly - room) * room_nights + (meals - meal) * person_days
            if saving > 0:
                suggestions.append(f'改用{_TIERS[lower]}档，住宿和餐饮预计可省{saving}元。')
        if not suggestions:
            suggestions.append('当前已是经济档，可优先调整收费景点或比较公交和打车费用。')

    return {
        'budgetLimit': request.budget,
        'budgetOptions': options.model_dump(),
        'totalBudget': total,
        'budgetBreakdown': breakdown,
        'budgetEstimate': {'items': items, 'pending': pending, 'suggestions': suggestions},
    }
