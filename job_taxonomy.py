import re


RECRUITMENT_TYPES = {"intern": "实习", "campus": "校招", "social": "社招"}
JOB_CATEGORIES = ("技术", "产品", "设计", "运营", "市场", "销售与客服", "职能", "其他")
POPULAR_CITIES = ("北京", "上海", "深圳", "杭州", "广州", "成都", "南京", "武汉", "西安", "苏州", "重庆", "合肥", "大连")

MAINLAND_PLACES = frozenset(POPULAR_CITIES) | frozenset("""
天津 河北 山西 内蒙古 辽宁 吉林 黑龙江 江苏 浙江 安徽 福建 江西 山东 河南 湖北 湖南 广东 广西 海南 四川 贵州 云南 西藏 陕西 甘肃 青海 宁夏 新疆
石家庄 唐山 秦皇岛 邯郸 保定 张家口 承德 衡水 廊坊 沧州 邢台 太原 大同 长治 运城 临汾 晋中 呼和浩特 包头 鄂尔多斯 呼伦贝尔
沈阳 大连 鞍山 抚顺 丹东 锦州 营口 盘锦 长春 吉林市 延边 哈尔滨 齐齐哈尔 大庆 牡丹江 佳木斯
无锡 常州 南通 扬州 镇江 泰州 盐城 徐州 连云港 淮安 宿迁 昆山 太仓 常熟 江阴 张家港 宜兴 慈溪 余姚
宁波 温州 嘉兴 绍兴 湖州 金华 义乌 衢州 舟山 台州 丽水 芜湖 马鞍山 蚌埠 阜阳 淮南 安庆 滁州 六安 铜陵 宣城 黄山 池州
福州 厦门 泉州 漳州 莆田 三明 龙岩 宁德 南平 晋江 南昌 赣州 九江 上饶 宜春 景德镇 吉安 抚州 鹰潭 萍乡 新余
济南 青岛 烟台 潍坊 威海 济宁 泰安 临沂 德州 淄博 枣庄 东营 菏泽 聊城 滨州 日照 郑州 洛阳 开封 新乡 许昌 焦作 平顶山 南阳 商丘 周口 安阳 驻马店 濮阳 信阳
宜昌 襄阳 黄石 十堰 荆州 荆门 孝感 鄂州 咸宁 随州 恩施 长沙 株洲 湘潭 衡阳 益阳 岳阳 常德 郴州 邵阳 张家界 娄底 湘西 永州 怀化
佛山 东莞 珠海 中山 惠州 江门 肇庆 湛江 茂名 汕头 揭阳 潮州 清远 韶关 河源 阳江 梅州 汕尾 云浮 南宁 桂林 柳州 梧州 北海 玉林 百色 钦州 防城港 贵港
海口 三亚 儋州 琼海 文昌 绵阳 德阳 宜宾 泸州 自贡 南充 乐山 眉山 遂宁 广元 达州 雅安 凉山 阿坝 甘孜 内江 资阳 广安
贵阳 遵义 六盘水 安顺 铜仁 黔东南 黔南 昆明 曲靖 玉溪 大理 丽江 保山 普洱 红河 楚雄 西双版纳 拉萨 咸阳 宝鸡 渭南 延安 汉中 榆林 安康 铜川 商洛
兰州 天水 酒泉 嘉峪关 张掖 西宁 银川 石嘴山 固原 乌鲁木齐 克拉玛依 伊犁 喀什 和田 阿克苏 昌吉 哈密 石河子 博乐 库尔勒 奎屯
雄安 两江新区 滨海新区 浦东新区 西咸新区 苏州工业园区 京津冀 珠三角 长三角 澄迈 来宾 德宏 黄冈
""".split())

PLACE_ALIASES = {
    "横琴粤澳深度合作区": "珠海",
    "海淀区": "北京",
    "安吉县": "湖州",
    "西双版纳傣族自治州": "西双版纳",
    "大理白族自治州": "大理",
    "德宏傣族景颇族自治州": "德宏",
}
PLACE_AT_START = re.compile(
    r"^(?:中国大陆|中国)?\s*(" + "|".join(map(re.escape, sorted(MAINLAND_PLACES, key=len, reverse=True)))
    + r")(?=$|市|省|县|盟|地区|自治州|自治区|壮族自治区|回族自治区|维吾尔自治区|\s|[（(·-])"
)
CITY_SEPARATOR = re.compile(r"[、，,；;|/／\s]+")
INTERN_TITLE = re.compile(r"实习|\bintern(?:ship|s)?\b", re.I)
CAMPUS_TITLE = re.compile(r"校招|校园招聘|应届生|\d{2,4}届|\b(?:fresh\s+)?graduate\b|\bearly\s+careers\b", re.I)

TECHNICAL = re.compile(
    r"研发|开发|算法|软件|测试|运维|客户端|前端|后端|全栈|嵌入式|机器学习|深度学习|大模型|"
    r"数据(?:工程|科学|分析|平台)|系统架构|数据库|网络安全|信息安全|计算机视觉|图形引擎|技术支持|"
    r"硬件|芯片|仿真|机器人|自动驾驶|编程|工业工程|工程师|\b(?:sre|devops|developer|software|engineering|engineer|backend|frontend|full[ -]?stack|data scientist)\b",
    re.I,
)
CATEGORY_RULES = (
    ("技术", re.compile(r"技术|研发|工程|数据科学|信息安全|程序|\br&d\b|engineering|technology|technical", re.I)),
    ("产品", re.compile(r"产品|\bproduct\b", re.I)),
    ("设计", re.compile(r"设计|视觉|\bdesign\b", re.I)),
    ("运营", re.compile(r"运营|\boperations?\b", re.I)),
    ("市场", re.compile(r"市场|营销|公关|品牌|marketing|\bPR\b", re.I)),
    ("销售与客服", re.compile(r"销售|客服|客户服务|客户成功|商务拓展|政企|sales|customer (?:service|success)", re.I)),
    ("职能", re.compile(r"职能|财务|法务|审计|风控|人力|人事|招聘|行政|合规|供应链|采购|finance|legal|\bHR\b", re.I)),
)
TITLE_OVERRIDES = (
    ("职能", re.compile(r"(?a:\b(?:HRBP|HR business partner)\b)|人力资源业务伙伴", re.I)),
    ("运营", re.compile(r"\boperations?\b|运营", re.I)),
    ("产品", re.compile(r"产品(?:经理|策划|专员|助理|实习)|product\s+(?:manager|owner)", re.I)),
    ("设计", re.compile(r"(?:UI|UX|交互|体验|平面|品牌|视觉|美术)设计|设计师|\bdesigner\b", re.I)),
    ("销售与客服", re.compile(r"销售|客服|客户成功|customer success|sales representative", re.I)),
)


def mainland_locations(city):
    """Keep the Mainland locations in a possibly mixed list of official job locations."""
    locations = []
    for part in CITY_SEPARATOR.split(city or ""):
        location = part.strip(" \t\u3000-·")
        match = PLACE_AT_START.match(location)
        name = PLACE_ALIASES.get(location) or (match[1] if match else "")
        if name and name not in locations:
            locations.append(name)
    return "、".join(locations)


def classify_recruitment(title, channel):
    if INTERN_TITLE.search(title):
        return "intern"
    if CAMPUS_TITLE.search(title):
        return "campus"
    return channel


def classify_category(title, official_category=""):
    for category, pattern in TITLE_OVERRIDES:
        if pattern.search(title):
            return category
    if TECHNICAL.search(title):
        return "技术"
    for category, pattern in CATEGORY_RULES:
        if pattern.search(official_category):
            return category
    for category, pattern in CATEGORY_RULES[1:]:
        if pattern.search(title):
            return category
    return "其他"
