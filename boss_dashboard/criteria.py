DIMENSIONS = [
    {"name": "引流", "description": "结合真实进场、曝光和流量来源，评估开场与进场变化。只有在线人数时待评。"},
    {"name": "留人", "description": "根据真实留存率、停留时长或离场数据分析悬念与节奏。在线人数不能代替留存。"},
    {"name": "互动", "description": "依据评论、关注和互动变化，观察提问后是否回应观众，不能凭号召次数评分。"},
    {"name": "转化", "description": "结合同款商品展示与真实支付订单或成交额分时变化。点击与下单不代表支付。"},
    {"name": "话术", "description": "用原话评估痛点、卖点、证据与购买提示是否清晰，指出重复和冷场。"},
    {"name": "镜头表现", "description": "根据连续画面判断商品展示、手势和面向镜头的配合程度。没有画面时待评。"},
]


COMMERCE_DIMENSIONS = [
    {"name": "钩子力", "description": "从开播后的前 180 秒原话评估谁该看、为什么继续看、是否有具体承诺。缺少开场原话时待评。"},
    {"name": "节奏感", "description": "比较同轮相邻片段，检查讲品、演示、公布条件和购买提示之间是否拖沓或跳步。"},
    {"name": "话术转化力", "description": "从原话看需求、卖点、使用证据和价格条件能否帮助做选择。没有支付证据不下成交结论。"},
    {"name": "信任构建", "description": "从可核对的演示、案例、适用边界和售后说明评估可信度，区分声称与验证。"},
    {"name": "逼单力", "description": "评估真实优惠条件、行动指引、异议处理和购买后答疑是否清晰。虚构稀缺和催促次数不加分。"},
    {"name": "场控力", "description": "依据真实互动或连续问答判断是否回应疑问、处理突发情况并带回主题。单次号召不足以评分。"},
]


def profile(axes: list[dict]) -> str:
    criteria = [{"name": a["name"], "description": a["description"]} for a in axes]
    if criteria == COMMERCE_DIMENSIONS:
        return "电商六维"
    return "通用六维" if criteria == DIMENSIONS else "自定义六维"


def dimensions(value: list) -> list[dict]:
    if value == []:
        return [d.copy() for d in DIMENSIONS]
    if not isinstance(value, list) or len(value) != 6:
        raise ValueError("请设置六个维度")
    items = []
    for d in value:
        if not isinstance(d, dict):
            raise ValueError("每项需要维度名称与评分标准")
        name, description = str(d.get("name", "")).strip(), str(d.get("description", "")).strip()
        if not 1 <= len(name) <= 16 or not 1 <= len(description) <= 500:
            raise ValueError("维度名称限 1 到 16 字，评分标准限 1 到 500 字")
        items.append({"name": name, "description": description})
    if len({d["name"] for d in items}) != 6:
        raise ValueError("六个维度名称不能重复")
    return items
