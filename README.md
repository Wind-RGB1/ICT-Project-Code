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

## 前端页面（三个页面 + 首页，Nginx 静态托管）

部署后直接访问 `http://<ECS公网IP>/`：

| 路径 | 页面 | 功能 |
|---|---|---|
| `/` | 首页 | 系统状态、今日概览、三个入口、**一键模拟跌倒事件**、重置演示数据 |
| `/agent.html` | 网格员工作台 | 工单列表、接单 / 到场 / 处置关闭、误报标记、响应时效统计 |
| `/family.html` | 家属端 · 安心日报 | 选择老人、今日脱敏摘要、事件明细、授权状态 |
| `/dashboard.html` | 社区看板 | 告警分级分布（ECharts）、工单状态分布、最近事件 |
| `/docs` | 接口文档 | 中文 Swagger UI（自托管，不依赖 CDN） |

**技术栈**：原生 HTML + CSS + JS（无构建、无 Node、无 CDN）。图表用自托管的 `echarts.min.js`。
改页面不用重新构建，直接改 `frontend/*.html` 后重跑 `deploy\deploy.ps1` 即可。

截图（PPT 可直接用）：`docs/screenshots/01_home.png`、`02_agent.png`、`03_family.png`、`04_dashboard.png`

**3 分钟演示顺序**：首页点“重置演示数据” → 点“模拟一条客厅跌倒事件” → 进网格员工作台接单/到场/处置 → 进家属端看脱敏日报 → 进社区看板看分级与时效。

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

## Docker Desktop 起不来？（本机 2026-11-30 实测结论）

现象：`docker --version` 正常，但 `docker ps` / `docker compose up` 报

```
failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine
```

**根因（Docker 自己的日志，不是猜的）**：WSL2 没装/没启用，Linux 引擎起不来后自己退出了。

```
com.docker.backend.exe.log:
engine linux/wsl failed to start: checking preconditions: checking WSL version:
executing wsl --version ... CommandTimedOut (exit status 1)
```

**一次性修复（3 步，需要管理员权限 + 重启）**：

1. 右键 `scripts\enable_wsl_and_docker.cmd` → **以管理员身份运行**
2. **重启电脑**（功能要重启才生效，这步跳过必然失败）
3. 重启后打开 Docker Desktop，等左下角引擎变绿，`docker run hello-world` 验证

还不行就在管理员 PowerShell 里补一句 `wsl --update`。

**修不好也不用纠结**：本仓库有免 Docker 的本地方案（上一节），而且比赛真正用的是**云上 RDS/DCS**，不是本机 Docker。别为这个熬夜。

### 两套本地方案二选一（会抢端口）

| 方案 | MySQL | Redis | 启动方式 |
|---|---|---|---|
| 免安装（已在用） | 3307 | 6379 | `.\scripts\local_env.ps1 start` |
| Docker | 3306 | 6379 | `docker compose up -d` |

**切换前先停掉另一套**（两套都要占 6379）：`.\scripts\local_env.ps1 stop`。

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

## 分级规则（阈值可在 `backend/rules.json` 里改，不用改代码）

| 条件 | level |
|---|---|
| 跌倒 + 置信度 ≥0.80 + 静止 ≥600s | 3 紧急 |
| 跌倒 + 置信度 ≥0.60 | 2 关注 |
| 跌倒但置信度 <0.60 | 1 提醒 |
| 长时间静止，超过个人基线 1.5 倍（下限 20 分钟） | 1 提醒 |
| 其余 | 0 不告警 |

**阈值配置**：全部在 `backend/rules.json`（带中文说明字段），优先级 **rules.json > 环境变量 > 内置默认**。

```bash
# 改完不用重启，热加载即可（D2 已实测：改 5 分钟阈值 → 判级立刻变化）
curl.exe -X POST http://<公网IP>/api/rules/reload

# 查看当前生效的阈值与来源
curl.exe http://<公网IP>/api/rules
```

改阈值后建议跑一遍 `python scripts/api_smoke.py --base-url http://<公网IP>` 回归。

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

- **已在华为云 ECS + RDS + DCS 上实际部署跑通**（见 `00_工程执行清单.md` 第 13/14 节的实测记录）：`api_smoke.py` 28/28 全通过。
- ⚠ **不要依赖国外 CDN**：FastAPI 默认的 `/docs` 从 `cdn.jsdelivr.net` 加载 Swagger UI，国内网络下连接失败 → 页面一片白。本仓库已把 `swagger-ui-bundle.js` / `swagger-ui.css` 自托管在 `backend/static/swagger/`，`/docs` 只引用本地资源。**以后做前端页面同样规矩：Vue/ECharts/字体全用 npm 装到本地或走国内镜像，别写 `<script src="https://unpkg.com/...">`。**
- 这是演示级实现：没有登录鉴权、没有分页、没有并发保护。评委不看这些，别在上面花时间。
- 演示前必做：`curl -X POST http://<公网IP>/api/demo/reset`，保证每次开演数据一致。
