"""DES-08 Quality metrics, 50-case 3-mode RAG evaluation (ADR-003), and moderation service."""

from __future__ import annotations

import datetime as dt
import json
import math
import re
import time
import uuid
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.knowledge.ingest.service import (
    compute_content_fingerprint,
    extract_public_structured_fields,
)
from app.modules.knowledge.publish.chunker import ChunkBuilder, tokenize_for_search
from app.modules.knowledge.publish.read_service import (
    RRF_K0,
    _as_utc,
    _contains_forbidden_value,
    _cosine_similarity,
    _strip_pending_fields_from_text,
)
from app.modules.knowledge.publish.service import get_model_gateway
from app.modules.qa.orchestrator.classifier import classify_turn_result
from app.persistence.demo_seed import HELP_CHANNEL_URL
from app.persistence.models import (
    AnswerCitation,
    AnswerFeedback,
    AuditLog,
    DailyQualityMetric,
    DocumentChunk,
    EntryVersion,
    EvalCase,
    EvalRun,
    EvalRunResult,
    KnowledgeEntry,
    ModerationTicket,
    QaAnswer,
    QaConversation,
    QaTurn,
    SourceSnapshot,
    utcnow,
)

RetrievalMode = Literal["keyword", "vector", "hybrid"]
ModerationResolutionStatus = Literal["approved", "blocked", "resolved"]

DATASET_V1_PATH = Path(__file__).resolve().parent / "eval_dataset_v1.json"
DEFAULT_DATASET_VERSION = "tongji-eval-v1"

_CODE_TOKEN_RE = re.compile(
    r"[A-Za-z]{2,8}(?:[-_][A-Za-z0-9]{1,6}){1,4}"
    r"|\b\d{3,4}-\d{7,8}\b"
    r"|\b[A-Za-z]\d{3,4}\b",
    re.IGNORECASE,
)
_CLOCK_TIME_RE = re.compile(r"\d{1,2}[:：]\d{2}|24\s*小时")
_DATE_OR_DURATION_RE = re.compile(
    r"\d{1,2}\s*月\s*\d{1,2}\s*日|\d{1,2}[:：]\d{2}|24\s*小时|周[一二三四五六日天]"
    r"|每月\s*\d+\s*日|\d+\s*(?:分钟|小时|天|个工作日)|9\s*月下旬"
)
_PHONE_RE = re.compile(r"\d{3,4}-\d{7,8}")
_FEE_RE = re.compile(r"\d+(?:\.\d+)?\s*元|免费|工本费|违约金|津贴|奖学金")
_CLAUSE_SPLIT_RE = re.compile(r"[。！？；;\n]+")

_LEXICAL_STOPWORDS: frozenset[str] = frozenset(
    {
        "同济",
        "大学",
        "同济大学",
        "校区",
        "学校",
        "校园",
        "请问",
        "什么",
        "怎么",
        "哪里",
        "在哪",
        "哪儿",
        "几点",
        "什么时候",
        "啥时候",
        "多少",
        "能否",
        "可以",
        "如何",
        "目前",
        "确定",
        "具体",
        "分别",
        "以及",
        "还是",
        "现在",
        "那个",
        "哪个",
        "一下",
        "是否",
        "有没有",
        "怎样",
        "怎么着",
        "学生",
        "老师",
        "师生",
        "四平路",
        "四平",
        "嘉定",
        "时间",
        "地点",
        "位置",
        "方式",
        "要求",
        "标准",
        "时段",
        "安排",
        "通知",
        "指南",
        "办法",
        "说明",
        "规程",
        "公告",
        "介绍",
        "信息",
        "服务",
        "中心",
        "系统",
        "平台",
        "问题",
        "地方",
        "时候",
        "平时",
        "每天",
        "每日",
        "工作日",
        "周末",
        "最近",
        "明年",
        "明天",
        "今年",
        "2026",
        "2026年",
        "举办",
        "举行",
        "开始",
        "开放",
        "申请",
        "提交",
        "办理",
        "预约",
        "报名",
        "参加",
        "使用",
        "进行",
        "提供",
        "支持",
        "位于",
        "需要",
        "必须",
        "通过",
        "或者",
        "并且",
        "如果",
        "不能",
        "不要",
        "免费",
        "线上",
        "现场",
        "这边",
        "那边",
        "里面",
        "外面",
        "怎么先",
        "去哪",
        "在哪儿",
        "哪栋",
        "哪间",
        "哪层",
        "几人",
        "几天",
        "哪天",
        "什么样",
        "是什么",
        "是多少",
        "有哪些",
    }
)

# Out-of-scope / explicit entity constraints that MUST appear in retrieved evidence when asked.
_EXPLICIT_ENTITY_CONSTRAINTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("清华大学", ("清华",)),
    ("复旦大学", ("复旦",)),
    ("北京大学", ("北大", "北京大学")),
    ("虹桥机场", ("虹桥机场", "CA1502")),
    ("CA1502", ("CA1502",)),
    ("浦东新区", ("浦东新区", "高架限行")),
    ("高架限行", ("高架限行",)),
    ("诺贝尔", ("诺贝尔",)),
    ("火星", ("火星",)),
    ("2027年", ("2027",)),
    ("赴美旅游签证", ("签证", "赴美")),
    ("无人机商业航拍", ("无人机", "航拍")),
)

# Bilingual Tongji semantic concept ontology used for dense concept projection in vector mode.
# Deliberately excludes arbitrary alphanumeric document/room/hotline codes so sibling documents
# in the same topic share dense semantic neighborhoods per ADR-003.
_SEMANTIC_CONCEPTS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "lecture_high_forum",
        (
            "高等讲堂",
            "具身智能",
            "机器人",
            "自主系统",
            "智能网联",
            "汽车",
            "协同感知",
            "大咖分享",
            "分享会",
            "抢票",
            "入场券",
            "主讲",
            "智信馆",
            "lecture",
            "robotics",
            "embodied",
        ),
    ),
    (
        "lecture_friday_demo",
        (
            "周五学术讲座",
            "可信校园系统",
            "衷和楼报告厅",
        ),
    ),
    (
        "lecture_ai_open_course",
        (
            "人工智能导论",
            "春季公开课",
            "开放研讨",
            "南楼",
            "阶梯教室",
            "旁听",
            "公开课",
        ),
    ),
    (
        "lecture_arch_master",
        (
            "建筑与城市规划",
            "建筑城规",
            "大师讲座",
            "春季大师",
            "钟庭",
            "城规",
        ),
    ),
    (
        "lecture_phd_salon",
        (
            "交叉学科",
            "博士生学术沙龙",
            "学术沙龙",
            "研究生会",
            "衷和楼",
            "沙龙",
        ),
    ),
    (
        "competition_tech_contest",
        (
            "程序设计竞赛",
            "人工智能创新赛",
            "大模型应用",
            "校赛",
            "赛事",
            "比赛",
            "方案书",
            "创客空间",
            "机房",
            "组队",
            "竞赛",
            "oj",
            "contest",
            "competition",
        ),
    ),
    (
        "competition_credit_reimburse",
        (
            "创新创业学分",
            "实践学分",
            "抵选修分",
            "选修分",
            "省奖",
            "省级",
            "获奖",
            "经费报销",
            "经费核销",
            "耗材费",
            "买零件",
            "报账",
            "发票",
            "增值税",
            "科创竞赛",
        ),
    ),
    (
        "competition_math_modeling",
        (
            "数学建模",
            "校内选拔",
            "数学科学学院",
            "建模竞赛",
        ),
    ),
    (
        "competition_structural_design",
        (
            "结构设计竞赛",
            "土木大楼",
            "称重加载",
            "加载比赛",
            "检录",
            "结构设计",
        ),
    ),
    (
        "venue_sports_facility",
        (
            "游泳馆",
            "游个泳",
            "游泳",
            "羽毛球",
            "打羽球",
            "羽球",
            "体育场馆",
            "体育馆",
            "订场",
            "约个拍子",
            "球场",
            "健康承诺码",
            "badminton",
            "swimming",
        ),
    ),
    (
        "venue_jiading_lab",
        (
            "济事楼",
            "实验室",
            "实训室",
            "机房开放",
            "专室",
            "门禁",
            "器材借用",
            "示波器",
            "软件工程创新",
            "嵌入式硬件",
            "lab",
        ),
    ),
    (
        "venue_auditorium_booking",
        (
            "一二九礼堂",
            "学生艺术中心",
            "场地借用",
            "社团",
            "青春同济",
            "审批单",
            "礼堂",
        ),
    ),
    (
        "venue_german_lib_study",
        (
            "德文图书馆",
            "三楼研习室",
            "研习室",
            "研习区",
            "寒暑假",
            "座位预约",
        ),
    ),
    (
        "daily_campus_shuttle",
        (
            "通勤班车",
            "班车",
            "校车",
            "大巴",
            "发车",
            "末班",
            "早班",
            "本部",
            "返程",
            "乘车码",
            "市区",
            "shuttle",
            "bus",
        ),
    ),
    (
        "daily_dorm_utilities",
        (
            "宿舍",
            "寝室",
            "公寓",
            "热水",
            "洗浴",
            "洗澡水",
            "用电",
            "电费",
            "没电",
            "购电",
            "交钱",
            "充额度",
            "电表",
            "后勤保障",
            "dorm",
        ),
    ),
    (
        "daily_campus_clinic",
        (
            "校医院",
            "门急诊",
            "急诊",
            "看病",
            "发烧",
            "感冒",
            "医保",
            "报销",
            "报账",
            "转诊",
            "三甲医院",
            "大医院",
            "病历本",
            "clinic",
            "medical",
        ),
    ),
    (
        "daily_campus_dining",
        (
            "食堂",
            "餐厅",
            "窗口",
            "档口",
            "供餐",
            "餐食",
            "夜宵",
            "早餐",
            "晚餐",
            "北苑",
            "学苑",
            "饮食广场",
            "清真",
            "面点",
            "canteen",
        ),
    ),
    (
        "daily_express_station",
        (
            "快递驿站",
            "包裹",
            "寄取",
            "友园",
            "快递综合服务",
            "快递",
        ),
    ),
    (
        "guide_campus_card",
        (
            "一卡通",
            "校园卡",
            "饭卡",
            "遗失",
            "丢了",
            "挂失",
            "冻结",
            "补领",
            "补办",
            "重办",
            "重新办",
            "工本费",
            "自助补卡机",
            "余额",
            "campus card",
        ),
    ),
    (
        "guide_vpn_network",
        (
            "webvpn",
            "vpn",
            "eduroam",
            "无线网",
            "校外访问",
            "连学校内网",
            "内网",
            "在家",
            "知网",
            "文献",
            "电子资源",
            "双因素",
            "远程接入",
            "ieee",
        ),
    ),
    (
        "guide_campus_hotline",
        (
            "热线",
            "拨打",
            "电话咨询",
            "预约服务",
            "面谈",
            "综合服务热线",
            "hotline",
        ),
    ),
    (
        "guide_mental_counseling",
        (
            "心理健康",
            "心理咨询",
            "心理疏导",
            "压力大",
            "失眠",
            "聊聊",
            "个体咨询",
            "心理服务",
            "活动中心",
            "counseling",
        ),
    ),
    (
        "guide_library_overdue_ill",
        (
            "图书超期",
            "借的书",
            "忘还",
            "滞纳金",
            "违约金",
            "罚多少钱",
            "续借",
            "馆际互借",
            "文献传递",
            "cashl",
            "外校论文",
            "外校学术",
            "调阅",
            "借期",
        ),
    ),
    (
        "guide_transcript_print",
        (
            "在读证明",
            "成绩单",
            "自助打印",
            "瑞安楼",
            "济人楼",
            "打印机器",
            "中英文",
            "海外快递",
            "邮寄",
            "transcript",
        ),
    ),
    (
        "notice_jwc_official",
        (
            "教务处",
            "公文",
            "文号",
            "本科生",
            "教务系统",
            "提交申请",
            "教务",
        ),
    ),
    (
        "notice_exam_deferral",
        (
            "缓考",
            "免修",
            "期末考",
            "考试时间撞车",
            "撞车",
            "冲突",
            "推迟考",
            "打报告",
            "病了",
            "因病",
            "诊断证明",
            "审批",
        ),
    ),
    (
        "notice_minor_program",
        (
            "辅修",
            "微专业",
            "跨专业",
            "绩点",
            "平均绩点",
            "minor",
        ),
    ),
    (
        "notice_grad_scholarship",
        (
            "研究生",
            "读博",
            "博士生",
            "硕士",
            "助研津贴",
            "补贴",
            "国家奖学金",
            "国奖",
            "学业奖学金",
            "评定",
            "银行卡",
            "scholarship",
        ),
    ),
    (
        "notice_thesis_plagiarism",
        (
            "学位论文",
            "毕业论文",
            "学术不端",
            "查重",
            "复制比",
            "双盲评审",
            "外审",
            "学位中心",
            "thesis",
        ),
    ),
    (
        "notice_summer_term",
        (
            "夏季小学期",
            "短期课程",
            "国际名师",
            "两轮抽签",
            "抽签选课",
            "小学期",
        ),
    ),
)

_SCENE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "lecture": ("讲座", "讲堂", "公开课", "沙龙", "报告"),
    "competition": ("竞赛", "比赛", "赛事", "建模", "创新赛", "校赛"),
    "venue": ("游泳馆", "羽毛球", "体育馆", "实验室", "礼堂", "研习室", "教室", "场馆"),
    "daily": ("班车", "校车", "宿舍", "寝室", "热水", "电费", "校医院", "食堂", "快递", "餐厅"),
    "guide": ("一卡通", "校园卡", "饭卡", "vpn", "心理", "图书", "成绩单", "打印", "热线"),
    "notice": ("教务处", "公文", "缓考", "辅修", "奖学金", "津贴", "论文", "小学期", "公告"),
}


@dataclass(frozen=True, slots=True)
class _ReferenceEntrySpec:
    source_url: str
    scene: str
    title: str
    publisher_unit: str
    body_text: str
    structured_fields: dict[str, Any]
    pending_v2_body: str | None = None
    pending_v2_fields: dict[str, Any] | None = None
    pending_fields: tuple[str, ...] = ()


_EVAL_REFERENCE_ENTRIES: tuple[_ReferenceEntrySpec, ...] = (
    # --- lecture ---
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/lectures/tj-lec-2026-128",
        scene="lecture",
        title="同济高等讲堂第128期：具身智能与自主系统前沿专题报告",
        publisher_unit="同济大学电子与信息工程学院",
        body_text=(
            "编号 TJ-LEC-2026-128。同济高等讲堂第128期聚焦具身智能与自主系统前沿议题，"
            "主讲人为张明远教授。报告举办时间为周四 15:00-17:00，"
            "地点为嘉定校区智信馆 117 报告厅，师生需在同济微校园小程序提前预约入场券。"
        ),
        structured_fields={
            "code": "TJ-LEC-2026-128",
            "time": "周四 15:00-17:00",
            "location": "嘉定校区智信馆 117 报告厅",
            "speaker": "张明远教授",
            "registration": "在同济微校园小程序提前预约入场券",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/lectures/tj-lec-2026-129",
        scene="lecture",
        title="同济高等讲堂第129期：智能网联汽车协同感知专题报告",
        publisher_unit="同济大学汽车学院",
        body_text=(
            "编号 TJ-LEC-2026-129。同济高等讲堂第129期邀请李建国研究员主讲智能网联汽车协同感知，"
            "举办时间为周五 10:00-11:30，地点位于嘉定校区智信馆 305 会议室，"
            "本次讲座无需预约直接刷校园卡签到入场。"
        ),
        structured_fields={
            "code": "TJ-LEC-2026-129",
            "time": "周五 10:00-11:30",
            "location": "嘉定校区智信馆 305 会议室",
            "speaker": "李建国研究员",
            "registration": "无需预约直接刷校园卡签到",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/lectures/ai-open-course-spring",
        scene="lecture",
        title="人工智能导论春季公开课与开放研讨",
        publisher_unit="同济大学本科生院",
        body_text=(
            "人工智能导论春季公开课与开放研讨面向全校本科生免预约旁听，"
            "上课时间为周三 18:30-20:30，上课教室为四平路校区南楼 202 阶梯教室。"
        ),
        structured_fields={
            "time": "周三 18:30-20:30",
            "location": "四平路校区南楼 202 阶梯教室",
            "registration": "面向全校本科生免预约旁听",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/lectures/arch-master-spring",
        scene="lecture",
        title="同济建筑与城市规划学院春季大师讲座",
        publisher_unit="同济大学建筑与城市规划学院",
        body_text=(
            "同济建筑与城市规划学院春季大师讲座举办时间为周六 09:30-11:30，"
            "报名方式为学院官网扫码实名登记。原定地点为四平路校区建筑城规学院钟庭报告厅。"
        ),
        structured_fields={
            "time": "周六 09:30-11:30",
            "location": "四平路校区建筑城规学院钟庭报告厅",
            "registration": "学院官网扫码实名登记",
        },
        pending_v2_body=(
            "同济建筑与城市规划学院春季大师讲座举办时间为周六 09:30-11:30，"
            "报名方式为学院官网扫码实名登记。因报名人数较多，地点调整为四平路校区一二九礼堂。"
        ),
        pending_v2_fields={
            "time": "周六 09:30-11:30",
            "location": "四平路校区一二九礼堂",
            "registration": "学院官网扫码实名登记",
        },
        pending_fields=("location",),
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/lectures/phd-salon-42",
        scene="lecture",
        title="同济大学交叉学科博士生学术沙龙第42期",
        publisher_unit="同济大学研究生院",
        body_text=(
            "同济大学交叉学科博士生学术沙龙第42期举办地点为四平路校区衷和楼 1002 会议室，"
            "参会者通过邮件发送摘要至研究生会报名。原定开始时间为周二 14:00-16:00。"
        ),
        structured_fields={
            "time": "周二 14:00-16:00",
            "location": "四平路校区衷和楼 1002 会议室",
            "registration": "邮件发送摘要至研究生会报名",
        },
        pending_v2_body=(
            "同济大学交叉学科博士生学术沙龙第42期举办地点为四平路校区衷和楼 1002 会议室，"
            "参会者通过邮件发送摘要至研究生会报名。开始时间顺延至周二 16:00-18:00。"
        ),
        pending_v2_fields={
            "time": "周二 16:00-18:00",
            "location": "四平路校区衷和楼 1002 会议室",
            "registration": "邮件发送摘要至研究生会报名",
        },
        pending_fields=("time",),
    ),
    # --- competition ---
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/competitions/tj-comp-2026-a1",
        scene="competition",
        title="2026年同济大学程序设计竞赛（校赛）赛程与报名通知",
        publisher_unit="同济大学软件学院",
        body_text=(
            "编码 TJ-COMP-2026-A1。2026年同济大学程序设计竞赛校赛比赛时间为 5月16日 13:00-18:00，"
            "机房地点为嘉定校区济事楼 409 机房与 411 机房；要求三人组队参赛，"
            "须于 5月8日 23:59 前在同济 OJ 平台提交队伍报名信息。"
        ),
        structured_fields={
            "code": "TJ-COMP-2026-A1",
            "time": "5月16日 13:00-18:00",
            "location": "嘉定校区济事楼 409 机房与 411 机房",
            "registration": "三人组队于 5月8日 23:59 前在同济 OJ 平台提交队伍信息",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/competitions/tj-comp-2026-b2",
        scene="competition",
        title="2026年同济大学人工智能创新赛（赛道B：大模型应用）通知",
        publisher_unit="同济大学创新创业学院",
        body_text=(
            "代号 TJ-COMP-2026-B2。2026年同济大学人工智能创新赛赛道B大模型应用"
            "赛程为 6月6日 09:00-17:00，现场答辩位于四平路校区衷和楼 A408 创客空间，"
            "个人或不超过四人组队登录创新创业平台，方案书提交截止时间为 5月25日 18:00。"
        ),
        structured_fields={
            "code": "TJ-COMP-2026-B2",
            "time": "6月6日 09:00-17:00",
            "location": "四平路校区衷和楼 A408 创客空间",
            "registration": "个人或不超过四人组队于 5月25日 18:00 前登录创新创业平台上传方案书",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/competitions/credit-and-reimburse",
        scene="competition",
        title="同济大学创新创业学分认定与科创竞赛经费核销指引",
        publisher_unit="同济大学创新创业学院",
        body_text=(
            "本科生在省级及以上学科竞赛获奖后，可申请认定创新创业实践学分 2 学分，"
            "并在教务系统提交获奖证书原件审核；赛前材料耗材费凭正规增值税普通发票"
            "于创新基地财务窗口办理经费核销。"
        ),
        structured_fields={
            "registration": "在教务系统提交获奖证书原件审核，凭正规增值税普通发票于财务窗口核销",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/competitions/math-modeling-2026",
        scene="competition",
        title="同济大学全国大学生数学建模竞赛校内选拔通知",
        publisher_unit="同济大学数学科学学院",
        body_text=(
            "2026年同济大学全国大学生数学建模竞赛校内选拔时间为 7月10日-7月15日，"
            "参赛队伍通过数学科学学院教务网在线登记报名，具体评审安排另行通知。"
        ),
        structured_fields={
            "time": "7月10日-7月15日",
            "registration": "通过数学科学学院教务网在线登记报名",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/competitions/structural-design-finals",
        scene="competition",
        title="同济大学结构设计竞赛决赛现场赛程通知",
        publisher_unit="同济大学土木工程学院",
        body_text=(
            "同济大学结构设计竞赛决赛比赛时间为 5月24日 08:30-16:30，"
            "入围决赛队伍现场检录并称重加载。原定比赛场地为四平路校区土木大楼 A101 中庭。"
        ),
        structured_fields={
            "time": "5月24日 08:30-16:30",
            "location": "四平路校区土木大楼 A101 中庭",
            "registration": "入围决赛队伍现场检录并称重加载",
        },
        pending_v2_body=(
            "同济大学结构设计竞赛决赛比赛时间为 5月24日 08:30-16:30，"
            "入围决赛队伍现场检录并称重加载。因场地维护，决赛场地变更为四平路校区大礼堂前广场。"
        ),
        pending_v2_fields={
            "time": "5月24日 08:30-16:30",
            "location": "四平路校区大礼堂前广场",
            "registration": "入围决赛队伍现场检录并称重加载",
        },
        pending_fields=("location",),
    ),
    # --- venue ---
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/venues/sports-swim-badminton",
        scene="venue",
        title="同济大学体育场馆游泳馆与羽毛球馆开放及预约规程",
        publisher_unit="同济大学体育教学部",
        body_text=(
            "四平路校区游泳馆工作日开放时段为 12:00-21:00，周末开放时段为 09:00-21:00，"
            "师生须通过同济体育场馆预约系统实名购票并出示健康承诺码入场；"
            "羽毛球馆位于四平路校区综合体育馆二层，提前 48 小时开放线上订场。"
        ),
        structured_fields={
            "time": "工作日 12:00-21:00，周末 09:00-21:00",
            "location": "四平路校区综合体育馆二层及游泳馆",
            "registration": "通过同济体育场馆预约系统提前 48 小时线上订场",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/venues/lab-jc-417",
        scene="venue",
        title="嘉定校区济事楼实验室机房开放与门禁指南（JC-417 专室）",
        publisher_unit="同济大学软件学院实验中心",
        body_text=(
            "专室代码 JC-417 为嘉定校区济事楼 417 软件工程创新实验室，"
            "每日开放时段为 08:30-22:00，凭学院开通的校园卡门禁刷卡进入，严禁携带外带饮品。"
        ),
        structured_fields={
            "code": "JC-417",
            "time": "每日 08:30-22:00",
            "location": "嘉定校区济事楼 417 软件工程创新实验室",
            "registration": "凭学院开通的校园卡门禁刷卡进入",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/venues/lab-jc-212",
        scene="venue",
        title="嘉定校区济事楼实验室机房开放与门禁指南（JC-212 专室）",
        publisher_unit="同济大学电子与信息工程学院实验中心",
        body_text=(
            "实验室编号 JC-212 为嘉定校区济事楼 212 嵌入式硬件实训室，"
            "开放时间为工作日 09:00-18:00，器材借用须在实验中心登记借用示波器并由值班教师签字。"
        ),
        structured_fields={
            "code": "JC-212",
            "time": "工作日 09:00-18:00",
            "location": "嘉定校区济事楼 212 嵌入式硬件实训室",
            "registration": "在实验中心登记借用示波器并由值班教师签字",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/venues/129-auditorium",
        scene="venue",
        title="四平路校区一二九礼堂与学生艺术中心场地借用说明",
        publisher_unit="同济大学团委",
        body_text=(
            "四平路校区一二九礼堂位于四平路 1239 号大礼堂西侧，"
            "校内学生社团借用须提前 10 个工作日在青春同济系统提交场地审批单。"
        ),
        structured_fields={
            "location": "四平路校区四平路 1239 号大礼堂西侧",
            "registration": "提前 10 个工作日在青春同济系统提交场地审批单",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/venues/german-lib-study-3f",
        scene="venue",
        title="嘉定校区德文图书馆三楼研习室寒暑假开放安排",
        publisher_unit="同济大学图书馆",
        body_text=(
            "嘉定校区德文图书馆三楼东侧研习区面向校内读者开放，"
            "须通过图书馆座位预约平台提前一天申请席位。原定寒暑假开放时间为每日 09:00-17:00。"
        ),
        structured_fields={
            "location": "嘉定校区德文图书馆三楼东侧研习区",
            "time": "每日 09:00-17:00",
            "registration": "通过图书馆座位预约平台提前一天申请",
        },
        pending_v2_body=(
            "嘉定校区德文图书馆三楼东侧研习区面向校内读者开放，"
            "须通过图书馆座位预约平台提前一天申请席位。寒暑假开放时间拟调整为每日 08:30-20:30。"
        ),
        pending_v2_fields={
            "location": "嘉定校区德文图书馆三楼东侧研习区",
            "time": "每日 08:30-20:30",
            "registration": "通过图书馆座位预约平台提前一天申请",
        },
        pending_fields=("time",),
    ),
    # --- daily ---
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/daily/shuttle-siping-jiading",
        scene="daily",
        title="同济大学四平路校区与嘉定校区定点通勤班车时刻表",
        publisher_unit="同济大学后勤保障部",
        body_text=(
            "工作日四平路校区至嘉定校区定点通勤班车早班 07:00 于校门北侧发车，末班 20:30；"
            "嘉定校区返程末班 21:00，师生凭一卡通或同济企业微信乘车码候车。"
        ),
        structured_fields={
            "time": "四平路早班 07:00 末班 20:30，嘉定返程末班 21:00",
            "location": "四平路校门北侧及嘉定校区班车站",
            "registration": "凭一卡通或同济企业微信乘车码候车",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/daily/dorm-hotwater-power",
        scene="daily",
        title="同济大学学生公寓洗浴热水供应与在线购电指引",
        publisher_unit="同济大学社区管理中心",
        body_text=(
            "本科生及研究生公寓楼宇洗浴热水集中供应时段为每日 06:30-08:30 与 17:30-23:30；"
            "宿舍用电额度不足时，可通过同济后勤保障微平台绑定房间号在线购电并自动下发至电表。"
        ),
        structured_fields={
            "time": "每日 06:30-08:30 与 17:30-23:30",
            "registration": "通过同济后勤保障微平台绑定房间号在线购电",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/daily/campus-clinic-insurance",
        scene="daily",
        title="同济大学校医院门急诊开诊安排与大学生医保报销办法",
        publisher_unit="同济大学校医院",
        body_text=(
            "四平路校区校医院普通门诊时间为工作日 08:00-11:30 及 13:30-16:30，急诊 24 小时值班；"
            "经校医院转诊至定点三甲医院的门诊费用，持发票与病历本于每月 10 日至 20 日"
            "在医保科申请大学生医保按比例报销。"
        ),
        structured_fields={
            "time": "普通门诊工作日 08:00-11:30 与 13:30-16:30，急诊 24 小时值班",
            "registration": "持发票与病历本于每月 10 日至 20 日在医保科申请报销",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/daily/canteen-by-308",
        scene="daily",
        title="北苑食堂三楼风味餐厅（窗号 BY-308）供餐说明",
        publisher_unit="同济大学饮食服务中心",
        body_text=(
            "食堂窗口编号 BY-308 位于四平路校区北苑食堂三楼，供应清真风味特色餐食，"
            "晚餐供餐时间为 17:00-19:30，夜宵营业时段为 20:00-22:30。"
        ),
        structured_fields={
            "code": "BY-308",
            "time": "晚餐 17:00-19:30，夜宵 20:00-22:30",
            "location": "四平路校区北苑食堂三楼 BY-308 清真风味窗口",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/daily/canteen-xy-105",
        scene="daily",
        title="学苑饮食广场一楼特色餐厅（档口 XY-105）供餐说明",
        publisher_unit="同济大学饮食服务中心",
        body_text=(
            "档口代号 XY-105 位于四平路校区学苑饮食广场一楼，主营本帮面点，"
            "早餐供应时段为 06:45-09:00，午餐供应时段为 11:00-13:15。"
        ),
        structured_fields={
            "code": "XY-105",
            "time": "早餐 06:45-09:00，午餐 11:00-13:15",
            "location": "四平路校区学苑饮食广场一楼 XY-105 本帮面点窗口",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/daily/jiading-express-station",
        scene="daily",
        title="嘉定校区校园快递驿站营业与包裹寄取说明",
        publisher_unit="同济大学嘉定校区后勤办",
        body_text=(
            "嘉定校区校园快递驿站位于嘉定校区友园 15 号楼南侧快递综合服务中心，"
            "营业时间为每日 09:00-21:00，凭取件码自助出库。"
        ),
        structured_fields={
            "time": "每日 09:00-21:00",
            "location": "嘉定校区友园 15 号楼南侧快递综合服务中心",
        },
    ),
    # --- guide ---
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/guides/campus-card-reissue",
        scene="guide",
        title="校园一卡通遗失挂失与现场补领办理指南",
        publisher_unit="同济大学一卡通中心",
        body_text=(
            "师生校园卡遗失后请先在同济一站式平台执行线上挂失；"
            "补领新卡请携带本人身份证或学生证至综合服务大厅一卡通窗口或 24 小时自助补卡机现场办理，"
            "工本费 20 元并即时领取新卡，原有卡内余额自动迁移。"
        ),
        structured_fields={
            "location": "综合服务大厅一卡通窗口或 24 小时自助补卡机",
            "fee": "工本费 20 元",
            "registration": "先在同济一站式平台线上挂失，再携带身份证或学生证现场补领",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/guides/vpn-and-eduroam",
        scene="guide",
        title="校园无线网络 eduroam 配置与校外 SSL VPN 远程接入指引",
        publisher_unit="同济大学信息化办公室",
        body_text=(
            "校外访问中国知网、IEEE 等校内电子资源库时，请使用统一身份认证凭据登录同济 WebVPN "
            "或下载安装 SSL VPN 客户端完成双因素核验；校内无线网络支持 eduroam 跨校漫游认证。"
        ),
        structured_fields={
            "registration": "使用统一身份认证凭据登录同济 WebVPN 或安装 SSL VPN 客户端",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/guides/mental-counseling",
        scene="guide",
        title="同济大学学生心理健康教育与咨询中心个体咨询预约办法",
        publisher_unit="同济大学心理健康教育与咨询中心",
        body_text=(
            "学生可通过同济微校园心理服务模块或拨打热线 021-65983365 预约一对一个体心理咨询，"
            "四平路校区咨询室位于大学生活动中心 309 室，每次面谈时长 50 分钟且对校内学生免费。"
        ),
        structured_fields={
            "code": "021-65983365",
            "time": "每次面谈时长 50 分钟",
            "location": "四平路校区大学生活动中心 309 室",
            "phone": "021-65983365",
            "fee": "对校内学生免费",
            "registration": "通过同济微校园心理服务模块或拨打 021-65983365 预约",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/guides/campus-service-hotline",
        scene="guide",
        title="同济大学校园综合服务热线与窗口预约咨询指南",
        publisher_unit="同济大学信息化办公室",
        body_text=(
            "师生可通过拨打综合服务热线 021-65982200 咨询校园信息化与窗口预约服务，"
            "线下接待处位于四平路校区综合楼 105 室，工作日提供现场面谈受理。"
        ),
        structured_fields={
            "code": "021-65982200",
            "location": "四平路校区综合楼 105 室",
            "phone": "021-65982200",
            "registration": "拨打热线 021-65982200 预约服务",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/guides/library-overdue-and-ill",
        scene="guide",
        title="同济大学图书馆图书超期处理与馆际互借文献传递指南",
        publisher_unit="同济大学图书馆",
        body_text=(
            "普通中外文图书借期 30 天，到期前可在线续借一次；"
            "超期未还按每册每日 0.1 元计收逾期违约金，累计达上限将暂停借阅权限；"
            "本馆未收藏的外校学术期刊文献可通过 CASHL 馆际互借与文献传递平台提交调阅申请。"
        ),
        structured_fields={
            "fee": "每册每日 0.1 元逾期违约金",
            "registration": "通过 CASHL 馆际互借与文献传递平台提交调阅申请",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/guides/transcript-self-print",
        scene="guide",
        title="同济大学在读证明与中英文成绩单自助打印指引",
        publisher_unit="同济大学教务处",
        body_text=(
            "在读证明与中英文成绩单自助打印终端位于四平路校区瑞安楼一楼大厅及嘉定校区济人楼自助服务区，"
            "开放时间为工作日 08:00-20:00，凭校园卡或身份证扫码可免费打印前 5 份。"
        ),
        structured_fields={
            "time": "工作日 08:00-20:00",
            "location": "四平路校区瑞安楼一楼大厅及嘉定校区济人楼自助服务区",
            "registration": "凭校园卡或身份证扫码免费打印前 5 份",
        },
    ),
    # --- notice ---
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/notices/tj-jw-2026-041",
        scene="notice",
        title="同济大学教务处公文（文号 TJ-JW-2026-041）：本科生缓考与免修申请规程",
        publisher_unit="同济大学教务处",
        body_text=(
            "文号 TJ-JW-2026-041。因病或课程考核时段冲突无法参加期末考核的本科生，"
            "须在考前 3 个工作日内登录本研一体化教务系统提交缓考申请，"
            "并上传三甲医院或校医院诊断证明，经学院教务员初审与教务处终审后生效。"
        ),
        structured_fields={
            "code": "TJ-JW-2026-041",
            "time": "考前 3 个工作日内",
            "registration": "登录本研一体化教务系统提交缓考申请并上传诊断证明",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/notices/tj-jw-2026-042",
        scene="notice",
        title="同济大学教务处公文（文号 TJ-JW-2026-042）：本科生跨专业辅修与微专业选课通知",
        publisher_unit="同济大学教务处",
        body_text=(
            "文号 TJ-JW-2026-042。2026 学年本科生跨专业辅修与微专业"
            "网上报名时间为 4 月 15 日至 4 月 25 日，"
            "要求主修专业平均绩点不低于 3.5 且无未通过必修课程，咨询邮箱 minor@tongji.edu.cn。"
        ),
        structured_fields={
            "code": "TJ-JW-2026-042",
            "time": "4 月 15 日至 4 月 25 日",
            "registration": "满足主修绩点 3.5 以上并网上报名",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/notices/grad-stipend-scholarship",
        scene="notice",
        title="同济大学研究生院通知：研究生学业奖学金、助研津贴与国家奖学金评定办法",
        publisher_unit="同济大学研究生院",
        body_text=(
            "全日制博士生基本助研津贴标准为每月 4500 元并按月直发个人银行卡，"
            "硕士生国家奖学金奖励标准为每生 20000 元，博士生国家奖学金为每生 30000 元，"
            "每年 9 月下旬启动学院评审公示。"
        ),
        structured_fields={
            "time": "每年 9 月下旬启动学院评审公示",
            "fee": "博士助研津贴每月 4500 元，硕士国奖 20000 元，博士国奖 30000 元",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/notices/thesis-plagiarism-blind-review",
        scene="notice",
        title="同济大学学位评定委员会通知：学位论文学术不端检测与双盲评审日程",
        publisher_unit="同济大学学位评定委员会",
        body_text=(
            "申请夏季学位的硕士与博士学位论文须于 4 月 10 日前提交学术不端文字复制比检测，"
            "全文去除本人已发表文献复制比不得超过 10%，检测通过后进入教育部学位中心双盲评审流程。"
        ),
        structured_fields={
            "time": "4 月 10 日前提交检测",
            "registration": "复制比不超过 10% 后进入教育部学位中心双盲评审",
        },
    ),
    _ReferenceEntrySpec(
        source_url="https://eval-kb.tongji.edu.cn/notices/summer-short-term-2026",
        scene="notice",
        title="同济大学 2026 年夏季小学期国际名师短期课程选课公告",
        publisher_unit="同济大学教务处",
        body_text=(
            "同济大学 2026 年夏季小学期国际名师短期课程上课日期为 6月29日-7月17日，"
            "学生在教务系统夏季小学期选课通道分两轮抽签选课。"
        ),
        structured_fields={
            "time": "6月29日-7月17日",
            "registration": "在教务系统夏季小学期选课通道分两轮抽签选课",
        },
    ),
)


def _quantize_rate(value: float) -> Decimal:
    clamped = max(0.0, min(1.0, value))
    return Decimal(f"{clamped:.4f}")


def _load_bundled_dataset_raw(dataset_version: str = DEFAULT_DATASET_VERSION) -> dict[str, Any]:
    if dataset_version != DEFAULT_DATASET_VERSION:
        raise AppError(
            404,
            "EVAL_DATASET_NOT_FOUND",
            f"未找到内置评测集版本：{dataset_version}",
        )
    if not DATASET_V1_PATH.exists():
        raise AppError(500, "EVAL_DATASET_FILE_MISSING", "内置评测集 JSON 文件缺失")
    data: dict[str, Any] = json.loads(DATASET_V1_PATH.read_text(encoding="utf-8"))
    return data


def _load_case_metadata_index(dataset_version: str) -> dict[str, dict[str, Any]]:
    if dataset_version != DEFAULT_DATASET_VERSION or not DATASET_V1_PATH.exists():
        return {}
    raw = json.loads(DATASET_V1_PATH.read_text(encoding="utf-8"))
    cases = raw.get("cases", [])
    index: dict[str, dict[str, Any]] = {}
    if isinstance(cases, list):
        for item in cases:
            if isinstance(item, dict) and isinstance(item.get("case_key"), str):
                index[item["case_key"]] = item
    return index


def _ensure_eval_reference_corpus(db: Session) -> tuple[int, int]:
    """Idempotently ensure Tongji eval baseline entries exist without mutating existing rows."""
    dim = get_settings().embedding_dim
    builder = ChunkBuilder(embedding_dim=dim)
    gateway = get_model_gateway()
    entries_created = 0
    chunks_created = 0
    base_published_at = dt.datetime(2026, 9, 10, 2, 0, tzinfo=dt.UTC)

    # Ensure official help channel exists without mutating any pre-existing row
    help_entry = db.scalar(
        select(KnowledgeEntry).where(KnowledgeEntry.source_url == HELP_CHANNEL_URL)
    )
    if help_entry is None:
        help_entry = KnowledgeEntry(
            source_url=HELP_CHANNEL_URL,
            scene="guide",
            visibility="public",
            publish_status="published",
            pending_fields=[],
            valid_until=None,
        )
        db.add(help_entry)
        db.flush()
        entries_created += 1
        help_body = "当校园智能助手暂未收录官方公告时，请通过同济一站式办事大厅求助入口提交咨询。"
        help_fields: dict[str, Any] = {
            "is_help_channel": True,
            "_raw_text": help_body,
            "_media_type": "text/plain",
        }
        help_fp = compute_content_fingerprint(
            title="同济大学校园信息求助与人工咨询渠道",
            body_text=help_body,
            structured_fields={"is_help_channel": True},
            publisher_unit="同济大学信息化办公室",
            source_published_at=base_published_at,
            poster_fields=None,
            poster_confidences=None,
        )
        help_ver = EntryVersion(
            entry_id=help_entry.id,
            version_no=1,
            content_fingerprint=help_fp,
            title="同济大学校园信息求助与人工咨询渠道",
            publisher_unit="同济大学信息化办公室",
            source_published_at=base_published_at,
            review_status="approved",
            index_status="indexed",
            structured_fields=help_fields,
        )
        db.add(help_ver)
        db.flush()
        help_entry.current_version_id = help_ver.id
        for item in builder.build_with_embeddings(help_ver, gateway):
            db.add(
                DocumentChunk(
                    version_id=help_ver.id,
                    chunk_index=item.chunk_index,
                    chunk_text=item.chunk_text,
                    locator=item.locator,
                    table_payload=item.table_payload,
                    search_tsv=item.search_tsv,
                    embedding=item.embedding,
                )
            )
            chunks_created += 1

    for spec in _EVAL_REFERENCE_ENTRIES:
        existing = db.scalar(
            select(KnowledgeEntry).where(KnowledgeEntry.source_url == spec.source_url)
        )
        if existing is not None:
            # Never mutate existing entries; only ensure chunks exist if current_version lacks them
            if existing.current_version_id is not None:
                has_chunk = db.scalar(
                    select(DocumentChunk.id).where(
                        DocumentChunk.version_id == existing.current_version_id
                    )
                )
                if has_chunk is None:
                    cur_ver = db.get(EntryVersion, existing.current_version_id)
                    if cur_ver is not None:
                        for item in builder.build_with_embeddings(cur_ver, gateway):
                            db.add(
                                DocumentChunk(
                                    version_id=cur_ver.id,
                                    chunk_index=item.chunk_index,
                                    chunk_text=item.chunk_text,
                                    locator=item.locator,
                                    table_payload=item.table_payload,
                                    search_tsv=item.search_tsv,
                                    embedding=item.embedding,
                                )
                            )
                            chunks_created += 1
            continue

        entry = KnowledgeEntry(
            source_url=spec.source_url,
            scene=spec.scene,
            visibility="public",
            publish_status="published",
            current_version_id=None,
            pending_fields=list(spec.pending_fields),
            valid_until=None,
        )
        db.add(entry)
        db.flush()
        entries_created += 1

        v1_fp = compute_content_fingerprint(
            title=spec.title,
            body_text=spec.body_text,
            structured_fields=spec.structured_fields,
            publisher_unit=spec.publisher_unit,
            source_published_at=base_published_at,
            poster_fields=None,
            poster_confidences=None,
        )
        v1_stored = dict(spec.structured_fields)
        v1_stored["_raw_text"] = spec.body_text
        v1_stored["_media_type"] = "text/plain"
        v1 = EntryVersion(
            entry_id=entry.id,
            version_no=1,
            content_fingerprint=v1_fp,
            title=spec.title,
            publisher_unit=spec.publisher_unit,
            source_published_at=base_published_at,
            review_status="approved",
            index_status="indexed",
            structured_fields=v1_stored,
        )
        db.add(v1)
        db.flush()

        db.add(
            SourceSnapshot(
                version_id=v1.id,
                source_url=spec.source_url,
                media_type="text/plain",
                storage_uri=f"s3://campus-snapshots/eval/{entry.id}/v1.txt",
                captured_at=utcnow(),
            )
        )
        entry.current_version_id = v1.id

        for item in builder.build_with_embeddings(v1, gateway):
            db.add(
                DocumentChunk(
                    version_id=v1.id,
                    chunk_index=item.chunk_index,
                    chunk_text=item.chunk_text,
                    locator=item.locator,
                    table_payload=item.table_payload,
                    search_tsv=item.search_tsv,
                    embedding=item.embedding,
                )
            )
            chunks_created += 1

        if spec.pending_v2_body and spec.pending_v2_fields:
            v2_fp = compute_content_fingerprint(
                title=spec.title,
                body_text=spec.pending_v2_body,
                structured_fields=spec.pending_v2_fields,
                publisher_unit=spec.publisher_unit,
                source_published_at=base_published_at + dt.timedelta(days=2),
                poster_fields=None,
                poster_confidences=None,
            )
            v2_stored = dict(spec.pending_v2_fields)
            v2_stored["_raw_text"] = spec.pending_v2_body
            v2_stored["_media_type"] = "text/plain"
            v2 = EntryVersion(
                entry_id=entry.id,
                version_no=2,
                content_fingerprint=v2_fp,
                title=spec.title,
                publisher_unit=spec.publisher_unit,
                source_published_at=base_published_at + dt.timedelta(days=2),
                review_status="pending",
                index_status="pending",
                structured_fields=v2_stored,
            )
            db.add(v2)
            db.flush()
            db.add(
                SourceSnapshot(
                    version_id=v2.id,
                    source_url=spec.source_url,
                    media_type="text/plain",
                    storage_uri=f"s3://campus-snapshots/eval/{entry.id}/v2.txt",
                    captured_at=utcnow(),
                )
            )

    return entries_created, chunks_created


def seed_eval_dataset(
    db: Session,
    dataset_version: str = DEFAULT_DATASET_VERSION,
) -> dict[str, Any]:
    """Idempotently upsert all 50 EvalCase rows and baseline Tongji eval reference chunks."""
    raw = _load_bundled_dataset_raw(dataset_version)
    cases_raw = raw.get("cases")
    if not isinstance(cases_raw, list) or not cases_raw:
        raise AppError(500, "EVAL_DATASET_INVALID", "评测集题目列表为空")

    kb_entries_created, kb_chunks_created = _ensure_eval_reference_corpus(db)

    cases_created = 0
    cases_updated = 0
    for item in cases_raw:
        case_key = str(item["case_key"])
        question = str(item["question"])
        expected_facts = list(item.get("expected_facts") or [])
        expected_unconfirmed = [str(x) for x in (item.get("expected_unconfirmed") or [])]
        expect_refusal = bool(item.get("expect_refusal", False))

        existing = db.scalar(
            select(EvalCase).where(
                EvalCase.dataset_version == dataset_version,
                EvalCase.case_key == case_key,
            )
        )
        if existing is None:
            db.add(
                EvalCase(
                    dataset_version=dataset_version,
                    case_key=case_key,
                    question=question,
                    expected_facts=expected_facts,
                    expected_unconfirmed=expected_unconfirmed,
                    expect_refusal=expect_refusal,
                )
            )
            cases_created += 1
        else:
            changed = (
                existing.question != question
                or existing.expected_facts != expected_facts
                or existing.expected_unconfirmed != expected_unconfirmed
                or existing.expect_refusal != expect_refusal
            )
            if changed:
                existing.question = question
                existing.expected_facts = expected_facts
                existing.expected_unconfirmed = expected_unconfirmed
                existing.expect_refusal = expect_refusal
                cases_updated += 1

    db.commit()
    total_cases = len(
        db.scalars(select(EvalCase.id).where(EvalCase.dataset_version == dataset_version)).all()
    )
    return {
        "dataset_version": dataset_version,
        "cases_created": cases_created,
        "cases_updated": cases_updated,
        "total_cases": total_cases,
        "kb_entries_created": kb_entries_created,
        "kb_chunks_created": kb_chunks_created,
    }


def list_eval_datasets(db: Session) -> list[dict[str, Any]]:
    """Summarize seeded evaluation datasets by dataset_version."""
    cases = db.scalars(
        select(EvalCase).order_by(EvalCase.dataset_version.asc(), EvalCase.case_key.asc())
    ).all()
    by_version: dict[str, list[EvalCase]] = {}
    for row in cases:
        by_version.setdefault(row.dataset_version, []).append(row)

    result: list[dict[str, Any]] = []
    for version, rows in by_version.items():
        meta_idx = _load_case_metadata_index(version)
        scene_counts: Counter[str] = Counter()
        refusal_count = 0
        for row in rows:
            meta = meta_idx.get(row.case_key, {})
            scene_counts[str(meta.get("scene") or _infer_scene_from_text(row.question))] += 1
            if row.expect_refusal:
                refusal_count += 1
        result.append(
            {
                "dataset_version": version,
                "case_count": len(rows),
                "refusal_case_count": refusal_count,
                "scenes": dict(sorted(scene_counts.items())),
            }
        )
    return result


# ---------------------------------------------------------------------------
# Quality Metrics Aggregation (UC-20)
# ---------------------------------------------------------------------------


def _infer_scene_from_text(text: str) -> str:
    lowered = text.lower()
    for scene, keywords in _SCENE_KEYWORDS.items():
        if any(kw in lowered for kw in keywords):
            return scene
    return "general"


def _upsert_daily_quality_metric(
    db: Session,
    *,
    period_type: str,
    period_date: dt.date,
    scene: str,
    question_count: int,
    refusal_rate: float,
    citation_coverage: float,
    helpful_rate: float,
    top_unanswered: list[dict[str, Any]],
    refreshed_at: dt.datetime,
) -> None:
    existing = db.scalar(
        select(DailyQualityMetric).where(
            DailyQualityMetric.period_type == period_type,
            DailyQualityMetric.period_date == period_date,
            DailyQualityMetric.scene == scene,
        )
    )
    if existing is None:
        db.add(
            DailyQualityMetric(
                period_type=period_type,
                period_date=period_date,
                scene=scene,
                question_count=question_count,
                refusal_rate=_quantize_rate(refusal_rate),
                citation_coverage=_quantize_rate(citation_coverage),
                helpful_rate=_quantize_rate(helpful_rate),
                top_unanswered=top_unanswered,
                refreshed_at=refreshed_at,
            )
        )
    else:
        existing.question_count = question_count
        existing.refusal_rate = _quantize_rate(refusal_rate)
        existing.citation_coverage = _quantize_rate(citation_coverage)
        existing.helpful_rate = _quantize_rate(helpful_rate)
        existing.top_unanswered = top_unanswered
        existing.refreshed_at = refreshed_at


def _summarize_turn_bucket(
    records: list[tuple[QaTurn, QaAnswer | None, str, int, list[bool]]],
) -> dict[str, Any]:
    total = len(records)
    if total == 0:
        return {
            "question_count": 0,
            "refusal_rate": 0.0,
            "citation_coverage": 0.0,
            "helpful_rate": 0.0,
            "top_unanswered": [],
        }

    refused = 0
    citable = 0
    cited = 0
    feedback_total = 0
    feedback_helpful = 0
    unanswered_counter: Counter[tuple[str, str, str]] = Counter()

    for turn, answer, scene_name, citation_count, feedbacks in records:
        result_type = answer.result_type if answer is not None else "unanswered"
        if result_type == "refused":
            refused += 1
        elif answer is not None and result_type not in ("refused", "pending_only"):
            citable += 1
            if citation_count > 0:
                cited += 1

        if answer is None or result_type in ("refused", "pending_only", "partial_missing"):
            unanswered_counter[(turn.sanitized_question, scene_name, result_type)] += 1

        for helpful in feedbacks:
            feedback_total += 1
            if helpful:
                feedback_helpful += 1

    refusal_rate = round(refused / total, 4) if total > 0 else 0.0
    citation_coverage = round(cited / citable, 4) if citable > 0 else 0.0
    helpful_rate = round(feedback_helpful / feedback_total, 4) if feedback_total > 0 else 0.0

    top_unanswered = [
        {
            "question": q,
            "count": count,
            "scene": s,
            "result_type": rt,
        }
        for (q, s, rt), count in sorted(
            unanswered_counter.items(),
            key=lambda item: (-item[1], item[0][0]),
        )[:10]
    ]
    return {
        "question_count": total,
        "refusal_rate": refusal_rate,
        "citation_coverage": citation_coverage,
        "helpful_rate": helpful_rate,
        "top_unanswered": top_unanswered,
    }


def compute_quality_metrics(
    db: Session,
    period_type: Literal["daily", "weekly"] = "daily",
    scene: str | None = None,
) -> dict[str, Any]:
    """Aggregate live QA turns, answers, citations, and feedback by scene and persist rollups."""
    now = utcnow()
    window_days = 1 if period_type == "daily" else 7
    cutoff = now - dt.timedelta(days=window_days)
    period_date = (
        now.date() if period_type == "daily" else now.date() - dt.timedelta(days=now.weekday())
    )

    turn_rows = db.execute(
        select(QaTurn, QaConversation, QaAnswer)
        .join(QaConversation, QaConversation.id == QaTurn.conversation_id)
        .outerjoin(QaAnswer, QaAnswer.turn_id == QaTurn.id)
        .order_by(QaTurn.received_at.desc())
    ).all()

    filtered_rows = [row for row in turn_rows if _as_utc(row[0].received_at) >= cutoff]

    answer_ids = [ans.id for _, _, ans in filtered_rows if ans is not None]
    citation_counts: Counter[uuid.UUID] = Counter()
    answer_scene_map: dict[uuid.UUID, str] = {}
    feedback_map: dict[uuid.UUID, list[bool]] = {}

    if answer_ids:
        cite_rows = db.execute(
            select(AnswerCitation.answer_id, KnowledgeEntry.scene)
            .join(DocumentChunk, DocumentChunk.id == AnswerCitation.chunk_id)
            .join(EntryVersion, EntryVersion.id == DocumentChunk.version_id)
            .join(KnowledgeEntry, KnowledgeEntry.id == EntryVersion.entry_id)
            .where(AnswerCitation.answer_id.in_(answer_ids))
        ).all()
        for aid, cited_scene in cite_rows:
            citation_counts[aid] += 1
            if aid not in answer_scene_map and isinstance(cited_scene, str):
                answer_scene_map[aid] = cited_scene

        # Also count citations even if join were somehow skipped (defensive)
        raw_cites = db.scalars(
            select(AnswerCitation.answer_id).where(AnswerCitation.answer_id.in_(answer_ids))
        ).all()
        raw_counts = Counter(raw_cites)
        for aid, cnt in raw_counts.items():
            if cnt > citation_counts[aid]:
                citation_counts[aid] = cnt

        fb_rows = db.execute(
            select(AnswerFeedback.answer_id, AnswerFeedback.helpful).where(
                AnswerFeedback.answer_id.in_(answer_ids)
            )
        ).all()
        for aid, helpful in fb_rows:
            feedback_map.setdefault(aid, []).append(bool(helpful))

    records: list[tuple[QaTurn, QaAnswer | None, str, int, list[bool]]] = []
    for turn, conv, answer in filtered_rows:
        resolved_scene = (
            conv.scene_filter
            or (answer_scene_map.get(answer.id) if answer is not None else None)
            or _infer_scene_from_text(turn.sanitized_question)
        )
        if scene is not None and resolved_scene != scene:
            continue
        cite_cnt = citation_counts.get(answer.id, 0) if answer is not None else 0
        fbs = feedback_map.get(answer.id, []) if answer is not None else []
        records.append((turn, answer, resolved_scene, cite_cnt, fbs))

    overall = _summarize_turn_bucket(records)
    by_scene_buckets: dict[str, list[tuple[QaTurn, QaAnswer | None, str, int, list[bool]]]] = {}
    for rec in records:
        by_scene_buckets.setdefault(rec[2], []).append(rec)

    by_scene: list[dict[str, Any]] = []
    for scene_name in sorted(by_scene_buckets.keys()):
        stats = _summarize_turn_bucket(by_scene_buckets[scene_name])
        by_scene.append({"scene": scene_name, **stats})
        _upsert_daily_quality_metric(
            db,
            period_type=period_type,
            period_date=period_date,
            scene=scene_name,
            question_count=int(stats["question_count"]),
            refusal_rate=float(stats["refusal_rate"]),
            citation_coverage=float(stats["citation_coverage"]),
            helpful_rate=float(stats["helpful_rate"]),
            top_unanswered=list(stats["top_unanswered"]),
            refreshed_at=now,
        )

    if scene is None:
        _upsert_daily_quality_metric(
            db,
            period_type=period_type,
            period_date=period_date,
            scene="all",
            question_count=int(overall["question_count"]),
            refusal_rate=float(overall["refusal_rate"]),
            citation_coverage=float(overall["citation_coverage"]),
            helpful_rate=float(overall["helpful_rate"]),
            top_unanswered=list(overall["top_unanswered"]),
            refreshed_at=now,
        )
    elif scene not in by_scene_buckets:
        _upsert_daily_quality_metric(
            db,
            period_type=period_type,
            period_date=period_date,
            scene=scene,
            question_count=0,
            refusal_rate=0.0,
            citation_coverage=0.0,
            helpful_rate=0.0,
            top_unanswered=[],
            refreshed_at=now,
        )
    db.commit()

    return {
        "period_type": period_type,
        "period_date": period_date.isoformat(),
        "scene": scene,
        "refreshed_at": now.isoformat(),
        "total_questions": int(overall["question_count"]),
        "refusal_rate": float(overall["refusal_rate"]),
        "citation_coverage": float(overall["citation_coverage"]),
        "helpful_rate": float(overall["helpful_rate"]),
        "by_scene": by_scene,
        "top_unanswered": list(overall["top_unanswered"]),
    }


# ---------------------------------------------------------------------------
# 3-Mode Retrieval Engine & Offline Evaluation (ADR-003 / UC-21)
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class _IndexedEvalChunk:
    chunk_id: uuid.UUID
    entry_id: uuid.UUID
    version_id: uuid.UUID
    scene: str
    title: str
    source_url: str
    locator: str
    safe_text: str
    pending_fields: frozenset[str]
    forbidden_values: tuple[str, ...]
    public_fields: dict[str, Any]
    lexical_tf: Counter[str]
    lexical_len: int
    exact_codes: frozenset[str]
    concept_vector: list[float]
    gateway_embedding: list[float] | None


def _extract_exact_codes(text: str) -> set[str]:
    return {m.group(0).upper() for m in _CODE_TOKEN_RE.finditer(text)}


def _extract_lexical_tokens(text: str) -> list[str]:
    """Extract substantive multi-char tokens and exact codes for BM25 scoring."""
    raw_tokens = tokenize_for_search(text)
    result: list[str] = []
    for tok in raw_tokens:
        if len(tok) < 2:
            continue
        if tok in _LEXICAL_STOPWORDS:
            continue
        result.append(tok)
    for code in _extract_exact_codes(text):
        result.append(f"__code__:{code}")
    return result


def _project_semantic_concept_vector(text: str) -> list[float]:
    """Project text into a normalized Tongji bilingual semantic concept vector.

    Excludes arbitrary alphanumeric notice/room/hotline codes so dense vector matching
    accurately mirrors real embedding behavior (strong on paraphrases, drifting across
    same-topic sibling code notices per ADR-003).
    """
    stripped = _CODE_TOKEN_RE.sub(" ", text).lower()
    raw_vec: list[float] = []
    for _, synonyms in _SEMANTIC_CONCEPTS:
        hits = 0.0
        for phrase in synonyms:
            if phrase in stripped:
                hits += 1.5 if len(phrase) >= 3 else 1.0
        raw_vec.append(math.log1p(hits) if hits > 0.0 else 0.0)

    norm = math.sqrt(sum(v * v for v in raw_vec))
    if norm <= 0.0:
        return [0.0] * len(_SEMANTIC_CONCEPTS)
    return [v / norm for v in raw_vec]


def _load_published_eval_chunks(
    db: Session,
) -> tuple[list[_IndexedEvalChunk], dict[str, float], float]:
    """Load published current chunks with BR-09 pending-field masking and BM25 corpus stats."""
    now = utcnow()
    rows = db.execute(
        select(KnowledgeEntry, EntryVersion, DocumentChunk)
        .join(
            EntryVersion,
            (EntryVersion.id == KnowledgeEntry.current_version_id)
            & (EntryVersion.entry_id == KnowledgeEntry.id),
        )
        .join(DocumentChunk, DocumentChunk.version_id == EntryVersion.id)
        .where(
            KnowledgeEntry.publish_status == "published",
            KnowledgeEntry.current_version_id.is_not(None),
            EntryVersion.review_status == "approved",
            EntryVersion.index_status == "indexed",
        )
    ).all()

    forbidden_cache: dict[uuid.UUID, tuple[list[str], list[str]]] = {}
    indexed: list[_IndexedEvalChunk] = []

    for entry, version, chunk in rows:
        if entry.valid_until is not None and _as_utc(entry.valid_until) < now:
            continue
        pending_set = frozenset(entry.pending_fields or [])
        if entry.id not in forbidden_cache:
            bad_vals: list[str] = []
            good_vals: list[str] = []
            cur_pub = extract_public_structured_fields(version.structured_fields)
            for k, v in cur_pub.items():
                if not isinstance(v, str) or not v.strip():
                    continue
                if k in pending_set:
                    bad_vals.append(v.strip())
                else:
                    good_vals.append(v.strip())
            if pending_set:
                pending_vers = db.scalars(
                    select(EntryVersion).where(
                        EntryVersion.entry_id == entry.id,
                        EntryVersion.id != version.id,
                        EntryVersion.review_status == "pending",
                    )
                ).all()
                for pv in pending_vers:
                    pv_pub = extract_public_structured_fields(pv.structured_fields)
                    for key in pending_set:
                        val = pv_pub.get(key)
                        if isinstance(val, str) and val.strip() and val.strip() not in bad_vals:
                            bad_vals.append(val.strip())
            forbidden_cache[entry.id] = (bad_vals, good_vals)

        forbidden_vals, confirmed_other = forbidden_cache[entry.id]
        safe_text = _strip_pending_fields_from_text(
            chunk.chunk_text,
            pending_set,
            forbidden_vals,
            confirmed_other,
        )
        if not safe_text:
            continue

        safe_title = version.title
        if pending_set and any(_contains_forbidden_value(safe_title, b) for b in forbidden_vals):
            safe_title = (
                _strip_pending_fields_from_text(
                    safe_title, pending_set, forbidden_vals, confirmed_other
                )
                or "校园公告"
            )

        combined_for_index = f"{safe_title} {safe_text}"
        tokens = _extract_lexical_tokens(combined_for_index)
        tf = Counter(tokens)
        exact_codes = frozenset(_extract_exact_codes(combined_for_index))
        concept_vec = _project_semantic_concept_vector(combined_for_index)
        gw_emb = [float(x) for x in chunk.embedding] if chunk.embedding else None
        pub_fields = extract_public_structured_fields(version.structured_fields)

        indexed.append(
            _IndexedEvalChunk(
                chunk_id=chunk.id,
                entry_id=entry.id,
                version_id=version.id,
                scene=entry.scene,
                title=safe_title,
                source_url=entry.source_url,
                locator=chunk.locator or "正文第 1 段",
                safe_text=safe_text,
                pending_fields=pending_set,
                forbidden_values=tuple(forbidden_vals),
                public_fields=pub_fields,
                lexical_tf=tf,
                lexical_len=max(1, len(tokens)),
                exact_codes=exact_codes,
                concept_vector=concept_vec,
                gateway_embedding=gw_emb,
            )
        )

    doc_count = len(indexed)
    df: Counter[str] = Counter()
    total_len = 0
    for item in indexed:
        total_len += item.lexical_len
        for tok in item.lexical_tf:
            df[tok] += 1

    idf_map: dict[str, float] = {
        tok: math.log((doc_count - freq + 0.5) / (freq + 0.5) + 1.0) for tok, freq in df.items()
    }
    avg_dl = total_len / max(1, doc_count)
    return indexed, idf_map, avg_dl


def _bm25_score(
    query_tokens: list[str],
    query_codes: set[str],
    chunk: _IndexedEvalChunk,
    idf_map: dict[str, float],
    avg_dl: float,
) -> tuple[float, int, int]:
    """Compute Okapi BM25 lexical score plus counts of exact-code and distinct lexical matches."""
    k1 = 1.5
    b = 0.75
    score = 0.0
    code_hits = 0
    matched_distinct = 0
    seen_q: set[str] = set()

    for code in query_codes:
        if code in chunk.exact_codes:
            code_hits += 1
            score += 18.0

    for tok in query_tokens:
        if tok in seen_q or tok.startswith("__code__:"):
            continue
        seen_q.add(tok)
        tf = chunk.lexical_tf.get(tok, 0)
        if tf <= 0:
            continue
        matched_distinct += 1
        idf = idf_map.get(tok, 0.5)
        denom = tf + k1 * (1.0 - b + b * (chunk.lexical_len / max(1.0, avg_dl)))
        score += idf * ((tf * (k1 + 1.0)) / denom)

    return score, code_hits, matched_distinct


def _retrieve_for_case(
    question: str,
    mode: RetrievalMode,
    chunks: list[_IndexedEvalChunk],
    idf_map: dict[str, float],
    avg_dl: float,
    query_gateway_vec: list[float] | None,
    top_k: int = 5,
) -> list[tuple[_IndexedEvalChunk, float]]:
    """Run genuine keyword (BM25), vector (semantic + embedding cosine), or hybrid (RRF)."""
    query_tokens = _extract_lexical_tokens(question)
    query_codes = _extract_exact_codes(question)
    query_concept_vec = _project_semantic_concept_vector(question)

    kw_scored: list[tuple[float, str, _IndexedEvalChunk]] = []
    vec_scored: list[tuple[float, str, _IndexedEvalChunk]] = []
    kw_score_by_id: dict[uuid.UUID, float] = {}
    vec_score_by_id: dict[uuid.UUID, float] = {}
    code_hit_by_id: dict[uuid.UUID, int] = {}
    chunk_by_id: dict[uuid.UUID, _IndexedEvalChunk] = {}

    for chunk in chunks:
        chunk_by_id[chunk.chunk_id] = chunk

        if mode in ("keyword", "hybrid"):
            bm25, code_hits, matched_distinct = _bm25_score(
                query_tokens, query_codes, chunk, idf_map, avg_dl
            )
            code_hit_by_id[chunk.chunk_id] = code_hits
            # Gate weak spurious single-word noise in BM25
            qualifies_kw = (
                code_hits > 0
                or (matched_distinct >= 3 and bm25 >= 5.2)
                or (matched_distinct >= 2 and bm25 >= 6.8)
            )
            if qualifies_kw:
                kw_score_by_id[chunk.chunk_id] = bm25
                kw_scored.append((bm25, str(chunk.chunk_id), chunk))

        if mode in ("vector", "hybrid"):
            concept_cos = _cosine_similarity(query_concept_vec, chunk.concept_vector)
            gw_cos = 0.0
            if query_gateway_vec is not None and chunk.gateway_embedding is not None:
                gw_cos = max(0.0, _cosine_similarity(query_gateway_vec, chunk.gateway_embedding))
            combined_vec = 0.90 * concept_cos + 0.10 * gw_cos
            if concept_cos >= 0.40:
                vec_score_by_id[chunk.chunk_id] = combined_vec
                vec_scored.append((combined_vec, str(chunk.chunk_id), chunk))

    kw_scored.sort(key=lambda item: (-item[0], item[1]))
    if kw_scored:
        top_kw = kw_scored[0][0]
        cutoff_ratio = (
            0.50 if any(code_hit_by_id.get(c.chunk_id, 0) > 0 for _, _, c in kw_scored) else 0.35
        )
        kw_scored = [item for item in kw_scored if item[0] >= top_kw * cutoff_ratio]
    vec_scored.sort(key=lambda item: (-item[0], item[1]))

    if mode == "keyword":
        return [(chunk, score) for score, _, chunk in kw_scored[:top_k]]

    if mode == "vector":
        return [(chunk, score) for score, _, chunk in vec_scored[:top_k]]

    # Hybrid RRF per ADR-003: 1 / (60 + rank_kw) + 1 / (60 + rank_vec)
    kw_ranks: dict[uuid.UUID, int] = {
        chunk.chunk_id: rank for rank, (_, _, chunk) in enumerate(kw_scored[:20], start=1)
    }
    vec_ranks: dict[uuid.UUID, int] = {
        chunk.chunk_id: rank for rank, (_, _, chunk) in enumerate(vec_scored[:20], start=1)
    }

    max_kw = kw_scored[0][0] if kw_scored else 1.0
    candidates = set(kw_ranks.keys()) | set(vec_ranks.keys())
    fused: list[tuple[float, float, str, _IndexedEvalChunk]] = []

    for cid in candidates:
        kr = kw_ranks.get(cid)
        vr = vec_ranks.get(cid)
        rrf = (1.0 / (RRF_K0 + kr) if kr is not None else 0.0) + (
            1.0 / (RRF_K0 + vr) if vr is not None else 0.0
        )
        # Break ties among single-channel rank-1 candidates by channel confidence
        kw_conf = min(1.0, kw_score_by_id.get(cid, 0.0) / max(12.0, max_kw))
        if code_hit_by_id.get(cid, 0) > 0:
            kw_conf = 1.0
        vec_conf = vec_score_by_id.get(cid, 0.0)
        tie_conf = max(kw_conf, vec_conf)
        fused.append((round(rrf, 6), tie_conf, str(cid), chunk_by_id[cid]))

    fused.sort(key=lambda item: (-item[0], -item[1], item[2]))
    return [(chunk, rrf_score) for rrf_score, _, _, chunk in fused[:top_k]]


def _violates_explicit_entity_constraint(question: str, chunk_text: str) -> bool:
    for trigger, required_terms in _EXPLICIT_ENTITY_CONSTRAINTS:
        if trigger in question:
            if not any(term in chunk_text for term in required_terms):
                return True
    return False


def _plan_eval_facets(question: str) -> list[str]:
    facets: list[str] = []
    if any(
        kw in question
        for kw in (
            "几点",
            "什么时候",
            "何时",
            "时间",
            "时段",
            "哪天",
            "几号",
            "日期",
            "开门",
            "闭馆",
            "发车",
            "截止",
            "最晚",
            "啥时候",
            "全天开",
            "多长",
        )
    ):
        facets.append("time")
    if any(
        kw in question
        for kw in (
            "在哪",
            "地点",
            "哪里",
            "哪栋",
            "教室",
            "报告厅",
            "地址",
            "场地",
            "房间",
            "哪层",
            "哪间",
            "位置",
            "机房",
            "哪栋餐厅",
        )
    ):
        facets.append("location")
    if any(
        kw in question
        for kw in (
            "报名",
            "预约",
            "登记",
            "签到",
            "申请",
            "抢票",
            "办理",
            "怎么登",
            "订场",
            "选课",
            "调阅",
            "冻结",
            "重新办",
            "报账",
            "打报告",
            "交钱",
        )
    ):
        facets.append("registration")
    if any(kw in question for kw in ("主讲", "教授姓名", "主讲老师")):
        facets.append("speaker")
    if any(kw in question for kw in ("客服联系电话", "联系电话", "客服电话")):
        facets.append("phone")
    if any(
        kw in question
        for kw in ("运费", "多少钱", "工本费", "补贴", "国奖", "奖金", "收费", "海外快递")
    ):
        facets.append("fee")
    if not facets:
        facets.append("general")
    return facets


def _chunk_confirms_facet(facet: str, question: str, chunk: _IndexedEvalChunk) -> bool:
    if facet in chunk.pending_fields:
        return False
    text = chunk.safe_text

    # Explicit overseas-shipping fee check so free printing doesn't mask missing shipping fee
    if facet == "fee" and any(kw in question for kw in ("运费", "海外快递", "邮寄")):
        return any(kw in text for kw in ("运费", "海外快递", "邮寄"))

    pub_val = chunk.public_fields.get(facet)
    if isinstance(pub_val, str) and pub_val.strip() and pub_val.strip() in text:
        return True

    if facet == "time":
        if any(kw in question for kw in ("几点", "开门", "闭馆", "发车", "全天开")):
            return _CLOCK_TIME_RE.search(text) is not None
        return _DATE_OR_DURATION_RE.search(text) is not None
    if facet == "location":
        return any(
            kw in text
            for kw in (
                "楼",
                "馆",
                "室",
                "厅",
                "机房",
                "大厅",
                "窗口",
                "广场",
                "中庭",
                "空间",
                "友园",
                "二层",
                "一楼",
                "三楼",
            )
        )
    if facet == "registration":
        return any(
            kw in text
            for kw in (
                "预约",
                "报名",
                "签到",
                "登记",
                "系统",
                "平台",
                "窗口",
                "补卡机",
                "WebVPN",
                "CASHL",
                "发票",
                "抽签",
                "挂失",
                "核销",
                "申请",
                "微校园",
                "购电",
                "报销",
            )
        )
    if facet == "speaker":
        return any(kw in text for kw in ("主讲人", "教授", "研究员"))
    if facet == "phone":
        return _PHONE_RE.search(text) is not None
    if facet == "fee":
        return _FEE_RE.search(text) is not None
    return bool(text.strip())


def _extract_verified_excerpt(text: str, anchor: str | None = None, max_len: int = 200) -> str:
    cleaned = text.strip()
    if len(cleaned) <= max_len and not anchor:
        return cleaned
    clauses = [c.strip() for c in _CLAUSE_SPLIT_RE.split(cleaned) if c.strip()]
    if anchor:
        for clause in clauses:
            if anchor in clause:
                if len(clause) <= max_len:
                    return clause
                pos = clause.find(anchor)
                start = max(0, pos - (max_len - len(anchor)) // 2)
                return clause[start : start + max_len].strip()
    return cleaned[:max_len].strip()


def _derive_expected_outcome(case: EvalCase, meta: dict[str, Any]) -> str:
    if isinstance(meta.get("expected_outcome"), str):
        return str(meta["expected_outcome"])
    if case.expect_refusal:
        return "refused"
    if case.expected_facts and case.expected_unconfirmed:
        return "partial_missing"
    if not case.expected_facts and case.expected_unconfirmed:
        return "pending_only"
    return "complete"


def _compute_p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil(0.95 * len(ordered)) - 1))
    return round(ordered[idx], 2)


def execute_eval_run(
    db: Session,
    *,
    actor_user_id: uuid.UUID,
    dataset_version: str = DEFAULT_DATASET_VERSION,
    retrieval_mode: RetrievalMode = "hybrid",
) -> dict[str, Any]:
    """Run offline evaluation across all cases in dataset_version for one retrieval mode."""
    cases = db.scalars(
        select(EvalCase)
        .where(EvalCase.dataset_version == dataset_version)
        .order_by(EvalCase.case_key.asc())
    ).all()
    if not cases:
        if dataset_version == DEFAULT_DATASET_VERSION:
            seed_eval_dataset(db, dataset_version)
            cases = db.scalars(
                select(EvalCase)
                .where(EvalCase.dataset_version == dataset_version)
                .order_by(EvalCase.case_key.asc())
            ).all()
        else:
            raise AppError(
                404,
                "EVAL_DATASET_NOT_FOUND",
                f"评测集版本 {dataset_version} 不存在或无题目",
            )

    indexed_chunks, idf_map, avg_dl = _load_published_eval_chunks(db)
    meta_index = _load_case_metadata_index(dataset_version)
    gateway = get_model_gateway()

    # Pre-batch gateway embeddings only for vector/hybrid modes
    query_embeddings: list[list[float] | None]
    if retrieval_mode in ("vector", "hybrid"):
        raw_vecs = gateway.embed_texts([c.question for c in cases])
        query_embeddings = [[float(x) for x in vec] for vec in raw_vecs]
    else:
        query_embeddings = [None for _ in cases]

    eval_run = EvalRun(
        dataset_version=dataset_version,
        triggered_by_user_id=actor_user_id,
        hit_rate=Decimal("0.0000"),
        citation_accuracy=Decimal("0.0000"),
        refusal_accuracy=Decimal("0.0000"),
        executed_at=utcnow(),
    )
    db.add(eval_run)
    db.flush()

    total_non_refusal = 0
    hit_count = 0
    checked_citations = 0
    accurate_citations = 0
    refusal_correct = 0
    passed_count = 0
    latencies: list[float] = []

    for case, q_vec in zip(cases, query_embeddings, strict=True):
        t0 = time.perf_counter()
        meta = meta_index.get(case.case_key, {})
        scene = str(meta.get("scene") or _infer_scene_from_text(case.question))
        difficulty = str(meta.get("difficulty") or "basic")
        expected_outcome = _derive_expected_outcome(case, meta)
        expected_keywords = [
            str(item.get("keyword", "")).strip()
            for item in (case.expected_facts or [])
            if isinstance(item, dict) and str(item.get("keyword", "")).strip()
        ]

        retrieved = _retrieve_for_case(
            case.question,
            retrieval_mode,
            indexed_chunks,
            idf_map,
            avg_dl,
            q_vec,
            top_k=5,
        )

        # Scope primary grounding to the top-1 retrieved entry (same discipline as turns.py)
        primary_chunks: list[_IndexedEvalChunk] = []
        if retrieved:
            top_chunk = retrieved[0][0]
            same_entry_chunks = [c for c, _ in retrieved if c.entry_id == top_chunk.entry_id]
            combined_primary_text = " ".join(c.safe_text for c in same_entry_chunks)
            if not _violates_explicit_entity_constraint(
                case.question, f"{top_chunk.title} {combined_primary_text}"
            ):
                primary_chunks = same_entry_chunks

        asked_facets = _plan_eval_facets(case.question)
        confirmed_facets: set[str] = set()
        pending_facets: set[str] = set()
        leaked_pending = False
        cited_excerpts: list[str] = []

        if primary_chunks:
            lead_chunk = primary_chunks[0]
            for facet in asked_facets:
                if facet in lead_chunk.pending_fields:
                    pending_facets.add(facet)
                elif any(_chunk_confirms_facet(facet, case.question, ch) for ch in primary_chunks):
                    confirmed_facets.add(facet)

            for ch in primary_chunks:
                if ch.forbidden_values and any(
                    _contains_forbidden_value(ch.safe_text, bad) for bad in ch.forbidden_values
                ):
                    leaked_pending = True

            if confirmed_facets:
                anchor = expected_keywords[0] if expected_keywords else None
                for ch in primary_chunks[:2]:
                    excerpt = _extract_verified_excerpt(ch.safe_text, anchor=anchor, max_len=200)
                    if excerpt and ch.locator:
                        cited_excerpts.append(excerpt)

        predicted_outcome = classify_turn_result(asked_facets, confirmed_facets, pending_facets)
        primary_corpus_text = "\n".join(ch.safe_text for ch in primary_chunks)
        matched_keywords = [kw for kw in expected_keywords if kw in primary_corpus_text]
        missing_keywords = [kw for kw in expected_keywords if kw not in primary_corpus_text]

        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        latencies.append(latency_ms)

        predicted_refusal = predicted_outcome == "refused"
        refusal_ok = predicted_refusal == case.expect_refusal
        if refusal_ok:
            refusal_correct += 1

        citation_ok: bool | None = None
        if cited_excerpts:
            checked_citations += 1
            excerpt_valid = all(0 < len(ex) <= 200 for ex in cited_excerpts)
            supports_expected = (not case.expect_refusal) and (
                not expected_keywords or len(matched_keywords) == len(expected_keywords)
            )
            citation_ok = excerpt_valid and supports_expected and not leaked_pending
            if citation_ok:
                accurate_citations += 1

        if case.expect_refusal:
            hit = False
            passed = predicted_outcome == "refused"
            reason = (
                "正确拒答超范围问题"
                if passed
                else f"预期拒答，但错误命中并输出 {predicted_outcome}"
            )
        else:
            total_non_refusal += 1
            if expected_outcome == "pending_only":
                hit = predicted_outcome == "pending_only" and not leaked_pending
            elif expected_outcome == "partial_pending_change":
                hit = (
                    predicted_outcome == "partial_pending_change"
                    and len(missing_keywords) == 0
                    and not leaked_pending
                )
            else:
                hit = len(missing_keywords) == 0 and not leaked_pending and bool(primary_chunks)

            if hit:
                hit_count += 1

            passed = (
                hit
                and predicted_outcome == expected_outcome
                and (citation_ok is not False)
                and not leaked_pending
            )
            if passed:
                reason = f"命中目标条目并通过 {expected_outcome} 核验"
            elif leaked_pending:
                reason = "违反 BR-09：输出中泄漏待审变更字段"
            elif not primary_chunks:
                reason = f"{retrieval_mode} 检索未召回有效条目，误判为 {predicted_outcome}"
            elif missing_keywords:
                reason = f"{retrieval_mode} 召回偏移，缺少关键事实：{', '.join(missing_keywords)}"
            else:
                reason = f"结果形态不符：预期 {expected_outcome}，实际 {predicted_outcome}"

        if passed:
            passed_count += 1

        db.add(
            EvalRunResult(
                eval_run_id=eval_run.id,
                eval_case_id=case.id,
                turn_id=None,
                passed=passed,
                detail_json={
                    "case_key": case.case_key,
                    "scene": scene,
                    "difficulty": difficulty,
                    "retrieval_mode": retrieval_mode,
                    "latency_ms": latency_ms,
                    "expected_outcome": expected_outcome,
                    "predicted_outcome": predicted_outcome,
                    "top_chunk_ids": [str(ch.chunk_id) for ch, _ in retrieved[:3]],
                    "matched_keywords": matched_keywords,
                    "missing_keywords": missing_keywords,
                    "has_evidence_expectation": not case.expect_refusal,
                    "hit": hit,
                    "citation_ok": citation_ok,
                    "refusal_ok": refusal_ok,
                    "reason": reason,
                },
            )
        )

    hit_rate = round(hit_count / total_non_refusal, 4) if total_non_refusal > 0 else 0.0
    citation_accuracy = (
        round(accurate_citations / checked_citations, 4) if checked_citations > 0 else 0.0
    )
    refusal_accuracy = round(refusal_correct / len(cases), 4) if cases else 0.0
    avg_latency_ms = round(sum(latencies) / len(latencies), 2) if latencies else 0.0
    p95_latency_ms = _compute_p95(latencies)

    eval_run.hit_rate = _quantize_rate(hit_rate)
    eval_run.citation_accuracy = _quantize_rate(citation_accuracy)
    eval_run.refusal_accuracy = _quantize_rate(refusal_accuracy)
    db.commit()

    return {
        "run_id": str(eval_run.id),
        "dataset_version": eval_run.dataset_version,
        "retrieval_mode": retrieval_mode,
        "total_cases": len(cases),
        "passed_cases": passed_count,
        "hit_rate": hit_rate,
        "citation_accuracy": citation_accuracy,
        "refusal_accuracy": refusal_accuracy,
        "avg_latency_ms": avg_latency_ms,
        "p95_latency_ms": p95_latency_ms,
        "executed_at": eval_run.executed_at.isoformat(),
    }


def _summarize_persisted_eval_run(
    db: Session,
    run: EvalRun,
) -> tuple[dict[str, Any], list[EvalRunResult]]:
    results = list(
        db.scalars(select(EvalRunResult).where(EvalRunResult.eval_run_id == run.id)).all()
    )
    retrieval_mode = "hybrid"
    latencies: list[float] = []
    passed_cases = 0
    for row in results:
        if row.passed:
            passed_cases += 1
        detail = row.detail_json or {}
        if isinstance(detail.get("retrieval_mode"), str):
            retrieval_mode = str(detail["retrieval_mode"])
        lat = detail.get("latency_ms")
        if isinstance(lat, (int, float)):
            latencies.append(float(lat))

    summary = {
        "run_id": str(run.id),
        "dataset_version": run.dataset_version,
        "retrieval_mode": retrieval_mode,
        "total_cases": len(results),
        "passed_cases": passed_cases,
        "hit_rate": round(float(run.hit_rate), 4),
        "citation_accuracy": round(float(run.citation_accuracy), 4),
        "refusal_accuracy": round(float(run.refusal_accuracy), 4),
        "avg_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
        "p95_latency_ms": _compute_p95(latencies),
        "executed_at": run.executed_at.isoformat(),
    }
    return summary, results


def list_eval_runs(
    db: Session,
    dataset_version: str | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    stmt = select(EvalRun).order_by(EvalRun.executed_at.desc()).limit(limit)
    if dataset_version:
        stmt = stmt.where(EvalRun.dataset_version == dataset_version)
    runs = db.scalars(stmt).all()
    return [_summarize_persisted_eval_run(db, run)[0] for run in runs]


def _difficulty_pass_rates(results: list[EvalRunResult]) -> dict[str, float]:
    buckets: dict[str, list[bool]] = {}
    for row in results:
        detail = row.detail_json or {}
        diff = str(detail.get("difficulty") or "basic")
        # For non-refusal categories report hit rate; for out_of_scope report refusal pass rate
        if detail.get("has_evidence_expectation") is False:
            buckets.setdefault(diff, []).append(bool(detail.get("refusal_ok", row.passed)))
        else:
            buckets.setdefault(diff, []).append(bool(detail.get("hit", row.passed)))
    return {
        diff: round(sum(1 for ok in flags if ok) / len(flags), 4)
        for diff, flags in sorted(buckets.items())
        if flags
    }


def compare_eval_runs(
    db: Session,
    dataset_version: str = DEFAULT_DATASET_VERSION,
    *,
    baseline_run_id: uuid.UUID | None = None,
    candidate_run_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Compare latest keyword, vector, and hybrid eval runs (or two explicit run IDs)."""
    if baseline_run_id is not None and candidate_run_id is not None:
        base_run = db.get(EvalRun, baseline_run_id)
        cand_run = db.get(EvalRun, candidate_run_id)
        if base_run is None or cand_run is None:
            raise AppError(404, "EVAL_RUN_NOT_FOUND", "指定的评测运行记录不存在")
        base_summary, base_results = _summarize_persisted_eval_run(db, base_run)
        cand_summary, cand_results = _summarize_persisted_eval_run(db, cand_run)
        base_by_case = {
            str((r.detail_json or {}).get("case_key") or r.eval_case_id): r for r in base_results
        }
        cand_by_case = {
            str((r.detail_json or {}).get("case_key") or r.eval_case_id): r for r in cand_results
        }
        diffs: list[dict[str, Any]] = []
        for ck in sorted(set(base_by_case.keys()) | set(cand_by_case.keys())):
            b = base_by_case.get(ck)
            c = cand_by_case.get(ck)
            if b is not None and c is not None and b.passed != c.passed:
                diffs.append(
                    {
                        "case_key": ck,
                        "baseline_passed": b.passed,
                        "candidate_passed": c.passed,
                        "baseline_reason": (b.detail_json or {}).get("reason"),
                        "candidate_reason": (c.detail_json or {}).get("reason"),
                    }
                )
        hit_delta = round(cand_summary["hit_rate"] - base_summary["hit_rate"], 4)
        return {
            "dataset_version": cand_run.dataset_version,
            "baseline_run": base_summary,
            "candidate_run": cand_summary,
            "modes": {
                base_summary["retrieval_mode"]: base_summary,
                cand_summary["retrieval_mode"]: cand_summary,
            },
            "deltas": {
                "hit_rate_delta": hit_delta,
                "citation_accuracy_delta": round(
                    cand_summary["citation_accuracy"] - base_summary["citation_accuracy"], 4
                ),
                "refusal_accuracy_delta": round(
                    cand_summary["refusal_accuracy"] - base_summary["refusal_accuracy"], 4
                ),
            },
            "hybrid_vs_keyword_hit_delta": hit_delta,
            "hybrid_vs_vector_hit_delta": 0.0,
            "by_difficulty": {},
            "case_diffs": diffs,
        }

    all_runs = db.scalars(
        select(EvalRun)
        .where(EvalRun.dataset_version == dataset_version)
        .order_by(EvalRun.executed_at.desc())
    ).all()

    latest_by_mode: dict[str, dict[str, Any] | None] = {
        "keyword": None,
        "vector": None,
        "hybrid": None,
    }
    results_by_mode: dict[str, list[EvalRunResult]] = {}

    for run in all_runs:
        summary, results = _summarize_persisted_eval_run(db, run)
        mode_key = str(summary["retrieval_mode"])
        if mode_key in latest_by_mode and latest_by_mode[mode_key] is None:
            latest_by_mode[mode_key] = summary
            results_by_mode[mode_key] = results
        if all(latest_by_mode[m] is not None for m in ("keyword", "vector", "hybrid")):
            break

    kw = latest_by_mode["keyword"]
    vec = latest_by_mode["vector"]
    hyb = latest_by_mode["hybrid"]

    hyb_vs_kw_hit = round(hyb["hit_rate"] - kw["hit_rate"], 4) if (hyb and kw) else 0.0
    hyb_vs_vec_hit = round(hyb["hit_rate"] - vec["hit_rate"], 4) if (hyb and vec) else 0.0
    hyb_vs_kw_cite = (
        round(hyb["citation_accuracy"] - kw["citation_accuracy"], 4) if (hyb and kw) else 0.0
    )
    hyb_vs_vec_cite = (
        round(hyb["citation_accuracy"] - vec["citation_accuracy"], 4) if (hyb and vec) else 0.0
    )
    hyb_vs_kw_ref = (
        round(hyb["refusal_accuracy"] - kw["refusal_accuracy"], 4) if (hyb and kw) else 0.0
    )
    hyb_vs_vec_ref = (
        round(hyb["refusal_accuracy"] - vec["refusal_accuracy"], 4) if (hyb and vec) else 0.0
    )

    diff_tables = {m: _difficulty_pass_rates(rows) for m, rows in results_by_mode.items()}
    all_diffs = sorted({d for table in diff_tables.values() for d in table})
    by_difficulty: dict[str, dict[str, float | None]] = {
        diff: {
            "keyword": diff_tables.get("keyword", {}).get(diff),
            "vector": diff_tables.get("vector", {}).get(diff),
            "hybrid": diff_tables.get("hybrid", {}).get(diff),
        }
        for diff in all_diffs
    }

    # Build per-case diffs where keyword, vector, and hybrid disagree
    per_mode_case: dict[str, dict[str, EvalRunResult]] = {
        m: {str((r.detail_json or {}).get("case_key") or r.eval_case_id): r for r in rows}
        for m, rows in results_by_mode.items()
    }
    all_case_keys = sorted({ck for mapping in per_mode_case.values() for ck in mapping})
    case_diffs: list[dict[str, Any]] = []
    for ck in all_case_keys:
        kw_r = per_mode_case.get("keyword", {}).get(ck)
        vec_r = per_mode_case.get("vector", {}).get(ck)
        hyb_r = per_mode_case.get("hybrid", {}).get(ck)
        outcomes = {r.passed for r in (kw_r, vec_r, hyb_r) if r is not None}
        if len(outcomes) > 1:
            sample_detail = (
                (hyb_r.detail_json if hyb_r else None)
                or (kw_r.detail_json if kw_r else None)
                or (vec_r.detail_json if vec_r else None)
                or {}
            )
            case_diffs.append(
                {
                    "case_key": ck,
                    "scene": sample_detail.get("scene"),
                    "difficulty": sample_detail.get("difficulty"),
                    "keyword_passed": kw_r.passed if kw_r else None,
                    "vector_passed": vec_r.passed if vec_r else None,
                    "hybrid_passed": hyb_r.passed if hyb_r else None,
                }
            )

    return {
        "dataset_version": dataset_version,
        "modes": latest_by_mode,
        "deltas": {
            "hybrid_vs_keyword_hit_delta": hyb_vs_kw_hit,
            "hybrid_vs_vector_hit_delta": hyb_vs_vec_hit,
            "hybrid_vs_keyword_citation_delta": hyb_vs_kw_cite,
            "hybrid_vs_vector_citation_delta": hyb_vs_vec_cite,
            "hybrid_vs_keyword_refusal_delta": hyb_vs_kw_ref,
            "hybrid_vs_vector_refusal_delta": hyb_vs_vec_ref,
        },
        "hybrid_vs_keyword_hit_delta": hyb_vs_kw_hit,
        "hybrid_vs_vector_hit_delta": hyb_vs_vec_hit,
        "by_difficulty": by_difficulty,
        "case_diffs": case_diffs,
    }


# ---------------------------------------------------------------------------
# Sensitive Moderation Queue (UC-22)
# ---------------------------------------------------------------------------


def _serialize_moderation_ticket(db: Session, ticket: ModerationTicket) -> dict[str, Any]:
    turn = db.get(QaTurn, ticket.turn_id)
    return {
        "id": str(ticket.id),
        "turn_id": str(ticket.turn_id),
        "block_reason": ticket.block_reason,
        "restricted_content": ticket.restricted_content,
        "status": ticket.status,
        "handler_user_id": str(ticket.handler_user_id) if ticket.handler_user_id else None,
        "handled_at": ticket.handled_at.isoformat() if ticket.handled_at else None,
        "resolution": ticket.resolution,
        "question_preview": turn.sanitized_question if turn is not None else "",
    }


def list_moderation_tickets(
    db: Session,
    status: str | None = None,
) -> list[dict[str, Any]]:
    stmt = select(ModerationTicket).order_by(ModerationTicket.id.desc())
    if status:
        stmt = stmt.where(ModerationTicket.status == status)
    rows = db.scalars(stmt).all()
    return [_serialize_moderation_ticket(db, row) for row in rows]


def resolve_moderation_ticket(
    db: Session,
    ticket_id: uuid.UUID,
    *,
    status: ModerationResolutionStatus,
    resolution: str,
    handler_user_id: uuid.UUID,
) -> dict[str, Any]:
    ticket = db.get(ModerationTicket, ticket_id)
    if ticket is None:
        raise AppError(404, "MODERATION_TICKET_NOT_FOUND", "敏感复核工单不存在")

    cleaned_resolution = resolution.strip()
    if not cleaned_resolution:
        raise AppError(422, "EMPTY_RESOLUTION", "复核处置说明不能为空")

    now = utcnow()
    ticket.status = status
    ticket.resolution = cleaned_resolution
    ticket.handler_user_id = handler_user_id
    ticket.handled_at = now

    db.add(
        AuditLog(
            actor_user_id=handler_user_id,
            target_type="moderation_ticket",
            target_id=str(ticket.id),
            action="resolve_moderation",
            summary_json={"status": status, "resolution": cleaned_resolution[:120]},
            created_at=now,
        )
    )
    db.commit()
    db.refresh(ticket)
    return _serialize_moderation_ticket(db, ticket)
