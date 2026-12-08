# 两场共用触觉响应器

组内两场的拍号指同一台响应器上的同一个拍。组外场次仍按原接口解释各自的拍号。

## 请求与回读

新增请求沿用 README.md 里的 JSON POST 约定。

| 路径 | 请求 | 成功结果 |
| --- | --- | --- |
| `/shared-response` | `group_id` 为非空字符串，`session_ids` 为两个不同的场次号 | `group_id`、`session_ids`、共用响应台 `station_id`、全服务口径 `policy` |
| `/shared-advance` | `group_id`、目标拍 `target` | `closed_beat`、按实振拍序排列的本次新增 `actions`，动作字段沿用原推进响应 |

例如组登记可提交 `{"group_id":"shared-east","session_ids":["morning","afternoon"]}`，共同推进可提交 `{"group_id":"shared-east","target":6}`。两场须已有相同的响应台号和不同的领拍台号。任一场已入组、已受理签发、已约示范或已推进都会使首次登记失格。原组号和同一对场次可复领已成立的结果。已装妥的单可按原领拍请求办理，共同走拍等两单均装妥。

组内继续使用原 `/preview`、`/issue`、`/demo` 和 `/lead`。校样只读，`issuable` 表示这份稿若此刻用于新签发，全部仍可能的组合能否兑现。`opportunities` 沿用原形状。逐候选可列的回振拍须能在至少一个含该候选的合法组合中兑现。是否能签以 `issuable` 为准。一个已闭合且未实领的候选不再占用后续机会。实领在第 `t` 拍发生时，其回振只可用 `t+1` 或 `t+2`。响应台已确认任一场当拍实领后，当拍已进入实演，首次申请该拍的示范须退回。已受理示范按其原场和原拍兑现。

`policy` 为 `fixed` 或 `flexible`。`fixed` 在响应台确认实领时公开并锁定仍能保全全部承诺的最早回振拍。后来申请的示范不能占该拍。`flexible` 只公开回振窗口。后来的示范合乎原拍序要求且所有承诺仍有解时须受理。组内原 `/state` 回读共同闭合拍及本场示范、实振，并增加本场的 `commitment`。响应台未确认实领时其值为 `null`。确认后可见 `permit_id`、`lead_action_id`、按升序排列的两拍 `window` 和 `fixed_beat`。机动口径的 `fixed_beat` 为 `null`。查询不推进。原 `/close` 和 `/archive` 按本场原据办理。另一场的动作不充作本场依据。

组内调用原 `/advance` 返回 409。两单尚未装齐时共同推进返回 202，不闭拍。协调连接断开后，已装妥的组仍可领拍和共同推进。现场信号不可用且请求跨入新拍时，共同推进返回 503，本次请求不改变闭合拍或实振记录。按原 `/fixture/replay` 重投相同原信号不增加实振。组登记异参、首次办理失格、预约或签发无解及倒退请求返回 409，未知引用返回 404，字段无效返回 400。共同闭合拍及已成原执在服务重开后仍可回读，同拍重推不新增动作。

## 请求示例

- 两场的领拍候选都是 `[4]`。两单装妥后推到第3拍，两场均在第4拍领拍，再推进至第6拍。第5、6拍各有一笔响应动作。两个原执各指向所属场的原领拍，分别可封存。若在签发前已有第6拍示范，第一单可签，第二单冲突，原示范保留，组仍待两单装齐。
- 甲候选 `[4]`，乙候选 `[7]`。两单装妥，甲第4拍首领已获响应台确认并走完该拍，再约乙的第5拍示范。固定口径下甲已经锁定第5拍，乙的示范退回。机动口径下第5拍兑现乙的示范，第6拍兑现甲的回振，乙仍能在第7拍实领。
- 两场均有候选 `[4,7]`。第3拍末申请第5拍示范会占去双实领需要的一拍。两场均未领并走完第4拍后，同一预约可以成立。乙在第7拍领拍并得到回振后，甲的收场结论可为未领，乙按真实响应收场。

## 运行

`.pointwise-runtime.json` 使用 `version` 1 和 `kind` `api`。`start`、`verify`、`demo` 各含一条 argv，`setup` 含启动前所需的 argv 列表。本服务在 `POINTWISE_HOST` 指定的回环地址和 `POINTWISE_PORT` 端口运行，`readiness_path` 对应 `GET /health`。原回归与原业务演示仍可按 README.md 中的命令运行。

基线的普通场同台号对照经真实 HTTP 执行，两个场次沿用独立拍钟。

```sh
python3 -B -m unittest -v tests.shared_response_scenarios.LegacySharedStation
```

新增接口可用后，可经同一 HTTP 服务运行同台组请求演练。

```sh
python3 -B -m unittest -v tests.shared_response_scenarios.SharedStationScenarios
```
