import re
from unicodedata import normalize


GROUPS = {
    "skills": ("必需技能", 40),
    "experience": ("相关经历", 30),
    "duties": ("职责对应", 20),
    "bonus": ("加分项", 10),
}
EVIDENCE_SECTIONS = {
    "work": "工作经历", "internships": "实习经历", "projects": "项目经历",
    "skills": "专业技能", "education": "教育经历", "strengths": "个人优势",
}
EXPERIENCE_SECTIONS = {"work", "internships", "projects"}
KEYWORDS = (
    ("Java",), ("Python",), ("Go", "Golang"), ("JavaScript", "JS"), ("TypeScript", "TS"),
    ("C++",), ("C#",), ("Rust",), ("Kotlin",), ("Swift",), ("PHP",), ("Scala",),
    ("SQL",), ("MySQL",), ("PostgreSQL", "Postgres"), ("Redis",), ("MongoDB",),
    ("Elasticsearch",), ("Oracle",), ("ClickHouse",), ("Kafka",), ("RabbitMQ",), ("RocketMQ",),
    ("Spring Boot", "SpringBoot"), ("Spring Cloud", "SpringCloud"), ("Spring",),
    ("Django",), ("Flask",), ("FastAPI",), ("Node.js", "NodeJS"),
    ("Vue", "Vue.js", "Vue3"), ("React", "React.js"), ("Angular",), ("HTML",), ("CSS",),
    ("Docker",), ("Kubernetes", "K8s"), ("Linux",), ("Git",), ("CI/CD",), ("Nginx",),
    ("PyTorch",), ("TensorFlow",), ("Spark",), ("Flink",), ("Hadoop",), ("Hive",),
    ("机器学习",), ("深度学习",), ("大模型", "LLM"), ("RAG",), ("数据分析",), ("数据建模",),
    ("微服务",), ("分布式",), ("接口开发", "API 开发"), ("性能优化",),
    ("故障排查", "问题排查"), ("自动化测试",), ("单元测试",), ("需求分析",), ("高并发",),
    ("Agent", "智能体", "Agents"), ("Prompt", "提示词"), ("MCP",), ("SFT",), ("AIGC",),
    ("多模态",), ("世界模型", "World Model"), ("模型调优", "模型微调", "微调", "Fine-tuning"),
    ("Transformer",), ("CNN",), ("NLP", "自然语言处理"), ("计算机视觉",), ("自动驾驶",),
    ("强化学习",), ("推荐系统",), ("搜索引擎",), ("向量检索",), ("模型训练",), ("模型推理",),
    ("BI",), ("Excel",), ("Tableau",), ("数据可视化", "可视化"), ("数据清洗",), ("数据看板",),
    ("数据仓库", "数仓"), ("A/B 测试", "AB测试", "A/B测试"), ("统计分析",), ("数据处理",),
    ("数据结构",), ("操作系统",), ("计算机网络",), ("面向对象",), ("设计模式",),
    ("Android",), ("iOS",), ("Flutter",), ("TCP",), ("HTTP",), ("网络编程",), ("Shell",),
    ("多线程",), ("并发编程",), ("大数据",), ("云原生",), ("容器化",), ("测试用例",),
    ("缓存穿透",), ("缓存击穿",), ("数据库索引", "建立索引", "添加索引", "索引优化"),
)
ALIASES = {alias.casefold(): names[0] for names in KEYWORDS for alias in names}
TERMS = re.compile(
    r"(?<![a-z0-9])(?:" + "|".join(map(re.escape, sorted(ALIASES, key=len, reverse=True)))
    + r")(?![a-z0-9])", re.IGNORECASE,
)
SPLIT_CLAUSE = re.compile(r"[\n。；;]+|(?<!\d)\.\s+")
BULLET = re.compile(r"^(?:[-•●▪·*]+\s*|\d{1,2}[.、．)）]\s*)")
BONUS = re.compile(r"加分(?:项)?|优先(?:考虑)?|preferred|nice to have|bonus", re.IGNORECASE)
ALTERNATIVE = re.compile(r"\s*(?:或(?:者)?|/|／|\bor\b)\s*", re.IGNORECASE)
DEGREE = re.compile(r"大专|专科|本科|学士|硕士|博士")
DEGREE_LEVEL = {"大专": 1, "专科": 1, "本科": 2, "学士": 2, "硕士": 3, "博士": 4}
QUALIFICATION = re.compile(r"[一二三四五六七八九十\d]+\s*年(?:以上|及以上)?(?:相关|工作|开发|实际)?(?:经验|经历)|"
                           r"[一二三四五六七八九十\d]+\s*年以上|毕业(?:时间|年份|日期)|\d{4}\s*届|"
                           r"每周(?:至少)?(?:到岗|出勤|实习)|实习(?:至少|不少于|时长|期限)|至少(?:连续)?实习")
EXPERIENCE = re.compile(r"经历|经验|实习|参与|负责|独立|项目|experience|worked", re.IGNORECASE)
HEADING = re.compile(r"^(?:任职要求|任职资格|岗位要求|岗位职责|工作职责|基本要求|职位要求|优先条件|加分项|"
                     r"requirements|responsibilities|qualifications|preferred(?: qualifications)?)\s*[:：]?\s*",
                     re.IGNORECASE)
LEADING_VERB = re.compile(r"^(?:负责|熟悉|精通|掌握|了解|具备|拥有|有|参与|能够|协助|进行|至少)+\s*")
NEGATION = re.compile(r"(?:没有|缺乏|尚未|未曾|未做过|不了解|不熟悉|不会|不具备|\bno\b|\bnot\b)", re.IGNORECASE)


def clauses(text):
    return [BULLET.sub("", line.strip()).strip() for line in SPLIT_CLAUSE.split(text or "") if line.strip()]


def terms(text):
    return {ALIASES[match.group().casefold()] for match in TERMS.finditer(normalize("NFKC", text))}


def term_groups(text):
    text = normalize("NFKC", text)
    groups = []
    end = 0
    for match in TERMS.finditer(text):
        name = ALIASES[match.group().casefold()]
        gap = text[end:match.start()]
        either = ALTERNATIVE.fullmatch(gap) or ("任一" in text and gap.strip() in {"、", ","})
        if groups and either:
            groups[-1].add(name)
        else:
            groups.append({name})
        end = match.end()
    return groups


def job_criteria(job):
    criteria = []
    gates = []
    seen = set()
    for key in ("requirements", "responsibilities"):
        bonus_section = False
        for item in clauses(job.get(key)):
            heading = HEADING.match(item)
            if heading:
                bonus_section = bool(BONUS.search(heading.group()))
                item = item[heading.end():].strip()
            if len(item) < 3 or item in seen:
                continue
            seen.add(item)
            preferred = bonus_section or bool(BONUS.search(item))
            identity = re.match(r"^(?:要求|须为|仅限)?在校(?:大学生|学生|生)(?:[，,。]|$)", item)
            if identity and key == "requirements" and not bonus_section:
                gates.append((identity.group().rstrip("，,。"), None))
            degree = DEGREE.search(item)
            qualification = QUALIFICATION.search(item)
            gate = key == "requirements" and (degree or qualification) and (
                not preferred or re.search(r"至少|不少于|要求|及以上|或以上", item)
            )
            if gate:
                needs_manual_check = qualification or re.search(r"仅限|在读|应届|毕业年", item)
                gates.append((item[:240], degree.group() if degree and not needs_manual_check else None))

            groups = term_groups(item)
            if preferred:
                group = "bonus"
            elif key == "responsibilities":
                group = "duties"
            elif not groups or EXPERIENCE.search(item):
                group = "experience"
            else:
                group = "skills"
            if not groups and gate:
                continue
            criteria.append((group, item[:240], groups))
    return criteria[:36], gates[:12]


def resume_evidence(profile):
    sections = profile.get("sections", {})
    return [
        (key, line[:320], terms(line[:320]))
        for key in EVIDENCE_SECTIONS
        for entry in sections.get(key, [])
        for line in clauses(entry)
        if len(line) >= 2 and not NEGATION.search(line)
    ]


def has_match_sections(profile):
    sections = profile.get("sections", {})
    return any(sections.get(key) for key in EVIDENCE_SECTIONS)


def evidence_for(requirement, required_terms, candidates):
    if not required_terms:
        phrase = LEADING_VERB.sub("", requirement).strip(" .,:，：")
        match = next((row for row in candidates if len(phrase) >= 4 and phrase.casefold() in row[1].casefold()), None)
        return (1, [match]) if match else (0, [])

    matched = []
    covered = 0
    for options in required_terms:
        row = next((row for row in candidates if options & row[2]), None)
        if row:
            covered += 1
            if row not in matched:
                matched.append(row)
    return covered / len(required_terms), matched[:3]


def excerpt(row):
    return {"area": EVIDENCE_SECTIONS[row[0]], "text": row[1]}


def score_rows(rows):
    groups = []
    for key, (label, weight) in GROUPS.items():
        results = [row["coverage"] for row in rows if row["group"] == key]
        if results:
            groups.append({"label": label, "weight": weight, "coverage": sum(results) / len(results)})
    total_weight = sum(group["weight"] for group in groups)
    if not total_weight:
        return None, groups
    score = round(sum(group["weight"] * group["coverage"] for group in groups) * 100 / total_weight)
    return score, groups


def gap_prompt(row):
    missing = "、".join(row.get("missing", [])[:3])
    if "group" not in row:
        if "实习" in row["requirement"]:
            return "在求职意向里注明最早到岗日、每周可出勤天数和连续实习月数，逐项核对时间要求。"
        if DEGREE.search(row["requirement"]):
            return "在教育经历中列明学历、专业、在读状态和预计毕业年月，核对岗位限制。"
        return "对照资格条件，在工作或教育经历里写明对应的起止年月。"
    if missing:
        if row["group"] == "skills":
            return f"如果用过{missing}，请写明在哪个项目使用、解决了什么问题，以及如何验证结果。"
        return f"选一段实际使用{missing}的经历，写清你承担的任务、关键做法和可核实的结果。"
    return "选一个能说明这项能力的具体案例，写下当时的任务、你的行动和最终结果。"


def build_suggestions(rows, gates):
    suggestions = []
    for row in sorted(rows, key=lambda item: item["group"] == "bonus"):
        if row["evidence"]:
            source = row["evidence"][0]
            if any(item["original"] == source["text"] for item in suggestions):
                continue
            suggestions.append({"kind": "rewrite", "area": source["area"], "requirement": row["requirement"],
                                "original": source["text"], "draft": "", "question":
                                (f"围绕{'、'.join(row['matched'][:3])}，写出你做的具体操作和验证结果。"
                                 if row["matched"] else "把这段经历放在前面，突出你的职责和项目成果。")})
            if len(suggestions) == 2:
                break

    pending = [row for row in gates if not row["evidence"]]
    pending += sorted((row for row in rows if row["coverage"] < 1),
                      key=lambda item: (-GROUPS[item["group"]][1], item["coverage"]))
    for row in pending[:4 - len(suggestions)]:
        area = "资格核对" if "group" not in row else GROUPS[row["group"]][0]
        suggestions.append({"kind": "question", "area": area, "requirement": row["requirement"],
                            "original": "", "draft": "", "question": gap_prompt(row),
                            "missing": row.get("missing", [])})
    return suggestions


def analyze_job(job, profile, evidence=None):
    criteria, gates = job_criteria(job)
    if evidence is None:
        evidence = resume_evidence(profile)
    rows = []
    for group, item, required_terms in criteria:
        candidates = [row for row in evidence if group not in {"experience", "duties"} or row[0] in EXPERIENCE_SECTIONS]
        coverage, matched = evidence_for(item, required_terms, candidates)
        known = set().union(*(row[2] for row in candidates))
        rows.append({"group": group, "requirement": item, "coverage": coverage,
                     "manual": not required_terms and not matched,
                     "matched": sorted({term for options in required_terms for term in options & known}),
                     "missing": [" 或 ".join(sorted(options)) for options in required_terms if not options & known],
                     "evidence": [excerpt(row) for row in matched]})

    gate_rows = []
    for item, degree in gates:
        proof = None
        if degree:
            proof = next((row for row in evidence if row[0] == "education" and any(
                DEGREE_LEVEL[token.group()] >= DEGREE_LEVEL[degree] for token in DEGREE.finditer(row[1])
            )), None)
        gate_rows.append({"requirement": item, "evidence": [excerpt(proof)] if proof else []})

    scored = [row for row in rows if not row["manual"]]
    score, groups = score_rows(scored) if any(row["group"] != "bonus" for row in scored) else (None, [])
    strengths = list(dict.fromkeys(term for row in scored for term in row["matched"]))
    missing = list(dict.fromkeys(term for row in scored if row["group"] != "bonus" for term in row["missing"]))
    return {"score": score, "groups": groups, "criteria": rows, "gates": gate_rows,
            "strengths": strengths, "missing": missing,
            "suggestions": build_suggestions(scored or rows, gate_rows)}
