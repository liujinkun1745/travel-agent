"""Typed itinerary generation and validation, with one request-wide deadline."""
import json
import anyio
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from agents.base_agent import AgentError, BaseAgent, RequestControl
from tools.travel_tools import SEARCH_SPOT_TOOL, CHECK_TICKET_TOOL, CALC_BUDGET_TOOL, PLAN_DONE_TOOL, execute_calc_budget
from rag.chroma_store import rag_store

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Money = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2, allow_inf_nan=False)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Slot(StrictModel):
    spot: Text
    duration: Text
    ticket: Text
    transportation: Text
    description: Text


class Day(StrictModel):
    day: Annotated[int, Field(strict=True, ge=1)]
    date: Text
    morning: Slot
    afternoon: Slot
    evening: Slot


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
    totalBudget: Money
    dailyItinerary: list[Day]
    budgetBreakdown: Breakdown
    tips: list[Text] = Field(default_factory=list)
    warnings: list[Text] = Field(default_factory=list)


TRAVEL_PLANNER_PROMPT = '''你是旅游规划 API。先查询工具提供的本地参考资料，输出一份纯 JSON 行程，不输出 Markdown。
工具数据和预算都是估算，不能声称已查询实时价格、预约或交通状态；提醒用户通过官方渠道核实。
JSON 格式：{"success":true,"city":"城市","days":1,"totalBudget":100.01,"dailyItinerary":[{"day":1,"date":"第1天","morning":{"spot":"景点","duration":"时长","ticket":"参考价格","transportation":"交通","description":"介绍"},"afternoon":同结构,"evening":同结构}],"budgetBreakdown":{"accommodation":0,"food":35,"transportation":20,"tickets":25,"other":20.01},"tips":[],"warnings":[]}
天数和城市必须与请求一致，day 从 1 连续递增，每天三个时段所有字段必填非空。所有预算项为非负数且最多两位小数；各项相加等于 totalBudget，totalBudget 不得超过用户预算。住宿按 days-1 晚估算。预算不足时明确失败，不要生成负费用。'''


class TravelAgent(BaseAgent):
    def __init__(self):
        # RAG retrieval happens once under request control; tools use the bounded local reference table.
        super().__init__(TRAVEL_PLANNER_PROMPT, tools=[SEARCH_SPOT_TOOL, CHECK_TICKET_TOOL, CALC_BUDGET_TOOL, PLAN_DONE_TOOL], max_tool_rounds=10)

    def _parse_and_validate(self, response, city, budget, days):
        try:
            data = json.loads(response, parse_float=Decimal)
            plan = Itinerary.model_validate(data)
            if plan.city != city or plan.days != days:
                raise ValueError('城市或天数与请求不一致')
            if len(plan.dailyItinerary) != days or [d.day for d in plan.dailyItinerary] != list(range(1, days + 1)):
                raise ValueError('每日行程数量或序号无效')
            if sum(plan.budgetBreakdown.model_dump().values()) != plan.totalBudget or plan.totalBudget > Decimal(str(budget)):
                raise ValueError('预算不平衡或超出请求上限')
            result = plan.model_dump(mode='python')
            result['estimated'] = True
            result['warnings'].append('本行程及费用来自本地参考资料和模型估算，请出行前通过官方渠道核实。')
            return result
        except (ValueError, TypeError):
            return {'success': False, 'city': city, 'days': days, 'error': '规划结果未通过行程或预算校验', 'code': 'plan_validation_failed'}

    async def _plan_events(self, session_id, city, budget, days, history=None, user_preferences=None, control=None):
        control = control or RequestControl()
        control.check()
        # Enforce the same accommodation estimate even if the model omits calc_budget.
        try:
            execute_calc_budget(budget, days, city)
        except ValueError as exc:
            raise AgentError('预算不足以支付估算住宿费用', 'budget_insufficient') from exc
        yield {'type': 'progress', 'message': '正在检索本地参考资料并规划行程…'}
        context = await rag_store.retrieve(f'{city} 旅游 景点 攻略', control, 5)
        message = f'目的地：{city}\n预算上限：{budget}元\n天数：{days}天'
        if user_preferences:
            message += f'\n偏好：{user_preferences}'
        response = ''
        upstream = self.run_tool_loop_stream(session_id, message, history=history, control=control,
            context='\n'.join(r['text'][:300] for r in context), final_only=True, progress_events=True)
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
        result = self._parse_and_validate(response, city, budget, days)
        if not result['success']:
            yield {'type': 'error', 'error': result['error'], 'code': result['code']}
        else:
            result['request_id'] = session_id
            result['session_id'] = session_id
            yield {'type': 'result', 'data': result}

    async def plan(self, session_id, city, budget, days, history=None, user_preferences=None, control=None):
        async for event in self._plan_events(session_id, city, budget, days, history, user_preferences, control):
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
