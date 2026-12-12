# 测光窗 · 相机测光校准咨询预估

相机测光校准咨询触点 → 按成熟预约窗校准的维修入口安排

## 工作台命令

| 操作 | HTTP / CLI 命令 | 主输入 | 结果字段 |
|---|---|---|---|
| 相机修理店 | `shop` | city, slots | rank, score |
| 相机机身 | `camera` | shop_key, mount, age | rank, score |
| 测光校准 | `calibration` | camera_key, meter, target | rank, score |
| 咨询触点 | `touchpoint` | calibration_key, channel, enabled | rank, score |
| 预约转化估计 | `forecast` | touchpoint_key, observations, conversions | rank, score |

首次启动需要 Python 3.11.2，无需安装依赖。数据库默认写到 `data/service.sqlite3`。

```sh
python3 -m app seed
python3 -m app demo
python3 -m app commands --role operator
python3 -m app call inspect-forecast --body '{"ref": "forecast-7"}' 
python3 -m unittest
pytest -q
docker compose up -d --build --wait
```

HTTP 的 `POST /session` 接收 `role` 与 `password`，业务指令由 `POST /commands/<命令>` 执行。观测、操作、管理角色的本地开发密码依次为 `viewer-demo`、`operator-demo`、`admin-demo`。

每个业务命令都有 `inspect-`、`history-`、`withdraw-` 和 `list-` 对应入口。首次登记使用 0 版；更新携带 `expected_revision`。查询会逐层核对发布或撤回记录。只有管理角色可撤回记录，历史读取限于操作和管理角色。

运行说明见 [HTTP 命令](docs/http.md)、[持久化](docs/persistence.md)、[业务操作](docs/workflow.md)。采用 MIT 许可证。


## 在线接口

流量事件按触点码和版本持久化。读取时仅成熟曝光入分母，点击、预约必须按事件时间先后且落在归因窗内。重复预约不会重复归因，晚到的有效事件可在相同 as_of 重算。

```sh
python3 -m app call estimate-meter-consults --body '{"forecast": "forecast-7", "as_of": "2026-12-09T12:00:00+00:00", "window_hours": 24}'
```

确认数据的在线传播时，查询 `inspect-forecast` 可读取持久化回执。
