"""
旅游 Agent 工具集
每个工具包含: name, description, parameters_schema, execute 函数
"""
import json
from decimal import Decimal
from agents.json_codec import dumps


def normalize_city(city: str) -> str:
    return city.strip().removesuffix('市').rstrip()


def lodging_estimate(city: str, days: int) -> tuple[int, Decimal]:
    """返回每晚参考价和按实际晚数计算的住宿预算下限。"""
    if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 30:
        raise ValueError('天数必须为 1 到 30 的整数')
    rate = 300 if normalize_city(city) in {'北京', '上海', '广州', '深圳', '杭州'} else 200
    return rate, Decimal(rate * (days - 1))


# ==============================================
# 景点知识库（RAG 提供，这里做 fallback）
# ==============================================
_SPOT_KNOWLEDGE = {
    "故宫": {
        "name": "故宫博物院",
        "city": "北京",
        "ticket": "旺季60元，淡季40元",
        "booking_status": "需要预约",
        "duration": "3-4小时",
        "transportation": "地铁1号线天安门东站",
        "description": "明清皇家宫殿，世界文化遗产，9000余间房屋",
        "tips": "必须提前在公众号预约，无现场售票",
        "rating": 4.9
    },
    "天安门": {
        "name": "天安门广场",
        "city": "北京",
        "ticket": "免费（需预约）",
        "booking_status": "需要预约",
        "duration": "1-2小时",
        "transportation": "地铁1号线天安门东站/天安门西站",
        "description": "世界最大城市广场，可参观人民英雄纪念碑、毛主席纪念堂",
        "tips": "安检严格，携带身份证",
        "rating": 4.8
    },
    "颐和园": {
        "name": "颐和园",
        "city": "北京",
        "ticket": "旺季30元，淡季20元",
        "duration": "2-3小时",
        "transportation": "地铁4号线北宫门站",
        "description": "中国古典园林典范，以昆明湖和万寿山为核心",
        "tips": "面积较大，建议穿运动鞋",
        "rating": 4.7
    },
    "西湖": {
        "name": "西湖",
        "city": "杭州",
        "ticket": "免费（部分景点收费）",
        "duration": "半天",
        "transportation": "地铁1号线龙翔桥站",
        "description": "中国最著名的湖泊景观，十景闻名天下",
        "tips": "建议骑行或步行游览，避开节假日高峰",
        "rating": 4.9
    },
    "兵马俑": {
        "name": "秦始皇兵马俑博物馆",
        "city": "西安",
        "ticket": "120元",
        "duration": "2-3小时",
        "transportation": "公交游5路/306路",
        "description": "世界第八大奇迹，秦始皇陵陪葬坑",
        "tips": "距市区40公里，建议预留半天时间",
        "rating": 4.9
    },
    "外滩": {
        "name": "外滩",
        "city": "上海",
        "ticket": "免费",
        "duration": "1-2小时",
        "transportation": "地铁2号线/10号线南京东路站",
        "description": "黄浦江畔，万国建筑博览群，陆家嘴天际线",
        "tips": "白天和夜景各有特色，推荐黄昏时分前往",
        "rating": 4.7
    },
    "大熊猫繁育基地": {
        "name": "大熊猫繁育研究基地",
        "city": "成都",
        "ticket": "55元",
        "duration": "2-3小时",
        "transportation": "地铁3号线熊猫大道站转景区直通车",
        "description": "近距离观赏国宝大熊猫，包括幼崽",
        "tips": "上午9-10点是大熊猫最活跃的时间",
        "rating": 4.8
    },
}

# ==============================================
# Tool: search_spot
# ==============================================
SEARCH_SPOT_TOOL = {
    "type": "function",
    "function": {
        "name": "search_spot",
        "description": "查找本地收录的景点门票、交通方式和游览建议，未收录的信息须通过官方渠道核实",
        "parameters": {
            "type": "object",
            "properties": {
                "spot_name": {
                    "type": "string",
                    "description": "景点名称，如：故宫、西湖"
                },
                "city": {
                    "type": "string",
                    "description": "所在城市，如：北京"
                }
            },
            "required": ["spot_name", "city"]
        }
    }
}

def _find_spot(spot_name: str, city: str = "") -> dict | None:
    """只认收录的简称、全名及对应城市前缀，避免把沈阳故宫当作北京故宫。"""
    name = spot_name.strip()
    for key, info in _SPOT_KNOWLEDGE.items():
        if city and normalize_city(city) != info["city"]:
            continue
        for prefix in ("", info["city"], info["city"] + "市"):
            if name in (prefix + key, prefix + info["name"]):
                return info
    return None


def execute_search_spot(spot_name: str, city: str = "", rag_store=None) -> str:
    """搜索景点信息，优先从 RAG 检索，fallback 到内置知识库"""
    # 优先 RAG
    if rag_store:
        rag_result = rag_store.search(f"{spot_name} {city}")
        if rag_result:
            return json.dumps(rag_result, ensure_ascii=False)

    # Fallback 到内置知识库
    info = _find_spot(spot_name, city)
    if info:
        return json.dumps({**info, 'source': '本地参考资料，出行前请通过官方渠道核实', 'realtime': False}, ensure_ascii=False, indent=2)

    # 未找到时返回通用模板
    return json.dumps({
        "name": spot_name,
        "source": "无匹配的本地参考资料", "realtime": False,
        "city": city or "未知",
        "ticket": "请查看官方渠道",
        "duration": "未知",
        "transportation": "未知",
        "description": "本地资料未收录，请通过官方渠道核实景点信息",
        "tips": "请通过景区官方渠道核实开放时间和预约要求"
    }, ensure_ascii=False, indent=2)


# ==============================================
# Tool: check_ticket
# ==============================================
CHECK_TICKET_TOOL = {
    "type": "function",
    "function": {
        "name": "check_ticket",
        "description": "查询本地参考门票资料；不是实时价格或预约状态，须官方核实",
        "parameters": {
            "type": "object",
            "properties": {
                "spot_name": {
                    "type": "string",
                    "description": "景点名称"
                },
                "city": {
                    "type": "string",
                    "description": "已知时请提供所在城市，以免混淆同名景点"
                }
            },
            "required": ["spot_name"]
        }
    }
}

def execute_check_ticket(spot_name: str, city: str = "") -> str:
    """查询门票信息"""
    info = _find_spot(spot_name, city)
    status = info.get("booking_status", "未知") if info else "未知"
    return json.dumps({
        "source": "本地参考资料" if info else "无匹配的本地参考资料", "realtime": False,
        "spot": info["name"] if info else spot_name,
        "ticket": info["ticket"] if info else "建议查询官方渠道获取最新价格",
        "booking": f"预约要求：{status}，请通过景区官方渠道核实",
        "status": status
    }, ensure_ascii=False, indent=2)


# ==============================================
# Tool: calc_budget
# ==============================================
CALC_BUDGET_TOOL = {
    "type": "function",
    "function": {
        "name": "calc_budget",
        "description": "按城市和天数估算一人一间、舒适档的住宿、餐饮和备用金。门票和交通尚未计入，预算仅作上限。",
        "parameters": {
            "type": "object",
            "properties": {
                "total_budget": {
                    "type": "number",
                    "description": "总预算（元）"
                },
                "days": {
                    "type": "integer",
                    "description": "旅行天数"
                },
                "city": {
                    "type": "string",
                    "description": "城市"
                }
            },
            "required": ["total_budget", "days", "city"]
        }
    }
}

def budget_rates(city: str, tier: str) -> tuple[int, int, int]:
    """本地规划假设，依次为每间夜房费、每人每天餐费和备用金，单位为元。"""
    standard, _ = lodging_estimate(city, 1)
    return {
        'economy': (standard * 7 // 10, 60, 10),
        'comfort': (standard, 100, 20),
        'premium': (standard * 16 // 10, 160, 30),
    }[tier]


def execute_calc_budget(total_budget: float, days: int, city: str = "") -> str:
    """行程生成前仅估算已知费用。"""
    total_budget = Decimal(str(total_budget))
    if not total_budget.is_finite() or total_budget < 0 or total_budget != total_budget.quantize(Decimal('.01')):
        raise ValueError('预算必须为非负、最多两位小数的金额')
    hotel_per_night, accommodation = lodging_estimate(city, days)
    if total_budget < accommodation:
        raise ValueError('预算不足以支付估算住宿费用')
    _, meals, reserve = budget_rates(city, 'comfort')
    return dumps({
        "city": city,
        "days": days,
        "total_budget": total_budget,
        "estimated": True,
        "breakdown": {
            "accommodation": accommodation,
            "food": meals * days,
            "transportation": 0,
            "tickets": 0,
            "other": reserve * days
        },
        "per_night_hotel": hotel_per_night,
        "note": "按一人一间舒适档估算，住宿按天数减一晚。门票和交通待行程确定后另计。"
    })


# ==============================================
# Tool: search_web
# ==============================================
SEARCH_WEB_TOOL = {
    "type": "function",
    "function": {
        "name": "search_web",
        "description": "查询本地参考攻略，不联网，不提供实时天气、价格或交通状态",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "搜索关键词"
                }
            },
            "required": ["query"]
        }
    }
}

def execute_search_web(query: str) -> str:
    """只查询本地参考资料。"""
    if any(term in query for term in ("签证", "免签", "入境", "过境")):
        return json.dumps({
            "query": query, "source": "本地未收录出入境政策", "realtime": False,
            "result": "无法判断是否需要签证。请根据所持证件和行程，向目的地及过境地的使领馆或移民部门核实最新官方要求。"
        }, ensure_ascii=False)
    tips_db = {
        "北京美食": "推荐：北京烤鸭（全聚德/便宜坊）、炸酱面、豆汁焦圈、卤煮火烧、涮羊肉（东来顺）",
        "上海美食": "推荐：小笼包（南翔馒头店）、生煎包、本帮红烧肉、葱油拌面、蟹壳黄",
        "成都美食": "推荐：火锅、串串香、担担面、龙抄手、麻婆豆腐、夫妻肺片",
        "杭州美食": "推荐：西湖醋鱼、龙井虾仁、东坡肉、叫花鸡、片儿川",
        "西安美食": "推荐：肉夹馍、羊肉泡馍、凉皮、Biangbiang面、葫芦头",
        "天气": "建议出发前3天查看天气预报，中国天气网: weather.com.cn",
        "交通": "请通过地图或当地交通部门核实路线和班次",
        "住宿": "请按入住日期和人数核实房价及退订条件",
        "保险": "请向保险机构核实保障范围、除外责任和保费",
    }

    for key, value in tips_db.items():
        if key in query:
            return json.dumps({"query": query, "result": value, "source": "本地参考资料", "realtime": False}, ensure_ascii=False)

    return json.dumps({
        "query": query,
        "source": "无匹配的本地参考资料", "realtime": False,
        "result": "本地资料未收录，请通过相关官方渠道核实。"
    }, ensure_ascii=False, indent=2)


# ==============================================
# Tool: travel_plan_done (Goal completion marker)
# ==============================================
PLAN_DONE_TOOL = {
    "type": "function",
    "function": {
        "name": "travel_plan_done",
        "description": "当旅游规划完成并准备好 JSON 输出时调用此工具，标记任务完成",
        "parameters": {
            "type": "object",
            "properties": {
                "summary": {
                    "type": "string",
                    "description": "简要总结已完成的规划内容"
                }
            },
            "required": ["summary"]
        }
    }
}

def execute_travel_plan_done(summary: str) -> str:
    return json.dumps({"status": "done", "summary": summary}, ensure_ascii=False)


# ==============================================
# 工具注册表
# ==============================================
ALL_TOOLS = [
    SEARCH_SPOT_TOOL,
    CHECK_TICKET_TOOL,
    CALC_BUDGET_TOOL,
    SEARCH_WEB_TOOL,
    PLAN_DONE_TOOL,
]

TOOL_EXECUTORS = {
    "search_spot": execute_search_spot,
    "check_ticket": execute_check_ticket,
    "calc_budget": execute_calc_budget,
    "search_web": execute_search_web,
    "travel_plan_done": execute_travel_plan_done,
}
