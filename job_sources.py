import json
import re
import time
from collections import deque
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from http.cookiejar import CookieJar
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener
from uuid import uuid4

from job_taxonomy import classify_recruitment, mainland_locations


TENCENT = "https://careers.tencent.com"
TENCENT_CAMPUS = "https://join.qq.com"
BAIDU = "https://talent.baidu.com"
BYTEDANCE = "https://jobs.bytedance.com"
BYTEDANCE_SEED_CAREERS = "https://seed.bytedance.com/zh/career"
BYTEDANCE_CAMPUS_SEEDS = (
    "7622248278591359285",  # Seed 多模态算法实习
    "7628600470865348869",  # Commercial AI 大模型实习
    "7694628352997689653",  # 芯片软件研发校招
    "7694631292499593525",  # 存储固件开发校招
    "7708593744442886453",  # 抖音多模态后端实习
    "7707538824640858421",  # 机器人仿真实习
    "7708646033999497477",  # 模型数据工程全栈研发实习
    "7709426690371864885",  # 算力调度研发实习
    "7709427746365753605",  # TikTok 搜索实习
    "7706381878681782581",  # AI Platform 数据与评测实习
)
BYTEDANCE_R_AND_D = "6704215862603155720"
BYTEDANCE_RECRUIT_TYPES = {"101": "social", "201": "campus", "202": "intern", "301": "intern"}
BYTEDANCE_RECOMMENDED_DETAIL_LIMIT = 180
BYTEDANCE_SEED_LINK = re.compile(
    r'href="https?://(?:jobs\.bytedance\.com|job\.toutiao\.com)/'
    r'(?:experienced/position/(\d+)/detail|society/position/detail/(\d+))(?=[?"#])'
)
MEITUAN = "https://job.meituan.com"
DIDI = "https://talent.didiglobal.com"
XIAOHONGSHU = "https://job.xiaohongshu.com"
BILIBILI = "https://jobs.bilibili.com"
NETEASE = "https://hr.163.com"
JD = "https://zhaopin.jd.com"
CHINA_TIME = timezone(timedelta(hours=8))
HTML_MARKUP = re.compile(r"</?(?:br|p|div|li|ul|ol|span|strong|b)(?:\s[^<>]*|\s*/?)>", re.I)
REQUIREMENTS_HEADING = re.compile(
    r"(?m)^[ \t]*(?:[【\[ ]*)"
    r"(?:任职要求|任职资格|职位要求|岗位要求|工作要求|岗位资格|招聘要求|Requirements|Qualifications)"
    r"(?:[】\] ]*)[ \t]*(?:[：:]|(?=\n|$))[ \t]*",
    re.IGNORECASE,
)
RESPONSIBILITIES_HEADING = re.compile(r"^(?:工作职责|岗位职责|职位职责|职位描述)[：:]\s*")


class SourceError(Exception):
    pass


@dataclass(frozen=True)
class Job:
    source: str
    source_job_id: str
    company: str
    title: str
    city: str
    published_at: date | None
    source_updated_at: date | None
    apply_url: str
    responsibilities: str
    requirements: str
    recruitment_type: str = "social"
    job_category: str = ""
    city_cn: str | None = None


class PublicJobsClient:
    def __init__(self, headers=None):
        self.headers = {"User-Agent": "JobListingCollector/1.0", **(headers or {})}
        self.opener = build_opener(HTTPCookieProcessor(CookieJar()))

    def fetch(self, url, *, data=None, form=False):
        headers = self.headers.copy()
        if data is not None:
            if form:
                data = urlencode(data).encode()
                headers["Content-Type"] = "application/x-www-form-urlencoded"
            else:
                data = json.dumps(data).encode()
                headers["Content-Type"] = "application/json"
        request = Request(url, data=data, headers=headers)
        for attempt in range(2):
            time.sleep(0.5)
            try:
                with self.opener.open(request, timeout=20) as response:
                    return response.read().decode("utf-8-sig")
            except HTTPError as error:
                retry_after = error.headers.get("Retry-After", "2")
                if (attempt or error.code not in (429, 502, 503, 504)
                        or not retry_after.isdecimal() or int(retry_after) > 20):
                    raise
                error.close()
                time.sleep(max(2, int(retry_after)))
            except (URLError, TimeoutError, ConnectionError):
                if attempt:
                    raise
                time.sleep(2)

    def json(self, url, *, data=None, form=False):
        response = self.fetch(url, data=data, form=form)
        try:
            return json.loads(response)
        except ValueError as error:
            raise SourceError(f"{url} 返回了非 JSON 响应") from error


class JobTextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in ("br", "li", "p", "div"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("li", "p", "div"):
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)


def clean_text(value):
    text = (value or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if HTML_MARKUP.search(text):
        parser = JobTextParser()
        parser.feed(text)
        parser.close()
        text = re.sub(r"\n{3,}", "\n\n", "".join(parser.parts)).strip()
    return text


def source_date(value):
    if not value:
        return None
    try:
        if isinstance(value, (int, float)) or str(value).isdigit():
            timestamp = float(value)
            if timestamp >= 100_000_000_000:
                timestamp /= 1000
            return datetime.fromtimestamp(timestamp, tz=CHINA_TIME).date()
        value = re.sub(r"年|月|/", "-", str(value)).replace("日", "")
        match = re.match(r"\d{4}-\d{1,2}-\d{1,2}", value)
        return datetime.strptime(match[0], "%Y-%m-%d").date() if match else None
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def split_jd(value):
    text = clean_text(value)
    heading = REQUIREMENTS_HEADING.search(text)
    if heading is None:
        return RESPONSIBILITIES_HEADING.sub("", text), ""
    responsibilities = RESPONSIBILITIES_HEADING.sub("", text[:heading.start()].strip())
    requirements = text[heading.end():].strip()
    return responsibilities, requirements


def paginated_rows(fetch_page, id_field, limit):
    import progress
    cp = progress.current.get() if fetch_page.__name__ != "<lambda>" else None
    seen = cp.seen.copy() if cp else set()
    page = cp.page if cp else 1
    while limit is None or len(seen) < limit:
        rows, total = fetch_page(page)
        if not isinstance(rows, list):
            raise SourceError(f"第 {page} 页缺少有效的职位列表")
        if not rows:
            if len(seen) < total:
                raise SourceError(f"第 {page} 页提前为空，只获取到 {len(seen)}/{total} 条岗位")
            return

        before = len(seen)
        for row in rows:
            if row.get(id_field) in (None, ""):
                continue
            job_id = str(row[id_field])
            if job_id in seen:
                continue
            seen.add(job_id)
            yield row
            if limit is not None and len(seen) >= limit:
                return
        if len(seen) >= total and seen:
            return
        if len(seen) == before:
            raise SourceError(f"第 {page} 页没有新的岗位 ID，分页可能已变更")
        page += 1
        if cp: cp.advance(page,seen)


def tencent_jobs(limit):
    client = PublicJobsClient()

    def tencent_data(endpoint, **params):
        query = urlencode({**params, "language": "zh-cn"})
        result = client.json(f"{TENCENT}/tencentcareer/api/post/{endpoint}?{query}")
        if result.get("Code") != 200 or "Data" not in result:
            raise SourceError(f"腾讯接口 {endpoint} 返回状态 {result.get('Code')}")
        return result["Data"]

    def fetch_page(page):
        data = tencent_data("Query", pageIndex=page, pageSize=20, area="cn", attrId=1)
        return data["Posts"] or [], int(data["Count"])

    for post in paginated_rows(fetch_page, "PostId", limit):
        job_id = str(post["PostId"])
        try:
            detail = tencent_data("ByPostId", postId=job_id)
        except HTTPError as error:
            if error.code != 404:
                raise
            error.close()
            continue
        if detail:
            yield Job(
                "tencent", job_id, "腾讯",
                clean_text(detail.get("RecruitPostName") or post["RecruitPostName"]),
                clean_text(detail.get("LocationName") or post.get("LocationName")),
                None, source_date(detail.get("LastUpdateTime") or post.get("LastUpdateTime")),
                f"{TENCENT}/jobdesc.html?{urlencode({'postId': job_id})}",
                clean_text(detail.get("Responsibility")), clean_text(detail.get("Requirement")),
                job_category=clean_text(detail.get("CategoryName") or post.get("CategoryName")),
            )


def tencent_students(limit, recruitment_type, *, project_ids=None):
    client = PublicJobsClient()
    if project_ids is None:
        project_ids = {"intern": [2, 12, 20], "campus": [1, 14, 16]}[recruitment_type]
    category_names = {2: "技术", 3: "产品", 4: "设计", 5: "市场", 6: "职能", 7: "技术"}

    def fetch_page(page):
        result = client.json(f"{TENCENT_CAMPUS}/api/v1/position/searchPosition", data={
            "pageIndex": page, "pageSize": 20, "workCountryType": 0,
            "projectMappingIdList": project_ids,
        })
        if result.get("status") != 0:
            raise SourceError(f"腾讯校园招聘列表返回状态 {result.get('status')}")
        data = result["data"]
        return data["positionList"] or [], int(data["count"])

    for post in paginated_rows(fetch_page, "postId", limit):
        job_id = str(post["postId"])
        query = urlencode({"postId": job_id})
        result = client.json(f"{TENCENT_CAMPUS}/api/v1/jobDetails/getJobDetailsByPostId?{query}")
        detail = result.get("data") or {}
        cities = "、".join(clean_text(post.get("workCities")).replace("总部", "").split())
        responsibilities = clean_text(detail.get("desc")) or clean_text(detail.get("topicDetail"))
        requirements = clean_text(detail.get("request")) or clean_text(detail.get("topicRequirement"))
        yield Job(
            "tencent", job_id, "腾讯", clean_text(post["positionTitle"]), cities, None, None,
            f"{TENCENT_CAMPUS}/post_detail.html?{urlencode({'postid': job_id})}",
            responsibilities, requirements,
            recruitment_type=recruitment_type,
            job_category=category_names.get(post.get("positionFamily"), ""),
        )


def baidu_jobs(limit, recruitment_type="social"):
    portal_type = {"social": "SOCIAL", "campus": "GRADUATE", "intern": "INTERN"}[recruitment_type]
    landing_page = f"{BAIDU}/jobs/{'social-list' if recruitment_type == 'social' else 'list'}"
    client = PublicJobsClient({"Origin": BAIDU, "Referer": landing_page})
    client.fetch(landing_page)

    def fetch_page(page):
        result = client.json(f"{BAIDU}/httservice/getPostListNew", form=True, data={
            "recruitType": portal_type, "curPage": page, "pageSize": 20,
            "keyWord": "", "projectType": "",
        })
        if result.get("status") != "ok":
            raise SourceError(f"百度职位接口返回 {result.get('message') or result.get('status')}")
        data = result["data"]
        return data["list"] or [], int(data["total"])

    for post in paginated_rows(fetch_page, "postId", limit):
        job_id = str(post["postId"])
        yield Job(
            "baidu", job_id, "百度", clean_text(post["name"]), clean_text(post.get("workPlace")),
            source_date(post.get("publishDate")), source_date(post.get("updateDate")),
            f"{BAIDU}/jobs/detail/{portal_type}/{quote(job_id, safe='')}",
            clean_text(post.get("workContent")), clean_text(post.get("serviceCondition")),
            recruitment_type=recruitment_type, job_category=clean_text(post.get("postType")),
        )


def bytedance_cities(post):
    cities = [post.get("city_info") or {}, *(post.get("city_list") or [])]
    return "、".join(dict.fromkeys(clean_text(city["name"]) for city in cities if city.get("name")))


def bytedance_beijing_rd(post):
    category = post.get("job_category") or {}
    root = category.get("parent") or category
    return (root.get("id") == BYTEDANCE_R_AND_D
            and "北京" in mainland_locations(bytedance_cities(post)).split("、"))


def bytedance_jobs(limit, recruitment_type="social"):
    # The listing endpoint currently returns HTTP 405 in the official portal.
    # Follow the public related positions on the job detail pages to collect a subset.
    social = recruitment_type == "social"
    wanted_types = {recruitment_type} if recruitment_type else {"intern", "campus"}
    channel, portal, portal_type = ("society", "experienced", 2) if social else ("campus", "campus", 3)
    client = PublicJobsClient({
        "Portal-Channel": channel, "Portal-Platform": "pc",
        "Accept-Language": "zh-CN", "website-path": channel,
        "Referer": f"{BYTEDANCE}/{portal}/position",
    })
    if social:
        seed_page = client.fetch(BYTEDANCE_SEED_CAREERS)
        initial_ids = [new_id or old_id for new_id, old_id in BYTEDANCE_SEED_LINK.findall(seed_page)]
        if not initial_ids:
            raise SourceError("字节跳动 Seed 招聘页未返回职位链接")
    else:
        initial_ids = BYTEDANCE_CAMPUS_SEEDS

    queued = set(initial_ids)
    pending = deque(dict.fromkeys(initial_ids))
    remaining = BYTEDANCE_RECOMMENDED_DETAIL_LIMIT
    emitted = 0
    query = urlencode({"portal_type": portal_type, "with_recommend": "true"})
    while pending and remaining and (limit is None or emitted < limit):
        job_id = pending.popleft()
        remaining -= 1
        try:
            result = client.json(f"{BYTEDANCE}/api/v1/job/posts/{job_id}?{query}")
        except HTTPError as error:
            if error.code not in (404, 410):
                raise
            continue
        if result.get("code") != 0:
            raise SourceError(f"字节跳动职位 {job_id} 返回状态 {result.get('code')}")

        data = result.get("data") or {}
        for recommendation in data.get("recommend_job_post_List") or ():
            related_id = str(recommendation.get("id") or "")
            if related_id.isdecimal() and related_id not in queued and bytedance_beijing_rd(recommendation):
                pending.append(related_id)
                queued.add(related_id)

        post = data.get("job_post_detail") or {}
        kind = BYTEDANCE_RECRUIT_TYPES.get((post.get("recruit_type") or {}).get("id"))
        if (post.get("channel_online_status") != 1 or not bytedance_beijing_rd(post)
                or kind not in wanted_types):
            continue
        emitted += 1
        yield Job(
            "bytedance", job_id, "字节跳动", clean_text(post["title"]), bytedance_cities(post),
            source_date(post.get("publish_time")), None, f"{BYTEDANCE}/{portal}/position/{job_id}/detail",
            clean_text(post.get("description")), clean_text(post.get("requirement")),
            recruitment_type=kind, job_category="技术",
        )


def meituan_jobs(limit, recruitment_type="social"):
    client = PublicJobsClient()
    # The public listing groups pages by these two query identifiers.
    user_query_id = uuid4().hex
    request_query_id = f"{int(time.time() * 1000)}{uuid4().int % 100_000_000:08d}"
    channels = {"campus": ("1", ["1", "3", "7"]), "intern": ("2", ["1", "3", "6"])}
    type_names = {"1": "campus", "2": "intern", "3": "social"}
    website = "https://zhaopin.meituan.com"

    def fetch_page(page):
        payload = {
            "page": {"pageSize": 50, "pageNo": page}, "jobShareType": "1",
            "u_query_id": user_query_id, "r_query_id": request_query_id,
        }
        endpoint = f"{MEITUAN}/api/official/mobile/job/getJobList"
        if recruitment_type != "social":
            code, subcodes = channels[recruitment_type]
            endpoint = f"{website}/api/official/job/getJobList"
            payload.update({"keywords": "", "cityList": [], "department": [], "jfJgList": [],
                            "specialCode": [], "jobType": [{"code": code, "subCode": subcodes}]})
        result = client.json(endpoint, data=payload)
        if result.get("status") != 1:
            raise SourceError(f"美团职位接口返回状态 {result.get('status')}")
        data = result["data"]
        rows = data["list"] or []
        pagination = data["page"]
        total = int(pagination["totalCount"])
        if not rows and page > int(pagination["totalPage"]):
            return rows, 0
        return rows, total

    for post in paginated_rows(fetch_page, "jobUnionId", limit):
        job_id = str(post["jobUnionId"])
        cities = "、".join(city["name"] for city in post.get("cityList") or [] if city.get("name"))
        channel = type_names.get(str(post.get("jobType")), recruitment_type)
        query = urlencode({"jobUnionId": job_id, "highlightType": "social" if channel == "social" else "campus"})
        yield Job(
            "meituan", job_id, "美团", clean_text(post["name"]), cities,
            source_date(post.get("firstPostTime")), source_date(post.get("refreshTime")),
            f"{website}/web/position/detail?{query}",
            clean_text(post.get("jobDuty")), clean_text(post.get("jobRequirement")),
            recruitment_type=channel, job_category=clean_text(post.get("jobFamily")),
        )


def didi_jobs(limit):
    client = PublicJobsClient()

    def fetch_page(page):
        query = urlencode({"page": page, "size": 50})
        result = client.json(f"{DIDI}/recruit-portal-service/api/job/front/list?{query}")
        if result["meta"]["code"] != 0:
            raise SourceError(f"滴滴职位接口返回状态 {result['meta']['code']}")
        data = result["data"]
        return data["items"] or [], int(data["total"])

    for post in paginated_rows(fetch_page, "jdId", limit):
        job_id = str(post["jdId"])
        yield Job(
            "didi", job_id, "滴滴", clean_text(post["jobName"]), clean_text(post.get("workArea")),
            None, source_date(post.get("refreshTime")),
            f"{DIDI}/social/jobDetail?{urlencode({'jdId': job_id})}",
            clean_text(post.get("jobDuty")), clean_text(post.get("jobQualification")),
            job_category=clean_text(post.get("jobTypeName")),
        )


def xiaohongshu_jobs(limit, recruitment_type="social"):
    client = PublicJobsClient()

    def fetch_page(page, channel=recruitment_type):
        result = client.json(f"{XIAOHONGSHU}/websiterecruit/position/pageQueryPosition", data={
            "positionName": "", "pageNum": page, "pageSize": 50, "recruitType": channel,
        })
        if result.get("success") is not True:
            raise SourceError(f"小红书职位接口返回状态 {result.get('errorCode')}")
        data = result["data"]
        return data["list"] or [], int(data["total"])

    internship_ids = set()
    if recruitment_type == "campus":
        internship_ids = {
            str(post["positionId"])
            for post in paginated_rows(lambda page: fetch_page(page, "intern"), "positionId", None)
        }
    portal = {"social": "social/position", "intern": "campus/intern/position", "campus": "campus/position"}[recruitment_type]
    for post in paginated_rows(fetch_page, "positionId", limit):
        job_id = str(post["positionId"])
        if job_id in internship_ids:
            continue
        yield Job(
            "xiaohongshu", job_id, "小红书", clean_text(post["positionName"]),
            clean_text(post.get("workplace")), source_date(post.get("publishTime")), None,
            f"{XIAOHONGSHU}/{portal}/{quote(job_id, safe='')}",
            clean_text(post.get("duty")), clean_text(post.get("qualification")),
            recruitment_type=recruitment_type,
            job_category=clean_text(post.get("directionName") or post.get("jobType")),
        )


def bilibili_jobs(limit, recruitment_type="social"):
    client = PublicJobsClient({"X-AppKey": "ops.ehr-api.auth", "X-UserType": "2"})

    def refresh_token():
        result = client.json(f"{BILIBILI}/api/auth/v1/csrf/token")
        if not result.get("data"):
            raise SourceError("哔哩哔哩招聘的匿名会话初始化失败")
        client.headers["X-CSRF"] = result["data"]

    portal = "social" if recruitment_type == "social" else "campus"

    def fetch_page(page):
        channel = "srs" if portal == "social" else "campus"
        path = f"{BILIBILI}/api/{channel}/position/positionList"
        params = {"pageNum": page, "pageSize": 50}
        result = client.json(path, data=params)
        if result.get("code") == -3:
            refresh_token()
            result = client.json(path, data=params)
        if result.get("code") != 0:
            raise SourceError(f"哔哩哔哩职位接口返回状态 {result.get('code')}")
        data = result["data"]
        return data["list"] or [], int(data["total"])

    refresh_token()
    for post in paginated_rows(fetch_page, "id", limit):
        job_id = str(post["id"])
        label = clean_text(post.get("positionTypeName"))
        title = clean_text(post["positionName"])
        channel = classify_recruitment(f"{label} {title}", "social" if portal == "social" else "campus")
        if channel != recruitment_type:
            continue
        responsibilities, requirements = split_jd(post.get("positionDescription"))
        yield Job(
            "bilibili", job_id, "哔哩哔哩", title,
            clean_text(post.get("workLocation")), source_date(post.get("pushTime")), None,
            f"{BILIBILI}/{portal}/positions/{quote(job_id, safe='')}", responsibilities, requirements,
            recruitment_type=channel, job_category=clean_text(post.get("postCodeName")),
        )


def netease_jobs(limit):
    client = PublicJobsClient()

    def fetch_page(page):
        result = client.json(f"{NETEASE}/api/hr163/position/queryPage", data={
            "currentPage": page, "pageSize": 50,
        })
        if str(result.get("code")) != "200":
            raise SourceError(f"网易职位接口返回状态 {result.get('code')}")
        data = result["data"]
        return data["list"] or [], int(data["total"])

    for post in paginated_rows(fetch_page, "id", limit):
        job_id = str(post["id"])
        yield Job(
            "netease", job_id, "网易", clean_text(post["name"]),
            "、".join(post.get("workPlaceNameList") or []), None, source_date(post.get("updateTime")),
            f"{NETEASE}/job-detail.html?{urlencode({'id': job_id})}",
            clean_text(post.get("description")), clean_text(post.get("requirement")),
            job_category=clean_text(post.get("firstPostTypeName")),
        )


def jd_jobs(limit):
    client = PublicJobsClient({"X-Requested-With": "XMLHttpRequest"})
    filters = {"workCityJson": "[]", "jobTypeJson": "[]", "depTypeJson": "[]", "jobSearch": ""}
    total = int(client.fetch(f"{JD}/web/job/job_count", data=filters, form=True))

    def fetch_page(page):
        rows = client.json(f"{JD}/web/job/job_list", data={
            **filters, "pageIndex": page, "pageSize": 50,
        }, form=True)
        return rows, total

    for post in paginated_rows(fetch_page, "requirementId", limit):
        job_id = str(post["requirementId"])
        yield Job(
            "jd", job_id, "京东", clean_text(post.get("positionNameOpen") or post["positionName"]),
            clean_text(post.get("workCity")), source_date(post.get("publishTime")), None,
            f"{JD}/web/job-info-detail?{urlencode({'requementId': job_id})}",
            clean_text(post.get("workContent")), clean_text(post.get("qualification")),
            job_category=clean_text(post.get("jobType")),
        )


def kuaishou_jobs(limit, recruitment_type="campus"):
    """Public campus listings include full-time and conversion internships."""
    client = PublicJobsClient()
    host = "https://campus.kuaishou.cn"

    def fetch_page(page):
        result = client.json(host + "/recruit/campus/e/api/v1/open/positions/simple",
                             data={"pageNum": page, "pageSize": 50})
        if result.get("code") != 0:
            raise SourceError(f"快手校招职位接口返回状态 {result.get('code')}")
        data = result["result"]
        return data["list"] or [], int(data["total"])

    for row in paginated_rows(fetch_page, "id", limit):
        mode = {"intern": "intern", "fulltime": "campus"}.get(row.get("positionNatureCode"))
        if mode != recruitment_type or row.get("ifShowRecruitWebsite") is False:
            continue
        identifier = str(row["id"])
        city = "、".join(clean_text(item.get("name")) for item in row.get("workLocationDicts") or [])
        yield Job(
            "kuaishou", "campus-" + identifier, "快手", clean_text(row["name"]), city,
            source_date(row.get("releaseTime")), source_date(row.get("updateTime")),
            f"{host}/#/campus/job-info/{quote(identifier, safe='')}",
            clean_text(row.get("description")), clean_text(row.get("positionDemand")),
            recruitment_type=mode,
        )


SOURCES = {
    "kuaishou": ("快手", kuaishou_jobs),
    "meituan": ("美团", meituan_jobs),
    "jd": ("京东", jd_jobs),
    "xiaohongshu": ("小红书", xiaohongshu_jobs),
    "didi": ("滴滴", didi_jobs),
    "netease": ("网易", netease_jobs),
    "bilibili": ("哔哩哔哩", bilibili_jobs),
    "baidu": ("百度", baidu_jobs),
    "bytedance": ("字节跳动北京研发", bytedance_jobs),
    "tencent": ("腾讯", tencent_jobs),
}

STUDENT_SOURCES = {
    "kuaishou": kuaishou_jobs,
    "bytedance": bytedance_jobs,
    "baidu": baidu_jobs,
    "xiaohongshu": xiaohongshu_jobs,
    "bilibili": bilibili_jobs,
    "meituan": meituan_jobs,
    "tencent": tencent_students,
}
