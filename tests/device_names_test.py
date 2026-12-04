"""Factory-name variants share Chinese labels without overwriting nicknames."""

from tests._isolate import isolate
isolate()

from app.core import name_override_store, name_store
from app.core.device_names import localized_name, resolve_names
from app.core.models import DeviceInfo

cases = {
    "Mi Smart Computer Monitor Light Bar": "显示器挂灯",
    "Mi Smart Computer Monitor Light Bar 1S": "显示器挂灯 1S",
    "MI SMART COMPUTER MONITOR LIGHT BAR": "显示器挂灯",
    "Xiaomi Smart Speaker": "智能音箱",
    "Xiaomi Smart Speaker Lite": "智能音箱 Lite",
    "Xiaomi Smart Speaker (IR Control)": "红外版智能音箱",
    "Xiaomi Smart Speaker IR Control": "红外版智能音箱",
    "Xiaomi Wireless Switch": "无线开关",
    "Xiaomi Wireless Switch (Bluetooth)": "蓝牙无线开关",
    "Xiaomi Wireless Switch 2": "无线开关 2",
    "Mijia Smart Air Fryer": "空气炸锅",
    "Mi Smart Air Fryer (3.5L)": "空气炸锅 (3.5L)",
    "Mi Smart Air Fryer 6.5L": "空气炸锅 6.5L",
    "Mi Body Composition Scale 2": "体脂秤 2",
    "Mijia Body Composition Scale S400": "体脂秤 S400",
    "Mi Smart Standing Fan 2 Pro": "落地扇 2 Pro",
    "Mi Bluetooth Remote Control": "蓝牙遥控器",
    "PTX wireless situation knob switch": "无线情景旋钮开关",
    "Aqara Wireless Mini Switch": "无线开关",
    "Yeelight LED Desk Lamp": "LED 台灯",
    "Xiaomi™ Smart Air Purifier 4 Lite": "空气净化器 4 Lite",
}
for factory, expected in cases.items():
    assert localized_name(factory) == expected, (factory, localized_name(factory))
assert localized_name("Xiaomi Smart Speaker Pro", product_name="Xiaomi 智能音箱 Pro") == "小米智能音箱 Pro"
assert localized_name("Xiaomi 智能音箱 Pro", product_name="Xiaomi 智能音箱 Pro") == "小米智能音箱 Pro"
assert localized_name("Xiaomi 我的音箱", product_name="Xiaomi 智能音箱 Pro") == "Xiaomi 我的音箱"
assert localized_name("Xiaomi Wireless Switch (Bluetooth)", product_name="小米无线开关（蓝牙版）") == "小米无线开关（蓝牙版）"
for nickname in ("Reading corner", "Office Sensor", "Speaker in my office", "Mi study lamp", "我的 Lamp"):
    assert localized_name(nickname, "xiaomi.wifispeaker.test", "小爱音箱") == nickname
assert localized_name("xiaomi.airfryer.test", "xiaomi.airfryer.test") == "空气炸锅"
assert localized_name("", "xiaomi.wifispeaker.test") == "智能音箱"
assert localized_name("", "unknown.category.test") == "智能设备"

info = DeviceInfo("factory", "Mi Smart Computer Monitor Light Bar", "test.light.v1", "家", "书房", True)
translated = resolve_names([info])[0]
assert translated.name == "显示器挂灯"
assert translated.cloud_name == info.name and info.name.startswith("Mi ")
name_store.save({info.model: "米家显示器挂灯"})
assert resolve_names([info])[0].name == "米家显示器挂灯"
name_override_store.set_name(info.did, "Reading corner")
assert resolve_names([info])[0].name == "Reading corner"
name_override_store.set_name(info.did, "")
assert resolve_names([info])[0].name == "米家显示器挂灯"
print("DEVICE NAMES PASS: factory variants, Chinese product cache, model fallback and preserved nicknames")
