"""Stateless chat: caller supplies committed history, current message stays separate."""
from agents.base_agent import BaseAgent, RequestControl
from tools.travel_tools import SEARCH_SPOT_TOOL, CHECK_TICKET_TOOL, SEARCH_WEB_TOOL
from rag.chroma_store import rag_store
import anyio

CHAT_AGENT_PROMPT = '''你是旅游助手小旅。问候、闲聊和通用常识直接回答，不调用工具。
具体景点问题可查询工具。工具仅提供本地参考资料，不能声称联网搜索、实时天气、实时票价或实时预约状态；提醒用户通过官方渠道核实。'''


class ChatAgent(BaseAgent):
    def __init__(self):
        super().__init__(CHAT_AGENT_PROMPT, tools=[SEARCH_SPOT_TOOL, CHECK_TICKET_TOOL, SEARCH_WEB_TOOL], temperature=.8)

    async def chat_stream(self, session_id, message, history=None, control=None):
        control = control or RequestControl()
        references = await rag_store.retrieve(message, control)
        upstream = self.run_tool_loop_stream(session_id, message, history=history, control=control,
            context='\n'.join(item['text'][:200] for item in references))
        try:
            async for content in upstream:
                yield content
        finally:
            with anyio.move_on_after(2, shield=True):
                await upstream.aclose()


chat_agent = ChatAgent()
