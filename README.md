# 科学馆双台触觉示教

市科学馆互动展厅的编排员登记当班双台并保存拍表，值班员校样和签发，现场讲解员领拍、安排单独示范，带班员按两台实际动作收场，接班人按复盘号领取封存件。

## 运行

Python 3.11 标准库。完整回归入口由控制台随工程提供。

```sh
python3 -B check_project.py
python3 -B -m issue.http demo
python3 -B -m issue.http init .local/workshop
python3 -B -m issue.http init .local/workshop --sample samples/workshop.json
python3 -B -m issue.http serve .local/workshop --port 8765
```

服务绑定 `127.0.0.1`，只接收 JSON 对象。`init` 补建三个 SQLite 库。显式样例导入在工作区首次成功导入时登记工位、场次和样例草稿。之后重复初始化保留用户草稿、原动作及复盘。演示在独立临时工作区启动真实 HTTP 服务并核对拍表、断联实演和封存结果。

## 请求

下表中的路径均为 POST，使用 `Content-Type: application/json`。场次、台号、跟拍号和示范号是非空字符串。草稿号、稿次号是返回的整数。每场使用一对台和一份正式跟拍单。同一对台可用于不同场次，拍序各自计算。

| 路径 | JSON 参数 | 成功结果 |
| --- | --- | --- |
| `/station` | `station_id`, `role`（`lead` 或 `response`） | 登记工位 |
| `/session` | `session_id`, `lead_station`, `response_station` | 绑定双台 |
| `/draft` | `session_id`, `lead_station`, `response_station`, `candidates`, `demo_plan` | 保存草稿，返回 `draft_id` |
| `/get-draft` | `draft_id` | 原草稿 |
| `/freeze` | `session_id`, `draft_id` | 固定稿及 `revision_id` |
| `/get-revision` | `revision_id` | 固定稿 |
| `/preview` | `revision_id` | `issuable` 和逐候选 `opportunities` |
| `/issue` | `permit_id`, `revision_id` | `issued` 和原许可 |
| `/lookup` | `permit_id` | 原许可和 `recorded` 或 `delivered` |
| `/demo` | `session_id`, `station_id`, `demo_id`, `beat` | `accepted` 与原拍凭据 |
| `/lead` | `permit_id`, `beat` | 原实领及信号投递结果 |
| `/lead-state` | `permit_id` | `lead` 为原实领或空 |
| `/advance` | `session_id`, `station_id`, `target` | `closed_beat` 与本次新增的 `actions` |
| `/state` | `session_id`, `station_id` | 当前闭合拍、受理示范和全部本台实演 |
| `/close` | `session_id`, `permit_id` | `sealed`、复盘号和结论 |
| `/archive` | `review_id` | 固定稿、原单、实领、实振和实际时间线 |

整数拍从 0 起，闭合拍初值为 -1。`advance` 推进到目标拍末。`lead` 在下一未闭合拍的拍初办理，例如先推进到 6，再在 7 领拍，随后继续推进。已存的相同领拍请求可在之后复领。示范须申请未来拍，拍初已收到实领的当拍已进入执行阶段。候选领拍去重并排序，空候选、浮点、布尔值、空值和负拍拒绝。`demo_plan` 是规划拍数组，计划由讲解员经 `/demo` 受理后才形成占用。

每个候选 `t` 各自检查 `t+1`、`t+2`。互斥候选可以共享同一个可用拍。正式签发重新核算响应台当前占用。新示范可受理时，叠加新占用后每个仍可能的领拍还至少有一个回振机会。已经闭合且没有实领的选择退出。实领后保护本次尚需的回振窗口，响应台在最早空拍执行一次回振。已受理示范在原拍实演，每个响应拍只有一笔动作。

HTTP 400 表示非法参数，404 表示未知对象，409 表示占用、同号异参或拍序冲突。校样发现冲突仍返回 200 并标明 `issuable: false`。签发交付或收场待核使用 202。暂不可用使用 503。同号同参重试领取原凭据。重复推进同拍不新增动作。带班员收场时核对当时已受理的示范及两台实际记录。已有实领须确有一笔窗口内实振，无实领须已处理全部候选拍。封存件按原号复领，后来另存的资料和实演不重写封存件。

## 现场演练入口

`/fixture/links` 接受任选的布尔字段 `coordinator`、`lead_delivery`、`signal`。三条连接默认可用。`coordinator` 控制协调端与两台的联系，`lead_delivery` 单独控制签发传达，`signal` 控制现场信号。夹具开关只作用于本次服务进程。`/fixture/replay` 接受 `permit_id`，从领拍台的持久记录重投原信号。现场链路恢复后可重投，或推进以消费各拍已经持久记录的原信号。现场链路暂不可用时推进返回 503，未闭合拍保持原样。协调连接断开时本地领拍、示范、推进和原现场信号仍可使用。
