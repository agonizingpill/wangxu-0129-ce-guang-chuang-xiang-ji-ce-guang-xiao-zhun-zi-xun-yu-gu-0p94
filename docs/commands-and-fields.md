# 请求字段和参照关系

- `shop` 读取 city, slots，关联 无外部记录。示例请求 `{"ref": "shop-17", "city": "云津", "slots": 8}`。
- `camera` 读取 shop_key, mount, age，关联 repair_shops。示例请求 `{"ref": "cam-7", "shop_key": "shop-17", "mount": "M42", "age": 12, "repair_shops": "shop-17"}`。
- `calibration` 读取 camera_key, meter, target，关联 cameras。示例请求 `{"ref": "cal-7", "camera_key": "cam-7", "meter": 98, "target": 100, "cameras": "cam-7"}`。
- `touchpoint` 读取 calibration_key, channel, enabled，关联 calibrations。示例请求 `{"ref": "touch-7", "calibration_key": "cal-7", "channel": "web", "enabled": true, "calibrations": "cal-7"}`。
- `forecast` 读取 touchpoint_key, observations, conversions，关联 touchpoints。示例请求 `{"ref": "forecast-7", "touchpoint_key": "touch-7", "observations": 120, "conversions": 18, "touchpoints": "touch-7"}`。
- `placement` 读取 shift, as_of, window_hours（可选），读取所有在线的 repair_shops → cameras → calibrations → touchpoints → forecasts 链路。示例请求 `{"ref": "placement-morning", "shift": "2026-12-11-morning", "as_of": "2026-12-10T12:00:00+00:00", "window_hours": 24}`。`inspect-placement` 可额外携带 `shop` 按店回查。
