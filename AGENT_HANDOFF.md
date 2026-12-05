# 接手说明（给"下一个上下文"/隔天回来的自己）

> **一句话现状（2026-12-05 更新）**：系统已恢复运行（IP 111.18.194.165），110 测试 + 28 项验收 + 全链路回归全绿；工单闭环/误报回流/基线定时/演示脚本均已完成。**团队交付仍为 0**：已由工程侧补齐算法脚手架（algo/predict.py）、12 页 PPT 骨架、设计文档骨架，等队友填内容（硬截止 12/5 21:00）。
> 读完这份 + `git log --oneline`，你就能无缝继续。

---

## 1. 现在是什么状态（2026-12-02 收工）

| 资源 | 值 |
|---|---|
| ECS | `124.70.65.190`（公网 EIP，**不要释放**），私有 `192.168.0.93`，Ubuntu 22.04 |
| 部署目录 | `/opt/elder-care`，systemd 服务 `elder-care`，Nginx 80 → 127.0.0.1:8000 |
| RDS MySQL | 内网 `192.168.0.154:3306`，库 `elder_care`，账号 `elder` |
| DCS Redis | 内网地址见 ECS 的 `/etc/elder-care.env`（域名解析到 192.168.0.170） |
| IoTDA | 实例 `elder_care`（标准版 S0），产品 `智慧养老守护`，服务 `elderlyMonitor`，设备 `elder-001` |
| 设备接入 | `39cd494d7d.st1.iotda-device.cn-north-4.myhuaweicloud.com:8883`（TLS） |
| FunctionGraph | 函数 `elder-care-iotda-forward`（Python3.9，超时30s，环境变量 `BACKEND_URL`） |
| 网页 | `http://124.70.65.190/`（首页）/ `agent.html`（工作台）/ `family.html`（家属端）/ `dashboard.html`（看板）/ `docs`（接口文档） |
| 仓库 | https://github.com/Wind-RGB1/ICT-Project-Code （私有） |

**服务器上的配置**：`/etc/elder-care.env`（MySQL/Redis 地址与密码、DEMO_MODE）。
**SSH 私钥**：`C:\Users\89314\.ssh\elder_ict`（免密登录 root@124.70.65.190）。
**本机口令备忘**：`C:\Users\89314\Documents\deepseek-harness\default-workspace\elder-care-secrets.local.md`（**不在 Git 里，勿上传**）。

---

## 2. 每天开工必做（顺序别乱）

```powershell
# 1. 控制台开机：RDS 启动 → DCS 启动 → ECS 开机
# 2. 安全组 22 的源地址改成当天出口 IP（移动宽带会变）：
curl.exe -s https://ifconfig.me/ip
# 3. 验证
curl.exe -s http://124.70.65.190/healthz          # 应 status=ok, mysql=true, redis=true
cd "C:\Users\89314\Documents\deepseek-harness\default-workspace\智慧养老-工程开工包"
python -m pytest                                   # 应 110 passed
python scripts\api_smoke.py --base-url http://124.70.65.190   # 应 28 项全通过
```

**收工必做**：ECS 关机 / RDS 停止 / DCS 停止 / IoTDA 可停用；**EIP 不释放**（换了 IP 所有文档截图要返工）。

---

## 3. 常用命令

```powershell
# 部署（改完代码）
.\deploy\deploy.ps1 -EcsHost 124.70.65.190 -KeyPath "$env:USERPROFILE\.ssh\elder_ict"

# 连数据库自检（ECS 上）
ssh -i $env:USERPROFILE\.ssh\elder_ict root@124.70.65.190
#   然后：python /opt/elder-care/scripts/check_conn.py

# 看服务日志
ssh ... "journalctl -u elder-care -n 50; tail -20 /var/log/nginx/error.log"

# 真设备 MQTT 上报（参数见 secrets 备忘）
python device\iotda_mqtt_report.py --host <MQTT地址> --port 8883 --tls \
  --device-id <设备ID> --secret <设备密钥> --elderly-id 1001 --stay 30

# 本地无云开发
.\scripts\local_env.ps1 start     # MySQL 3307 + Redis 6379
```

---

## 4. 已完成里程碑

| 日期 | 内容 |
|---|---|
| 12/01（D1） | ECS+RDS+DCS 部署、公网可访问、5 表+演示数据、28 项验收、中文接口文档、前端 4 页、GitHub 仓库 |
| 12/02（D2） | 阈值配置化（rules.json + 热加载）、IoTDA 产品/服务/设备、**真实 MQTT 接入**（踩掉华为 HMAC 参数顺序坑）、FunctionGraph 转发、**端到端链路验证**、**CodeArts 生成 110 个单元测试**、省钱 SOP |

---

## 5. 接下来（D3 起）

见 `07_D3任务分工与交接.md`：
- 工程：每天开机验证 → 工单闭环实测 → 基线定时任务 → 硬件串口接入 → 阈值联调
- 算法手：`algo/predict.py`（confidence）+ 三个阈值初值 + 数据集说明（D4 截止）
- 产品手：PPT 8 页骨架 + 设计文档 + 演示脚本 v0.1（D4 截止）

12 天总计划见 `00_工程执行清单.md` 第 2 节（D1—D12 倒排）。

---

## 6. 必须知道的 8 个坑（都踩过）

1. **IoTDA MQTT 密码**：`HMAC-SHA256(key=时间戳, message=设备密钥)` 的 **64 位十六进制**；网上教程普遍参数写反 → 表现为 CONNACK 0x04
2. **DCS 连接地址**：控制台给的是 `主机:6379`，`REDIS_HOST` 只能填冒号前的主机名
3. **`.env` 追加**：最后一行没换行时用 `>>` 会把内容粘到上一行，导致服务启动即崩 → 整体重写文件
4. **安全组**：22 只放当天 IP；80 放 0.0.0.0/0；改 22 时别删 80
5. **本机无 Docker**：用 `scripts/local_env.ps1` 起 MySQL+Redis（tools/ 目录，不在 Git）
6. **PowerShell 5.1**：中文 `.ps1` 必须带 UTF-8 BOM，否则解析报错；`.sh` 必须 LF（`.gitattributes` 已锁）
7. **前端不能用国外 CDN**：jsdelivr 不通 → Swagger UI 白屏；已自托管 `backend/static/swagger/`
8. **仓库是唯一真相**：本机 `.venv`、`tools/`、SSH 密钥、`/etc/elder-care.env` 都不在 Git；换环境需重建

---

## 7. 文档索引（按需取用）

| 文档 | 解决什么问题 |
|---|---|
| `00_工程执行清单.md` | 12 天总计划、架构、契约、D1/D2 实测记录（第 13—16 节） |
| `01_RDS与Redis接入手册.md` | 数据库连不上、白名单、报错对照表 |
| `02_华为云控制台点选清单.md` | 买 ECS/RDS/DCS 逐字段、安全组、VPC 入门 |
| `03_工程手职责与交接清单.md` | 角色边界、和算法/产品的接口 |
| `04_设备接入与处置指南.md` | 三条接入路线、**MQTT 鉴权详情**、设备离线说明 |
| `05_资源开关机与省钱SOP.md` | 关机 vs 释放、每日节奏、开机验证 |
| `06_CodeArts落地计划.md` | 为什么用 CodeArts、三个任务与提示词 |
| `07_D3任务分工与交接.md` | 明天的任务与给队友的群消息 |
| `docs/CodeArts使用记录.md` | CodeArts 使用证据（提示词/产出/截图） |
| `README.md` | 快速跑起来、前端页面说明、测试方法 |

---

## 8. 新会话开场白（复制给 AI 用）

```
请先读 C:\Users\89314\Documents\deepseek-harness\default-workspace\智慧养老-工程开工包\AGENT_HANDOFF.md
和 07_D3任务分工与交接.md，了解当前状态后，按 D3 任务表继续。
需要凭据时看 elder-care-secrets.local.md（本机，勿上传）。
今天是 D3，先帮我：开机验证 → 工单闭环实测 → 基线定时任务。
```

---

## 9. 2026-12-03 补充（D3 当天）

- 新增文档：`docs/演示脚本_v1.0.md`（3 分钟演示，含口播/耗时/翻车点）
- 新增坑：**关闭工单弹窗的处置结论必须选**（默认空、说明必填），否则误报不会回流
- 新增坑：**浏览器缓存**会让部署"看起来没生效"；Nginx 已加 `Cache-Control: no-store`，若仍异常用 `?v=1` 或无痕窗口
- 新增坑：每天 IP 变化 → 安全组 22 需更新（80 不受影响）
- 当前数据：1 条事件 + 1 条已关闭工单（误报）+ 1 条 feedback，可随时 `POST /api/demo/reset` 复位

---

## 10. 2026-12-05 补充（D5 追进度）

- 12/4 全队无工作；12/5 恢复环境并验证全绿
- 新增给队友的骨架：
  - `algo/predict.py`（置信度推理骨架，`python algo/predict.py --selftest` 自测 8/8）
  - `algo/阈值提案.json`（三阈值填空）
  - `docs/参赛PPT骨架_v1.pptx`（12 页，`docs/make_deck.py` 可重新生成）
  - `docs/设计文档骨架_v1.md`
- 待办优先级：队友交付 > 录演示视频 > CodeArts 代码审查 > 阈值联调

---

## 11. 演示素材位置（2026-12-05）

| 素材 | 路径 |
|---|---|
| 演示视频（定稿） | `D:\demo\elder-care-v1.mp4`（2:43） |
| 演示视频（备用/修复前） | `D:\demo\elder-care-v0-raw.mp4`（3:05） |
| 系统截图 | 仓库 `docs/screenshots/`（4 张页面 + 2 张 CodeArts 证据） |
| 3 分钟演示脚本 | `docs/演示脚本_v1.0.md` |
| PPT 骨架 | `docs/参赛PPT骨架_v1.pptx`（`docs/make_deck.py` 可重生成） |
| 设计文档骨架 | `docs/设计文档骨架_v1.md` |

> 视频不入 Git（`.gitignore` 忽略 mp4）；演示当天建议放一份到网盘/U 盘。

