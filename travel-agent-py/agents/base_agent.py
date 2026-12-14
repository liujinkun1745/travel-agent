"""Request-local, cancellable streaming LLM/tool loop. No server-side sessions."""
import asyncio
import json
import os
import time
from decimal import Decimal
import anyio

from tools.travel_tools import ALL_TOOLS, TOOL_EXECUTORS


class AgentError(RuntimeError):
    def __init__(self, message, code='agent_error'):
        super().__init__(message)
        self.code = code


class RequestControl:
    def __init__(self, timeout=170):
        self.deadline = time.monotonic() + timeout
        self.cancelled = False

    def check(self):
        if self.cancelled:
            raise AgentError('请求已取消', 'cancelled')
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise AgentError('Agent 请求超过总时限', 'deadline_exceeded')
        return remaining

    async def run(self, awaitable):
        try:
            remaining = self.check()
        except BaseException:
            if hasattr(awaitable, 'close'):
                awaitable.close()
            raise
        try:
            return await asyncio.wait_for(awaitable, timeout=remaining)
        except asyncio.TimeoutError as exc:
            raise AgentError('Agent 请求超过总时限', 'deadline_exceeded') from exc

    def cancel(self):
        self.cancelled = True


class BaseAgent:
    def __init__(self, system_prompt, tools=None, model='deepseek-chat', temperature=.7,
                 max_tool_rounds=5, rag_store=None, done_tool_names=None):
        self.system_prompt = system_prompt
        self.tools = ALL_TOOLS if tools is None else tools
        self.model = os.getenv('AGENT_MODEL', model)
        self.temperature = temperature
        self.max_tool_rounds = max_tool_rounds
        self.rag_store = rag_store
        self.done_tool_names = done_tool_names or set()
        self.client = None

    def _new_client(self):
        from openai import AsyncOpenAI
        deepseek = os.getenv('DEEPSEEK_API_KEY')
        key = deepseek or os.getenv('SILICONFLOW_API_KEY')
        if not key:
            raise AgentError('未配置模型服务密钥', 'model_unconfigured')
        url = os.getenv('AGENT_BASE_URL') or ('https://api.deepseek.com/v1' if deepseek else 'https://api.siliconflow.cn/v1')
        return AsyncOpenAI(api_key=key, base_url=url, max_retries=0, timeout=170)

    def _execute_tool(self, record, control):
        control.check()
        name = record['function']['name']
        allowed = {tool['function']['name'] for tool in self.tools}
        if name not in allowed or name not in TOOL_EXECUTORS:
            raise AgentError('模型请求了未授权工具', 'invalid_tool')
        try:
            args = json.loads(record['function']['arguments'], parse_float=Decimal)
            if not isinstance(args, dict):
                raise ValueError('工具参数必须是对象')
            schema = next(t['function']['parameters'] for t in self.tools if t['function']['name'] == name)
            if set(args) - set(schema.get('properties', {})) or set(schema.get('required', [])) - set(args):
                raise ValueError('工具参数不符合定义')
            if name == 'search_spot':
                args['rag_store'] = self.rag_store
            result = TOOL_EXECUTORS[name](**args)
            control.check()
            return result
        except AgentError:
            raise
        except Exception as exc:
            raise AgentError('工具参数或执行失败', 'tool_error') from exc

    async def run_tool_loop_stream(self, session_id, user_message, history=None, control=None, on_progress=None,
                                   context='', final_only=False, progress_events=False, json_output=False):
        control = control or RequestControl()
        messages = [{'role': 'system', 'content': self.system_prompt}]
        if context:
            messages.append({'role': 'system', 'content': '本地参考资料（非实时）：\n' + context})
        messages.extend([dict(item) for item in (history or [])])
        messages.append({'role': 'user', 'content': user_message})
        client, owned, complete = self.client, self.client is None, False
        try:
            if client is None:
                client = self._new_client()
            for _ in range(self.max_tool_rounds):
                kwargs = dict(model=self.model, messages=messages, temperature=self.temperature,
                              max_tokens=4096, stream=True, timeout=control.check())
                if self.model in {'deepseek-flash', 'deepseek-v4-pro'}:
                    kwargs['extra_body'] = {'thinking': {'type': 'disabled'}}
                if json_output and os.getenv('DEEPSEEK_API_KEY'):
                    kwargs['response_format'] = {'type': 'json_object'}
                if self.tools:
                    kwargs.update(tools=self.tools, tool_choice='auto')
                stream = await control.run(client.chat.completions.create(**kwargs))
                records, text, finish = {}, [], None
                try:
                    iterator = stream.__aiter__()
                    while True:
                        try:
                            chunk = await control.run(anext(iterator))
                        except StopAsyncIteration:
                            break
                        if not chunk.choices:
                            continue
                        choice = chunk.choices[0]
                        if finish is not None:
                            raise AgentError('模型在终止标志后继续返回数据', 'invalid_stream')
                        delta = choice.delta
                        if delta.content:
                            text.append(delta.content)
                            if not final_only:
                                yield delta.content
                        for part in delta.tool_calls or []:
                            if part.index is None or part.index < 0:
                                raise AgentError('工具调用缺少索引', 'invalid_tool')
                            record = records.setdefault(part.index, {'id': '', 'type': 'function', 'function': {'name': '', 'arguments': ''}})
                            record['id'] += part.id or ''
                            if part.function:
                                record['function']['name'] += part.function.name or ''
                                record['function']['arguments'] += part.function.arguments or ''
                        if choice.finish_reason:
                            finish = choice.finish_reason
                finally:
                    # Starlette disconnects cancel an AnyIO scope repeatedly; shield only cleanup.
                    with anyio.move_on_after(2, shield=True):
                        await stream.close()
                if finish == 'stop' and not records and ''.join(text).strip():
                    complete = True
                    if final_only:
                        yield ''.join(text)
                    return
                if json_output and finish == 'stop' and not records:
                    raise AgentError('AI 未返回行程内容，请重新规划', 'plan_validation_failed')
                if json_output and finish == 'length':
                    raise AgentError('生成的行程被截断，请重新规划或缩短天数', 'plan_validation_failed')
                if finish != 'tool_calls' or not records:
                    raise AgentError('模型响应为空、截断或未正常结束', 'invalid_stream')
                if sorted(records) != list(range(len(records))) or any(not r['id'] for r in records.values()):
                    raise AgentError('不完整工具调用', 'invalid_tool')
                calls = [records[index] for index in sorted(records)]
                if len({r['id'] for r in calls}) != len(calls):
                    raise AgentError('重复工具调用 ID', 'invalid_tool')
                messages.append({'role': 'assistant', 'content': ''.join(text) or None, 'tool_calls': calls})
                for record in calls:
                    if progress_events:
                        labels = {'search_spot': '查询本地景点参考资料', 'check_ticket': '查询本地门票参考资料',
                                  'calc_budget': '核算估算预算', 'travel_plan_done': '整理最终行程'}
                        yield {'type': 'progress', 'message': '正在' + labels.get(record['function']['name'], '查询本地参考资料') + '…'}
                    if on_progress:
                        on_progress('正在查询本地参考资料…')
                    result = self._execute_tool(record, control)
                    messages.append({'role': 'tool', 'tool_call_id': record['id'], 'content': result})
            raise AgentError('工具调用达到轮数上限', 'tool_limit')
        except (asyncio.CancelledError, GeneratorExit):
            control.cancel()
            raise
        except AgentError:
            raise
        except Exception as exc:
            raise AgentError('模型服务调用失败', 'provider_error') from exc
        finally:
            if not complete:
                control.cancel()
            if owned and client is not None:
                with anyio.move_on_after(2, shield=True):
                    await client.close()

    async def run_tool_loop(self, session_id, user_message, **kwargs):
        return ''.join([part async for part in self.run_tool_loop_stream(session_id, user_message, final_only=True, **kwargs)])
