import re
from .rules import terms

FACT_TOKEN = re.compile(
    r"[A-Za-z][A-Za-z0-9+#_-]*(?:[./][A-Za-z0-9+#_-]+)*|\d+(?:[.,]\d+)*(?:\s*[%％])?|"
    r"[一二三四五六七八九十百千万亿]+(?:万|亿|年|个月|次|人|倍|项|天|条)"
)
CLAIM = re.compile(
    r"主导|带领|独立|牵头|首创|从零搭建|显著|大幅|获奖|专利|上线|千万级|百万级|"
    r"提升|降低|减少|节省|获评|增长|负责|设计|部署|测试|管理"
)


def supported_draft(draft, original):
    if (
        not draft
        or len(draft) > min(300, max(45, len(original) * 2))
        or "[已隐藏]" in draft
    ):
        return False
    facts = set(FACT_TOKEN.findall(draft.casefold()))
    source_facts = set(FACT_TOKEN.findall(original.casefold()))
    return (
        facts <= source_facts
        and terms(draft) <= terms(original)
        and set(CLAIM.findall(draft)) <= set(CLAIM.findall(original))
    )
