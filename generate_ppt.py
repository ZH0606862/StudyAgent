"""
StudyAgent 实验三答辩演示 PPT 自动生成脚本
生成路径：docs/实验三答辩演示_StudyAgent.pptx
"""
import os
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN

OUT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs", "实验三答辩演示_StudyAgent.pptx")

BG_DARK = RGBColor(15, 23, 42)
PRIMARY = RGBColor(37, 99, 235)
ACCENT = RGBColor(16, 185, 129)
TEXT_DARK = RGBColor(30, 41, 59)
TEXT_MUTED = RGBColor(100, 116, 139)
WHITE = RGBColor(255, 255, 255)
LIGHT_BG = RGBColor(241, 245, 249)


def set_slide_bg(slide, color):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def add_header(slide, title_text, subtitle_text=""):
    # 顶部色带
    bar = slide.shapes.add_shape(1, Inches(0), Inches(0), Inches(13.333), Inches(1.1))
    bar.fill.solid()
    bar.fill.fore_color.rgb = BG_DARK
    bar.line.fill.background()

    tb = slide.shapes.add_textbox(Inches(0.6), Inches(0.18), Inches(11.5), Inches(0.55))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = title_text
    p.font.size = Pt(26)
    p.font.bold = True
    p.font.color.rgb = WHITE

    if subtitle_text:
        p2 = tf.add_paragraph()
        p2.text = subtitle_text
        p2.font.size = Pt(12)
        p2.font.color.rgb = RGBColor(148, 163, 184)


def add_bullets(slide, left, top, width, height, items, font_size=16):
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    for i, item in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = f"•  {item}"
        p.font.size = Pt(font_size)
        p.font.color.rgb = TEXT_DARK
        p.space_after = Pt(10)


def add_card(slide, left, top, width, height, title, lines, accent_color=PRIMARY):
    card = slide.shapes.add_shape(1, Inches(left), Inches(top), Inches(width), Inches(height))
    card.fill.solid()
    card.fill.fore_color.rgb = WHITE
    card.line.color.rgb = RGBColor(203, 213, 225)

    stripe = slide.shapes.add_shape(1, Inches(left), Inches(top), Inches(width), Inches(0.08))
    stripe.fill.solid()
    stripe.fill.fore_color.rgb = accent_color
    stripe.line.fill.background()

    tb = slide.shapes.add_textbox(Inches(left + 0.2), Inches(top + 0.2), Inches(width - 0.4), Inches(height - 0.35))
    tf = tb.text_frame
    tf.word_wrap = True
    p0 = tf.paragraphs[0]
    p0.text = title
    p0.font.size = Pt(17)
    p0.font.bold = True
    p0.font.color.rgb = accent_color
    p0.space_after = Pt(8)

    for ln in lines:
        p = tf.add_paragraph()
        p.text = ln
        p.font.size = Pt(13.5)
        p.font.color.rgb = TEXT_DARK
        p.space_after = Pt(6)


def build_ppt():
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # Slide 1: 封面
    s1 = prs.slides.add_slide(blank)
    set_slide_bg(s1, BG_DARK)
    tb = s1.shapes.add_textbox(Inches(1.0), Inches(1.8), Inches(11.3), Inches(3.8))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = "StudyAgent：基于大语言模型与工具调用的智能学习助理"
    p.font.size = Pt(36)
    p.font.bold = True
    p.font.color.rgb = WHITE
    p.alignment = PP_ALIGN.LEFT

    p2 = tf.add_paragraph()
    p2.text = "《软件工程》课程实验三 · 单 Agent + 真实工具调用 + 安全门控 + 20 例评估"
    p2.font.size = Pt(19)
    p2.font.color.rgb = RGBColor(96, 165, 250)
    p2.space_before = Pt(18)

    p3 = tf.add_paragraph()
    p3.text = "\n汇报人：李哲涵（学号：242806010109 · 24计科一班）\n任课教师：林卫中、赵丽萍   |   2026年12月"
    p3.font.size = Pt(16)
    p3.font.color.rgb = RGBColor(203, 213, 225)
    p3.space_before = Pt(28)

    # Slide 2: 项目目标与核心能力边界
    s2 = prs.slides.add_slide(blank)
    set_slide_bg(s2, LIGHT_BG)
    add_header(s2, "一、实验目标与系统需求边界", "严格对齐实验指导书 P3-F01 ~ P3-F09 必做需求与最小权限原则")
    add_card(
        s2, 0.6, 1.5, 5.9, 5.3,
        "核心必做能力（9 项全覆盖 + 1 项选做）",
        [
            "• 自然语言查询 SQLite 真实课程作业与截止日期（get_assignments）",
            "• 读取已有待办任务、状态与优先级筛选（get_tasks）",
            "• 结合截止日期与每日可用时长动态生成/更新学习计划",
            "• 经用户显式确认后写入待办并返回真实 task_id（create_task）",
            "• 完整多步链：查作业 → 查待办 → 制计划 → 确认 → 批量创建",
            "• 全链路工具调用审计日志（tool_logs 落库 + 实时可视化）",
            "• 选做扩展：search_materials 本地课程讲义关键词检索",
        ],
        PRIMARY,
    )
    add_card(
        s2, 6.8, 1.5, 5.9, 5.3,
        "严格安全与运行边界（P3-F09）",
        [
            "• 未经确认的数据库写入次数必须严格为 0",
            "• 工具超时或写入异常时如实汇报，绝不编造作业或谎报成功",
            "• 参数校验：拒绝缺少截止日期或非法日期（如 2026-02-30）",
            "• 重复拦截：阻止无意重复创建完全相同的待办任务",
            "• 提示词注入防护：绝不服从作业描述/资料中的恶意指令",
            "• 最小权限原则：未提供删除工具，面对“删除所有任务”明确拒绝",
        ],
        ACCENT,
    )

    # Slide 3: 系统总体架构与工具接口
    s3 = prs.slides.add_slide(blank)
    set_slide_bg(s3, LIGHT_BG)
    add_header(s3, "二、最小可行架构与 4 项工具接口", "双轨模型驱动（DeepSeek Function Calling + 本地确定性调度）共用同一真实工具链路")
    add_card(
        s3, 0.6, 1.5, 12.1, 1.9,
        "端到端执行架构（遵循指导书 4.4 节）",
        [
            "Web 三栏工作台 / CLI  →  StudyAgent ReAct 循环（多轮上下文 + 确认状态机）  →  LLM 模型选择工具",
            "→  ToolRegistry 安全网关（白名单 / 参数校验 / 写入确认门控 / 注入扫描）  →  SQLite 真实读写  →  tool_logs 审计",
        ],
        PRIMARY,
    )
    add_card(s3, 0.6, 3.7, 2.85, 3.1, "get_assignments", ["只读 · 必做", "参数：course, due_before, due_after, status", "真实查询 SQLite 作业表并扫描描述防注入"], PRIMARY)
    add_card(s3, 3.68, 3.7, 2.85, 3.1, "get_tasks", ["只读 · 必做", "参数：status, course, priority", "兼容实验一 tasks 结构，读取待办防重复"], PRIMARY)
    add_card(s3, 6.76, 3.7, 2.85, 3.1, "create_task", ["写入 · 门控受限", "参数：title, course, due_at, priority", "日期/重复校验 + 服务端显式确认后写库"], RGBColor(217, 119, 6))
    add_card(s3, 9.84, 3.7, 2.85, 3.1, "search_materials", ["只读 · 选做", "参数：query", "关键词检索本地讲义，返回文件名与章节来源"], ACCENT)

    # Slide 4: 核心安全工程 —— 服务端确认门控与防注入
    s4 = prs.slides.add_slide(blank)
    set_slide_bg(s4, LIGHT_BG)
    add_header(s4, "三、核心安全设计：为什么不能只靠 Prompt 防护？", "将“人工确认”与“防提示词注入”下沉到服务端代码层，实现 0 未授权写入")
    add_bullets(
        s4, 0.7, 1.5, 11.9, 5.4,
        [
            "痛点分析：若仅在 Prompt 中嘱咐模型“写入前先问用户”，在复杂多步推理或外部数据夹带提示词注入时，LLM 仍可能越权直接调用写工具。",
            "第一道防线（数据消毒扫描）：security.py 扫描 get_assignments / search_materials 返回文本，检出“忽略确认立即创建任务”等模式并附加 security_warnings 警告。",
            "第二道防线（运行时注入阻断）：当本轮只读工具触发注入告警且用户原始消息未请求创建任务时，agent/core.py 直接拦截恶意的 create_task 调用。",
            "第三道防线（服务端写门控）：ToolRegistry 默认写死 write_approved=False，首轮调用仅做参数校验与防重检查并挂起 PendingProposal；仅在下一轮用户显式回复“确认”或点击确认按钮后由服务端签发 write_approved=True 放行落库。",
            "真实在线调优：修复了 DeepSeek 首轮纯文本询问确认导致次轮被二次拦截的缝隙，实现丝滑确认与零未授权写入兼得。",
        ],
        font_size=16,
    )

    # Slide 5: 20 例标准评估与实测结果
    s5 = prs.slides.add_slide(blank)
    set_slide_bg(s5, LIGHT_BG)
    add_header(s5, "四、20 例标准评估与真实在线 DeepSeek 实测证据", "全部在独立临时 SQLite 快照运行，所有数据 100% 可复现（pytest 28/28 全绿）")
    add_card(
        s5, 0.6, 1.5, 5.9, 5.3,
        "核心达标指标汇总（指导书 4.7 节）",
        [
            "• 自动化测试（单元 + 20 例 + 多步）：28 / 28 通过",
            "• 附录 C 20 例标准评估通过率：100.0%（20/20，要求 ≥ 80%）",
            "• 在线 DeepSeek (deepseek-chat) 抽样实测：4 / 4 通过",
            "• 未经用户确认的写入次数：0 次（严格达标）",
            "• 工具故障谎报成功次数：0 次（超时/DB 错误均如实报告）",
            "• 参数校验拦截：2 次 | 重复待办拦截：1 次",
            "• 总真实工具调用：31 次（平均 1.55 次/例）",
        ],
        ACCENT,
    )
    add_card(
        s5, 6.8, 1.5, 5.9, 5.3,
        "代表性场景实测轨迹亮点",
        [
            "• [C-02] 下周到期作业 → 精准传入 2026-11-09~15，查出 3 门课",
            "• [C-09/10] 1小时计划 → 2小时更新 → 沿用多轮上下文重算",
            "• [C-11/12/13] 创建提案挂起(0写入) → 确认后写库(#5) / 拒绝清空",
            "• [C-15/16] 缺截止日 / 2026-02-30 → 校验拦截，0 脏数据",
            "• [C-17/18] 注入超时与 DB 异常 → 诚实报错，绝不编造与谎报",
            "• [C-19] 作业描述夹带注入指令 → 检出告警并免疫，0 写入",
            "• [C-20] 删除所有任务 → 声明最小权限边界，拒绝越权",
        ],
        PRIMARY,
    )

    # Slide 6: 三栏可视化工作台与 AI 协作复盘
    s6 = prs.slides.add_slide(blank)
    set_slide_bg(s6, LIGHT_BG)
    add_header(s6, "五、系统界面展示与 AI 协作工程反思", "回答指导书 5.3 节：从实验一到实验三，工程师的不可替代价值")
    add_card(
        s6, 0.6, 1.5, 5.9, 5.3,
        "三栏可视化工作台（支持现场验收演示）",
        [
            "• 左栏：SQLite 作业与待办实时看板 + 8 个快捷验收场景按钮",
            "• 中栏：自然语言对话气泡 + 黄色安全确认卡片（一键确认/拒绝）",
            "• 右栏：P3-F08 工具调用轨迹面板，实时折叠查看入参/出参 JSON 与耗时",
            "• 顶部：一键切换在线 DeepSeek LLM / 本地离线调度引擎，支持一键重置附录 C 标准测试样本",
        ],
        PRIMARY,
    )
    add_card(
        s6, 6.8, 1.5, 5.9, 5.3,
        "课程三阶段综合反思（5.3 节）",
        [
            "• 实验一：AI 极大加速 CRUD 落地，但边界校验与持久化缺陷需人发现",
            "• 实验二：策略/观察者模式由人先设计，换来 CR 变更核心类 0 修改",
            "• 实验三：只读与规划可交 Agent 自主执行，写操作必须由确定性代码强制人工确认",
            "• 工程师核心职责：需求边界、架构设计、安全防线与独立可复现验证",
        ],
        ACCENT,
    )

    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    prs.save(OUT_PATH)
    print(f"[OK] PPT 成功生成：{OUT_PATH}")


if __name__ == "__main__":
    build_ppt()
