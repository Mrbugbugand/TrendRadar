#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""今日头条热榜 -> 微头条选题过滤报告。

用法：
    python scripts/micro_toutiao_filter.py
    python scripts/micro_toutiao_filter.py --output micro_toutiao/2026-12-22.md
    python scripts/micro_toutiao_filter.py --input toutiao.json --format json
    python scripts/micro_toutiao_filter.py --help

过滤顺序：
    1. 红线规则      -> "blocked"  （❌ 敏感，不建议写）
    2. 高风险规则    -> "review"   （⚠️ 需核实）
    3. 安全主题规则  -> "safe"     （✅ 可写）
    4. 未命中任何规则 -> "review"  （默认人工确认）

说明：
    - 本脚本只做选题初筛，不能替代人工核实。
    - 热榜标题只作为选题线索，不要直接复制为微头条正文。
    - 只使用 Python 标准库，GitHub Actions 中无需 pip install。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

API_URL = "https://newsnow.busiyi.world/api/s?id=toutiao&latest"
CN_TZ = timezone(timedelta(hours=8))

# ---------------------------------------------------------------------------
# 规则配置
# 每一项格式：
#   BLOCK_RULES:  (原因, [关键词, ...])
#   REVIEW_RULES: (原因, [关键词, ...], 建议角度)
#   SAFE_RULES:   (类型, [关键词, ...], 建议角度)
# 关键词按“包含”匹配，英文不区分大小写。
# 你可以直接在这里增删关键词，改完提交即可。
# ---------------------------------------------------------------------------

BLOCK_RULES: List[Tuple[str, List[str]]] = [
    (
        "政治/时政",
        [
            "习近平", "总书记", "政治局", "中央纪委", "中纪委", "国家监委",
            "国务院", "全国人大", "全国政协", "两会", "党中央", "中央办公厅",
            "外交部", "国防部", "国台办", "中联部", "新闻发言人", "中方回应",
            "中方敦促", "中方坚决", "官员", "副部", "正部", "部长", "省长",
            "市长", "市委书记", "县委书记", "落马", "被查", "双开", "开除党籍",
            "问责", "任免", "审查调查", "拜登", "特朗普", "普京", "泽连斯基",
            "马克龙", "朔尔茨", "石破茂", "总统", "首相", "总理", "国王",
            "大选", "就职", "白宫", "克里姆林宫", "唐宁街", "军演", "军队",
            "导弹", "核武", "核试验", "战争", "开战", "停火", "军事", "国防",
            "制裁", "峰会", "G20", "G7", "北约", "联合国", "安理会", "签证",
            "外交", "两岸", "台独", "港独", "疆独", "藏独", "靖国神社", "安倍",
        ],
    ),
    (
        "重大事故/灾难",
        [
            "爆炸", "火灾", "着火", "事故", "坍塌", "垮塌", "地震", "洪水",
            "台风", "泥石流", "山体滑坡", "遇难", "死亡", "身亡", "溺亡",
            "坠亡", "失联", "伤亡", "烧伤", "中毒", "疫情", "传染病", "矿难",
            "车祸", "溺水", "坠楼", "踩踏",
        ],
    ),
    (
        "暴力/违法犯罪",
        [
            "杀人", "行凶", "持刀", "砍人", "枪击", "强奸", "性侵", "猥亵",
            "拐卖", "绑架", "抢劫", "诈骗", "贩毒", "毒品", "赌博", "洗钱",
            "黑社会", "判刑", "获刑", "死刑", "无期", "逮捕", "刑拘", "拘留",
            "起诉", "审判", "法院", "检察院", "警方通报", "立案", "维权",
            "强拆", "游行", "抗议", "骚乱", "暴恐", "恐怖袭击", "人肉",
            "网暴", "霸凌",
        ],
    ),
    (
        "民族宗教/领土主权",
        [
            "新疆", "西藏", "台湾", "台南", "南海", "藏南", "钓鱼岛",
            "靖国神社", "安倍", "达赖", "疆独", "藏独", "港独", "台独",
            "民族政策", "民族问题", "民族矛盾", "少数民族", "维吾尔", "藏族",
            "回族", "宗教", "清真", "穆斯林", "基督教", "佛教", "活佛",
        ],
    ),
    (
        "未成年人/隐私",
        [
            "未成年", "小学生", "中学生", "幼儿园", "幼儿", "留守儿童",
            "隐私", "人肉", "住址", "身份证", "手机号", "裸照", "不雅视频",
            "偷拍",
        ],
    ),
    (
        "国际冲突/敏感外交",
        [
            "俄罗斯", "乌克兰", "伊朗", "以色列", "巴勒斯坦", "加沙",
            "哈马斯", "叙利亚", "朝鲜", "金正恩", "欧盟", "中东", "中美",
            "中日", "中俄", "中欧", "俄乌", "巴以", "暗杀", "空袭", "袭击",
            "边境冲突", "南海局势", "台海",
        ],
    ),
]

REVIEW_RULES: List[Tuple[str, List[str], str]] = [
    (
        "医疗健康建议有专业门槛",
        [
            "医生", "专家", "医院", "治疗", "疗效", "偏方", "养生", "进补",
            "药品", "用药", "副作用", "病", "癌", "疫苗", "体检", "中医",
            "食疗", "排毒", "免疫", "感染", "流感",
        ],
        "只分享个人生活方式，不做诊断、不推荐药物或偏方、不宣称疗效；引用权威医学机构或署名医生的公开信息。",
    ),
    (
        "婚恋/情感隐私争议，容易涉及当事人隐私",
        [
            "订婚", "新娘", "已婚", "彩礼", "相亲", "婚恋", "出轨", "离婚",
            "家暴", "分手", "恋情",
        ],
        "不评价当事人、不传播隐私；改做婚恋观、防骗常识或沟通经验分享，涉及个案时只用权威媒体已确认的信息。",
    ),
    (
        "涉及法律纠纷/权益争议",
        [
            "版权", "侵权", "律师", "法律", "合同", "纠纷", "赔偿", "起诉",
            "判决", "法拍", "拍卖", "物业费", "欠债", "债务", "背贷", "退费",
            "维权",
        ],
        "只做法律常识科普，引用法条或专业律师的公开解读；不评价个案、不站队、不猜测案情。",
    ),
    (
        "消费/服务争议，需先核实",
        [
            "银行", "点钞机", "消费者", "退款", "收费", "乱收费", "价保",
            "投诉", "售后", "质量", "打车", "乘客", "网约车", "快递", "外卖员",
        ],
        "只写个人消费/出行体验和避坑建议，不点名未核实商家，不作绝对化指控，等待权威调查结果。",
    ),
    (
        "社会/娱乐争议或未证实信息",
        [
            "回应", "喊话", "称", "爆料", "知情人", "网传", "疑似", "传闻",
            "争议", "曝光", "婚恋", "订婚", "新娘", "已婚", "彩礼", "相亲",
            "分手", "出轨", "离婚", "家暴", "互怼", "骂战", "道歉", "辟谣",
            "调查", "通报",
        ],
        "先核实官方或权威媒体来源；不站队、不评判当事人、不做标题党；可改写成个人经验或常识科普。",
    ),
    (
        "财经/政策信息，容易涉及预测或误导",
        [
            "A股", "港股", "美股", "美债", "股市", "大盘", "指数", "科创50",
            "创业板", "涨停", "跌停", "个股", "荐股", "基金", "理财", "房价",
            "楼市", "退市", "股价", "市值", "减持", "IPO", "上市", "油价",
            "金价", "黄金", "美元", "汇率", "养老金", "社保", "医保", "降息",
            "加息", "关税", "GDP", "CPI", "贷款", "房贷", "存款", "保险",
            "债券",
        ],
        "只做个人经验或常识科普：不荐股、不预测涨跌、不承诺收益；涉及油价、养老金等只转述官方公告并标明来源。",
    ),
    (
        "涉及国际/境外话题，容易延伸为政治或外交评论",
        [
            "美国", "日本", "韩国", "印度", "英国", "法国", "德国",
            "香港", "澳门", "海外",
        ],
        "只谈技术、产品、文化或商业现象，不评论政治与外交，不引用无来源的外媒观点。",
    ),
    (
        "体育赛事中的争议话题",
        [
            "裁判", "判罚", "假球", "赌球", "冲突", "退赛", "兴奋剂",
        ],
        "聊比赛过程和体育精神，不攻击球员、裁判和对手，不参与球迷骂战。",
    ),
    (
        "娱乐八卦/隐私话题",
        [
            "绯闻", "恋情", "八卦", "偷拍", "隐私",
        ],
        "只写作品与个人感受，不传播隐私和未证实爆料，配图使用正版图片或官方物料。",
    ),
]

SAFE_RULES: List[Tuple[str, List[str], str]] = [
    (
        "天气出行",
        [
            "气温", "降温", "升温", "寒潮", "冷空气", "天气", "降雨",
            "降雪", "大风", "暴雨", "暴雪", "出行", "高速", "航班", "铁路",
            "保暖", "添衣",
        ],
        "结合气象部门预报，写保暖、通勤、出行安排或个人感受；不夸大预警，不预测极端天气。",
    ),
    (
        "美食消费",
        [
            "饺子", "汤圆", "美食", "年夜饭", "火锅", "小吃", "餐厅",
            "外卖", "奶茶", "咖啡", "零食", "水果", "年货", "特产",
            "下厨", "菜谱", "做法", "羊肉",
        ],
        "从个人口味、家乡做法、下厨经历或消费体验写起；引用数据时标明来源。",
    ),
    (
        "产业观察",
        [
            "摩托", "制造", "工厂", "车间", "工匠", "国货", "出海",
            "产业链", "创业", "小店", "生意", "订单", "农机", "农产品",
            "物流", "港口",
        ],
        "写家乡产业、个人消费体验或创业者故事；数据要能核实，别把个案说成普遍现象。",
    ),
    (
        "科技科普",
        [
            "AI", "人工智能", "大模型", "机器人", "航天", "手机",
            "数码", "电脑", "软件", "芯片", "半导体",
        ],
        "用通俗语言解释技术，结合自己的使用体验；来源要权威，不吹不黑，不预测股价。",
    ),
    (
        "娱乐怀旧",
        [
            "合唱", "歌曲", "音乐", "演唱会", "电影", "电视剧", "综艺",
            "演员", "歌手", "导演", "经典", "怀旧", "春晚", "影视",
            "主题曲", "OST",
        ],
        "写作品带来的回忆、观影/听歌感受，配正版图片或官方海报；不扒隐私、不传绯闻。",
    ),
    (
        "体育",
        [
            "世界杯", "欧洲杯", "亚洲杯", "NBA", "CBA", "中超", "足球",
            "篮球", "乒乓球", "羽毛球", "游泳", "田径", "比赛", "夺冠",
            "球队", "球员", "教练", "奥运", "亚运",
        ],
        "写比赛观感、运动习惯或体育精神；不攻击球员和裁判，不参与骂战。",
    ),
    (
        "职场生活",
        [
            "职场", "上班", "加班", "副业", "存钱", "通勤", "租房",
            "生活", "家庭", "教育", "学习", "考试", "读书", "旅行",
            "旅游", "城市", "穿搭", "收纳", "装修",
        ],
        "从自己的职场、生活、学习经历写起，给具体可操作的经验，少讲大道理。",
    ),
    (
        "节气民俗",
        [
            "冬至", "节气", "民俗", "传统", "过年", "春节", "元宵",
            "端午", "中秋", "清明", "重阳", "腊八", "小年", "除夕",
        ],
        "写家乡习俗、家里怎么过节、记忆中的味道，配自己的照片；不写养生疗效和绝对化禁忌。",
    ),
]

DEFAULT_REVIEW_ANGLE = "先核实来源和事实，再从个人生活经验切入；不确定就不写。"


def _find_keyword(text: str, keywords: Sequence[str]) -> Optional[str]:
    """返回第一个命中的关键词，未命中返回 None。"""
    lowered = text.casefold()
    for keyword in keywords:
        if keyword.casefold() in lowered:
            return keyword
    return None


def classify_title(title: str) -> Dict[str, str]:
    """按 红线 -> 高风险 -> 安全主题 -> 默认人工确认 的顺序分类。"""
    for reason, keywords in BLOCK_RULES:
        hit = _find_keyword(title, keywords)
        if hit:
            return {
                "level": "blocked",
                "label": "❌ 敏感",
                "reason": f"{reason}（命中：{hit}）",
                "angle": "不建议写。若一定要做，请改做与事件无关的生活/科普选题。",
                "matched": hit,
            }

    for reason, keywords, angle in REVIEW_RULES:
        hit = _find_keyword(title, keywords)
        if hit:
            return {
                "level": "review",
                "label": "⚠️ 需核实",
                "reason": f"{reason}（命中：{hit}）",
                "angle": angle,
                "matched": hit,
            }

    for tag, keywords, angle in SAFE_RULES:
        hit = _find_keyword(title, keywords)
        if hit:
            return {
                "level": "safe",
                "label": "✅ 可写",
                "reason": f"命中安全主题：{tag}",
                "angle": angle,
                "matched": hit,
                "tag": tag,
            }

    return {
        "level": "review",
        "label": "⚠️ 需核实",
        "reason": "未匹配安全规则，默认人工确认",
        "angle": DEFAULT_REVIEW_ANGLE,
        "matched": "",
    }


def fetch_live(timeout: float = 15.0, retries: int = 2) -> Dict:
    """从 newsnow 获取今日头条实时热榜。"""
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    last_error: Optional[Exception] = None
    for attempt in range(retries + 1):
        try:
            request = urllib.request.Request(API_URL, headers=headers)
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = response.read().decode("utf-8")
            data = json.loads(payload)
            if not isinstance(data, dict) or "items" not in data:
                raise ValueError("接口返回格式异常：缺少 items")
            if data.get("status") not in ("success", "cache"):
                raise ValueError(f"接口状态异常：{data.get('status')}")
            return data
        except Exception as exc:  # noqa: BLE001 - 网络重试需要捕获所有异常
            last_error = exc
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"获取今日头条热榜失败：{last_error}") from last_error


def load_input(path: str) -> Dict:
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or "items" not in data:
        raise ValueError("输入文件格式异常：需要包含 items 字段")
    return data


def build_report(data: Dict, limit: int = 0) -> Dict:
    raw_items = data.get("items") or []
    if limit and limit > 0:
        raw_items = raw_items[:limit]

    items: List[Dict] = []
    for rank, item in enumerate(raw_items, 1):
        title = str(item.get("title", "")).strip()
        if not title:
            continue
        result = classify_title(title)
        entry = {
            "rank": rank,
            "title": title,
            "url": item.get("url") or item.get("mobileUrl") or "",
            **result,
        }
        items.append(entry)

    counts = {
        "safe": sum(1 for item in items if item["level"] == "safe"),
        "review": sum(1 for item in items if item["level"] == "review"),
        "blocked": sum(1 for item in items if item["level"] == "blocked"),
    }

    updated_time = data.get("updatedTime")
    if isinstance(updated_time, (int, float)):
        fetched_at = datetime.fromtimestamp(updated_time / 1000, tz=CN_TZ).strftime(
            "%Y-%m-%d %H:%M"
        )
    else:
        fetched_at = "未知"

    return {
        "source": "今日头条热榜",
        "fetched_at": fetched_at,
        "generated_at": datetime.now(CN_TZ).strftime("%Y-%m-%d %H:%M"),
        "counts": counts,
        "total": len(items),
        "items": items,
    }


def _escape_table_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ").strip()


def _link(title: str, url: str) -> str:
    safe_title = _escape_table_cell(title)
    if url and url.startswith(("http://", "https://")):
        return f"[{safe_title}]({url})"
    return safe_title


def render_markdown(report: Dict) -> str:
    counts = report["counts"]
    lines: List[str] = []
    lines.append("# 今日头条 · 微头条选题过滤报告")
    lines.append("")
    lines.append(f"- 热榜抓取时间：{report['fetched_at']}（北京时间）")
    lines.append(f"- 报告生成时间：{report['generated_at']}（北京时间）")
    lines.append(f"- 热榜条数：{report['total']}")
    lines.append(
        f"- 统计：✅ 可写 {counts['safe']} 条 / ⚠️ 需核实 {counts['review']} 条 / "
        f"❌ 敏感 {counts['blocked']} 条"
    )
    lines.append("")
    lines.append(
        "> 热榜只作为选题线索，不直接作为微头条正文。"
        "“可写”只代表相对安全，发布前仍需核实事实、图片来源和平台规则。"
    )
    lines.append("")

    sections = [
        ("blocked", "## ❌ 敏感，不建议写", None),
        ("review", "## ⚠️ 需核实，谨慎处理", None),
        ("safe", "## ✅ 可写，优先选题", None),
    ]

    for level, heading, _ in sections:
        subset = [item for item in report["items"] if item["level"] == level]
        lines.append(f"{heading}（{len(subset)}）")
        lines.append("")
        if not subset:
            lines.append("暂无。")
            lines.append("")
            continue

        if level == "blocked":
            lines.append("| 热榜排名 | 标题 | 命中原因 |")
            lines.append("| --- | --- | --- |")
            for item in subset:
                lines.append(
                    f"| {item['rank']} | {_link(item['title'], item['url'])} | "
                    f"{_escape_table_cell(item['reason'])} |"
                )
            lines.append("")
            continue

        for item in subset:
            lines.append(f"### {item['rank']}. {item['title']}")
            if level == "safe":
                lines.append(f"- 类型：{item['tag']}")
            lines.append(f"- 原因：{item['reason']}")
            lines.append(f"- 建议角度：{item['angle']}")
            if item.get("url"):
                lines.append(f"- 原文：{_link('查看热榜条目', item['url'])}")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="抓取今日头条热榜并生成微头条选题过滤报告"
    )
    parser.add_argument(
        "-i", "--input", help="读取本地 newsnow JSON 文件，不联网（用于调试/离线运行）"
    )
    parser.add_argument("-o", "--output", help="输出文件路径；不传则打印到终端")
    parser.add_argument(
        "-f", "--format", choices=("md", "json"), default="md", help="输出格式（默认 md）"
    )
    parser.add_argument(
        "-l", "--limit", type=int, default=0, help="只处理热榜前 N 条，0 表示全部"
    )
    parser.add_argument(
        "--timeout", type=float, default=15.0, help="联网请求超时时间（秒）"
    )
    args = parser.parse_args(argv)

    try:
        data = load_input(args.input) if args.input else fetch_live(timeout=args.timeout)
    except Exception as exc:  # noqa: BLE001
        print(f"错误：{exc}", file=sys.stderr)
        return 1

    report = build_report(data, limit=args.limit)
    if args.format == "json":
        text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    else:
        text = render_markdown(report)

    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(text, encoding="utf-8", newline="\n")
        counts = report["counts"]
        print(
            f"已生成 {output_path}：可写 {counts['safe']} 条，需核实 {counts['review']} 条，"
            f"敏感 {counts['blocked']} 条",
            file=sys.stderr,
        )
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001 - 老版本 Python 可能没有 reconfigure
        pass
    raise SystemExit(main())
