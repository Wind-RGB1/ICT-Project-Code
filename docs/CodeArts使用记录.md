# 码道 CodeArts 使用记录

> 用途：证明"我们真的使用了华为云码道 CodeArts"，并留下可核验的证据。
> 赛题要求使用指定华为技术，本文件对应 **CodeArts（智能开发工具）** 这一项。

---

## 1. 环境

| 项 | 值 |
|---|---|
| 工具 | 华为云 **CodeArts Agent**（桌面版，VS Code 内核） |
| 版本 | `26.11.302`（commit `26fdeea8`） |
| 安装位置 | `D:\CodeArts Agent\` |
| 内置扩展 | `huaweicloud.codearts-snap`（CodeArts 代码智能体，含 CodeBot） |
| 使用日期 | 2026-12-02 |
| 工作区 | `智慧养老-工程开工包`（本项目仓库） |

---

## 2. 任务 A：生成单元测试（已完成）

### 使用的技能

CodeArts Agent 的 **「单元测试」** 技能（SkillTool：`generate-ut-for-python`），自动执行 6 步技能计划：

1. 理解目标与依赖（读取 `backend/main.py`、`requirements.txt`，梳理纯函数）
2. 生成 pytest 单元测试
3. 编译与执行验证 + 修复
4. 覆盖率验证与提升（目标 ≥80%）
5. 断言健壮性自检
6. 输出结构化测试报告

### 给 CodeArts 的提示词（原文）

```
为 backend/main.py 中的纯函数生成 pytest 单元测试，保存到 tests/，不要修改 backend/main.py。

覆盖：
1) grade() —— 跌倒三级（置信度>=0.80 且静止>=600s）、二级（>=0.60）、一级（<0.60）、
   无跌倒但静止超基线 1.5 倍、基线缺失、activity 判 0
2) parse_ts() —— 带时区、不带时区、非法字符串
3) _is_placeholder() —— <...> 形式、CHANGE_ME 前缀、正常值
4) _load_rules() —— 文件缺失用默认、文件存在覆盖、非法值忽略

要求：不连数据库和 Redis，直接 pytest -q 能跑通。
```

### CodeArts 的产出

| 文件 | 说明 |
|---|---|
| `backend/tests/conftest.py` | 把 `backend/` 加入 `sys.path`，使测试可 `import main`（人工未改动） |
| `backend/tests/test_main.py` | **68 个测试**，覆盖 `parse_ts / parse_date / _i / _f / _mask_name / _is_placeholder / dedup_hit / grade / _load_rules` |

覆盖的功能点（CodeArts 自报）：

```
parse_ts      None/空串兜底、ISO、带时区、Z 后缀、非法输入
parse_date    None/空 → 今天、合法日期、4 类非法 → HTTPException(400)
_i / _f       空值、0、正负数、字符串、浮点截断、非法输入
_mask_name    多字/单字/空值脱敏
_is_placeholder  <xx>、CHANGE_ME、IP、空串、非字符串
dedup_hit     首次→False、已存在→True、Redis 异常降级（mock）
grade         跌倒三级分级、复合条件、个人基线、night_wander、activity 等 14 个分支
_load_rules   默认值/env/rules.json 三层合并、非法与异常回退
```

### 验证结果

```bash
# 仓库根目录直接运行（pytest.ini 已配置 testpaths）
$ python -m pytest
....................................................................     [100%]
68 passed in 0.85s
```

### 人工审改记录

- 代码逻辑：**未修改**（生成即通过）
- 清理：删除 CodeArts/pytest 产生的临时目录（`backend/pytest-of-*`、`.arts/`、`.security/`），加入 `.gitignore`
- 补充：新增 `pytest.ini`，使仓库根目录可直接跑测试

### 截图证据

> 请把聊天面板截图保存到以下路径（PPT / 设计文档引用）：
>
> - `docs/screenshots/codearts-01-plan.png` —— 技能执行计划（6 步）
> - `docs/screenshots/codearts-02-result.png` —— 生成完成 / 测试通过

---

## 3. 任务 B：代码审查（待做）

提示词：

```
请审查 frontend/agent.html、frontend/family.html、frontend/assets/api.js：
1) 是否存在 XSS 风险（用户数据是否都经过转义）
2) 错误处理是否完整（接口失败时用户能否看到提示）
3) 可访问性问题（对比度、键盘操作、语义标签）
给出最小改动的补丁建议，不要重写整个文件。
```

验收：采纳 1—2 条建议并提交。

---

## 4. 任务 C：部署文档（待做）

提示词：

```
根据 deploy/ 目录下的 bootstrap_ecs.sh、init_db.sh、nginx.conf、elder-care.service 和 deploy.ps1，
生成一份中文部署文档章节：前置条件、部署步骤、每步验收标准、常见错误与排查。
输出 Markdown，可直接并入 README。
```

验收：并入 `docs/部署文档.md` 或 README。

---

## 5. 真实性说明（写材料时必须一致）

**准确的表述**：

> "使用华为云码道 CodeArts Agent（单元测试技能 `generate-ut-for-python`）辅助生成了 68 个 pytest 单元测试用例，并用于代码审查与文档生成；核心业务逻辑（告警分级、工单闭环、家属端脱敏、设备接入）由团队设计实现。后端部署于华为云 ECS，数据存储于 RDS for MySQL 与 DCS Redis，设备经 IoTDA 接入并通过 FunctionGraph 触发业务流转。"

**不要写**："全部代码由 CodeArts 生成"（不实，且评审核验会穿帮）。

### 追加产出（覆盖率补强阶段）：`backend/tests/test_rules.py`

CodeArts 在执行「覆盖率验证与提升至 ≥80%」这一步时，又生成了一份更完整的测试文件：

| 项 | 值 |
|---|---|
| 文件 | `backend/tests/test_rules.py`（13.6 KB） |
| 测试函数 | 30 个（含参数化后共 42 个用例） |
| 侧重 | `_load_rules()` 的三层合并（环境变量覆盖、非法值、`rules.json` 覆盖、读取失败）、`parse_ts` 边界、`grade` 全分支 |
| 人工审改 | 无（生成即通过） |

### 最终验证（两份测试合并）

```bash
$ python -m pytest
........................................................................ [ 65%]
......................................                                   [100%]
110 passed in 0.73s
```

