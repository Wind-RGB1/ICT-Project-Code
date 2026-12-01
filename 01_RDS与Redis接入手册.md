# RDS MySQL / DCS Redis 接入手册（工程角色专用）

> 起因：不知道 CodeArts IDE 该怎么"接入"华为云数据库。
> 结论先说：**IDE 不负责连数据库，也不需要它负责。** 读完这一页，你的疑问会变成"白名单加哪个 IP"这种具体问题。

---

## 0. 先破除一个误解：IDE 不是数据库客户端

| 你可能以为 | 实际 |
|---|---|
| 在 CodeArts IDE 里点一个"连接华为云数据库"按钮，配好就能用 | ❌ 没有这种通道。IDE 是 编辑器 + 终端 + Git，它不知道什么叫 RDS |
| 数据库连接是某种"华为云账号授权" | ❌ 就是标准的 MySQL/Redis 客户端连接，账号密码 + 地址端口 |
| 连不上是 IDE 的问题 | ❌ 99% 是网络：**RDS/DCS 在 VPC 内网里，只有同一 VPC 的 ECS 能直连**；你的 Windows 笔记本不在那个 VPC 里 |

**"接入 RDS"只有三件事：① 拿到连接信息（地址/端口/账号/密码）② 打通网络（同 VPC + 白名单）③ 代码里用驱动连（pymysql / redis-py）。**

这三件事在 CodeArts IDE 里做还是记事本里做，没有任何区别。IDE 唯一的价值是：能通过 Remote-SSH 直接编辑 **ECS 上**的代码，这样你"在 IDE 里跑"的程序就在 ECS 上，天然在 VPC 内网。

---

## 1. 先选路线（三条，别混着来）

| 你的目标 | 走哪条 | 前提 |
|---|---|---|
| **D1 本地写代码、调逻辑** | 本机 `docker-compose` 起 MySQL + Redis（已经给你了），**完全不连云** | 装 Docker Desktop（你机器上还没有） |
| **云端真正跑起来 / 建表 / 演示** | 在 ECS 上用命令行跑 `init.sql`、启动服务；IDE 用 Remote-SSH 连 ECS | 有一台 ECS |
| **本机 GUI 看云上数据**（Navicat/DBeaver 情结） | ① 浏览器用 **DAS**（不装任何软件，**推荐**）② SSH 隧道把内网端口映射到本地 | ECS 当跳板 |

> 日常开发走 1，部署演示走 2，要查数据用 3 里的 DAS。**你不需要让 IDE 连上云数据库。**

---

## 2. 第一步：拿到连接信息（3 个地方）

**RDS for MySQL** → 控制台 → 实例列表 → 点实例名：

- **内网地址**：形如 `xxx.rds.myhuaweicloud.com` 或内网 IP，端口 `3306` ← 代码里用这个
- **数据库账号**：同实例"账号管理"里创建业务账号（别用 root 跑业务，答辩会被问）
- **密码**：创建账号时设的；忘了就在账号管理里重置
- **数据库名**：建议 `elder_care`（没有就自己建，见第 5 步）

**DCS Redis** → 控制台 → 实例详情 → **连接信息**：

- **内网地址**：端口 `6379`
- **密码**：创建实例时若设了密码就有；没设则免密（演示环境建议设一个）

**⚠ D1 开实例时最容易返工的一点：** RDS/DCS 必须和 ECS **同区域、同 VPC、同子网**。开错了就得重建实例或配对等连接。**先确认 ECS 在哪个 VPC，再开 RDS。**

---

## 3. 第二步：打通网络（90% 的失败都在这一步）

1. **RDS 白名单**：实例 → 连接管理 → 白名单 → 添加 **ECS 的内网 IP**（在 ECS 上 `ip addr` 或控制台"弹性公网 IP/网卡"里看）。
2. **DCS 访问控制**：若实例开了白名单/安全组，同样加 ECS 内网 IP。
3. **不要**加 `0.0.0.0/0`（全放行）——既不安全，评委会看，也没必要。

> 判断口诀：**"谁能连"由白名单决定，"连上后能干什么"由数据库账号权限决定。** 超时 = 白名单/VPC；Access denied = 账号权限。两类错误别混。

---

## 4. 第三步：在 ECS 上先命令行验证（先证明网络通，再上代码）

```bash
sudo apt update && sudo apt install -y mysql-client redis-tools

# MySQL
mysql -h <RDS内网地址> -P 3306 -u elder -p -e "SELECT VERSION();"

# Redis
redis-cli -h <DCS内网地址> -p 6379 -a '<密码>' ping
```

两个命令都返回结果（`8.0.x` / `PONG`），说明网络和账号全部正确，**代码里就一定能连**。
连不上就停在这一步排查，别急着改代码——代码不会比命令行多做任何事。

---

## 5. 建表：两条路，选 B 更省事

**A. 命令行（ECS 上）**
```bash
mysql -h <RDS内网地址> -u elder -p -e "CREATE DATABASE IF NOT EXISTS elder_care DEFAULT CHARACTER SET utf8mb4;"
mysql -h <RDS内网地址> -u elder -p elder_care < db/init.sql
```

**B. 浏览器 DAS（推荐，零安装、还能截图进部署文档）**

1. 控制台搜索 **"数据管理服务 DAS"** → 新增数据库连接 → 选 RDS 实例 → 输入账号密码。
   - **用户名填 `root`**：华为云 RDS 购买时让你设的那个"管理员密码"，就是 **root** 账号的密码。
   - 忘了密码：实例列表 →【更多】→【重置密码】重置 root 密码即可。
   - 不放心自己的账号名：实例 →【账号管理】页会列出所有账号（默认 `root`，自建的 `elder` 也在里面）。
   - "数据库"那一栏可留空，登录后在 SQL 窗口里 `USE elder_care;` 或直接执行 `init.sql`（里面有 `CREATE DATABASE`）。
2. 打开 SQL 窗口，把 `db/init.sql` 全文粘进去，执行。
3. 刷新看到 5 张表和 3 条 `elderly` 数据 = 建表成功。
4. 顺手截一张 DAS 里 `select * from elderly;` 的图 → D11 做 PPT/部署文档直接用，也能证明"数据是真的"。

> 如果 RDS 控制台也提供"登录/登录数据库"的入口，效果等同 DAS，二选一即可。
> 其实这一步也可以完全不手动：把密码填进 ECS 的 `/etc/elder-care.env` 后跑 `deploy/init_db.sh`，脚本会建库建表。

---

## 6. 第四步：代码里怎么连（已经写好了，你只需要填环境变量）

`backend/main.py` **不硬编码任何连接信息**，全部从环境变量读：

```bash
# 在 ECS 上启动前 export（或写进 systemd unit / docker-compose 的 environment）
export MYSQL_HOST=<RDS内网地址>
export MYSQL_PORT=3306
export MYSQL_USER=elder
export MYSQL_PASSWORD=<密码>
export MYSQL_DB=elder_care
export REDIS_HOST=<DCS内网地址>
export REDIS_PORT=6379
export REDIS_PASSWORD=<密码或不填>

uvicorn main:app --host 0.0.0.0 --port 8000
```

> **回答"CodeArts IDE 怎么接入"：** 不需要接入。你在 IDE 里改的是这些环境变量和代码；
> 真正连库的是 IDE 启动的那个 Python 进程里的 `pymysql` / `redis-py`。
> 如果实在想在 IDE 里"看到表"，装个数据库插件（CodeArts IDE 与 VS Code 生态的 SQLTools/MySQL 插件）**可以**，但它连的地址/端口/白名单还是本节这三步——插件不是"华为云专用通道"，不会帮你打通网络。

---

## 7. 本机 Windows 想直连云库：SSH 隧道（不推荐但可用）

前提：ECS 的 22 端口对你开放，且 RDS 白名单里有 ECS 内网 IP。

```powershell
# 各开一个 PowerShell 窗口，保持不关
ssh -N -L 13306:<RDS内网地址>:3306 root@<ECS公网IP>
ssh -N -L 16379:<DCS内网地址>:6379 root@<ECS公网IP>
```

然后本机 Navicat/DBeaver 连 `127.0.0.1:13306`，redis 客户端连 `127.0.0.1:16379`，账号密码同上。

**不建议**的做法：给 RDS 开公网访问 + 白名单 `0.0.0.0/0`。要多花钱、有安全扣分风险，还容易变成"演示当天忘了关"的事故点。

---

## 8. IDE 到底怎么用（这才是 CodeArts 的正确姿势）

| 用法 | 说明 |
|---|---|
| ✅ 写代码 + Git 提交 | 主战场。仓库在 Gitee，IDE 里 clone、改、commit、push |
| ✅ **Remote-SSH 到 ECS** | 在 IDE 里直接编辑 ECS 上的文件，终端也在 ECS 里跑 —— 这样 RDS/DCS 是内网直连，**不需要任何隧道**。这是最省心的组合 |
| ✅ 跑码道 Skills 生成骨架/单测/部署脚本 | 清单里"用 Skills 生成项目骨架"就是这个 |
| ✅ 装数据库插件看表 | 可选，锦上添花；DAS 更好用 |
| ❌ 指望 IDE 自动"接入华为云数据库" | 不存在这个功能，也不用找 |

赛题文档里这句话交给产品同学写：
> "后端代码由码道 CodeArts 辅助生成；RDS/DCS 通过 VPC 内网接入，连接参数由环境变量注入，未在代码中硬编码。"

这样既写了用了 CodeArts，又写了用了 RDS/Redis，还顺手体现安全意识。

---

## 9. 报错对照表（照着查）

| 现象 | 原因 | 处理 |
|---|---|---|
| `timed out` / `10060` | 白名单没加该 IP、RDS 与 ECS 不同 VPC、安全组拦截 | 加白名单；核对 VPC；用 ECS 试连 |
| `2003 Can't connect to MySQL server` | 端口写错、实例未运行/创建中 | 核对 3306、看实例状态 |
| `1045 Access denied for user` | 账号或密码错；账号没授权该库 | 重置密码；`GRANT ALL ON elder_care.* TO 'elder'@'%';` |
| `1049 Unknown database` | 库没建，或 `MYSQL_DB` 拼错 | 先建库 → 跑 `init.sql` |
| `2059 Authentication plugin 'caching_sha2_password'` | pymysql 缺 `cryptography`（MySQL 8 默认认证插件） | `pip install cryptography`（requirements 里已包含） |
| `1366 Incorrect string value`（插中文姓名时报） | 客户端按 GBK 读 UTF-8 的 SQL 文件（Windows 上必现） | `init.sql` 顶部已加 `SET NAMES utf8mb4;`；命令行再加 `--default-character-set=utf8mb4` |
| 接口整体卡 20—30 秒才报错 | Redis 连不上时 redis-py 默认重试约 27 秒 | `backend/main.py` 已关重试、2s 超时（实测 2 秒降级）；再核对 DCS 白名单 |
| `Redis NOAUTH Authentication required` | 实例要密码 | 加 `REDIS_PASSWORD` |
| `Redis ConnectionError: refused` | 地址端口错，或不在同一 VPC | 核对内网地址；用 ECS 试 |
| `Name or service not known`（含 DCS 域名） | `REDIS_HOST` 填成了 `主机:6379`（DCS 控制台给的是一整个字符串） | `REDIS_HOST` 只填**冒号前的主机名**，端口单独放 `REDIS_PORT` |
| 服务启动即崩：`invalid literal for int() ... '300REDIS_HOST=...'` | `.env` 最后一行没换行，追加内容粘到了上一行 | 整体重写 `.env`（或先补一个换行再追加），别连续 sed |
| 偶发断连、超时 | 走了公网/隧道，不稳定 | 演示链路一律走内网 |

---

## 10. 自检脚本：一条命令定位卡在第几层

```bash
python scripts/check_conn.py
```

它按三层报告，哪层红就查哪节：

1. **TCP 可达**（socket 探活，不需要任何驱动）→ 失败看第 3 节
2. **驱动连接 + 账号认证**（pymysql / redis-py）→ 失败看第 9 节
3. **业务结构**（5 张表是否齐、Redis 能否读写、演示数据是否存在）

在 **ECS 上**跑一遍、在**你 Windows 上**跑一遍，两份输出一对比，问题位置立刻分明。
退出码 0 = 全绿，可以直接下一步。

---

## 11. 时间安排（别今晚折腾，今晚有更急的）

- **今晚**：不用碰 RDS（实例还没开）。先把报名、Git、Docker、华为云实名搞定。
- **D1 上午**：开 RDS + DCS（**先看 ECS 的 VPC 再开**）→ 加白名单 → ECS 上 `mysql`/`redis-cli` 验证 → 跑 `check_conn.py` → DAS 跑 `init.sql` 建表。
- 预计 40—60 分钟。**第一次基本都会卡在白名单**，这属于正常流程，不是你不会。
- **D1 验收**：`check_conn.py` 全绿 + DAS 里 `select * from elderly;` 能看到 3 条数据 + 公网能打开 `http://<ECS公网IP>/docs`。
