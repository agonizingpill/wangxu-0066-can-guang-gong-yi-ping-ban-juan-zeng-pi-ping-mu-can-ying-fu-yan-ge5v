# 残光 · 公益平板捐赠批屏幕残影复验

岑港公益器材站把旧平板转给学习桌和听读点。残影探头与参考仪有双向误差，单一时刻的残留不能说明是否持续，捐赠人有时只允许转语音用途。服务给资产领用员留下受理授权、实测时间和比较区间。课堂不合格的设备还需要实际扬声测试才可转听读点。

```sh
cp .env.example .env
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl http://127.0.0.1:18645/health
docker compose down -v --remove-orphans
```

HTTP 网关 18645、FastAPI 19645、PostgreSQL 18145、接口契约 `/openapi.json`。Python 3.11/FastAPI，PostgreSQL 管任务队列，Redis 写健康心跳，Nginx 转发。可在 `backend` 安装 requirements，设置 `DATABASE_URL`、`REDIS_URL`、`JWT_SECRET`、`PROJECT_ID` 启动 API 和 `python -m core.queue_worker`。示例默认 `SEED_DEMO=true`。admin、operator、viewer 口令分别为 admin-wangxu-demo、operator-wangxu-demo、viewer-wangxu-demo。主管建捐赠批、配对量测及审签，操作员记录资产和实际量测，三角色查询。

1. 09:00 按序列 `SN-XA01` 找 `TAB-A01` 及捐赠联 `REC-783`。
2. 09:30 开屏测单 `TS-A1`，登记 15 秒和 60 秒的残影比例 0.140 与 0.047。
3. 09:45 用 `METER-04` 的参考档拟合校正曲线，160 轮成对重采样提供区间。
4. 10:00 补录该探头的新参考对，未核发的旧估计耐用性需重新校核。
5. 10:45 探头范围内的 `TAB-A01` 签课堂领用，限语音用途的同批之外设备拒绝课堂。
6. 11:10 检查 `TAB-A02` 的实物扬声器，填写 `AUDIO-02`。由主管批准听读点，领用号 `DOC-A2`。

模型为 Deming regression，利用已声明的双仪器误差方差比，至少 20 组同探头配对量测。两时刻都存在才用 60 秒读值，明显逆向序列退回复核。固定随机种子抽 160 次成对校准，展示 5%/95% 的拟合值区间。课堂依据区间上界和原捐赠授权。数据与阈值均为合成演示。状态和用途枚举见迁移 010/030、`domain/donation.py`、`domain/routing.py`。许可证见 LICENSE。

## 临界复验与补录重算

初测 60 秒区间跨过一成（下界 < 0.10 < 上界）的平板每台只约一次复验。预约必须在开测前用 `POST /tablets/{code}/retests` 定好另一支探头和另一位测员，`request_ref` 重放不重复占位；`POST /tests/{code}/retests` 由预约时确定的测员、用约定的探头开复验单，错人或换探头都被拒。

复验仍在本探头配对量测上校准。课堂签单时两次区间都用各自探头的配对量测校准：`POST /tablets/{code}/handoff` 的 `retest_estimate` 给出复验估计，两区间须相交且复验上界不超过一成才可签；捐赠授权照验（只有语音授权的批仍拒课堂）。交付单 `evidence` 冻结签单时两次测验、探头、标定代次与区间，`GET /tablets/{code}/handoff` 可直接查看。

某探头补录参考对后其标定代次加一，该探头旧估计随即失效。补录与签单同时提交时按平板、预约、探头的行锁排序，先提交者胜：补录先成则旧判失效、签单须等重算；先签则保留原依据。`POST /tablets/{code}/retests/recalculations` 受理重算、队列按代次判效，晚回的旧代次判为 `stale`、不可签，重算后两估计都换成本探头当前校准才算数。

