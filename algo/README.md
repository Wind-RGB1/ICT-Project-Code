# 算法手联调包（algo/）

> 给负责"行为识别模型 / 告警分级规则 / 误报回流"的同学：
> 这个目录告诉你**从仓库里拿到的东西能干什么**，以及**你怎么和云上系统对接**。
> 你不需要华为云账号，也不需要碰 RDS/ECS。

---

## 1. 你从仓库能拿到什么

| 文件 | 你能用来做什么 |
|---|---|
| `00_工程执行清单.md` 第 6.1 节 | **事件 JSON 契约**：你的模型要产出什么字段（核心是 `confidence`） |
| `db/init.sql` | 数据模型：事件、基线、工单、误报反馈 5 张表的字段含义 |
| `backend/main.py` 的 `grade()` | **告警分级规则**（3 级怎么判），你要提的阈值就改这里/后续的 `rules.json` |
| `simulator/simulate.py` | 现成的事件模拟器：不写一行代码就能把系统跑通，看分级结果 |
| `scripts/api_smoke.py` | 28 项验收：你改完东西跑一遍，确认没把系统搞坏 |
| `algo/integrate_example.py` | **你的模型接入口**：把 confidence 打进系统看判级 |

---

## 2. 三步把系统跑起来（15 分钟）

```powershell
# 1) 克隆（需要工程手把你加成仓库 Collaborator）
git clone https://github.com/Wind-RGB1/ICT-Project-Code.git
cd ICT-Project-Code

# 2) 起本地数据库（Windows 免 Docker 方案；装了 Docker 也可以用 docker compose up -d）
.\scripts\local_env.ps1 start

# 3) 起后端
cd backend
pip install -r requirements.txt
$env:MYSQL_HOST="127.0.0.1"; $env:MYSQL_PORT="3307"
$env:MYSQL_USER="elder"; $env:MYSQL_PASSWORD="elder123"; $env:MYSQL_DB="elder_care"
$env:REDIS_HOST="127.0.0.1"; $env:REDIS_PORT="6379"
uvicorn main:app --host 127.0.0.1 --port 8000
```

另开一个终端，跑现成的演示链路：

```powershell
python simulator/simulate.py --base-url http://127.0.0.1:8000 --reset
```

看到 `level=3`、自动建单、去重命中，说明你的本地环境好了。

> 不想配本地库也可以直接打云上演示环境：`--base-url http://124.70.65.190`

---

## 3. 你的模型怎么接进来（改动只有一处）

```powershell
python algo/integrate_example.py --base-url http://127.0.0.1:8000 --reset
```

打开 `algo/integrate_example.py`，只需要替换一个函数：

```python
def my_model_predict(sample: dict) -> tuple[str, float]:
    # sample 是 algo/samples.csv 的一行：elderly_id, area, static_seconds, label
    # TODO: 这里换成你的模型推理
    return "fall_detected", 0.87     # (event_type, confidence)
```

脚本会把你返回的 `confidence` 打进 `POST /api/events`，并打印系统判定的等级、是否自动建单。
**这就是你和工程侧唯一的接口**：你给 `confidence`，分级/去重/建单/工单全由工程侧实现。

---

## 4. 你需要交付给工程侧的东西

| 交付物 | 格式 | 用途 |
|---|---|---|
| 模型/规则输出 | `confidence`（0—1）+ `event_type` | 接入 `/api/events` |
| 告警阈值初值 | 三个数：跌倒高置信、跌倒中置信、静止超时分钟数 | 写进分级规则（现在在 `main.py` 的 `RULES`） |
| 训练数据说明 | 公开数据集名称/链接、样本量、划分方式 | 写进 PPT「数据集与模型说明」 |
| 指标记录 | 准确率 / 召回率 / 误报率，最好带混淆矩阵 | 写进 PPT 和设计文档 |

**误报回流怎么用**：D6 之后，工单处置时标记"误报"的数据会写入 `feedback` 表，你可以用它调整阈值或重训模型：

```sql
SELECT e.event_type, e.confidence, f.is_false_alarm
FROM feedback f JOIN event e ON e.id = f.event_id;
```

---

## 5. 协作规则（避免改冲突）

1. **不要直接改 `backend/main.py` 的业务逻辑**——那是工程手的地盘。你要改分级阈值，先在群里说一声，由工程侧改或单独改 `RULES`。
2. **用分支提交**：`git checkout -b algo/你的名字-改动`，推分支后发 PR，别直接推 `main`。
3. **云上资源别碰**：RDS 白名单只放行 ECS，你在本机连不上云数据库——这是设计如此，不是故障。
4. 每次改完跑一遍 `python scripts/api_smoke.py --base-url <地址>`，28 项全绿再提交。

---

## 6. 常见问题

| 问题 | 答案 |
|---|---|
| 我没有华为云账号能用吗？ | 能。本地起数据库 + 直接打云上演示地址都行 |
| 我需要训练模型才能联调吗？ | 不需要。先用 `integrate_example.py` 里的占位规则把链路跑通，再换真模型 |
| 我的模型是 PyTorch/ONNX，怎么部署？ | 初赛建议**离线跑推理出 confidence 表**；在线推理等 D6 再谈（ModelArts） |
| 为什么我的事件没建工单？ | `level<2` 不建单。看 `integrate_example.py` 打印的 `level` 和 `reason` |
| 为什么重复上报没有新工单？ | 5 分钟去重生效了（Redis），这是预期行为 |
