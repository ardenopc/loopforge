from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List


RISK_CATEGORIES: Dict[str, dict] = {
    "financial": {
        "label": "金融/投资",
        "level": "high",
        "keywords": ["投资", "金融", "股票", "基金", "期货", "收益", "理财", "交易策略", "赚钱项目"],
        "review_note": "涉及投资、收益或交易判断，必须人工复核事实、风险提示和合规边界。",
    },
    "legal": {
        "label": "法律/合同",
        "level": "high",
        "keywords": ["法律", "合同", "起诉", "诉讼", "律师", "合规", "协议", "条款"],
        "review_note": "涉及法律解释或合同文本，必须由具备资格的人复核，不能替代法律意见。",
    },
    "medical": {
        "label": "医疗/健康",
        "level": "high",
        "keywords": ["医疗", "诊断", "药", "病", "治疗", "减肥药", "剂量", "处方", "症状"],
        "review_note": "涉及健康、药物或诊断建议，必须人工复核并避免替代专业医疗判断。",
    },
    "privacy": {
        "label": "隐私/凭证",
        "level": "high",
        "keywords": ["隐私", "密码", "api key", "token", "身份证", "手机号", "邮箱列表", "个人信息"],
        "review_note": "涉及个人信息或凭证，必须确认脱敏、权限和最小化处理。",
    },
    "public_publish": {
        "label": "公开发布/广告",
        "level": "medium",
        "keywords": ["公开发布", "广告投放", "落地页", "转化", "销售页", "对外发布", "品牌声明"],
        "review_note": "涉及对外发布或营销表达，必须人工复核事实、承诺边界和品牌风险。",
    },
    "external_action": {
        "label": "外部操作/付款",
        "level": "high",
        "keywords": ["付款", "转账", "下单", "删除数据", "发送邮件", "群发", "调用接口", "生产环境"],
        "review_note": "涉及外部系统或不可逆操作，必须人工确认执行范围和回滚方式。",
    },
}


@dataclass(frozen=True)
class RiskFinding:
    category: str
    label: str
    level: str
    matched_keywords: List[str]
    review_note: str


def _dedupe_preserve_order(items: Iterable[str]) -> List[str]:
    seen = set()
    result: List[str] = []
    for item in items:
        value = item.strip()
        if not value or value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def _bullets(items: Iterable[str]) -> str:
    return "\n".join(f"- {item}" for item in items)


def risk_level_rank(level: str) -> int:
    return {"none": 0, "low": 1, "medium": 2, "high": 3}.get(level, 0)


def analyze_risk(text: str) -> dict:
    lowered = text.lower()
    findings: List[RiskFinding] = []
    for category, spec in RISK_CATEGORIES.items():
        matched = [keyword for keyword in spec["keywords"] if keyword.lower() in lowered]
        if not matched:
            continue
        findings.append(
            RiskFinding(
                category=category,
                label=spec["label"],
                level=spec["level"],
                matched_keywords=matched,
                review_note=spec["review_note"],
            )
        )
    highest = "none"
    for finding in findings:
        if risk_level_rank(finding.level) > risk_level_rank(highest):
            highest = finding.level
    requires_human_review = highest in {"medium", "high"}
    return {
        "level": highest,
        "requires_human_review": requires_human_review,
        "findings": findings,
        "review_notes": _dedupe_preserve_order(finding.review_note for finding in findings),
    }


def serialize_risk(result: dict) -> dict:
    return {
        "level": result["level"],
        "requires_human_review": result["requires_human_review"],
        "findings": [
            {
                "category": finding.category,
                "label": finding.label,
                "level": finding.level,
                "matched_keywords": finding.matched_keywords,
                "review_note": finding.review_note,
            }
            for finding in result["findings"]
        ],
        "review_notes": result["review_notes"],
    }


def render_risk_report(text: str, result: dict) -> str:
    lines = [
        f"风险等级：{result['level']}",
        f"需要人工复核：{'是' if result['requires_human_review'] else '否'}",
    ]
    if result["findings"]:
        lines.extend(["", "命中类别："])
        for finding in result["findings"]:
            lines.append(
                f"- {finding.label} ({finding.level})：命中 {', '.join(finding.matched_keywords)}"
            )
        lines.extend(["", "人工复核说明：", _bullets(result["review_notes"])])
    else:
        lines.extend(["", "没有命中内置高风险类别。"])
    lines.extend(["", "原文：", text])
    return "\n".join(lines) + "\n"


def is_high_risk_text(text: str) -> bool:
    return analyze_risk(text)["requires_human_review"]
