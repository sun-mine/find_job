(() => {
"use strict";
const $ = selector => document.querySelector(selector);
const hub = $("#career");
const editor = $("#edit-track");
const names = {smart:"智能求职助手",
    board: "投递工作台", recommend: "为我推荐", calendar: "面试日历", market: "招聘风向标",
    weekly: "求职周报", versions: "简历版本与优化", practice: "AI 模拟面试", history: "面试记录",
    notes: "经验与复盘", plans: "学习计划", inbox: "站内消息", settings: "求职偏好",
};
const groups = [["recommend","smart"],["board","calendar","plans"],["market","weekly"],["practice","history","notes"],["inbox","settings"]];
let state = {jobs:[],stages:{},preferences:{},skills:[]};
let ready = false;
let view, generation = 0, stage = "", days = 7, mistakes = false;
let versionData, practiceData, currentQuestion, optimized, targetKey;
const selected = new Set();
const key = job => JSON.stringify([job.source,job.source_job_id]);
const ref = job => ({source:job.source,source_job_id:job.source_job_id});
const tracked = job => state.jobs.find(t => key(t) === key(job));
const api = "/api/career/";
let toastTimer;
function notify(message) {
    clearTimeout(toastTimer);
    const toast = $("#toast");
    toast.textContent = message;
    toast.hidden = false;
    toastTimer = setTimeout(() => toast.hidden=true,4000);
}

// Only static markup and nested templates are trusted. All data is escaped.
class Markup {
    constructor(value) { this.value = value; }
}
function escape(value) {
    if (value instanceof Markup) return value.value;
    if (Array.isArray(value)) return value.map(escape).join("");
    return String(value ?? "").replace(/[&<>"']/g, char =>
        ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[char]);
}
function html(parts,...data) {
    return new Markup(parts.reduce((out,part,i) => out + part + escape(data[i]),""));
}
function draw(node,markup) {
    node.innerHTML = escape(markup);
    node.querySelectorAll("[data-logo]").forEach(el => markCompany(el,el.dataset.logo));
}
function post(path, fields={}) {
    const body = fields instanceof FormData ? fields : new URLSearchParams();
    if (!(fields instanceof FormData)) {
        for (const [k,v] of Object.entries(fields)) {
            for (const item of Array.isArray(v) ? v : [v]) body.append(k,item);
        }
    }
    body.set("csrf_token",csrfToken);
    return fetchJson(api+path,undefined,{method:"POST",body});
}
const get = path => fetchJson(api+path);
const action = (id,text,style="plain") => html`<button type="button" data-act="${id}" class="${style}">${text}</button>`;
const primary = (id,text) => action(id,text,"button button-primary");
const tags = (items,style="") => html`<div class="job-tags ${style}">${items.map(t=>html`<span>${t}</span>`)}</div>`;
const empty = (text,href="#jobs",link="去找岗位") => html`<div class="blank"><p>${text}</p><a class="button button-secondary" href="${href}">${link}</a></div>`;
const needResume = () => empty("请先保存一份包含经历、技能或教育信息的简历。",resumeUrl,"上传或填写简历");
const option = (value,label,chosen) => html`<option value="${value}" ${chosen?"selected":""}>${label}</option>`;
const logo = job => html`<span class="company-logo" data-logo="${job.company}"></span>`;
const jobLabel = j => j.company+" · "+j.title;
const detail = j => html`<button class="title-link" data-open="${key(j)}" type="button">${j.title}</button>`;
const score = n => n==null ? "待核对" : n+"%";
const when = t => (t || "").replace("T"," ");
const disclaimer = "点击生成时，会将岗位要求和相关简历片段发送给 AI，请核对生成内容。";

let refreshId=0;
async function refresh() {
    const latestRequest=++refreshId;
    const latest = await get("workspace");
    if (latestRequest === refreshId) setWorkspace(latest);
}
function setWorkspace(latest) {
    state = latest;
    ready = true;
    $("#unread").hidden = !state.unread;
    $("#unread").textContent = state.unread;
    for (const id of selected) if (!state.jobs.some(j=>j.id===id)) selected.delete(id);
    document.querySelectorAll(".save-job").forEach(button => {
        if (button.job) paintSave(button);
    });
}
function paintSave(button) {
    const saved = tracked(button.job);
    button.disabled = !ready;
    button.classList.toggle("is-saved",!!saved);
    button.textContent = saved ? "★ "+state.stages[saved.stage] : "☆ 收藏";
    button.title = saved ? "管理投递进度或移除收藏" : "加入投递工作台";
    button.setAttribute("aria-label",button.title+" "+button.job.title);
}
function bindSave(button,job) {
    button.hidden = false;
    button.job = job;
    paintSave(button);
    button.onclick = async e => {
        e.stopPropagation();
        const saved = tracked(job);
        if (saved) return editTrack(saved);
        button.disabled = true;
        try {
            await post("save",{...ref(job),receipt:job.receipt||""});
            await refresh();
            if (dialog.open) $("#detail-save").focus();
            else notify("已收藏到投递工作台");
        } catch (error) { alert(error.message); }
        finally { paintSave(button); }
    };
}
window.careerApp = {bindSave};

function editTrack(j) {
    draw(editor,html`<form id="edit-form" class="stack">
        <div class="spread"><h2 id="edit-title">管理投递</h2>${action("cancel","关闭")}</div>
        <strong>${jobLabel(j)}</strong>
        <small>收藏于 ${when(j.created_at)} · 时间均为北京时间</small>
        <input type="hidden" name="id" value="${j.id}"><input type="hidden" name="revision" value="${j.revision}">
        <div class="two">
        <label>投递状态<select name="stage">${Object.entries(state.stages).map(([v,l])=>option(v,l,j.stage===v))}</select></label>
        <label>投递日期<input type="date" name="applied_on" value="${j.applied_on}"></label>
        <label>下次笔试 / 面试<input type="datetime-local" name="next_at" value="${j.next_at}"></label>
        <label>投递简历版本<input name="resume_label" maxlength="100" list="version-names" value="${j.resume_label}" placeholder="输入或选择版本"></label>
        <datalist id="version-names"></datalist></div>
        <label>面试轮次、薪资与备注<textarea rows="4" maxlength="4000" name="notes">${j.notes}</textarea></label>
        <p role="alert" class="error"></p>
        <div class="spread">${action("remove","移出工作台","danger")}<button class="button button-primary">保存进度</button></div>
    </form>`);
    editor.showModal();
    const f = $("#edit-form");
    get("versions").then(data=>{
        if (f.isConnected) draw($("#version-names"),data.history.map(v=>option(v.label,v.label,false)));
    }).catch(()=>{});
    f.elements.stage.onchange=()=>{
        if (f.elements.stage.value==="applied" && !f.elements.applied_on.value) f.elements.applied_on.value=state.today;
    };
    f.querySelector("[data-act=cancel]").onclick=()=>editor.close();
    async function update(remove=false) {
        if (remove && !confirm("将同时删除该岗位的进度和备注，确定移出工作台吗？")) return;
        const data = new FormData(f);
        if (remove) data.set("action","remove");
        try {
            await post("track",data);
            await refresh();
            editor.close();
            if (view==="board" || view==="calendar") board();
            notify(remove?"已移出工作台":"投递进度已保存");
        } catch (error) { f.querySelector(".error").textContent=error.message; }
    }
    f.onsubmit=e=>{e.preventDefault();update();};
    f.querySelector("[data-act=remove]").onclick=()=>update(true);
}
function header(subtitle) {
    const tabs = groups.find(items=>items.includes(view)) || [];
    return html`<header class="spread hub-title"><div><h1>${names[view]}</h1><p>${subtitle}</p></div>
        <nav>${tabs.map(id=>html`<a href="#${id}" class="${id===view?"active":""}">${names[id]}</a>`)}</nav></header>`;
}
const filtered = () => state.jobs.filter(j=>!stage || j.stage===stage);
function board() {
    const calendar = view==="calendar";
    const jobs = calendar ? state.jobs.filter(j=>j.next_at).sort((a,b)=>a.next_at.localeCompare(b.next_at)) : filtered();
    const stages = {"":"全部"};
    for (const k of ["saved","ready","applied","exam","interview","offer","rejected","withdrawn"]) stages[k]=state.stages[k];
    draw(hub,html`${header(calendar?"按北京时间排列，在管理投递中设置下次笔试或面试。":"收藏想投的岗位，记录每一步进展。投递需前往公司官网完成。")}
        ${calendar?"":html`<div class="stage-nav">${Object.entries(stages).map(([id,text])=>html`
            <button data-stage="${id}" aria-pressed="${stage===id}">${text} <b>${state.jobs.filter(j=>!id||j.stage===id).length}</b></button>`)}</div>
        <div class="spread select-bar">
            <label><input type="checkbox" id="pick-all"> 本页全选</label><span id="pick-count"></span>
            ${action("clear","清空选择")}${primary("compare","批量匹配与对比")}
        </div><div id="comparison"></div>`}
        <section class="panel track-list">${jobs.length ? jobs.map(j=>html`<article class="track">
            ${calendar?html`<strong class="when">${when(j.next_at)}</strong>`:html`<input type="checkbox" aria-label="选择 ${jobLabel(j)}" data-pick="${j.id}" ${selected.has(j.id)?"checked":""}>`}
            ${logo(j)}<div class="grow">${detail(j)}
                <p>${j.company}　${j.city}　${j.recruitment_label}　${j.closed?"疑似下线":""}</p>
                <small>${[j.applied_on && j.applied_on+" 投递",j.resume_label,!calendar&&j.next_at&&"下次 "+when(j.next_at)].filter(Boolean).join("　")}</small>
                ${j.applied_on||["applied","exam","interview","offer","rejected"].includes(j.stage)?action("archive-"+j.id,"查看投递快照与面试提纲"):""}
                ${j.notes?html`<details><summary>查看备注</summary><p class="preserve">${j.notes}</p></details>`:""}
            </div><span class="stage" data-state="${j.stage}">${state.stages[j.stage]}</span>
            ${action("edit-"+j.id,"管理投递")}
        </article>`) : empty(calendar?"还没有笔试或面试日程。":"当前没有岗位，点击岗位旁的收藏即可加入。",calendar?"#board":"#jobs",calendar?"管理投递":"去找岗位")}</section>`);
    picks();
}
function picks() {
    if (!$("#pick-count")) return;
    $("#pick-count").textContent = "已选 "+selected.size+" / 20";
    $("#pick-all").checked = filtered().length>0 && filtered().every(j=>selected.has(j.id));
    $("#pick-all").indeterminate = !$("#pick-all").checked && filtered().some(j=>selected.has(j.id));
    $("#comparison").replaceChildren();
}
function jobCard(j, compare=false) {
    return html`<article class="track">
        ${logo(j)}<div class="grow">${j.closed?j.title:detail(j)}<p>${j.company}　${j.city}　${j.recruitment_label}　${j.closed?"疑似下线":""}</p>
        ${j.reason?html`<strong>${j.reason}</strong>`:""}
        ${j.why?.length?html`<small>命中需求 · ${j.why.join("、")}</small>`:""}
        ${j.plan?html`<details><summary>岗位要求、来源与准备建议</summary>
          ${j.deadline?html`<p>截止时间 ${j.deadline}</p>`:""}
          <p class="preserve">${j.brief}</p>${j.plan.map(x=>html`<p>${x}</p>`)}
          ${j.alternatives.map(x=>html`<p>其他来源 ${detail(x)}</p>`)}
          <div><button type="button" class="plain" data-act="changes" data-ref="${JSON.stringify(ref(j))}">查看历史变更</button></div></details>`:""}
        ${j.strengths?.length?tags(j.strengths,"positive"):tags((j.skills||[]).slice(0,6))}
        ${j.missing?.length?html`<p class="warn">待补充　${j.missing.join("、")}</p>`:""}
        ${j.gates?.length?html`<p>需核对　${j.gates.join("；")}</p>`:""}
        ${compare?html`<details><summary>岗位要求摘录</summary><p class="preserve">${j.brief}</p></details>`:""}</div>
        <strong class="percent">${score(j.score)}</strong>
        ${compare?action("edit-"+j.id,"管理投递"):html`<button class="save-job" data-save="${key(j)}"></button>`}
    </article>`;
}
let visibility;
function bindCards(jobs) {
    visibility?.disconnect();
    const report = (card,event) => {
        const body = new URLSearchParams({event,receipt:card.dataset.receipt,csrf_token:csrfToken});
        fetch(api+"feedback",{method:"POST",body,keepalive:true}).catch(()=>{});
    };
    visibility = new IntersectionObserver(entries => {
        for (const entry of entries) {
            if (!entry.isIntersecting || !entry.target.isConnected) continue;
            report(entry.target,"seen");
            visibility.unobserve(entry.target);
        }
    });
    const map = new Map(jobs.map(j=>[key(j),j]));
    hub.querySelectorAll("[data-save]").forEach(b=>{
        const job=map.get(b.dataset.save);
        bindSave(b,job);
        if (!job?.receipt) return;
        const card=b.closest(".track");
        card.dataset.receipt=job.receipt;
        visibility.observe(card);
        card.querySelector(".title-link")?.addEventListener("click",()=>report(card,"click"),{once:true});
    });
}
async function compare() {
    if (!selected.size) return notify("请先勾选要比较的岗位。");
    const box = $("#comparison");
    const selection = [...selected];
    const data = await post("compare",{id:selection});
    if (!box.isConnected || String(selection)!==String([...selected])) return;
    const top = data.targets.slice(0,12);
    const gaps = data.targets.filter(t=>!t.known).slice(0,4);
    const plan = gaps.map((g,i)=>`第 ${i+1} 周 · ${g.name}（${g.count} 个岗位提及）\n${task(g.name)}\n完成后用一段真实项目经历说明选择、实现和验证方式。`).join("\n\n");
    draw(box,html`<section class="panel compare">
        <div class="spread"><h2>目标岗位画像</h2>${action("collapse","收起")}</div>
        <p>按任职要求统计，每个岗位每项技能只计一次。匹配度按当前简历计算，资格要求需单独核对。</p>
        ${!data.has_resume?html`<a href="${resumeUrl}" target="_blank" rel="noopener">先补充简历，再返回这里重新匹配</a>`:""}
        <div class="targets">${top.map(t=>html`<div><b>${t.name}</b><progress max="${data.jobs.length}" value="${t.count}"></progress>
             <small>${t.count}/${data.jobs.length}　${!data.has_resume?"":t.known?"已体现":"待核对"}</small></div>`)}</div>
        ${plan&&data.has_resume?html`<details><summary>根据技能缺口制定学习计划</summary>
            <form data-form="plan" class="stack"><input aria-label="计划名称" name="label" maxlength="140" value="${gaps.map(g=>g.name).join(" / ")} 学习计划" required>
            <textarea name="text" rows="8" maxlength="5000" required>${plan}</textarea><button class="button button-primary">保存学习计划</button></form></details>`:""}
        <h3>岗位对比</h3>
        <div class="table-wrap"><table><thead><tr><th>岗位</th><th>地点 / 类型</th><th>技能要求</th><th>匹配度</th></tr></thead>
        <tbody>${data.jobs.map(j=>html`<tr><td>${j.company}<br>${detail(j)}</td><td>${j.city} / ${j.recruitment_label}</td>
            <td>${j.skills.join("、")||"需核对"}</td><td class="percent">${score(j.score)}</td></tr>`)}</tbody></table></div>
        ${data.jobs.map(j=>jobCard(j,true))}
    </section>`);
    box.scrollIntoView({block:"start"});
}
function task(name) {
    if (/SQL|Redis|Mongo|数据库/.test(name)) return "搭建样例数据集，复现一次慢查询或缓存失效，比较优化前后的延迟。";
    if (/模型|学习|RAG|Agent|PyTorch|NLP|视觉/.test(name)) return "准备一组小型评测样本，复现基线，尝试一次改进并分析失败样例。";
    if (/Docker|Linux|Kubernetes|运维/.test(name)) return "部署一个服务，模拟故障并练习监控、排障和恢复。";
    return "用 "+name+" 完成一个小型示例，补充边界测试，记录实现取舍和实测结果。";
}

function bars(title,items,kind="") {
    return html`<section class="panel chart"><h2>${title}</h2>${items.map(([name,n])=>html`
        <div class="bar-row">${kind?html`<button class="plain" data-search="${kind}" data-value="${name}">${name}</button>`:html`<span>${name}</span>`}
        <progress value="${n}" max="${items[0][1]}"></progress><b>${n}</b></div>`)}</section>`;
}
function metrics(items) {
    return html`<div class="metrics">${Object.entries(items).map(([label,value])=>html`<div><small>${label}</small><strong>${numberFormat.format(value)}</strong></div>`)}</div>`;
}
function marketPage(data) {
    const weekly = view==="weekly";
    const m = weekly ? data.market : data;
    const series = Object.entries(m.trend).sort();
    const sum = col => series.reduce((n,[,v])=>n+v[col],0);
    const max = Math.max(...series.flatMap(([,v])=>v),1);
    const p = data.personal;
    draw(hub,html`${header(weekly?"最近七天的求职进展与技术岗位变化。":"展示本站收录并尚未标记下线的技术岗位，城市按工作地点分别统计。")}
        ${weekly?html`${metrics({"近七天收藏":p.collected,"近七天投递":p.applied,"近七天作答":p.practice,"面试中":p.interviews,"已录用":p.offers})}
        <section class="panel stack"><div class="spread"><h2>本周回顾</h2>${action("interpret","AI 解读市场")}</div>
        <p>近七天新增 ${sum(0)} 个岗位，疑似下线 ${sum(1)} 个。当前任职要求中高频技能有 ${m.skills.slice(0,5).map(([k])=>k).join("、")||"暂无数据"}。</p>
        <p>${p.interviews?"检查面试日历，在面试前练习项目追问。":p.applied?"记得更新每次投递的反馈与后续安排。":"先收藏目标岗位，比较技能差距后选出本周准备投递的岗位。"}</p>
        <p id="interpretation" role="status"></p><a href="#board">查看投递工作台</a></section>`:
        metrics({"当前收录":m.total,"覆盖公司":m.company_count,["近"+days+"天新增"]:sum(0),["近"+days+"天疑似下线"]:sum(1)})}
        <section class="panel chart">
            <div class="spread"><h2>岗位变化</h2>
            ${weekly?"":html`<div class="tabs">${action("7","近 7 天",days===7?"active":"plain")}${action("30","近 30 天",days===30?"active":"plain")}</div>`}</div>
            <small>蓝色为首次收录，橙色为疑似下线。从启用统计之日起累计，此前的 0 表示没有记录。</small>
            <div class="trend">${series.map(([day,[up,down]])=>html`<div title="${day} 新增 ${up} 疑似下线 ${down}">
                <b>${up} / ${down}</b><div><i style="height:${up/max*104+2}px"></i><i style="height:${down/max*104+2}px"></i></div>
                <small>${day.slice(5)}</small></div>`)}</div>
        </section>
        <div class="two">${bars("公司岗位数",m.companies,"company")}${bars("热门城市",m.cities,"city")}
        ${bars("招聘类型",m.types)}${bars("技术方向",m.roles)}
        ${bars("学历提及",m.degrees)}${bars("经验年限提及",m.experience)}</div>
        <section class="panel stack"><h2>高频技能</h2>
            <div class="cloud">${m.skills.map(([name,n])=>html`<button data-search="q" data-value="${name}" style="font-size:${14+14*n/m.skills[0][1]}px">${name} <small>${n}</small></button>`)}</div>
            <small>技能按任职要求去重统计。方向按标题推断，学历和经验提取首个识别结果，具体条件请核对岗位原文。</small>
        </section>`);
    $(".trend").scrollLeft=$(".trend").scrollWidth;
}
function settings() {
    const p=state.preferences;
    const checks=(field,items)=>html`<div class="checks">${items.map(([key,label])=>html`
        <label><input type="checkbox" name="${field}" value="${key}" ${p[field]?.includes(key)?"checked":""}>${label}</label>`)}</div>`;
    const companies=Array.from(companyFilter.options).map(o=>o.value).filter(Boolean);
    draw(hub,html`${header("偏好同时用于推荐和岗位动态订阅。未选的条件不限。")}
        <form data-form="settings" class="panel stack">
            <div class="two">
                <label>目标岗位关键词<input name="keywords" value="${p.keywords?.join("，")}" placeholder="后端，Java，服务端"></label>
                <label>工作城市<input name="cities" value="${p.cities?.join("，")}" placeholder="北京，上海"></label>
            </div>
            <small>多个关键词或城市用逗号分隔，同一栏内满足一项即可。</small>
            <h3>招聘类型</h3>${checks("types",[["intern","实习"],["campus","校招"],["social","社招"]])}
            <h3>关注公司</h3>${checks("companies",companies.map(k=>[k,k]))}
            <details><summary>指定技能（所选技能需全部出现）</summary>${checks("skills",state.skills.map(k=>[k,k]))}</details>
            <label>最低匹配度（%）<input type="number" name="threshold" min="0" max="100" value="${p.threshold||0}" required></label>
            <label class="inline"><input type="checkbox" name="subscribe" value="1" ${p.subscribe?"checked":""}>每天在站内接收符合条件的新增岗位</label>
            <small>推送新岗位、信息变更、明确截止提醒和收藏岗位状态变化，设置最低匹配度后需要先保存简历。</small>
            <div><button class="button button-primary">保存偏好</button>　<a href="#recommend">查看推荐</a></div>
        </form>`);
}
function inbox(data) {
    draw(hub,html`${header("最近 30 条岗位订阅消息，点击在招岗位名称查看详情。")}
        <div class="spread"><a href="#settings">${state.preferences.subscribe?"管理已开启的岗位订阅":"设置岗位订阅"}</a>${state.unread?action("read","全部标为已读"):""}</div>
        ${data.messages.length?data.messages.map(m=>html`<details class="panel" ${!m.is_read?"open":""}><summary>${m.day}　${m.jobs.length} 条岗位动态 ${m.is_read?"":" · 未读"}</summary>
            ${m.jobs.map(j=>jobCard(j))}</details>`):empty("暂无消息。你可以先填写目标岗位和工作城市。","#settings","设置偏好")}`);
    bindCards(data.messages.flatMap(m=>m.jobs));
}
function analysisForm(jobs) {
    const options=jobs.filter(j=>j.receipt);
    if(!options.length)return "";
    return html`<form class="panel stack" data-form="assist">
        <h2>对比岗位与面试准备</h2>
        <small>选择 1 至 5 个岗位，核对资格条件，生成三天练习计划。</small>
        <div class="selection-grid">${options.map((j,i)=>html`<label class="inline">
            <input type="checkbox" name="receipt" value="${j.receipt}" ${i<2?"checked":""}> ${jobLabel(j)}</label>`)}</div>
        <label>想重点了解什么？<textarea name="question" rows="2" required maxlength="240">有哪些条件要核对？三天内如何准备面试？</textarea></label>
        <label class="inline"><input type="checkbox" name="share">同时提供我的匹配技能与待补技能</label>
        <small>提交后可将问题、岗位名称、技能和资格要求发送给模型。请勿填写联系方式。简历原文不会发送。</small>
        <div><button class="button button-primary">分析所选岗位</button></div>
        <section class="stack" aria-live="polite"></section>
    </form>`;
}
async function analyzeJobs(f,data) {
    const count=data.getAll("receipt").length;
    if(count<1 || count>5)throw new Error("请选择 1 至 5 个岗位。");
    data.set("scope",data.has("share")?"match":"public");
    const output=f.querySelector("section");
    draw(output,html`<p>正在核对岗位与准备建议…</p>`);
    let r;
    try {r=await post("assist",data);}
    catch(error) { draw(output,html`<p class="warn">${error.message}</p>`);return; }
    if(!output.isConnected)return;
    const names={compareJobs:"对比岗位",checkRequirements:"核对门槛",summarizeGaps:"汇总技能缺口"};
    draw(output,html`
        <strong>${r.mode==="agent"?"AI 面试计划":"模型不可用，已生成站内规则提纲"} · ${r.match?"结合当前简历":"仅分析公开要求"}</strong>
        ${r.mode==="agent"?html`<small>${r.tools.map(t=>names[t]).join(" → ")} · ${r.tokens} tokens</small>`:""}
        ${r.facts.map(j=>html`<article class="analysis-fact"><strong>${j.ref} · ${j.title}</strong>
            ${r.match?html`<p>简历覆盖 ${score(j.score)}　待补证据 ${j.missing.join("、")||"暂无"}</p>`:""}
            <p class="warn">待本人核对 · ${j.gates.join("；")||"未提取到明确门槛，请回看原文"}</p>
            ${tags(j.skills)}</article>`)}
        ${r.tasks.map(t=>html`<p><b>第 ${t.day} 天 · ${t.ref} ${t.skill}</b>　${t.action}</p>`)}
        ${r.fallback.map(item=>html`<div><strong>${item.ref} 练习计划</strong>${item.steps.map(s=>html`<p>${s}</p>`)}</div>`)}
    `);
}

function recommend(data) {
    draw(hub,html`${header("结合求职偏好、简历技能、收藏及投递记录排序，匹配度单独计算。")}
        <div class="spread"><a href="#settings">调整推荐偏好</a><a href="#board">比较收藏的岗位</a></div>
        ${data.jobs.length?html`<section class="panel">
        <p>展示最多 10 个岗位。${data.has_resume?"绿色表示简历已体现的技能，分数反映岗位要求覆盖程度。":"可补充简历以查看岗位要求覆盖率。"}</p>
        ${data.jobs.map(j=>jobCard(j))}</section>`:empty("暂时没有符合这些条件的岗位。","#settings","调整条件")}
        ${analysisForm(data.jobs)}`);
    bindCards(data.jobs);
}
function selector() {
    const active=state.jobs.filter(j=>!j.closed);
    if (!active.some(j=>key(j)===targetKey)) targetKey=active.length?key(active[0]):null;
    return active.length?html`<label>目标岗位<select id="target">${active.map(j=>option(key(j),jobLabel(j),key(j)===targetKey))}</select></label>`:
        html`<a href="#jobs">先去收藏一个在招岗位</a>`;
}
function chosen() {
    const [source,source_job_id]=JSON.parse(targetKey);
    return {source,source_job_id};
}
function versions(data) {
    versionData=data;
    const profile=data.profile;
    draw(hub,html`${header("为不同岗位保留独立版本。导出的是简历文字排版，上传的原件保持不变。")}
        <div class="spread"><a href="${resumeUrl}">返回简历编辑</a><a href="#practice">根据简历练习面试</a></div>
        ${profile.sections?html`<div class="two">
            <section class="panel stack"><h2>保存当前版本</h2>
                <form data-form="version" class="stack"><label>版本名称<input name="label" maxlength="100" required placeholder="例如 后端通用版"></label>
                <button class="button button-primary">另存为新版本</button></form>
            </section>
            <section class="panel stack"><h2>定制岗位简历</h2>${selector()}
                <small>${disclaimer}</small>
                ${targetKey?primary("tailor","生成优化方案"):""}
            </section>
        </div><div id="tailoring"></div>`:needResume()}
        <section class="panel"><h2>简历档案</h2>
        ${(profile.sections?[{id:0,label:"当前简历",created:"正在使用"},...data.history]:data.history).map(v=>html`
            <div class="track"><div class="grow"><strong>${v.label}</strong><p>${v.created}</p></div>
            ${action("preview-"+v.id,"预览 / PDF")}<a href="${api}version/${v.id}?format=docx">Word</a>
            ${v.id?html`<a href="/resume/version/${v.id}">载入编辑</a>${action("delete-"+v.id,"删除","danger")}`:""}
            </div>`)}</section><div id="paper"></div>`);
}
async function preview(id) {
    const paper=$("#paper");
    const data=await get("version/"+id);
    if (!paper.isConnected) return;
    const person=data.personal;
    draw(paper,html`<div class="spread"><p>打印时选择“另存为 PDF”即可下载。</p>${primary("print","打印 / 保存 PDF")}</div>
        <article id="print-sheet"><h1>${person.name||"个人简历"}</h1>
        <p>${[person.target_role,person.phone,person.email,person.location].filter(Boolean).join("　")}</p>
        ${Object.entries(versionData.labels).map(([k,name])=>data.sections[k]?html`
            <h2>${name}</h2>${data.sections[k].map(line=>html`<p class="preserve">${line}</p>`)}`:"")}</article>`);
    paper.scrollIntoView();
}
async function tailor() {
    const job=state.jobs.find(j=>key(j)===targetKey);
    const panel=$("#tailoring");
    const data=await post("tailor",ref(job));
    if (!panel.isConnected || key(job)!==targetKey) return;
    optimized=data;
    draw(panel,html`<section class="panel stack"><h2>${jobLabel(job)} · 当前匹配度 ${score(data.score)}</h2>
        <small>${data.source==="llm"?"AI 建议已生成":"当前显示规则建议"}。勾选要采纳的改动，可继续编辑，未勾选项会保留原文。</small>
        ${data.advice.map(line=>html`<p>${line}</p>`)}
        <form data-form="optimized" class="stack">
        ${data.changes.length?data.changes.map(c=>html`
            <label class="inline"><input type="checkbox" data-accept="${c.key}" checked>采纳「${c.title}」修改</label>
            <div class="two"><div><b>原文</b><p class="preserve">${c.before.join("\n\n")}</p></div>
            <label>优化稿<textarea rows="6" name="${c.key}">${c.after.join("\n\n")}</textarea></label></div>`):
            html`<p>暂时没有可自动采纳的修改。可根据上方建议手动调整。</p>
            ${Object.entries(versionData.profile.sections).map(([k,lines])=>html`<label>${versionData.labels[k]}<textarea name="${k}" rows="4">${lines.join("\n\n")}</textarea></label>`)}`}
        <label>版本名称<input name="label" maxlength="100" required value="${jobLabel(job).slice(0,100)}"></label>
        <button class="button button-primary">保存版本并重新评分</button></form></section>`);
    panel.scrollIntoView();
}
function practice(data,history) {
    versionData=data;
    practiceData=history;
    const valid = history.practice.filter(r=>r.payload.revision===data.revision && r.payload.score>=75);
    const passed = new Set(valid.map(r=>r.payload.index).filter(i=>i>=0));
    draw(hub,html`${header("选择一个收藏岗位，针对岗位或简历中的一句话练习。达到 75 分的简历要点标为已通过。")}
        ${!data.points.length?needResume():html`<section class="panel stack">
            ${selector()}<small>出题和评分时，会把岗位要求、所选简历片段和作答发给 AI。请勿填写敏感信息。</small>
            ${targetKey?primary("ask","开始岗位模拟面试"):""}
        </section>
        <div id="question-box"></div>
        <section class="panel stack">
            <div class="spread"><h2>简历深挖</h2><strong>本版已通过 ${passed.size} / ${data.points.length}</strong></div>
            <progress max="${data.points.length}" value="${passed.size}"></progress>
            ${data.points.map((item,i)=>html`<button class="point ${passed.has(i)?"passed":""}" type="button" data-act="point-${i}">
                <small>${item.area} · ${passed.has(i)?"已通过":"点击练习"}</small><br>${item.text}</button>`)}
        </section>`}`);
}
function question(point,text) {
    currentQuestion={point,text};
    const box=$("#question-box");
    draw(box,html`<form data-form="answer" class="panel stack">
        <h2>${text}</h2>
        <label>你的回答<textarea name="answer" rows="6" maxlength="3000" required></textarea></label>
        <button class="button button-primary">提交并评分</button></form>`);
    box.scrollIntoView();
}
function evaluation(data) {
    return html`<div class="stack"><strong>${data.ai?"综合 "+data.score+" 分":"未评分"}</strong>
        ${data.scores.length?metrics(Object.fromEntries(["技术准确性","完整性","项目理解","表达逻辑"].map((k,i)=>[k,data.scores[i]]))):""}
        <p>${data.feedback}</p><h3>参考思路</h3><p>${data.example}</p><h3>追问</h3><p>${data.followup}</p></div>`;
}
function historyPage(data) {
    practiceData=data;
    const scored=data.practice.filter(i=>i.payload.ai);
    const list=mistakes?scored.filter(r=>r.payload.score<75):data.practice;
    const avg=i=>Math.round(scored.reduce((n,r)=>n+r.payload.scores[i],0)/scored.length);
    const frequent = new Map();
    for (const r of data.practice) frequent.set(r.payload.question,(frequent.get(r.payload.question)||0)+1);
    draw(hub,html`${header("按历次模拟面试作答生成能力报告。错题本收录低于 75 分的回答。")}
        ${scored.length?metrics({"技术准确性":avg(0),"完整性":avg(1),"项目理解":avg(2),"表达逻辑":avg(3)}):""}
        <section class="panel stack"><h2>高频练习题</h2>
        ${[...frequent].sort((a,b)=>b[1]-a[1]).slice(0,5).map(([q,n])=>html`<p>${n} 次　${q}</p>`)}
        ${!frequent.size?html`<p>完成一次模拟面试后，这里会统计你练习过的问题。</p>`:""}</section>
        <div class="spread"><h2>${mistakes?"错题本":"全部作答"} · ${list.length}</h2>${action("mistakes",mistakes?"查看全部":"查看错题本")}</div>
        ${list.map(r=>html`<details class="panel"><summary>${r.label}　${r.payload.score??"未评分"}　${r.created}</summary>
            <div class="stack"><h3>${r.payload.question}</h3><p class="preserve">${r.payload.answer}</p>${evaluation(r.payload)}
            <div class="spread">${action("retry-"+r.id,"重新练习")}${action("delete-"+r.id,"删除","danger")}</div></div>
        </details>`)}
        ${!list.length?empty("暂无作答记录。","#practice","去练习"):""}`);
}
function notebook(data) {
    const isPlan=view==="plans";
    const rows=isPlan?data.plans:data.notes;
    draw(hub,html`${header(isPlan?"在投递工作台选择岗位并批量匹配，即可根据共同技能缺口生成学习计划。":"记录真实面试中的题目、解法和复盘，仅当前账号可见。")}
        ${isPlan?html`<a href="#board">按目标岗位生成计划</a>`:""}
        <form class="panel stack" data-form="${isPlan?"plan":"note"}">
            <label>${isPlan?"学习计划名称":"公司、岗位和面试轮次"}<input name="label" required maxlength="140"></label>
            <label>${isPlan?"学习任务和验收目标":"面试问题、回答和改进思路"}<textarea rows="5" required name="text" maxlength="5000"></textarea></label>
            <div><button class="button button-primary">${isPlan?"保存计划":"记录面试经验"}</button></div>
        </form>
        ${rows.map(r=>html`<article class="panel stack"><div class="spread"><h2>${r.label}</h2>${action("delete-"+r.id,"删除","danger")}</div>
        <small>${r.created}</small><p class="preserve">${r.payload.text}</p></article>`)}`);
}
function smartPage(){
    draw(hub,html`${header("描述想找的工作，结合简历与收藏投递记录筛选合适岗位。")}
    <form class="panel stack" data-form="smart">
      <label>求职需求<textarea rows="3" maxlength="240" name="q" required placeholder="例如：北京或上海的后训练实习，2028 届，偏好 Python 和大模型微调"></textarea></label>
      <div class="spread"><label><input type="checkbox" name="ai" value="1"> 让 AI 规划搜索和对比（将发送上方文字，请勿填写联系方式）</label>
      <button class="button button-primary">搜索并匹配</button></div>
      <small>默认在站内解析，搜索结果按岗位文本、技能相关性和简历覆盖度综合排序。未注明届别的岗位需自行核实。</small>
    </form><section id="smart-result" aria-live="polite"></section>`);
}
async function smartResults(f,data){
    const area=$("#smart-result");
    draw(area,html`<div class="panel">正在解析需求并匹配岗位…</div>`);
    let res;
    try {res=await post("discover",data);}
    catch (err){if(area.isConnected)draw(area,html`<p class="panel">${err.message}</p>`);return;}
    if(!f.isConnected)return;
    const x=res.filters, info=[res.rerank&&"BGE 精排",...x.cities,...x.companies,...x.keywords,...x.exclude.map(v=>"排除 "+v),{intern:"实习",campus:"校招",social:"社招"}[x.kind],x.days&&"近 "+x.days+" 天",x.year&&x.year+" 届"].filter(Boolean);
    draw(area,html`<div class="panel">
      <div class="spread"><strong>${x.ai?"AI 解析":data.has("ai")?"AI 不可用，已用站内解析":"站内解析"} · ${res.jobs.length} 个候选</strong><a href="#board">投递工作台</a></div>
      ${tags(info)}<small>展示最多 ${x.limit} 条 · 分数为简历要求覆盖率。日期优先使用发布日期，缺失时使用首次收录日期。</small>
      ${res.gaps?.length?html`<p>简历待核对 · ${res.gaps.map(([k,n])=>k+"（"+n+" 岗）").join("、")}</p>`:""}
      ${res.compare?html`<div class="table-wrap"><table><thead><tr><th>岗位</th><th>简历覆盖</th><th>待核对</th></tr></thead><tbody>${res.jobs.map(j=>html`<tr><td>${jobLabel(j)}</td><td>${score(j.score)}</td><td>${j.missing.join("、")}</td></tr>`)}</tbody></table></div>`:""}
      ${res.jobs.length?res.jobs.map(j=>jobCard(j)):empty("没有匹配岗位。尝试减少地点、时间或技能限制。")}
    </div>${analysisForm(res.jobs)}`);
    bindCards(res.jobs);
}
async function showArchive(id){
    const r=await get("archive/"+id),j=r.job;
    if(view!=="board" && view!=="calendar")return;
    draw(editor,html`<section class="stack"><div class="spread"><h2 id="edit-title">投递快照</h2>${action("dismiss","关闭")}</div>
       <strong>${jobLabel(j)}</strong><small>${r.created} · ${r.label} ${r.version>0?"#"+r.version:r.revision?"修订 "+r.revision:""}</small>
       <details open><summary>当时的职责和要求</summary><p class="preserve">${j.responsibilities}</p><p class="preserve">${j.requirements}</p></details>
       <h3>面试准备</h3>${r.has_resume?tags(j.skills,"positive"):html`<small>未绑定可用的简历版本，仅根据岗位生成提纲。</small>`}
       ${r.plan.map(v=>html`<p>${v}</p>`)}
       ${r.practice.map(v=>html`<details><summary>${v.question}</summary><p>${v.answer}</p><p>${v.feedback}</p></details>`)}
    </section>`);
    editor.querySelector("button").onclick=()=>editor.close();editor.showModal();
}

async function render() {
    const current=++generation;
    const route=location.hash.slice(1);
    view=Object.hasOwn(names,route)?route:"jobs";
    const group=groups.find(g=>g.includes(view));
    const root=group?group[0]:view==="versions"?"resume":view;
    document.querySelectorAll(".navigation nav a").forEach(a=>{
        if (a.hash==="#"+root || (root==="resume" && a.pathname==="/resume")) a.setAttribute("aria-current","page");
        else a.removeAttribute("aria-current");
    });
    if (current>1 && dialog.open) dialog.close();
    if (editor.open) editor.close();
    hub.hidden=view==="jobs";
    $(".jobs-page").hidden=!hub.hidden;
    document.title=(names[view]?names[view]+" · ":"")+"互联网招聘";
    window.scrollTo(0,0);
    if (!hub.hidden) draw(hub,html`<p role="status">正在加载${names[view]}…</p>`);
    try {
        if (view==="recommend") {
            const requested = ++refreshId;
            const [workspace, data]=await Promise.all([get("workspace"),get("recommend")]);
            if (current===generation) {
                if(requested===refreshId)setWorkspace(workspace);
                recommend(data);
            }
            return;
        }
        await refresh();
        if (current!==generation || hub.hidden) return;
        if (["board","calendar"].includes(view)) return board();
        if(view==="smart")return smartPage();
        if (view==="settings") {
            if (companyFilter.options.length<=1) await loadCompanies();
            if (current===generation) settings();
            return;
        }
        const routes={
            market:["market?days="+days,marketPage],weekly:["weekly",marketPage],
            inbox:["messages",inbox],versions:["versions",versions],notes:["history",notebook],
            plans:["history",notebook],history:["history",historyPage],
        };
        if (view==="practice") {
            const results=await Promise.all([get("versions"),get("history")]);
            if (current===generation) practice(...results);
        } else {
            const [path,show]=routes[view];
            const result=await get(path);
            if (current===generation) show(result);
        }
    } catch (error) {
        if (current!==generation) return;
        if (hub.hidden) notify(error.message);
        else draw(hub,html`<div class="panel stack"><p role="alert">${error.message}</p>
            ${action("reload","重试")}<a href="/login">重新登录</a></div>`);
    }
}
hub.onchange=e=>{
    if (e.target.id==="pick-all") {
        for (const j of filtered()) {
            if (!e.target.checked) selected.delete(j.id);
            else if (selected.size<20) selected.add(j.id);
        }
        board();
    } else if (e.target.dataset.pick) {
        const id=Number(e.target.dataset.pick);
        if (!e.target.checked) selected.delete(id);
        else if (selected.size<20) selected.add(id);
        else {e.target.checked=false;notify("每次最多比较 20 个岗位。");}
        picks();
    } else if (e.target.id==="target") {
        targetKey=e.target.value;
        $("#question-box")?.replaceChildren();
        $("#tailoring")?.replaceChildren();
    } else if (e.target.dataset.accept) {
        e.target.form.elements[e.target.dataset.accept].disabled=!e.target.checked;
    }
};
async function handle(button) {
    const {act,open,search,value}=button.dataset;
    if (open) {
        const [source,source_job_id]=JSON.parse(open);
        await loadDetail({source,source_job_id});
        return;
    }
    if (search) {
        for (const chip of skillChips) chip.setAttribute("aria-pressed","false");
        for (const field of ["q","type","city","company","added"]) form.elements[field].value="";
        form.elements[search].value=value;
        location.hash="jobs";
        form.requestSubmit();
        return;
    }
    if (button.hasAttribute("data-stage")) {stage=button.dataset.stage;return board();}
    if (!act) return;
    const [type,n]=act.split("-");
    const id=Number(n);
    if(type==="archive")return showArchive(id);
    if(type==="changes"){
        const result=await get("changes?"+new URLSearchParams(JSON.parse(button.dataset.ref)));
        if(button.isConnected)draw(button.parentElement,result.entries.length?result.entries.map(row=>html`<details><summary>${row.stamp.slice(0,10)} · ${row.kind}</summary><p class="preserve">${row.body}</p></details>`):html`<small>暂未记录到变更</small>`);
        return;
    }
    if (type==="edit") return editTrack(state.jobs.find(j=>j.id===id));
    if (type==="clear") {selected.clear();return board();}
    if (type==="collapse") return $("#comparison").replaceChildren();
    if (type==="compare") return compare();
    if (type==="reload") return render();
    if (act==="7"||act==="30") {days=Number(act);return render();}
    if (act==="read") {await post("read");return render();}
    if (act==="interpret") {
        const node=$("#interpretation");
        const result=await post("interpret");
        node.textContent=result.summary;
    }
    if (type==="preview") return preview(id);
    if (type==="print") return window.print();
    if (type==="tailor") return tailor();
    if (type==="delete" && confirm("确定永久删除这条记录吗？")) {
        await post("delete",{id});return render();
    }
    if (act==="mistakes") {mistakes=!mistakes;return historyPage(practiceData);}
    if (act==="ask"||type==="point") {
        if (!targetKey) return notify("请先收藏一个在招岗位。");
        const point=type==="point"?id:-1;
        const target=targetKey;
        const data=await post("interview",{...chosen(),point,revision:versionData.revision});
        if (button.isConnected && target===targetKey) question(point,data.question);
    }
    if (act==="follow") return question(currentQuestion.point,currentQuestion.followup);
    if (type==="retry") {
        const row=practiceData.practice.find(r=>r.id===id).payload;
        targetKey=key(row);
        if (!state.jobs.some(j=>key(j)===targetKey && !j.closed)) return notify("请先重新收藏对应在招岗位。");
        window.history.pushState(null,"","#practice");
        await render();
        if ($("#question-box")) question(row.revision===versionData.revision?row.index:-1,row.question);
    }
}
async function submit(f) {
    const kind=f.dataset.form;
    const data=new FormData(f);
    if (kind==="assist")return analyzeJobs(f,data);
    if(kind==="smart")return smartResults(f,data);
    if (kind==="settings") {
        await post("preferences",data);notify("求职偏好已保存");return render();
    }
    if (kind==="plan"||kind==="note") {
        data.set("kind",kind);
        await post("record",data);
        notify("已保存");
        if (view==="board") location.hash="plans";
        else return render();
    }
    if (kind==="version"||kind==="optimized") {
        data.set("revision",kind==="version"?versionData.revision:optimized.revision);
        if (kind==="optimized") for (const [k,v] of Object.entries(chosen())) data.set(k,v);
        const result=await post("version",data);
        notify("已保存新版本"+(result.score==null?"":"，匹配度 "+result.score+"%"));
        if (f.isConnected) { await render(); if (view==="versions") await preview(result.id); }
    }
    if (kind==="answer") {
        const result=await post("interview",{...chosen(),question:currentQuestion.text,point:currentQuestion.point,
            answer:data.get("answer"),revision:versionData.revision});
        if (!f.isConnected) return;
        currentQuestion.followup=result.followup;
        const point=currentQuestion.point;
        const latest=await get("history");
        if (!f.isConnected) return;
        practice(versionData,latest);
        draw($("#question-box"),html`<section class="panel stack">${evaluation(result)}${primary("follow","回答追问")}</section>`);
        currentQuestion.point=point;
        $("#question-box").scrollIntoView();
    }
}
async function busy(button,work) {
    const label=button.textContent;
    button.disabled=true;
    const plain=!button.children.length;
    const timer=setTimeout(()=>{if(plain) button.textContent="处理中…";},300);
    try { await work(); } catch (error) {notify(error.message);}
    finally { clearTimeout(timer);button.disabled=false;if(plain) button.textContent=label; }
}
hub.onclick=e=>{
    const button=e.target.closest("button[data-act],button[data-open],button[data-stage],button[data-search]");
    if (button) busy(button,()=>handle(button));
};
hub.onsubmit=e=>{e.preventDefault();busy(e.submitter||e.target.querySelector("button"),()=>submit(e.target));};
window.addEventListener("hashchange",render);
window.addEventListener("pageshow",event=>{if(event.persisted)render();});
document.addEventListener("DOMContentLoaded",render);
})();
