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


## 驻店安排

`placement` 接收 `ref`、`shift`、`as_of`、`window_hours`（可选，默认 24）。它把每家在线修理店按同一份电话/网页客群构成直接标准化后排名，选出本次流动测光台要去的店，并给出 `repair_reception`（先修接待）或 `rescue_bookings`（先救预约）。

| 结果字段 | 含义 |
|---|---|
| `shop_name`, `shop_ref` | 已发到门店的驻店店名 |
| `action`, `action_label` | 本次先修接待还是先救预约 |
| `issued` | 签发时的比较依据：`standard_mix`、`benchmark`、`ranking`、`chosen`、`totals`、`digest` |
| `current` | 采用当前事件（含晚到预约）重算的同一份比较 |
| `changed` | 当前结论是否已与签发时不同 |
| `late_bookings` | 已计入当前比较的晚到预约数 |
| `shop` | 带 `shop` 查询时该店在 `issued`/`current` 两份名单中的位置 |

`ranking` 中每店给出 `standardized_rate`/`standardized_rank`（同一构成）与 `raw_rate`/`raw_rank`（各店自身构成），并列出 `phone`、`web` 两路明细。同一 `shift` 重试返回原安排；机身或咨询点撤回后不再进入新比较，旧班记录与原依据仍可回查。
