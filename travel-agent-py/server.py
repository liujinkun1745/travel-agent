"""Internal stateless Agent service. Java owns authentication and durable history."""
import asyncio
import hmac
import logging
import os
import time
import anyio
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from agents.base_agent import AgentError, RequestControl
from agents.chat_agent import chat_agent
from agents.travel_agent import Money, travel_agent
from agents.json_codec import dumps
from rag.chroma_store import rag_store
from tools.route_planner import review_route
from tools.amap_routes import segment
from tools.budget import BudgetOptions, BudgetRequest, estimate_budget

# Map requests contain search coordinates and may include a server API key.
logging.getLogger('httpx').setLevel(logging.WARNING)

app = FastAPI(title='旅游 Agent 内部服务', version='2.0.0')


@app.middleware('http')
async def require_internal_token(request: Request, call_next):
    if request.url.path.startswith('/agent/'):
        expected = os.getenv('AGENT_INTERNAL_TOKEN', '')
        if not expected:
            return JSONResponse({'error': 'Agent 内部令牌尚未配置', 'code': 'service_unconfigured'}, status_code=503)
        supplied = request.headers.get('X-Agent-Token', '')
        if not hmac.compare_digest(supplied.encode('utf-8'), expected.encode('utf-8')):
            return JSONResponse({'error': 'Agent 内部认证失败', 'code': 'unauthorized'}, status_code=401)
    return await call_next(request)


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20000)]


class HistoryMessage(BaseModel):
    model_config = ConfigDict(extra='forbid')
    role: Literal['user', 'assistant']
    content: Text


class RequestBase(BaseModel):
    model_config = ConfigDict(extra='forbid')
    session_id: str | None = Field(default=None, max_length=128)
    history: list[HistoryMessage] = Field(default_factory=list, max_length=20)


RouteMode = Literal['driving', 'walking', 'transit', 'auto']
Place = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class RouteRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    city: Place
    stops: list[Place] = Field(min_length=2, max_length=3)
    mode: RouteMode
    base: Place | None = None
    locked: list[Annotated[int, Field(strict=True, ge=0, le=2)]] = Field(default_factory=list, max_length=3)

    @field_validator('locked')
    @classmethod
    def unique_locks(cls, values):
        if len(set(values)) != len(values):
            raise ValueError('固定时段不能重复')
        return values

    @model_validator(mode='after')
    def route_shape(self):
        if self.mode == 'auto':
            if len(self.stops) != 2 or self.stops[0] == self.stops[1] or self.base or self.locked:
                raise ValueError('单段推荐需要不同的起点和终点')
        elif len(self.stops) != 3:
            raise ValueError('每日路线需要三个地点')
        return self


class PlanRequest(RequestBase):
    city: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    budget: Money = Field(ge=100, le=1_000_000)
    budget_options: BudgetOptions = Field(default_factory=BudgetOptions)
    days: Annotated[int, Field(strict=True, ge=1, le=30)]
    user_preferences: str | None = Field(default=None, max_length=2000)
    route_mode: RouteMode | None = None


class ChatRequest(RequestBase):
    message: Text


def json_response(value, status_code=200):
    return Response(dumps(value), status_code=status_code, media_type='application/json')


def sse(event):
    return 'data: ' + dumps(event) + '\n\n'


def error_event(exc):
    if isinstance(exc, AgentError):
        return {'type': 'error', 'error': str(exc), 'code': exc.code}
    return {'type': 'error', 'error': 'Agent 处理失败', 'code': 'agent_error'}


@app.get('/health')
async def health():
    configured = bool(os.getenv('DEEPSEEK_API_KEY') or os.getenv('SILICONFLOW_API_KEY'))
    return {'status': 'degraded', 'service': '旅游 Agent 服务', 'timestamp': time.time(),
            'model': {'name': chat_agent.model, 'configured': configured,
                      'status': 'unverified' if configured else 'unconfigured',
                      'note': '未执行付费模型探测；配置存在不代表服务连通'},
            'rag': rag_store.get_stats(), 'stateless': True}


def plan_arguments(request, request_id, control):
    return dict(session_id=request_id, city=request.city, budget=request.budget, days=request.days,
                history=[m.model_dump() for m in request.history], user_preferences=request.user_preferences,
                route_mode=request.route_mode, budget_options=request.budget_options, control=control)


@app.post('/agent/budget')
async def budget(request: BudgetRequest):
    return json_response(estimate_budget(request))


@app.post('/agent/routes')
async def routes(request: RouteRequest):
    if request.mode == 'auto':
        if os.getenv('TRAVEL_MAP_PROVIDER', '').lower() == 'off':
            raise HTTPException(status_code=503, detail='地图服务未启用')
        return await segment(request.city, *request.stops)
    return await review_route(**request.model_dump())


@app.post('/agent/plan')
async def agent_plan(request: PlanRequest):
    request_id, control = str(uuid4()), RequestControl()
    try:
        result = await travel_agent.plan(**plan_arguments(request, request_id, control))
        result.update(request_id=request_id, session_id=request_id)
        return json_response(result)
    except AgentError as exc:
        status_code = 422 if exc.code == 'budget_insufficient' else 504 if exc.code == 'deadline_exceeded' else 502
        return json_response({'success': False, 'request_id': request_id, 'error': str(exc), 'code': exc.code},
                             status_code)
    except Exception:
        return json_response({'success': False, 'request_id': request_id, 'error': 'Agent 处理失败', 'code': 'agent_error'}, 500)
    finally:
        control.cancel()


@app.post('/agent/plan/stream')
async def agent_plan_stream(request: PlanRequest):
    request_id, control = str(uuid4()), RequestControl()

    async def generate():
        terminal = False
        upstream = travel_agent.plan_stream(**plan_arguments(request, request_id, control))
        try:
            async for event in upstream:
                if event.get('type') not in {'progress', 'result', 'error'}:
                    raise AgentError('无效的规划事件', 'invalid_stream')
                terminal = event['type'] in {'result', 'error'}
                yield sse(event)
                if terminal:
                    return
            raise AgentError('规划未返回终止事件', 'invalid_stream')
        except (asyncio.CancelledError, GeneratorExit):
            raise
        except Exception as exc:
            if not terminal:
                yield sse(error_event(exc))
        finally:
            control.cancel()
            with anyio.move_on_after(2, shield=True):
                await upstream.aclose()

    return stream_response(generate(), request_id)


@app.post('/agent/chat')
async def agent_chat(request: ChatRequest):
    request_id, control = str(uuid4()), RequestControl()

    async def generate():
        upstream = chat_agent.chat_stream(request.session_id or request_id, request.message,
            history=[m.model_dump() for m in request.history], control=control)
        try:
            emitted = False
            async for content in upstream:
                if content:
                    emitted = True
                    yield sse({'type': 'chunk', 'content': content})
            if not emitted:
                raise AgentError('模型未返回内容', 'invalid_stream')
            yield sse({'type': 'done'})
        except (asyncio.CancelledError, GeneratorExit):
            raise
        except Exception as exc:
            yield sse(error_event(exc))
        finally:
            control.cancel()
            with anyio.move_on_after(2, shield=True):
                await upstream.aclose()

    return stream_response(generate(), request_id)


def stream_response(generator, request_id):
    return StreamingResponse(generator, media_type='text/event-stream', headers={
        'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no', 'X-Request-ID': request_id})


@app.get('/agent/history/{session_id}')
async def get_history(session_id: str):
    raise HTTPException(status_code=410, detail='Python Agent 无状态；请从 Java 持久化会话接口读取历史，并在 history 字段中传入。')


@app.get('/agent/stats')
async def get_stats():
    return {'stateless': True, 'rag': rag_store.get_stats()}


if __name__ == '__main__':
    import uvicorn
    if not os.getenv('AGENT_INTERNAL_TOKEN'):
        raise SystemExit('必须设置 AGENT_INTERNAL_TOKEN')
    uvicorn.run(app, host=os.getenv('AGENT_BIND_HOST', '127.0.0.1'), port=int(os.getenv('AGENT_PORT', '5000')))
