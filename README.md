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

## 计算

按纸材只读同版标定片，最多 120 张，每个类别至少 6 张。特征是厚度和透过率。标准化后用收缩协方差的线性判别分析估计双张后验。分数达到 0.20 即进入人工复标。放行要验证每个流水号刚好出现一次，且每次疑片都有复标。程序不对模型给出的双张概率作票数舍入。

Python 3.11、FastAPI、scikit-learn、PostgreSQL、Redis、Nginx。域程序放在 `backend/domain`，迁移在 `backend/migrations`。纸材和状态约束见 SQL 与 `contracts.py`。本地运行可通过 Compose 启动 db、redis，将连接写入环境后，在 backend 目录安装 requirements，运行 `uvicorn main:app` 和 `python -m core.queue_worker`。默认演示种子及监听端口可在 `.env` 调整。许可证见 LICENSE。
