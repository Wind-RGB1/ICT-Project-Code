# 智慧养老守护云 · 工程开工包

给"工程/云"角色用的 D1 骨架：本机 10 分钟跑起**事件 → 分级 → 建单 → 处置 → 日报 → 统计**闭环。
执行计划看 **`00_工程执行清单.md`**，这个 README 只管"怎么跑起来"。

## 目录

```
智慧养老-工程开工包/
├── 00_工程执行清单.md       # 你的 12 天任务书（先看这个）
├── 01_RDS与Redis接入手册.md # "IDE 怎么连数据库"的疑问看这个
├── 02_华为云控制台点选清单.md # 控制台只要点 9 下
├── README.md
├── docker-compose.yml       # 本机 MySQL 8.0 + Redis 7（与云上同构）
├── db/init.sql              # 5 张表 DDL + 演示基础数据
├── backend/
│   ├── main.py              # FastAPI 骨架，全部接口已实现
│   ├── requirements.txt
│   ├── .env.example         # 本机
│   └── .env.cloud.example   # 云上 ECS
├── deploy/                  # ECS 一键部署（bootstrap / systemd / nginx / init_db）
├── scripts/
│   ├── check_conn.py        # RDS/DCS 三层连通性自检
│   ├── local_env.ps1        # 没有 Docker 时起本地 MySQL+Redis
│   └── api_smoke.py         # 28 项接口验收
└── simulator/simulate.py    # 事件模拟器（纯标准库）
```

## 快速开始

```bash
# 1. 起数据库（首次自动执行 init.sql）
docker compose up -d
docker compose ps                 # 等 mysql 变 healthy

# 2. 起后端
cd backend
python -m venv .venv && .venv\Scripts\activate     # Windows
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000 --reload

# 3. 另开一个终端，跑全链路演示
cd simulator
python simulate.py --reset
```

浏览器打开 <http://127.0.0.1:8000/docs>，那是 FastAPI 自动生成的接口文档——
**D1 验收"公网可访问"就看这个页面能不能在外网打开。**

预期输出：健康检查 ok → 跌倒事件 level=3 → 自动建单 → 接单/到场/关闭 → 去重命中 → 日报 → 时效统计。

## 本机没有 Docker？已经配好了（免安装、免管理员）

这台机器没装 Docker、也没有管理员权限，所以备了一套本地 MySQL + Redis：

```powershell
.\scripts\local_env.ps1 start     # MySQL 8.0.29 → 127.0.0.1:3307，Redis 5.0.14 → 127.0.0.1:6379
.\scripts\local_env.ps1 status
.\scripts\local_env.ps1 stop
```

- 二进制在 workspace 根的 `tools\`，不进 Git。
- 账号：`elder / elder123`，库：`elder_care`，演示数据已导入。
- 起后端：

```powershell
cd backend
$env:MYSQL_HOST="127.0.0.1"; $env:MYSQL_PORT="3307"
$env:MYSQL_USER="elder"; $env:MYSQL_PASSWORD="elder123"; $env:MYSQL_DB="elder_care"
$env:REDIS_HOST="127.0.0.1"; $env:REDIS_PORT="6379"
uvicorn main:app --host 0.0.0.0 --port 8000
```

## 一条命令验收整条链路

```powershell
python scripts\api_smoke.py --base-url http://127.0.0.1:8000
```

覆盖健康检查、三级分级、去重、接单/到场/关闭、误报回流、脱敏日报、授权开关、响应时效、基线重建、异常码（404/409）。
**全过 = 演示链路完好**（实测 28 项全通过），D10 联调和 D12 换机复现都跑它。

## 已实现的接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/healthz` | 存活检查（MySQL + Redis） |
| POST | `/api/events` | 事件上报 + 分级 + 去重 + 建单 |
| POST | `/api/iotda` | IoTDA 报文适配入口（给 FunctionGraph 调） |
| GET | `/api/events` | 事件列表 |
| GET | `/api/elderly` | 老人档案 |
| GET | `/api/elderly/{id}/daily-report` | 安心日报（脱敏） |
| GET | `/api/tickets` | 工单列表 |
| POST | `/api/tickets/{id}/accept` / `arrive` / `close` | 接单 / 到场 / 关闭 |
| POST | `/api/feedback` | 误报回流 |
| GET | `/api/metrics/response` | 响应时效统计 |
| POST | `/api/baseline/rebuild` | 重建行为基线 |
| POST | `/api/demo/reset` | 一键重置演示数据（`DEMO_MODE=1`） |

## 分级规则（当前实现，见 `main.py` 的 `grade()`）

| 条件 | level |
|---|---|
| 跌倒 + 置信度 ≥0.80 + 静止 ≥600s | 3 紧急 |
| 跌倒 + 置信度 ≥0.60 | 2 关注 |
| 跌倒但置信度 <0.60 | 1 提醒 |
| 长时间静止，超过个人基线 1.5 倍（下限 20 分钟） | 1 提醒 |
| 其余 | 0 不告警 |

阈值全部走环境变量（`.env.example`），D2 起建议挪到 `rules.json`，让产品改阈值不用改代码。

## 上云怎么改（D1 下午干的活）

只改环境变量，代码不动：

```bash
export MYSQL_HOST=<RDS 内网地址>
export MYSQL_USER=elder
export MYSQL_PASSWORD=<RDS 密码>
export REDIS_HOST=<DCS 内网地址>
export REDIS_PASSWORD=<DCS 密码>    # 若开了密码
export DEMO_MODE=1
```

部署形态：ECS 上 `uvicorn main:app --host 0.0.0.0 --port 8000`，Nginx 反代 80 端口，
前端静态页丢进 Nginx 的 html 目录。**公网只开 80，8000 不对外。**

## 上云前必须检查的 4 件事

1. RDS 白名单只加 ECS **内网 IP**（不要 `0.0.0.0/0`）。
2. RDS 参数：字符集 `utf8mb4`、时区 `+08:00`。
3. 安全组：只开 22/80；22 只放自己 IP。
4. `AK/SK`、数据库密码只进环境变量，`.env` 加进 `.gitignore`。

**接不上先别改代码**，跑自检：

```bash
python scripts/check_conn.py                 # 三层定位：TCP 可达 → 驱动认证 → 表结构
python scripts/check_conn.py --tcp-only      # 只测网络，不装依赖也能跑
```

分步操作（拿连接信息 → 加白名单 → ECS 验证 → DAS 建表 → 环境变量）见 **`01_RDS与Redis接入手册.md`**。

## 说明

- 骨架未在本机联调（当前环境没装 MySQL/Redis/FastAPI 依赖），**第一次跑通请按上面的预期输出逐条核对**，有报错把 `healthz` 返回贴出来最省事。
- 这是演示级实现：没有登录鉴权、没有分页、没有并发保护。评委不看这些，别在上面花时间。
- 演示前必做：`curl -X POST http://<公网IP>/api/demo/reset`，保证每次开演数据一致。
