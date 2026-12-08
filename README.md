# 夹页 · 义卖入场纸券双张分检复标

白麓秋季义卖每次印一批有连续流水号的纸券。两位准备组志愿者先清点和进给纸券，再由另一人把整盒交给门口。过去只比对进给次数和标称份数，叠在一起的两张券会漏记。不同纸材的透光率有差异，固定阈值容易报错。主管后来补记的序号没有和原始过片对上，重号和缺号一起出现仍可能总数正确。夹页把纸材标定、进给读数、人工复标和交盒串起来。演示纸券和传感读数为合成数据。

## 快速启动

```sh
cp .env.example .env
docker compose up -d --build --wait
curl -fsS http://127.0.0.1:18383/health
docker compose exec -T backend python -m scripts.seed_demo
```

网关在 18383，API 直连在 19383，数据库在 17883，均绑定本机。使用 `GET /openapi.json` 查看接口契约。向 `POST /auth/login` 提交 JSON 用户名和密码，后续请求发送 `Authorization: Bearer <access_token>`。

| 角色 | 演示账号 | 密码 | 权限 |
|---|---|---|---|
| admin | admin | admin-hexin-demo | 登记纸券、追加标定片、独立复标与放行 |
| operator | operator | operator-hexin-demo | 建进给批、记录厚度和透过率、请求分检 |
| viewer | viewer | viewer-hexin-demo | 查纸券档案、模型分数、复标状态与交盒 |

## 08:20 白麓义卖首盒

1. 通过 `GET /ticket-decks` 查看 `BM-KF-4`。这一盒用牛皮原纸，标称 101–104。
2. 用 `POST /feeder-runs` 建 `RUN-A`，通过 `POST /feeder-runs/RUN-A/passages` 登记 3 次过片。第 2 次前片为 102，厚度 232 μm、透过率 43%。
3. 用 `POST /feeder-runs/RUN-A/sort` 送检，经 `GET /jobs/{id}` 查看检测结果。
4. 用 `GET /feeder-runs/RUN-A/passages` 核对疑片。主管将第 2 次过片放回复标台，分别读到 102、103。
5. 用 `PUT /feeder-runs/RUN-A/passages/2/restamp` 提交 `{"stub_serials":[102,103]}`。若误录 104，清点会同时提示重号 104 和缺号 103。
6. 08:40 核对 `/feeder-runs/RUN-A/balance`，重号、缺号和未复标均清零后执行 `POST /feeder-runs/RUN-A/release`，接受该盒。
7. 中午换班从同一进给批读取带身份与时间的放行记录。

## 早班 200 片：复核取件单与复标叫片

早班同一盒纸券连续过片 200 次时，单/双张分界附近读数不同的过片，在旧复核取件单里都被压成同一个满分，主管只能按序号翻。迁移 `050_review_pickup.sql` 新增 `review_pickup_items`、`call_lists`、`handover_snapshots` 三张表；评分作业落库后幂等物化取件单，域逻辑在 `domain/triage.py`（纯排序）与 `domain/pickup.py`（持久化/快照/重跑）。

**三分类与叫片全序。** 每片过片按 LDA 双张后验归类：`clear_double` 清晰双张（p ≥ 0.80）、`boundary` 分界片（0.20 ≤ p < 0.80，下界与人工复标阈值 0.20 衔接）、`clear_single` 清晰单张（p < 0.20）。叫片次序为类别名次 `清晰双张(0) → 分界片(1) → 清晰单张(2)`，同类内按后验降序、过片序号升序兜底；每片带全批唯一 `call_rank`。复核分 `review_score = 100·p` 保留分界片之间的差异，不再并列同一个满分。复标台开场只叫 `call_rank` 前三片。

| 接口 | 说明 |
|---|---|
| `GET /feeder-runs/{code}/pickup` | 复核取件单：全量有序 `items`（200 项）+ `called`（前三片）+ `order_rule`；别名 `/pickup-sheet`、`/review-pickup`、`/review-pickups/{code}` |
| `GET /feeder-runs/{code}/call-list` | 复标台叫片单：仅前三片与 `ordered_indices`；别名 `/calls`、`/call-lists/{code}` |
| `POST /feeder-runs/{code}/pickup/generate` | 幂等（重新）生成取件单；别名 `/triage`，operator/admin |
| `POST /feeder-runs/{code}/spot-check` | 抽查重跑，体 `{"feed_indices":[…]}` 或 `{"sample_size":n}`，缺省全批；别名 `/rerun`、`/resort`，operator/admin |
| `GET /feeder-runs/{code}/handover` | 交盒回看快照（当时前三片 + 复标结果 + 清点）；别名 `/handover-snapshot`、`/snapshot`、`/handover-snapshots/{code}` |

**恢复与重跑不新增分数或取件项。** 登记以 `(run_code, feed_index)` 为自然键：中断后用相同读数重发同序号过片返回既有记录并带 `idempotent_replay: true`，同序号不同读数返回 409；整批 200 条重发后过片仍恰为 200 条。分类写入一律 `ON CONFLICT (run_code,feed_index) DO UPDATE`；取件项每次按全量确定性排序重建（每片一条，行数恒等于过片数）。已评分批的抽查重跑会 upsert 分数并重建取件单，已交盒批的抽查/重算只做只读比对，绝不改写。

**交盒即冻结。** `POST /feeder-runs/{code}/release` 在同一事务内把交盒当时的前三片、全部复标结果（验证人、物理张数、 witnessed 流水号、时间）与重号/缺号清点写入 `handover_snapshots`（每批一行，`ON CONFLICT DO NOTHING`），放行响应新增 `handover` 字段；交盒后的任何重跑都不改写这份回看记录。

**性能。** 取件单为一次带 `(run_code, call_rank)` 索引的集合查询，不逐片重算模型；200 项本地直连约 5 ms、经 HTTP 约 60 ms，整批交齐后查询远低于 6 秒上限。

复现 200 片场景（建 `BM-AM-200` / `RUN-AM-200`，可重复执行，已存在则只回看）：

```sh
docker compose exec -T backend python -m scripts.seed_morning
```

脚本构造 3 片清晰双张（序号 3/11/41，叫片前三固定 `[3,11,41]`）与 3 片分界片（序号 7/13/29，可比先后 `[13,7,29]`），其余 194 片为清晰单张；独立 admin 复标 6 片疑片后交盒并生成快照。纯排序不变量见 `backend/tests/test_triage.py`。

## 计算

按纸材只读同版标定片，最多 120 张，每个类别至少 6 张。特征是厚度和透过率。标准化后用收缩协方差的线性判别分析估计双张后验。分数达到 0.20 即进入人工复标。放行要验证每个流水号刚好出现一次，且每次疑片都有复标。程序不对模型给出的双张概率作票数舍入。复核取件单在同一后验上以 0.20/0.80 两档划分清晰单张、分界片与清晰双张，并按类别优先级加确定性兜底做全序叫片（见上文「早班 200 片：复核取件单与复标叫片」）。

Python 3.11、FastAPI、scikit-learn、PostgreSQL、Redis、Nginx。域程序放在 `backend/domain`，迁移在 `backend/migrations`。纸材和状态约束见 SQL 与 `contracts.py`。本地运行可通过 Compose 启动 db、redis，将连接写入环境后，在 backend 目录安装 requirements，运行 `uvicorn main:app` 和 `python -m core.queue_worker`。默认演示种子及监听端口可在 `.env` 调整。许可证见 LICENSE。
