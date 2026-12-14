"""Typed itinerary generation and validation, with one request-wide deadline."""
import json
import logging
import re
import time
import anyio
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from agents.base_agent import AgentError, BaseAgent, RequestControl
from tools.travel_tools import (
    SEARCH_SPOT_TOOL, CHECK_TICKET_TOOL, budget_rates, lodging_estimate, normalize_city,
)
from tools.budget import BudgetOptions, BudgetRequest, estimate_budget
from rag.chroma_store import rag_store
from tools.route_planner import fixed_slots, review_route

logger = logging.getLogger(__name__)

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Money = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2, allow_inf_nan=False)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Slot(StrictModel):
    spot: Text = Field(max_length=500)
    duration: Text
    ticket: Text = Field(max_length=500)
    transportation: Text
    description: Text


class Day(StrictModel):
    day: Annotated[int, Field(strict=True, ge=1)]
    date: Text
    morning: Slot
    afternoon: Slot
    evening: Slot


def _unique_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('重复字段')
    return obj


def _read_plan_json(raw):
    """Allow one structural delimiter correction. Never synthesize content or complete a truncated response."""
    try:
        return json.loads(raw, parse_float=Decimal, object_pairs_hook=_unique_fields)
    except json.JSONDecodeError as exc:
        if exc.msg != "Expecting ',' delimiter" or exc.pos >= len(raw):
            raise
        before, after = raw[:exc.pos], raw[exc.pos:]
        if after.startswith('，'):
            fixed = before + ',' + after[1:]
        elif re.match(r'"[A-Za-z_][A-Za-z_0-9]*"\s*:', after) or (
                before.rstrip().endswith('}') and after.startswith('{')):
            fixed = before + ',' + after
        elif before.rstrip().endswith('}') and after.startswith(']'):
            fixed = before + '}' + after
        elif before.rstrip().endswith('}') and re.match(r'}\s*]', after):
            fixed = before + after[1:]
        else:
            raise
    return json.loads(fixed, parse_float=Decimal, object_pairs_hook=_unique_fields)


def known_minutes(duration):
    # Only count unambiguous units, using the low end of a range. Leave e.g. 半天 undetermined.
    match = re.fullmatch(r'(?:约)?(\d{1,3}(?:\.\d{1,2})?)(?:[-~至–]\d+(?:\.\d+)?)?(小时|分钟|h|min)',
                         duration.replace(' ', ''), re.IGNORECASE)
    if not match:
        return 0
    return float(match[1]) * (60 if match[2].lower() in ('小时', 'h') else 1)


class Breakdown(StrictModel):
    accommodation: Money
    food: Money
    transportation: Money
    tickets: Money
    other: Money


class Itinerary(StrictModel):
    success: Literal[True]
    city: Text
    days: Annotated[int, Field(strict=True, ge=1, le=30)]
    totalBudget: Money | None = Field(default=None, validation_alias=AliasChoices('totalBudget', 'total_budget'))
    dailyItinerary: list[Day]
    budgetBreakdown: Breakdown | None = Field(default=None, validation_alias=AliasChoices('budgetBreakdown', 'breakdown'))
    tips: list[Text] = Field(default_factory=list)
    warnings: list[Text] = Field(default_factory=list)


TRAVEL_PLANNER_PROMPT = '''你是旅游规划 API。参考可用的本地资料，输出一份纯 JSON 行程，不输出 Markdown。不能声称已查询实时价格、预约或交通状态。
spot 只填一个可在地图搜索的真实地点全名。连续游览同一园区时沿用园区全名，分区和活动写入 description，换乘方式写入 transportation。
住宿地点未知时，以实际安排的最后一个公共地点结束当日路线，不得虚构酒店或地址，也不要输出返回酒店的套话。
根对象包含 success（true）、city（目的地）、days（全程总天数）、dailyItinerary（每天一个对象）、tips 和 warnings（字符串数组）。
以下仅展示 dailyItinerary 中单个元素的结构。必须逐一输出用户要求的全部日序号：
{"day":1,"date":"第1天",
"morning":{"spot":"景点全名","duration":"2小时","ticket":"免费","transportation":"交通","description":"介绍"},
"afternoon":{"spot":"景点全名","duration":"3小时","ticket":"参考25元","transportation":"交通","description":"介绍"},
"evening":{"spot":"景点全名","duration":"1小时","ticket":"免费","transportation":"交通","description":"介绍"}}
每天三个时段各填五个非空字符串，description 简要说明看点或玩法。date 写“第N天”。字符串内引用名称请用中文引号。用英文逗号分隔各字段及每天的对象。
tips 和 warnings 合计至多三条，限本次行程中可执行的具体提醒，例如哪天哪个场馆需预约、哪段路要留意末班车。没有则用空数组。不要重复景点介绍，不写资料未收录、以官方为准、预算估算等通用声明。连续游览同一景区无需提醒。
预算是所有人合计的上限。参考给出的食宿预留和消费档次选景点，预算紧张时优先免费景点和短距离交通。无需分完预算，不要返回费用汇总，程序会根据实际行程计算。
ticket 仅填每人单次门票。参考资料明确时填写“免费”“60元”或“旺季60元，淡季40元”等，预约要求和可选消费放在 description。无可靠价格写“待核实”，不虚构票价。'''


class TravelAgent(BaseAgent):
    def __init__(self):
        # RAG retrieval happens once under request control; tools use the bounded local reference table.
        super().__init__(TRAVEL_PLANNER_PROMPT, tools=[SEARCH_SPOT_TOOL, CHECK_TICKET_TOOL], max_tool_rounds=10)

    @staticmethod
    def _read_itinerary(response, city):
        try:
            raw = response.strip()
            # Accept a single fenced document, never extract a fragment from mixed output.
            fenced = re.fullmatch(r'```(?:json)?[ \t]*\r?\n(.*?)\r?\n```', raw, re.I | re.S)
            data = _read_plan_json(fenced[1] if fenced else raw)
            plan = Itinerary.model_validate(data)
        except ValidationError as exc:
            loc = exc.errors(include_input=False, include_url=False)[0]['loc']
            if loc and loc[0] in ('budgetBreakdown', 'breakdown', 'totalBudget', 'total_budget'):
                raise AgentError('AI 返回的预算金额缺失或格式有误，请重新规划', 'plan_validation_failed') from None
            if len(loc) > 1 and loc[0] == 'dailyItinerary' and isinstance(loc[1], int):
                slots = {'morning': '上午', 'afternoon': '下午', 'evening': '晚上'}
                slot = slots.get(loc[2], '') if len(loc) > 2 else ''
                raise AgentError(f'第{loc[1] + 1}天{slot}的行程信息不完整，请重新规划', 'plan_validation_failed') from None
            raise AgentError('AI 返回的行程字段缺失或格式有误，请重新规划', 'plan_validation_failed') from None
        except json.JSONDecodeError as exc:
            logger.warning('Invalid itinerary JSON: %s, position=%d', exc.msg, exc.pos)
            raise AgentError('AI 返回的行程格式无法读取，请重新规划', 'plan_validation_failed') from None
        except (ValueError, TypeError):
            raise AgentError('AI 返回的行程格式无法读取，请重新规划', 'plan_validation_failed') from None

        if normalize_city(plan.city) != normalize_city(city):
            raise AgentError('生成的目的地与所选城市不一致，请重新规划', 'plan_validation_failed')
        for day in plan.dailyItinerary:
            if sum(known_minutes(s.duration) for s in (day.morning, day.afternoon, day.evening)) > 24 * 60:
                raise AgentError(f'第{day.day}天的游览时长超过24小时，请重新规划', 'plan_validation_failed')
        return plan

    def _parse_and_validate(self, response, city, budget, days, budget_options=None):
        def invalid(message):
            return {'success': False, 'city': city, 'days': days, 'error': message, 'code': 'plan_validation_failed'}

        try:
            plan = response if isinstance(response, Itinerary) else self._read_itinerary(response, city)
        except AgentError as exc:
            return invalid(str(exc))
        if plan.days != days or [d.day for d in plan.dailyItinerary] != list(range(1, days + 1)):
            return invalid(f'未能生成完整的{days}天行程，请重新规划')
        result = plan.model_dump(mode='python')
        if budget_options is None and plan.budgetBreakdown is not None:
            # Older direct callers can still validate complete, pre-priced documents.
            total = sum(plan.budgetBreakdown.model_dump().values())
            if 'totalBudget' in plan.model_fields_set and plan.totalBudget != total:
                return invalid('AI 给出的费用合计与明细不符，请重新规划')
            if total > Decimal(str(budget)):
                return invalid('预计费用超出预算，请重新规划或调整偏好')
            _, lodging_floor = lodging_estimate(city, days)
            lodging = plan.budgetBreakdown.accommodation
            if lodging < lodging_floor or (days == 1 and lodging != 0):
                return invalid('住宿费与旅行晚数不符，请重新规划')
            result['totalBudget'] = total
        else:
            cost_days = [dict(stops=[dict(spot=s.spot, ticket=s.ticket) for s in (d.morning, d.afternoon, d.evening)],
                              legs=[None, None]) for d in plan.dailyItinerary]
            result.update(estimate_budget(BudgetRequest(city=city, budget=budget, days=cost_days,
                                                        budgetOptions=budget_options or BudgetOptions())))
        result['city'] = city
        result['estimated'] = True
        result['tips'] = list(dict.fromkeys(plan.tips))
        result['warnings'] = [item for item in dict.fromkeys(plan.warnings) if item not in result['tips']]
        return result

    async def _complete_days(self, session_id, city, message, plan, missing, control):
        # One short, tool-free request. Do not resend the full itinerary or conversation history.
        existing = {d.day: [s.spot[:80] for s in (d.morning, d.afternoon, d.evening)] for d in plan.dailyItinerary}
        prompt = (message + '\n已安排的景点（按天）：' + json.dumps(existing, ensure_ascii=False)
                  + '\n只补充' + '、'.join(f'第{i}天' for i in missing) + '，与已有日期衔接，不重复已有景点。'
                  + '使用相同的 JSON 根对象，dailyItinerary 仅包含缺失的日期，保留原 day 编号。')
        writer = BaseAgent(TRAVEL_PLANNER_PROMPT, tools=[], model=self.model, temperature=.2, max_tool_rounds=1)
        writer.client = self.client
        raw = await writer.run_tool_loop(session_id, prompt, control=control, json_output=True)
        control.check()
        extra = self._read_itinerary(raw, city)
        if sorted(d.day for d in extra.dailyItinerary) != missing:
            raise AgentError('补充的日期与缺失日期不一致', 'plan_validation_failed')
        # A new day number alone cannot turn an exact copy into a new day's plan.
        for day in extra.dailyItinerary:
            if any((day.morning, day.afternoon, day.evening) == (d.morning, d.afternoon, d.evening)
                   for d in plan.dailyItinerary):
                raise AgentError('补充的行程与其他日期完全重复', 'plan_validation_failed')
            plan.dailyItinerary.append(day)
        plan.tips.extend(extra.tips)
        plan.warnings.extend(extra.warnings)

    async def _plan_events(self, session_id, city, budget, days, history=None, user_preferences=None, control=None,
                           route_mode=None, budget_options=None):
        control = control or RequestControl()
        control.check()
        party = budget_options or BudgetOptions()
        nightly, meals, reserve = budget_rates(city, party.tier)
        lodging_floor = nightly * (days - 1) * party.rooms
        if Decimal(str(budget)) < lodging_floor:
            raise AgentError(f'按所选档次，{party.rooms}间房住{days - 1}晚预计需{lodging_floor}元，已超出总预算。请调整住宿或天数。', 'budget_insufficient')
        yield {'type': 'progress', 'message': '正在检索本地参考资料并规划行程…'}
        context = await rag_store.retrieve(f'{city} 旅游 景点 攻略', control, 5)
        message = f'目的地：{city}\n预算上限：{budget}元\n天数：{days}天'
        tier = {'economy':'经济', 'comfort':'舒适', 'premium':'品质'}[party.tier]
        message += f'\n全程{party.people}人，{tier}档，{party.rooms}间房住{days - 1}晚预计{lodging_floor}元。'
        message += f'餐饮及备用金预计{(meals + reserve) * party.people * days}元。以上均为全团参考金额。'
        if user_preferences:
            message += f'\n偏好：{user_preferences}'
        if route_mode:
            mode = {'driving': '驾车', 'walking': '步行', 'transit': '公交',
                    'auto': '默认地铁和公交优先，短途步行，公交不便时考虑打车，尊重用户明确的出行偏好'}[route_mode]
            message += f'\n市内主要交通方式：{mode}。尽量将邻近地点安排在同一天，考虑开放时间、换乘和游览时长。'
            message += '需要预约或固定时段的活动请在介绍中明确写出。交通时间只可估算，程序将在生成后单独核对地图。'
        expected = list(range(1, days + 1))
        schedule = '、'.join(map(str, expected))
        requirement = (f'\n请生成完整的{days}天行程。dailyItinerary 必须有{days}个对象，day 依次为{schedule}，'
                       f'共{3 * days}个时段。最后一天是第{days}天，检查无遗漏后再输出。')
        response = ''
        upstream = self.run_tool_loop_stream(session_id, message + requirement, history=history, control=control,
            context='\n'.join(r['text'][:300] for r in context), final_only=True, progress_events=True, json_output=True)
        try:
            async for item in upstream:
                if isinstance(item, dict):
                    yield item
                else:
                    response += item
        finally:
            with anyio.move_on_after(2, shield=True):
                await upstream.aclose()
        control.check()
        try:
            plan = self._read_itinerary(response, city)
            numbers = [d.day for d in plan.dailyItinerary]
            if numbers != expected or plan.days != days:
                logger.warning('Itinerary day mismatch: requested=%d declared=%d returned=%d indices=%s',
                               days, plan.days, len(numbers), numbers[:30])
            if not numbers or len(set(numbers)) != len(numbers) or not set(numbers).issubset(expected):
                raise AgentError('行程日期为空、重复或超出出行天数，请重新规划', 'plan_validation_failed')
            missing = sorted(set(expected) - set(numbers))
            if missing:
                label = '、'.join(f'第{i}天' for i in missing)
                if len(missing) > 3:
                    raise AgentError(f'只生成了{len(numbers)}天行程，请分段规划或重新规划', 'plan_validation_failed')
                control.check()
                yield {'type':'progress', 'message':f'保留已规划的{len(numbers)}天，正在补齐{label}…'}
                control.check()
                try:
                    await self._complete_days(session_id, city, message, plan, missing, control)
                except AgentError as exc:
                    if exc.code not in ('plan_validation_failed', 'invalid_stream'):
                        raise
                    raise AgentError(f'{label}未能补齐，请重新规划', 'plan_validation_failed') from None
            # Day numbers, not a repeated model-generated count, determine the order.
            plan.dailyItinerary.sort(key=lambda d: d.day)
            plan.days = days
            # After a repair, a legacy quote for the original subset no longer applies.
            result = self._parse_and_validate(plan, city, budget, days, party if missing else budget_options)
        except AgentError as exc:
            if exc.code != 'plan_validation_failed':
                raise
            yield {'type':'error', 'code':exc.code, 'error':str(exc)}
            return
        if not result['success']:
            yield {'type': 'error', 'error': result['error'], 'code': result['code']}
        else:
            if route_mode == 'auto':
                # Resolve only the day on screen. Provider results stay out of saved itineraries.
                result['routeMode'] = 'auto'
            elif route_mode:
                result['routeMode'] = route_mode
                # Leave time to deliver the plan even when an external map is slow.
                until = time.monotonic() + min(28, control.check() - 2)
                for day in result['dailyItinerary']:
                    remaining = until - time.monotonic()
                    if remaining < 2:
                        result['warnings'].append('部分日期未完成地图核对，可在当天行程里单独测算。')
                        break
                    yield {'type': 'progress', 'message': f"正在核对第{day['day']}天的地点与交通耗时…"}
                    control.check()
                    slots = [day[key] for key in ('morning', 'afternoon', 'evening')]
                    # Preserve the evening by default. The user can unlock flexible slots on review.
                    locked = sorted({2, *fixed_slots([s['description'] for s in slots])})
                    day['route'] = await review_route(city, [s['spot'] for s in slots], route_mode,
                                                      locked=locked, timeout=min(24, remaining))
                    if day['route']['status'] == 'unavailable':
                        if day['day'] < days:
                            result['warnings'].append('地图服务未完成核对，后续日期保留原计划，可按天重试。')
                        break
                control.check()
            result['request_id'] = session_id
            result['session_id'] = session_id
            yield {'type': 'result', 'data': result}

    async def plan(self, session_id, city, budget, days, history=None, user_preferences=None, control=None,
                   route_mode=None, budget_options=None):
        async for event in self._plan_events(session_id, city, budget, days, history, user_preferences, control, route_mode, budget_options):
            if event['type'] == 'result':
                return event['data']
            if event['type'] == 'error':
                return {'success': False, 'city': city, 'days': days, 'error': event['error'], 'code': event['code']}

    async def plan_stream(self, **kwargs):
        upstream = self._plan_events(**kwargs)
        try:
            async for event in upstream:
                yield event
        finally:
            with anyio.move_on_after(2, shield=True):
                await upstream.aclose()


travel_agent = TravelAgent()
