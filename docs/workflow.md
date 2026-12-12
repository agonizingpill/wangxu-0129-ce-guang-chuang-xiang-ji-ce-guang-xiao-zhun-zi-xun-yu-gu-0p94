# 业务操作路径

相机测光校准咨询触点 → 按成熟预约窗校准的维修入口安排

| 接续来源 | 操作 | 可核验结果 |
|---|---|---|
| 上游登记 | `shop` | `{"rank": 1, "score": 89}` |
| repair_shops | `camera` | `{"rank": 1, "score": 88}` |
| cameras | `calibration` | `{"rank": 1, "score": 98}` |
| calibrations | `touchpoint` | `{"rank": 1, "score": 94}` |
| touchpoints | `forecast` | `{"rank": 1, "score": 15}` |

先执行 `python3 -m app demo`。示例会在临时数据库内重放当前结果、传入脏输入、撤回源记录、重新读取下游结果。`fixtures/desk.json` 可作为真实输入格式示例。


## 录入事件

`record-consult-event` 接收 `event`、`trace`、`kind`、`at` 和 `touchpoint`。可在点击前收到预约上传，但只有预约事件时间晚于归因窗内的点击才能计入。`at` 必须含时区。
