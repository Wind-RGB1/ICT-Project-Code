"""生成《智慧养老守护云》参赛 PPT 骨架（可编辑）。

产物：docs/参赛PPT骨架_v1.pptx
设计：16:9，深蓝标题 + 白底正文，每页含演讲者备注（口播稿）。
用途：给产品手一个"不用从零开始"的骨架，填空 + 换截图即可。
"""

from __future__ import annotations

import os

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "参赛PPT骨架_v1.pptx")

NAVY = RGBColor(0x1F, 0x2A, 0x44)
BLUE = RGBColor(0x2B, 0x6C, 0xF6)
GRAY = RGBColor(0x5B, 0x68, 0x84)
LIGHT = RGBColor(0xF4, 0xF6, 0xFB)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
FONT = "微软雅黑"

prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)
BLANK = prs.slide_layouts[6]


def _text(slide, left, top, width, height, text, size, color=NAVY, bold=False,
          align=PP_ALIGN.LEFT, font=FONT):
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = box.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    run.font.name = font
    return box


def _rect(slide, left, top, width, height, fill, line=None):
    from pptx.enum.shapes import MSO_SHAPE
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(left), Inches(top),
                                   Inches(width), Inches(height))
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    if line is None:
        shape.line.fill.background()
    else:
        shape.line.color.rgb = line
    shape.shadow.inherit = False
    return shape


def _slide(title, page, subtitle=None):
    s = prs.slides.add_slide(BLANK)
    _rect(s, 0, 0, 13.333, 0.12, BLUE)
    _text(s, 0.7, 0.35, 11.5, 0.7, title, 28, NAVY, True)
    if subtitle:
        _text(s, 0.72, 1.02, 11.5, 0.4, subtitle, 14, GRAY)
    _text(s, 12.1, 6.95, 0.8, 0.3, f"{page:02d}", 11, GRAY)
    return s


def bullets(slide, items, top=1.6, size=17, gap=0.62, left=0.85, width=11.6):
    y = top
    for it in items:
        lvl = 0
        text = it
        if it.startswith("  "):
            lvl, text = 1, it.strip()
        _text(slide, left + lvl * 0.45, y, width - lvl * 0.5, 0.5,
              ("• " if lvl == 0 else "– ") + text, size - (2 if lvl else 0),
              NAVY if lvl == 0 else GRAY)
        y += gap + (0.12 if lvl else 0)


def note(slide, text):
    slide.notes_slide.notes_text_frame.text = text


def placeholder(slide, left, top, width, height, label):
    from pptx.enum.shapes import MSO_SHAPE
    ph = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(left), Inches(top),
                                Inches(width), Inches(height))
    ph.fill.solid()
    ph.fill.fore_color.rgb = LIGHT
    ph.line.color.rgb = RGBColor(0xC9, 0xD4, 0xE8)
    ph.shadow.inherit = False
    tf = ph.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    run = p.add_run()
    run.text = label
    run.font.size = Pt(13)
    run.font.color.rgb = GRAY
    run.font.name = FONT
    return ph


# ---------------------------------------------------------------- 01 封面
s = prs.slides.add_slide(BLANK)
_rect(s, 0, 0, 13.333, 7.5, NAVY)
_rect(s, 0, 5.1, 13.333, 0.06, BLUE)
_text(s, 1.2, 2.0, 11, 0.6, "智慧养老守护云", 44, WHITE, True)
_text(s, 1.25, 2.95, 11, 0.5, "边缘感知 + 华为云分级联动 的社区养老异常守护系统", 20, RGBColor(0xC9, 0xD4, 0xE8))
_text(s, 1.25, 3.9, 11, 0.4, "第十一届华为 ICT 大赛 · 创新赛 · 赛题 1", 15, RGBColor(0x8F, 0x9E, 0xBD))
_text(s, 1.25, 5.5, 11, 0.9,
      "团队：<成员1> / <成员2> / <成员3>     指导教师：<姓名>\n"
      "系统地址：http://124.70.65.190    仓库：github.com/Wind-RGB1/ICT-Project-Code",
      13, RGBColor(0xC9, 0xD4, 0xE8))
note(s, "开场 15 秒：我们做的是社区独居老人的异常守护——跌倒、长时间静止、夜间离床，"
         "通过毫米波雷达等边缘设备感知，上云做分级和社区联动。整套系统已在华为云上跑通，地址 124.70.65.190。")

# ---------------------------------------------------------------- 02 问题
s = _slide("一、问题：独居老人的“三不知”", 2, "为什么需要一套云端联动的守护系统")
bullets(s, [
    "家里出事，没人知道：跌倒后无人发现，独居老人平均送医延迟以小时计",
    "社区知道，但来不及：传统一键呼叫依赖老人主动按，跌倒后可能已无法操作",
    "通知家属，信息不对称：家属只能打电话问“今天怎么样”，缺少客观活动记录",
    "  → 现有方案要么只有硬件（不联动），要么只有软件（无数据）",
])
placeholder(s, 8.3, 1.5, 4.3, 4.6, "【此处放场景图 / 社区照片】\n（可用 draw.io 画三格漫画：跌倒→无人知→延迟送医）")
note(s, "1 分钟：问题不是“没有设备”，而是“设备报警了没人处理、通知不到家属”。"
         "我们的切入点是：把边缘事件接到云上，做分级、做工单、做家属通知，形成闭环。")

# ---------------------------------------------------------------- 03 方案
s = _slide("二、方案：一条从边缘到社区的闭环", 3, "边缘只传结构化事件，视频不出户")
steps = [
    ("① 边缘感知", "毫米波雷达 / 跌倒检测终端\n只输出结构化事件（类型/置信度/区域/静止时长）"),
    ("② 云端分级", "个人基线比对 + 三级分级\n.level 3 紧急 / 2 关注 / 1 提醒"),
    ("③ 工单闭环", "自动建单 → 网格员接单 → 到场 → 处置\n误报回流用于优化阈值"),
    ("④ 多方触达", "家属端脱敏日报 + 社区响应时效看板\n全程人工确认，不自动急救"),
]
x = 0.75
for name, desc in steps:
    _rect(s, x, 1.7, 2.95, 4.3, LIGHT)
    _text(s, x + 0.2, 1.9, 2.6, 0.5, name, 18, BLUE, True)
    _text(s, x + 0.2, 2.5, 2.6, 3.2, desc, 13, NAVY)
    x += 3.1
note(s, "1 分钟：四步——边缘感知、云端分级、工单闭环、多方触达。"
         "关键设计：边缘只上传几百字节的结构化事件，原始视频不出户，既省带宽又合规。")

# ---------------------------------------------------------------- 04 架构
s = _slide("三、系统架构（华为云）", 4, "5 个华为云服务均有真实调用，非示意图")
placeholder(s, 0.75, 1.5, 7.5, 5.0,
            "【此处放架构图】\n\n边缘设备 → IoTDA → FunctionGraph → ECS(FastAPI+前端)\n"
            "                                  ↓\n                    RDS for MySQL / DCS Redis / OBS(可选)")
bullets(s, [
    "IoTDA：设备 MQTT 接入（8883/TLS）",
    "FunctionGraph：事件驱动转发",
    "ECS：业务 API + 前端 + Nginx",
    "RDS for MySQL：5 张核心表",
    "DCS Redis：去重窗口 + 待办队列",
    "（可选）OBS：告警片段私有桶",
], top=1.55, size=14, gap=0.7, left=8.6, width=4.2)
note(s, "1 分 30 秒：全部跑在华为云上。设备经 IoTDA 接入，FunctionGraph 做事件驱动转发，"
         "业务在 ECS 上的 FastAPI，数据落 RDS，Redis 做 5 分钟去重和待办队列。"
         "部署脚本一键可复现。")

# ---------------------------------------------------------------- 05 分级规则
s = _slide("四、告警分级规则（可配置、可解释）", 5, "规则外置到配置文件，改阈值不用改代码")
rows = [
    ("条件", "等级", "处置方式"),
    ("跌倒 + 置信度≥0.80 + 静止≥600s", "三级·紧急", "自动建单，网格员立即到场"),
    ("跌倒 + 置信度≥0.60", "二级·关注", "自动建单，人工确认"),
    ("疑似跌倒（置信度<0.60）", "一级·提醒", "推送提醒，无需建单"),
    ("静止超个人基线 1.5 倍 / 夜间离床", "一级·提醒", "推送提醒"),
    ("正常活动 / 非告警", "0 级", "仅记录"),
]
tbl = s.shapes.add_table(len(rows), 3, Inches(0.85), Inches(1.7), Inches(11.6), Inches(4.0)).table
tbl.columns[0].width = Inches(5.6)
tbl.columns[1].width = Inches(2.2)
tbl.columns[2].width = Inches(3.8)
for r, row in enumerate(rows):
    for c, val in enumerate(row):
        cell = tbl.cell(r, c)
        cell.text = val
        for p in cell.text_frame.paragraphs:
            for run in p.runs:
                run.font.size = Pt(13 if r else 14)
                run.font.bold = (r == 0)
                run.font.color.rgb = WHITE if r == 0 else NAVY
                run.font.name = FONT
note(s, "1 分 30 秒：分级不是拍脑袋——跌倒置信度 + 静止时长双条件判定紧急；"
         "阈值全部外置在 rules.json，算法和产品改阈值调接口就生效，不用重新部署。")

# ---------------------------------------------------------------- 06 工单闭环
s = _slide("五、工单闭环与响应时效（实测数据）", 6, "从告警到人到位，全程可量化")
bullets(s, [
    "闭环链路：自动建单 → 网格员接单 → 到场确认 → 处置关闭（属实/误报）",
    "实测（2026-12-03）：创建→接单 35s，到场 1s，关闭 33s，闭环合计 69s",
    "误报回流：标记误报后写入 feedback 表，用于调整阈值 / 重训模型",
    "响应时效看板：平均接单、平均闭环，社区可据此考核",
])
placeholder(s, 0.85, 3.6, 11.6, 2.9, "【此处放截图：网格员工作台 + 工单明细（docs/screenshots/02_agent.png）】")
note(s, "2 分钟：这是系统的核心价值——不只是报警，而是一条能追踪的处置链。"
         "实测 69 秒闭环（人工点按速度），熟练可到 10 秒内。误报不是丢弃，而是回流优化。")

# ---------------------------------------------------------------- 07 家属端与合规
s = _slide("六、家属端与隐私合规", 7, "脱敏、授权、最小必要")
bullets(s, [
    "家属看到什么：今日活动摘要 + 异常事件脱敏通知（姓名显示“张**”）",
    "授权机制：consent 开关，未授权的老人不返回任何事件明细",
    "数据边界：边缘只传结构化事件，原始视频不在云端留存",
    "医疗边界：只做“异常提醒与社区联动”，不做诊断、不自动拨打急救",
    "所有级别告警均需人工确认后处置",
])
placeholder(s, 8.2, 2.2, 4.4, 3.8, "【此处放截图：家属端\n（docs/screenshots/03_family.png）】")
note(s, "2 分 30 秒：越界是这类项目的最大风险。我们只做提醒和联动，不做诊断；"
         "家属看到的是脱敏摘要；未授权就不给明细。这是设计红线，不是事后补的。")

# ---------------------------------------------------------------- 08 创新点
s = _slide("七、创新点", 8, "不是堆功能，是解决真实痛点")
bullets(s, [
    "个人基线分级：不是固定阈值，而是按每位老人的历史活动/静止分布做偏离判断",
    "5 分钟事件去重：Redis 窗口去重，避免同一次跌倒刷出十几条工单",
    "误报回流闭环：人工标注 → feedback 表 → 阈值优化 / 模型重训",
    "边缘-云协同与合规设计：结构化事件上云，视频不出户",
    "工程可复现：一键部署脚本 + 110 个单元测试 + 28 项接口验收，换机器可重跑",
])
note(s, "3 分钟：五个创新点里，最容易被记住的是“个人基线”和“误报回流”——"
         "前者解决误报多，后者让系统越用越准。")

# ---------------------------------------------------------------- 09 演示
s = _slide("八、3 分钟演示流程", 9, "现场可点、可复现")
bullets(s, [
    "① 首页：展示系统状态 + 今日概览，点“重置演示数据”",
    "② 点“模拟一条客厅跌倒事件” → 三级紧急 + 自动建单",
    "③ 网格员工作台：接单 → 到场 → 处置关闭（演示误报回流）",
    "④ 家属端：脱敏安心日报",
    "⑤ 社区看板：分级分布 + 响应时效",
    "⑥ 接口文档 /docs：中文 Swagger，可现场调接口",
], size=16, gap=0.6)
placeholder(s, 8.6, 2.0, 4.0, 3.6, "【此处放截图或二维码】\n系统地址\nhttp://124.70.65.190")
note(s, "演示 3 分钟，按 docs/演示脚本_v1.0.md 走。若现场网络异常，切换到提前录好的演示视频。")

# ---------------------------------------------------------------- 10 技术实现
s = _slide("九、技术实现与工程化", 10, "华为云 5 服务 + 码道 CodeArts + 自动化验证")
rows = [
    ("华为云服务", "在本系统中的真实用途"),
    ("IoTDA", "设备 MQTT 接入（真实连接、属性上报、规则转发）"),
    ("FunctionGraph", "事件驱动入口：IoTDA → 业务 API 转发"),
    ("ECS", "FastAPI 业务服务 + 前端静态页 + Nginx"),
    ("RDS for MySQL", "老人档案 / 事件 / 基线 / 工单 / 误报反馈 5 张表"),
    ("DCS Redis", "5 分钟去重窗口 + 网格员待办队列"),
    ("码道 CodeArts", "生成 110 个 pytest 单元测试、代码审查、部署文档"),
]
tbl = s.shapes.add_table(len(rows), 2, Inches(0.85), Inches(1.6), Inches(11.6), Inches(4.4)).table
tbl.columns[0].width = Inches(3.0)
tbl.columns[1].width = Inches(8.6)
for r, row in enumerate(rows):
    for c, val in enumerate(row):
        cell = tbl.cell(r, c)
        cell.text = val
        for p in cell.text_frame.paragraphs:
            for run in p.runs:
                run.font.size = Pt(14 if r else 15)
                run.font.bold = (r == 0)
                run.font.color.rgb = WHITE if r == 0 else NAVY
                run.font.name = FONT
note(s, "4 分钟：技术栈全部真实调用，不是示意图。左边是服务，右边是它在我们系统里具体干什么。"
         "工程化上有一键部署、110 个单元测试、28 项接口验收，换台机器能复现。")

# ---------------------------------------------------------------- 11 价值
s = _slide("十、价值与可复制性", 11, "社区、机构、家庭三方受益")
bullets(s, [
    "社区：从“事后处理”变“分钟级响应”，响应时效可量化考核",
    "家属：从“打电话问”到“每天一条安心日报”，且不侵犯隐私",
    "老人：无需主动操作，异常即上报；误报由人工确认，不打扰",
    "可复制：同一套架构可扩展到养老机构、居家照护、独居青年关怀",
    "成本可控：按需计费，演示期资源可关机，单社区月成本可估算",
])
note(s, "4 分 30 秒：价值不是“技术很酷”，而是三方都有明确收益，并且这套架构能复制到其他场景。")

# ---------------------------------------------------------------- 12 团队
s = _slide("十一、团队分工与下一步", 12, "工程 / 算法 / 产品 三方协同")
bullets(s, [
    "工程：云上架构、部署与可复现、接口与前端、验收自动化（110 测试 + 28 项）",
    "算法：行为识别置信度、告警阈值、数据集与指标、误报回流分析",
    "产品：需求与设计文档、PPT、演示脚本、合规说明、视频剪辑",
    "下一步：OBS 告警片段（授权可查看）、模型迭代、更多社区试点",
])
_text(s, 0.85, 5.2, 11.6, 0.9,
      "仓库：github.com/Wind-RGB1/ICT-Project-Code      系统：http://124.70.65.190",
      14, BLUE)
note(s, "5 分钟收尾：三方分工清晰，系统已跑通，下一步是打磨与扩展。谢谢。")

prs.save(OUT)
print(f"已生成：{OUT}")
print(f"页数：{len(prs.slides)}")
