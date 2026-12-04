"""Cloud identity and local presentation names share one resolution rule."""

from dataclasses import replace
import re

from app.core import name_override_store, name_store


_FACTORY_NAMES = {
    "lightctl light": "智能灯", "ftd light nomain": "智能灯",
    "light": "智能灯", "lamp": "智能灯", "desk lamp": "台灯",
    "led desk lamp": "LED 台灯", "ceiling light": "吸顶灯",
    "light bulb": "智能灯泡", "led bulb": "智能灯泡",
    "light strip": "灯带", "led light strip": "灯带",
    "computer monitor light bar": "显示器挂灯", "monitor light bar": "显示器挂灯",
    "plug": "智能插座", "socket": "智能插座", "power strip": "智能插线板",
    "air purifier": "空气净化器", "air conditioner": "空调",
    "air conditioner ir controller": "空调红外遥控器",
    "motion sensor": "人体传感器", "human body sensor": "人体传感器",
    "door and window sensor": "门窗传感器", "door window sensor": "门窗传感器",
    "wireless switch": "无线开关", "wireless remote switch": "无线开关",
    "wireless switch (bluetooth)": "蓝牙无线开关",
    "wireless situation knob switch": "无线情景旋钮开关",
    "wireless scene knob switch": "无线情景旋钮开关",
    "ptx wireless situation knob switch": "无线情景旋钮开关",
    "wireless mini switch": "无线开关", "wall switch": "墙壁开关",
    "switch": "开关", "remote control": "遥控器",
    "bluetooth remote control": "蓝牙遥控器",
    "scale": "体重秤", "body composition scale": "体脂秤",
    "body fat scale": "体脂秤", "speaker": "智能音箱",
    "speaker ir control": "红外版智能音箱", "speaker (ir control)": "红外版智能音箱",
    "speaker ir": "红外版智能音箱",
    "speaker pro": "智能音箱 Pro", "tv box": "电视盒子",
    "box": "电视盒子", "tv": "电视", "television": "电视",
    "air fryer": "空气炸锅", "electric air fryer": "空气炸锅",
    "rice cooker": "电饭煲", "electric kettle": "电水壶", "kettle": "电水壶",
    "fan": "风扇", "standing fan": "落地扇", "tower fan": "塔扇",
    "humidifier": "加湿器", "dehumidifier": "除湿机", "heater": "取暖器",
    "robot vacuum": "扫地机器人", "robot vacuum mop": "扫拖机器人",
    "vacuum cleaner": "吸尘器", "vacuum mop": "扫拖机器人",
    "camera": "摄像机", "security camera": "智能摄像机",
    "outdoor camera": "室外摄像机", "video doorbell": "可视门铃",
    "doorbell": "门铃", "door lock": "智能门锁",
    "gateway": "网关", "hub": "智能中枢", "multimode gateway": "多模网关",
    "multi mode gateway": "多模网关", "water purifier": "净水器",
    "water leak sensor": "水浸传感器", "smoke detector": "烟雾报警器",
    "gas detector": "燃气报警器", "curtain": "智能窗帘",
    "toothbrush": "电动牙刷", "electric toothbrush": "电动牙刷",
    "temperature and humidity sensor": "温湿度传感器",
    "temperature humidity sensor": "温湿度传感器",
}
_FACTORY_MATCHES = sorted(_FACTORY_NAMES.items(), key=lambda item: -len(item[0]))
# Only product editions/capacities are allowed after a recognized factory name.
# A cloud nickname such as "Speaker in my office" must not be translated.
_EDITION = re.compile(
    r"(?:\s+(?:\d+(?:\.\d+)?(?:[a-z]|\s?(?:l|ml|w|inch))?|"
    r"pro|plus|lite|ultra|max|mini|se|[a-z]\d+|\(\d+(?:\.\d+)?l\)))*$"
)
_MODEL_CATEGORIES = {
    "light": "智能灯", "lamp": "智能灯", "ceiling": "吸顶灯",
    "lightstrip": "灯带", "wifispeaker": "智能音箱", "speaker": "智能音箱",
    "sensor_ht": "温湿度计", "airfryer": "空气炸锅", "airfryerpro": "空气炸锅", "fryer": "空气炸锅",
    "airpurifier": "空气净化器", "aircondition": "空调", "fan": "风扇",
    "plug": "智能插座", "switch": "开关", "remote": "遥控器",
    "scale": "体重秤", "scales": "体重秤", "vacuum": "扫地机器人", "camera": "摄像机",
    "gateway": "网关", "curtain": "智能窗帘", "humidifier": "加湿器",
}


def _has_chinese(value: str) -> bool:
    return any("\u4e00" <= char <= "\u9fff" for char in value)


def _localized_product_name(value: str) -> str:
    """Product databases also return mixed-language manufacturer prefixes."""
    return re.sub(r"^(xiaomi|mijia|mi)\s+(?=[\u4e00-\u9fff])",
                  lambda match: "小米" if match[1].lower() == "xiaomi" else "米家",
                  value, flags=re.I)


def localized_name(name: str, model: str = "", product_name: str = "") -> str:
    """Translate recognizable factory names; preserve deliberate user names."""
    if _has_chinese(name):
        return _localized_product_name(name) if name == product_name else name
    product_name = _localized_product_name(product_name)
    normalized = re.sub(r"[\s_/-]+", " ", re.sub(r"[™®]", "", name).strip()).lower()
    climate = re.fullmatch(
        r"(?:(xiaomi|mijia|mi) )?(?:smart |bluetooth )?"
        r"temperature (?:and |& )?humidity (?:monitor|sensor|meter)"
        r"(?: (\d+)( pro)?)?", normalized)
    if climate:
        suffix = (climate[2] or "") + (" Pro" if climate[3] else "")
        if _has_chinese(product_name):
            return product_name
        return ("米家智能温湿度计" if climate[1] else "温湿度计") + suffix
    base = re.sub(r"^smart ", "", re.sub(
        r"^(?:xiaomi|mijia|mi|yeelight|aqara|redmi) ", "", normalized))
    for factory, chinese in _FACTORY_MATCHES:
        if base == factory or (base.startswith(factory + " ")
                               and _EDITION.fullmatch(base[len(factory):])):
            if _has_chinese(product_name):
                return product_name
            suffix = base[len(factory):].strip()
            suffix = re.sub(r"\b(pro|plus|lite|ultra|max|mini|se)\b",
                            lambda matched: "SE" if matched[0] == "se" else matched[0].capitalize(), suffix)
            suffix = re.sub(r"(?<=\d)l\b", "L", suffix)
            suffix = re.sub(r"\b(?:[a-z]\d+|\d+[a-z])\b", lambda matched: matched[0].upper(), suffix)
            return chinese + (" " + suffix if suffix else "")
    if not name.strip() or name.strip().lower() == model.strip().lower():
        if _has_chinese(product_name):
            return product_name
        category = model.lower().split(".")
        if len(category) >= 2:
            return _MODEL_CATEGORIES.get(category[1], "智能设备")
        return "智能设备"
    return name


def resolve_names(devices):
    overrides = name_override_store.load_all()
    products = name_store.load()
    return [replace(device, cloud_name=device.cloud_name or device.name,
                    name=overrides.get(device.did) or localized_name(
                        device.cloud_name or device.name, device.model, products.get(device.model, "")))
            for device in devices]
