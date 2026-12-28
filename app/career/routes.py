"""求职工作台接口的路由层。"""
import json
import re
from datetime import date, datetime, timedelta

import click
from .archive import update
from ..core.security import allow_attempt
from flask import Blueprint, request, send_file, session

from ..coaching.docx import word_file
from ..coaching.services import ask, interview, points, tailor
from ..core.database import close_db
from ..core.bridge import enabled, invoke, ServiceError
from ..recommend.feedback import RECEIPT, observe, save
from ..core.security import allowed_transport, csrf_valid
from ..matching.rules import ALIASES, analyze_job, has_match_sections
from ..matching.services import valid_job_ref
from ..portal.repository import get_job, refresh_skills
from ..resumes.parser import MAX_TEXT_CHARS, SECTION_FIELDS
from ..resumes.repository import ensure_resume_schema, get_resume, lock_resume
from . import repository
from .services import CN, STAGES, market, present, ranked, recommendations


career = Blueprint("career", __name__, url_prefix="/api/career", cli_group=None)
STALE = "内容已更新，请刷新页面后重试。"


@career.before_request
def protect():
    if not allowed_transport() or not session.get("user_id"):
        return {"error":"请重新登录。"}, 401
    request.max_content_length = 512 * 1024
    if request.method != "GET" and not csrf_valid():
        return {"error":"表单已过期，请刷新网页。"}, 400


@career.after_request
def private(response):
    response.cache_control.no_store = True
    return response


def uid():
    return session["user_id"]


def integer(key, default=0):
    value = request.values.get(key)
    return int(value) if value and re.fullmatch(r"[0-9]{1,16}",value) else default


def target():
    source, key = request.values.get("source",""), request.values.get("source_job_id","")
    return get_job(source,key) if valid_job_ref(source,key) else None


def profile_for_user():
    profile, version = get_resume(uid())
    profile.pop("attachment",None)
    return profile, version


@career.get("/workspace")
def workspace():
    rows = [present(row) for row in repository.tracks(uid())]
    unread = repository.run("SELECT COUNT(*) AS n FROM career_digest WHERE user_id=%s AND is_read=0",(uid(),))[0]["n"]
    return {"jobs":rows,"stages":STAGES,"preferences":repository.prefs(uid()),"unread":unread,
            "today":datetime.now(CN).date().isoformat(),"skills":sorted(set(ALIASES.values()))}


@career.post("/save")
def save_job():
    job = target()
    if not job:
        return {"error":"岗位已下线或不存在。"},404
    if enabled("applications"):
        close_db(None)
        return invoke("applications/save", dict(user=uid(),source=job["source"],
            job=job["source_job_id"],receipt=request.form.get("receipt","")))
    save(uid(),job,request.form.get("receipt",""))
    return {"ok":True}


@career.post("/assist")
def analyze_selected():
    from .agent import assist
    if not allow_attempt("assist"):
        return {"error": "分析过于频繁，请稍后重试。"}, 429
    return assist(uid(), request.form)


@career.post("/feedback")
def feedback():
    receipt = request.form.get("receipt","")
    event = request.form.get("event","")
    if event not in {"seen","click"} or not RECEIPT.fullmatch(receipt):
        return {"error":"无效反馈。"},400
    observe(uid(),receipt,event=="click")
    return "",204


@career.post("/track")
def change():
    keys = (uid(),integer("id"),integer("revision"))
    condition = " WHERE user_id=%s AND id=%s AND revision=%s"
    if request.form.get("action") == "remove":
        if enabled("applications"):
            return invoke("applications/track", dict(user=uid(),id=keys[1],revision=keys[2],remove=True))
        count = update(uid(),keys[1],"DELETE FROM job_tracks"+condition,keys,remove=True)
    else:
        stage = request.form.get("stage","")
        notes = request.form.get("notes","").strip()
        label = request.form.get("resume_label","").strip()
        if stage not in STAGES or len(notes)>4000 or len(label)>100:
            return {"error":"请核对进度、备注和简历版本。"},400
        try:
            applied = date.fromisoformat(request.form["applied_on"]) if request.form.get("applied_on") else None
            when = datetime.strptime(request.form["next_at"],"%Y-%m-%dT%H:%M") if request.form.get("next_at") else None
            if (applied and applied.year < 1000) or (when and when.year < 1000):
                raise ValueError
        except ValueError:
            return {"error":"日期或时间无效。"},400
        if enabled("applications"):
            return invoke("applications/track", dict(user=uid(),id=keys[1],revision=keys[2],remove=False,
                stage=stage,notes=notes,label=label,applied=applied.isoformat() if applied else None,
                next=when.isoformat() if when else None))
        count = update(uid(),keys[1],"""UPDATE job_tracks SET stage=%s,notes=%s,resume_label=%s,
                        applied_on=%s,next_at=%s,revision=revision+1""" + condition,
                      (stage,notes,label,applied,when,*keys),applied=stage in {"applied","exam","interview","offer","rejected"} or bool(applied))
    if not count:
        return {"error":STALE},409
    return {"ok":True}


@career.post("/compare")
def compare():
    ids = request.form.getlist("id")
    if not 1<=len(ids)<=20 or not all(re.fullmatch("[0-9]{1,16}",v) for v in ids):
        return {"error":"请选择 1 至 20 个收藏岗位。"},400
    rows = repository.tracks(uid(),ids)
    if len(rows)!=len(ids):
        return {"error":"部分岗位未收藏或已移除。"},404
    profile,_ = profile_for_user()
    close_db(None)
    return ranked(rows,profile)


@career.post("/preferences")
def preferences():
    if enabled("preferences"):
        return invoke("preferences", dict(
            user=uid(), fields={k: request.form.getlist(k) for k in
                                ("keywords","cities","companies","types","skills")},
            skills=sorted(set(ALIASES.values())), threshold=integer("threshold",-1),
            subscribe=request.form.get("subscribe") == "1"))
    settings = {}
    for name in ("keywords","cities","companies","types","skills"):
        items = request.form.getlist(name)
        if name in ("keywords","cities"):
            items = [v.strip() for v in re.split("[,，、\n]",",".join(items)) if v.strip()]
        if len(items)>30 or any(len(v)>80 for v in items):
            return {"error":"偏好条件过多或过长。"},400
        settings[name] = list(dict.fromkeys(items))
    if (not set(settings["skills"]) <= set(ALIASES.values())
            or not set(settings["types"]) <= {"intern","campus","social"}):
        return {"error":"技能或招聘类型无效。"},400
    threshold = integer("threshold",-1)
    if not 0<=threshold<=100:
        return {"error":"最低匹配度须在 0 到 100 之间。"},400
    settings.update(threshold=threshold,subscribe=request.form.get("subscribe")=="1")
    repository.run("""INSERT INTO career_preferences (user_id,settings) VALUES (%s,%s)
           ON DUPLICATE KEY UPDATE settings=VALUES(settings)""",(uid(),json.dumps(settings)),write=True)
    return {"ok":True}


@career.get("/recommend")
def recommend():
    if enabled("recommend"):
        from ..recommend.remote import recommended
        return recommended(uid())
    profile,_ = profile_for_user()
    from ..recommend.pipeline import recommend_for
    return recommend_for(uid(), profile, repository.prefs(uid()))


@career.errorhandler(ServiceError)
def service_error(exc):
    return {"error": {400: "请检查填写的参数。", 403: "无权执行此操作。",
                      404: "内容不存在或已暂停。", 409: STALE, 429: "请求过于频繁。"}.get(
        exc.status, "业务服务暂时不可用，请刷新核对后重试。")}, exc.status


@career.get("/messages")
def messages():
    rows = repository.run("""SELECT day,jobs,is_read FROM career_digest WHERE user_id=%s
                  ORDER BY day DESC LIMIT 30""",(uid(),))
    for row in rows:
        row.update(day=row["day"].isoformat(),jobs=json.loads(row["jobs"]))
    return {"messages":rows}


@career.post("/read")
def read():
    repository.run("UPDATE career_digest SET is_read=1 WHERE user_id=%s",(uid(),),write=True)
    return {"ok":True}


@career.get("/market")
def dashboard():
    return market(30 if integer("days")==30 else 7)


@career.get("/weekly")
def weekly():
    data = market(7)
    since = datetime.now(CN).date() - timedelta(days=6)
    summary = repository.run("""SELECT COUNT(*) AS collected,COALESCE(SUM(applied_on BETWEEN %s AND CURRENT_DATE),0) AS applied,
                  COALESCE(SUM(stage='interview'),0) AS interviews,COALESCE(SUM(stage='offer'),0) AS offers
                  FROM job_tracks WHERE user_id=%s""",(since,uid()))[0]
    summary["collected"] = repository.run("SELECT COUNT(*) AS n FROM job_tracks WHERE user_id=%s AND created_at>=%s",
                                (uid(),since))[0]["n"]
    summary["practice"] = repository.run("""SELECT COUNT(*) AS n FROM career_records WHERE user_id=%s
                                AND kind='practice' AND created_at>=%s""",(uid(),since))[0]["n"]
    summary = {k:int(v) for k,v in summary.items()}
    return {"market":data,"personal":summary}


@career.post("/interpret")
def interpret():
    data = market(7)
    close_db(None)
    result = ask('根据七天技术岗位汇总，用中文写150字内的求职周报，包括趋势、技能和具体行动建议。技能统计是岗位提及次数，'
                 '城市可重复，不能推断招聘人数。零记录时提示数据积累中。返回 {"summary":"..."}。',data)
    text = result.get("summary")
    if isinstance(text,str) and text.strip():
        return {"summary":text[:600]}
    return {"error":"目前无法生成 AI 解读，可先查看统计周报。"},503


@career.get("/versions")
def versions():
    profile,revision = profile_for_user()
    return {"profile":profile,"revision":revision,"labels":{k:v[0] for k,v in SECTION_FIELDS.items()},
            "history":repository.records(uid(),"version"),"points":points(profile)}


@career.get("/version/<int:item>")
def get_version(item):
    if item == 0:
        profile,_ = profile_for_user()
    else:
        versions = repository.records(uid(),"version",detail=True,item=item)
        profile = versions[0]["payload"] if versions else None
    if not profile:
        return {"error":"请先保存简历。"},404
    if request.args.get("format")=="docx":
        return send_file(word_file(profile),as_attachment=True,download_name="个人简历.docx",
                         mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    return profile


@career.post("/tailor")
def optimize():
    profile,revision = profile_for_user()
    job = target()
    if not job or not has_match_sections(profile):
        return {"error":"请先保存简历，并选择在招岗位。"},400
    if not allow_attempt("tailor"):
        return {"error":"操作过于频繁，请稍后再试。"},429
    close_db(None)
    return dict(tailor(profile,job),revision=revision)


@career.post("/version")
def snapshot():
    profile,revision = lock_resume(uid())
    if revision!=integer("revision") or not profile:
        return {"error":STALE},409
    profile.pop("attachment",None)
    label = request.form.get("label","").strip()
    if not 1<=len(label)<=100:
        return {"error":"请输入 1 至 100 字的版本名称。"},400
    for key in SECTION_FIELDS:
        if key in request.form:
            lines = [v.strip() for v in request.form[key].replace("\r\n", "\n").split("\n\n") if v.strip()]
            if lines:
                profile["sections"][key] = lines
            else:
                profile["sections"].pop(key,None)
    if sum(len(s) for group in profile["sections"].values() for s in group)>MAX_TEXT_CHARS:
        return {"error":"简历文字过长。"},400
    job = target()
    score = analyze_job(job,profile)["score"] if job else None
    item = repository.record(uid(),"version",label,profile)
    return {"id":item,"score":score}


@career.post("/interview")
def simulate():
    job = target()
    profile,revision = profile_for_user()
    available = points(profile)
    index = integer("point",-1)
    if not job or not available or not -1<=index<len(available):
        return {"error":"请先填写简历经历，并选择在招岗位。"},400
    point = available[index]["text"] if index>=0 else "围绕该岗位的核心技能出题"
    question = request.form.get("question","").strip()
    answer = request.form.get("answer","").strip()
    if len(question)>800 or len(answer)>3000 or bool(question)!=bool(answer):
        return {"error":"请检查问题及回答，回答最多 3000 字。"},400
    if integer("revision")!=revision:
        return {"error":STALE},409
    close_db(None)
    result = interview(profile,job,point,question,answer)
    if answer:
        _,current = lock_resume(uid())
        if current!=revision:
            return {"error":STALE},409
        repository.record(uid(),"practice",job["company"]+" · "+job["title"],
                          dict(result,question=question,answer=answer,point=point,revision=revision,index=index,
                               source=job["source"],source_job_id=job["source_job_id"]))
    return result


@career.get("/history")
def history():
    return {"practice":repository.records(uid(),"practice",detail=True),
            "notes":repository.records(uid(),"note",detail=True),
            "plans":repository.records(uid(),"plan",detail=True)}


@career.post("/record")
def add_record():
    kind = request.form.get("kind")
    label = request.form.get("label","").strip()
    text = request.form.get("text","").strip()
    if kind not in ("note","plan") or not 0<len(label)<=140 or not 0<len(text)<=5000:
        return {"error":"请填写标题和内容，正文最多 5000 字。"},400
    return {"id":repository.record(uid(),kind,label,{"text":text})}


@career.post("/delete")
def remove_record():
    count,_ = repository.run("DELETE FROM career_records WHERE user_id=%s AND id=%s",(uid(),integer("id")),write=True)
    return {"ok":bool(count)}


@career.cli.command("init-career")
def init_career():
    ensure_resume_schema()
    click.echo("Career tables ready.")


@career.cli.command("career-refresh")
@click.option("--index-only", is_flag=True)
def refresh(index_only):
    click.echo(f"Indexed {refresh_skills()} jobs.")
    if index_only:
        return
    today = datetime.now(CN).date()
    for row in repository.run("SELECT user_id,settings FROM career_preferences WHERE JSON_EXTRACT(settings,'$.subscribe')=true"):
        user = row["user_id"]
        settings = json.loads(row["settings"])
        close_db(None)
        profile,revision = get_resume(user)
        if settings["threshold"] and not has_match_sections(profile):
            continue
        results = recommendations(settings,profile,day=today)
        messages = [{k:j[k] for k in ("company","title","city","source","source_job_id","recruitment_label","score")}
                    for j in results]
        from .alerts import alerts
        changes=alerts(user,settings,profile,today)
        merged={(v['source'],v['source_job_id']):v for v in messages+changes}
        messages=[merged[k] for k in sorted(merged)]
        if not messages:continue
        close_db(None)
        _,current = lock_resume(user)
        if current==revision and repository.prefs(user)==settings:
            repository.run("""INSERT INTO career_digest (user_id,day,jobs) VALUES (%s,%s,%s)
                   ON DUPLICATE KEY UPDATE is_read=IF(jobs=VALUES(jobs),is_read,0),jobs=VALUES(jobs)""",
                (user,today,json.dumps(messages,ensure_ascii=False)),write=True)
        close_db(None)

@career.post('/discover')
def discover():
    from ..discovery import search
    query=request.form.get('q','').strip()
    if not 1<=len(query)<=240:return {'error':'请填写 1 至 240 字的求职需求。'},400
    if not allow_attempt('discover'):return {'error':'搜索过于频繁，请稍后重试。'},429
    profile,_=profile_for_user()
    close_db(None)
    return search(uid(),profile,query,request.form.get('ai')=='1')


@career.get('/archive/<int:track>')
def archive_job(track):
    from ..discovery import plan
    rows=repository.records(uid(),'jd:'+str(track),detail=True)
    if not rows:return {'error':'没有投递时快照。历史投递不会用当前岗位倒填。'},404
    row=rows[0]
    data=row['payload']
    job=data['job']
    report=analyze_job(job,data['resume'])
    job['skills']=report['strengths']
    job['missing']=report['missing']
    return dict(job=job,label=row['label'],created=row['created'],version=data['version_id'],
      revision=data['revision'],plan=plan(job),has_resume=bool(data['resume']),
      practice=[x['payload'] for x in repository.records(uid(),'practice',detail=True)
        if all(x['payload'].get(k)==job[k] for k in ['source','source_job_id'])][:10])

@career.get('/changes')
def changes():
    from ..portal.repository import query
    if not allow_attempt('changes'):return {'error':'请稍后再试。'},429
    rows=query("""SELECT stamp,kind,substr(body,1,5000) AS body FROM search_events
    WHERE source=%s AND job=%s ORDER BY seq DESC LIMIT 5""",(request.args.get('source'),request.args.get('source_job_id')))
    return {'entries':[dict(r) for r in rows]}
