import os

from typing import Optional
import requests

from utils.logger_handler import logger
from langchain_core.tools import tool
from rag.rag_service import RagSummarizeService
import random
from utils.config_handler import agent_conf
from utils.path_tool import get_abs_path

rag = RagSummarizeService()

user_ids = ["1001", "1002", "1003", "1004", "1005", "1006", "1007", "1008", "1009", "1010",]
month_arr = ["2025-01", "2025-02", "2025-03", "2025-04", "2025-05", "2025-06",
             "2025-07", "2025-08", "2025-09", "2025-10", "2025-11", "2025-12", ]

external_data = {}


@tool(description="从向量存储中检索参考资料")
def rag_summarize(query: str) -> str:
    return rag.rag_summarize(query)


# --- 简单的网络请求工具函数 ---
def _http_get_json(url: str, params: Optional[dict] = None, timeout: int = 10) -> dict:
    headers = {
        "User-Agent": "agent-project/1.0 (+https://example.com)"
    }
    r = requests.get(url, params=params, headers=headers, timeout=timeout)
    r.raise_for_status()
    return r.json()

@tool(description="获取用户所在城市的名称，以纯字符串形式返回")
def get_user_location() -> str:
    """
    基于公网IP的粗略定位（无需API Key）。
    返回：城市名（如 深圳 / 杭州），失败则返回“未知”。
    """
    try:
        # ipapi.co 免费接口：GET https://ipapi.co/json/ :contentReference[oaicite:2]{index=2}
        data = _http_get_json("https://ipapi.co/json/")
        city = (data.get("city") or "").strip()
        if city:
            return city
        # 有些情况下 city 为空，尝试 region/地区兜底
        region = (data.get("region") or "").strip()
        return region if region else "未知"
    except Exception:
        return "未知"

@tool(description="获取指定城市的天气，以消息字符串的形式返回")
def get_weather(city: str) -> str:
    """
    使用 Open-Meteo：
    1) Geocoding：城市 -> 经纬度  :contentReference[oaicite:3]{index=3}
    2) Forecast：根据经纬度取 current_weather :contentReference[oaicite:4]{index=4}
    返回：一句话天气描述（中文）
    """
    city = (city or "").strip()
    if not city:
        return "未提供城市名称，无法查询天气"

    try:
        # 1) 城市 -> 经纬度（Open-Meteo Geocoding API）
        geo = _http_get_json(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city, "count": 1, "language": "zh", "format": "json"},
            timeout=10
        )
        results = geo.get("results") or []
        if not results:
            return f"未找到城市“{city}”的地理信息，无法查询天气"

        loc = results[0]
        lat = loc["latitude"]
        lon = loc["longitude"]
        loc_name = loc.get("name") or city

        # 2) 实时天气（Open-Meteo Weather API）
        w = _http_get_json(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat,
                "longitude": lon,
                "current_weather": "true",
                "timezone": "auto"
            },
            timeout=10
        )

        cw = w.get("current_weather") or {}
        temp = cw.get("temperature")
        wind = cw.get("windspeed")
        wind_dir = cw.get("winddirection")
        code = cw.get("weathercode")

        # Open-Meteo 的 weathercode 简单映射（可按需扩充）
        code_map = {
            0: "晴",
            1: "大部晴朗",
            2: "局部多云",
            3: "多云",
            45: "有雾",
            48: "雾凇",
            51: "小毛毛雨",
            53: "毛毛雨",
            55: "较强毛毛雨",
            61: "小雨",
            63: "中雨",
            65: "大雨",
            71: "小雪",
            73: "中雪",
            75: "大雪",
            80: "阵雨",
            81: "较强阵雨",
            82: "强阵雨",
            95: "雷暴",
        }
        desc = code_map.get(code, "天气")

        parts = [f"城市{loc_name}实时天气：{desc}"]
        if temp is not None:
            parts.append(f"气温{temp}℃")
        if wind is not None:
            parts.append(f"风速{wind}km/h")
        if wind_dir is not None:
            parts.append(f"风向{wind_dir}°")
        return "，".join(parts)

    except requests.exceptions.Timeout:
        return f"查询城市{city}天气超时，请稍后再试"
    except requests.exceptions.RequestException as e:
        return f"查询城市{city}天气失败（网络错误）：{e}"
    except Exception as e:
        return f"查询城市{city}天气失败：{e}"


@tool(description="获取用户的ID，以纯字符串形式返回")
def get_user_id() -> str:
    return random.choice(user_ids)


@tool(description="获取当前月份，以纯字符串形式返回")
def get_current_month() -> str:
    return random.choice(month_arr)


def generate_external_data():
    """
    {
        "user_id": {
            "month" : {"特征": xxx, "效率": xxx, ...}
            "month" : {"特征": xxx, "效率": xxx, ...}
            "month" : {"特征": xxx, "效率": xxx, ...}
            ...
        },
        "user_id": {
            "month" : {"特征": xxx, "效率": xxx, ...}
            "month" : {"特征": xxx, "效率": xxx, ...}
            "month" : {"特征": xxx, "效率": xxx, ...}
            ...
        },
        "user_id": {
            "month" : {"特征": xxx, "效率": xxx, ...}
            "month" : {"特征": xxx, "效率": xxx, ...}
            "month" : {"特征": xxx, "效率": xxx, ...}
            ...
        },
        ...
    }
    :return:
    """
    if not external_data:
        external_data_path = get_abs_path(agent_conf["external_data_path"])

        if not os.path.exists(external_data_path):
            raise FileNotFoundError(f"外部数据文件{external_data_path}不存在")

        with open(external_data_path, "r", encoding="utf-8") as f:
            for line in f.readlines()[1:]:
                arr: list[str] = line.strip().split(",")

                user_id: str = arr[0].replace('"', "")
                feature: str = arr[1].replace('"', "")
                health: str = arr[2].replace('"', "")
                consumables: str = arr[3].replace('"', "")
                comparison: str = arr[4].replace('"', "")
                time: str = arr[5].replace('"', "")

                if user_id not in external_data:
                    external_data[user_id] = {}

                external_data[user_id][time] = {
                    "特征": feature,
                    "健康与运动": health,
                    "续航与耗材": consumables,
                    "对比": comparison,
                }


@tool(description="从外部系统中获取指定用户在指定月份的使用记录，以纯字符串形式返回， 如果未检索到返回空字符串")
def fetch_external_data(user_id: str, month: str) -> str:
    generate_external_data()

    try:
        return external_data[user_id][month]
    except KeyError:
        logger.warning(f"[fetch_external_data]未能检索到用户：{user_id}在{month}的使用记录数据")
        return ""


@tool(description="无入参，无返回值，调用后触发中间件自动为报告生成的场景动态注入上下文信息，为后续提示词切换提供上下文信息")
def fill_context_for_report():
    return "fill_context_for_report已调用"
