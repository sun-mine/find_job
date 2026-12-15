const { jobsUrl, companiesUrl, logoUrl, matchSource, matchJobId, resumeMatch } = document.body.dataset;
const form = document.querySelector("#job-filters");
const companyFilter = document.querySelector("#company-filter");
const cityInput = form.elements.city;
const cityChips = [...document.querySelectorAll("[data-city]")];
const skillChips = [...document.querySelectorAll(".skill-chip")];
const list = document.querySelector("#job-list");
const rowTemplate = document.querySelector("#job-row");
const status = document.querySelector("#job-status");
const retry = document.querySelector("#retry-jobs");
const pagination = document.querySelector("#pagination");
const previous = document.querySelector("#previous-page");
const next = document.querySelector("#next-page");
const pageNumber = document.querySelector("#page-number");
const dialog = document.querySelector("#job-dialog");
const detailLogo = document.querySelector("#detail-logo");
const detailTitle = document.querySelector("#detail-title");
const detailMeta = document.querySelector("#detail-meta");
const detailStatus = document.querySelector("#detail-status");
const responsibilitiesSection = document.querySelector("#responsibilities-section");
const requirementsSection = document.querySelector("#requirements-section");
const responsibilities = document.querySelector("#responsibilities");
const requirements = document.querySelector("#requirements");
const officialLink = document.querySelector("#official-job-link");
const matchSection = document.querySelector("#job-match-section");
const matchHelp = document.querySelector("#match-help");
const analyzeResume = document.querySelector("#analyze-resume");
const matchStatus = document.querySelector("#match-status");
const matchResumeLink = document.querySelector("#match-resume-link");
const resumeUrl = matchResumeLink.href;
const matchResult = document.querySelector("#match-result");
const matchScore = document.querySelector("#match-score");
const matchGap = document.querySelector("#match-gap");
const matchGroups = document.querySelector("#match-groups");
const matchGatesSection = document.querySelector("#match-gates-section");
const matchGates = document.querySelector("#match-gates");
const matchSuggestionsSection = document.querySelector("#match-suggestions-section");
const matchSuggestions = document.querySelector("#match-suggestions");
const matchEvidenceSection = document.querySelector("#match-evidence-section");
const matchEvidence = document.querySelector("#match-evidence");
const csrfToken = document.querySelector(".account-actions input[name=csrf_token]").value;
const numberFormat = new Intl.NumberFormat("zh-CN");

const added = document.querySelector("#added");
const todayButton = document.querySelector("#show-today");
const allButton = document.querySelector("#show-all");
function selectDay(day) {
    added.value = day;
    form.requestSubmit();
}
allButton.onclick = () => selectDay("");
todayButton.onclick = () => selectDay(added.max);
added.onchange = () => selectDay(added.value);

function renderDaily(days) {
    const today = days[days.length - 1];
    added.max = today.date;
    allButton.disabled = todayButton.disabled = false;
    const selected = filters.get("added");
    document.querySelector("#today-count").textContent = numberFormat.format(today.total);
    todayButton.setAttribute("aria-pressed", String(selected === today.date));
    allButton.setAttribute("aria-pressed", String(!selected));
    const max = Math.max(1, ...days.map(day => day.total));
    document.querySelector("#daily-bars").replaceChildren(...days.map(day => {
        const button = document.createElement("button");
        button.type = "button";
        button.title = day.date + " 新增 " + day.total + " 个岗位";
        button.setAttribute("aria-label", button.title);
        button.setAttribute("aria-pressed", String(day.date === selected));
        button.onclick = () => selectDay(selected === day.date ? "" : day.date);
        const bar = document.createElement("i");
        bar.style.height = (4 + 52 * day.total / max) + "px";
        button.append(matchText("b", day.total), bar, matchText("span", day === today ? "今天" : day.date.slice(5).replace("-", "/")));
        return button;
    }));
}

let filters = new URLSearchParams();
let currentPage = 1;
let listRequest;
let detailRequest;
let matchRequest;
let matchUrl;

async function fetchJson(url, signal, options = {}) {
    const response = await fetch(url, { ...options, signal, headers: { Accept: "application/json" } });
    if (!response.headers.get("Content-Type")?.includes("application/json")) {
        throw new Error("服务器暂时无法返回数据，请稍后重试。");
    }
    const data = await response.json();
    if (!response.ok) {
        const error = new Error(data.error || "请求失败，请稍后重试。");
        error.code = data.code;
        throw error;
    }
    return data;
}

function jobDate(job) {
    return job.published_at ? `${job.published_at} 发布`
        : job.source_updated_at ? `${job.source_updated_at} 更新` : "";
}

function jobMetadata(job) {
    return [job.company, job.city, job.recruitment_label, jobDate(job)].filter(Boolean).join("　");
}

const companyLogos = new Map([
    ["快手", "kuaishou.ico"], ["京东", "jd.ico"], ["哔哩哔哩", "bilibili.ico"], ["字节跳动", "bytedance.png"],
    ["小红书", "xiaohongshu.png"], ["滴滴", "didi.ico"], ["百度", "baidu.png"],
    ["网易", "netease.png"], ["美团", "meituan.ico"], ["腾讯", "tencent.png"],
]);

function markCompany(mark, name) {
    mark.setAttribute("aria-hidden", "true");
    mark.hidden = !name;
    mark.textContent = name?.slice(0, 1) || "";
    const file = companyLogos.get(name);
    if (!file) return;

    const image = new Image();
    image.alt = "";
    image.onerror = () => image.replaceWith(name.slice(0, 1));
    image.src = logoUrl + file;
    mark.replaceChildren(image);
}

function syncCompanies() {
    for (const button of document.querySelectorAll("#companies button")) {
        button.setAttribute("aria-pressed", String(button.value === companyFilter.value));
    }
}

async function loadCompanies() {
    try {
        const { companies } = await fetchJson(companiesUrl);
        const selected = companyFilter.value;
        const options = companies.map((company) => new Option(company, company));
        companyFilter.replaceChildren(new Option("全部公司", ""), ...options);
        companyFilter.value = companies.includes(selected) ? selected : "";
        document.querySelector("#companies").replaceChildren(...companies.map(name => {
            const button = document.createElement("button");
            button.value = name;
            const mark = matchText("span", "", "company-logo");
            markCompany(mark, name);
            button.append(mark, name);
            button.onclick = () => {
                companyFilter.value = companyFilter.value === name ? "" : name;
                form.requestSubmit();
            };
            return button;
        }));
        syncCompanies();
    } catch {
        // A list request displays the same connection error and offers a retry.
    }
}

async function loadJobs(page) {
    listRequest?.abort();
    listRequest = new AbortController();
    const { signal } = listRequest;
    const params = new URLSearchParams(filters);
    params.set("page", String(page));
    currentPage = page;
    list.setAttribute("aria-busy", "true");
    list.replaceChildren();
    pagination.hidden = true;
    retry.hidden = true;
    status.textContent = "正在加载岗位…";

    try {
        const data = await fetchJson(`${jobsUrl}?${params}`, signal);
        if (signal.aborted) return;

        renderDaily(data.daily);
        const rows = document.createDocumentFragment();
        for (const job of data.jobs) {
            const row = rowTemplate.content.cloneNode(true);
            row.querySelector(".job-title").textContent = job.title;
            markCompany(row.querySelector(".company-logo"), job.company);
            row.querySelector(".employer").textContent = job.company;
            row.querySelector(".location span").textContent = job.city;
            row.querySelector(".channel").textContent = job.recruitment_label;
            row.querySelector(".channel").dataset.type = job.recruitment_type;
            row.querySelector(".new").hidden = job.added_on !== added.max;
            for (const skill of job.skills.slice(0, 5)) {
                row.querySelector(".job-tags").append(matchText("span",skill));
            }
            window.careerApp.bindSave(row.querySelector(".save-job"),job);
            row.querySelector(".job-date").textContent = jobDate(job);
            const button = row.querySelector(".job-detail-button");
            button.setAttribute("aria-label", `${button.textContent.trim()}：${job.title}`);
            row.querySelector(".job-row").addEventListener("click", () => loadDetail(job));
            rows.append(row);
        }
        list.replaceChildren(rows);
        currentPage = data.page;
        status.textContent = data.total
            ? `${filters.has("added") ? filters.get("added") + " 新增 " : "共 "}${numberFormat.format(data.total)} 个岗位`
            : filters.has("added") ? filters.get("added") + " 暂无符合条件的新增岗位。"
            : filters.size ? "没有符合条件的岗位。" : "还没有岗位，爬虫入库后会在这里显示。";

        const pages = Math.ceil(data.total / data.page_size);
        if (pages > 1) {
            pageNumber.textContent = `第 ${currentPage} / ${pages} 页`;
            previous.disabled = currentPage <= 1;
            next.disabled = currentPage >= pages;
            pagination.hidden = false;
        }
    } catch (error) {
        if (signal.aborted) return;
        status.textContent = error.message;
        retry.hidden = false;
    } finally {
        if (!signal.aborted) list.setAttribute("aria-busy", "false");
    }
}

async function loadDetail(job, { resumeAnalysis = false } = {}) {
    detailRequest?.abort();
    matchRequest?.abort();
    detailRequest = new AbortController();
    const { signal } = detailRequest;
    markCompany(detailLogo, job.company);
    document.querySelector("#detail-save").hidden = true;
    detailTitle.textContent = job.title || "岗位详情";
    detailMeta.textContent = jobMetadata(job);
    detailStatus.textContent = "正在加载岗位详情…";
    responsibilitiesSection.hidden = requirementsSection.hidden = officialLink.hidden = matchSection.hidden = true;
    matchResult.hidden = matchResumeLink.hidden = true;
    matchEvidenceSection.open = false;
    matchStatus.textContent = "";
    analyzeResume.disabled = false;
    officialLink.removeAttribute("href");
    dialog.showModal();
    dialog.querySelector(".dialog-content").scrollTop = 0;
    analyzeResume.textContent = "分析岗位匹配度";

    try {
        const path = `${encodeURIComponent(job.source)}/${encodeURIComponent(job.source_job_id)}`;
        const detail = await fetchJson(`${jobsUrl}/${path}`, signal);
        if (signal.aborted) return;

        if (detail.company !== job.company) markCompany(detailLogo, detail.company);
        window.careerApp.bindSave(document.querySelector("#detail-save"),detail);
        detailTitle.textContent = detail.title;
        detailMeta.textContent = jobMetadata(detail);
        responsibilities.textContent = detail.responsibilities || "";
        requirements.textContent = detail.requirements || "";
        responsibilitiesSection.hidden = !detail.responsibilities;
        requirementsSection.hidden = !detail.requirements;
        detailStatus.textContent = (detail.responsibilities || detail.requirements) ? "" : "暂无岗位描述。";
        matchUrl = `${jobsUrl}/${path}/match`;
        const editUrl = new URL(resumeUrl);
        editUrl.searchParams.set("match_source", job.source);
        editUrl.searchParams.set("match_job_id", job.source_job_id);
        matchResumeLink.href = editUrl;
        matchSection.hidden = !(detail.responsibilities || detail.requirements);
        if (detail.apply_url) {
            officialLink.href = detail.apply_url;
            officialLink.dataset.source = detail.source;
            officialLink.dataset.jobId = detail.source_job_id;
            officialLink.hidden = false;
        }
        if (resumeAnalysis && !matchSection.hidden) loadMatch();
    } catch (error) {
        if (!signal.aborted) detailStatus.textContent = error.message;
    }
}

function matchText(tag, text, className) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    element.textContent = text;
    return element;
}

function renderMatchEvidence(row, coverage) {
    const result = row.manual ? "需自行核对" : coverage === 1 ? "找到相关内容" : coverage > 0 ? "部分体现" : "待补充";
    const entry = document.createElement("li");
    entry.append(matchText("strong", result), matchText("p", row.requirement));
    if (row.missing?.length) entry.append(matchText("p", "未体现 · " + row.missing.join("、"), "missing"));
    for (const item of row.evidence) {
        entry.append(matchText("p", `${item.area} · ${item.text}`, "match-note"));
    }
    return entry;
}

function renderMatch(data) {
    matchScore.textContent = data.score === null ? "待核对" : data.score + "%";
    matchScore.style.setProperty("--score", (data.score || 0) + "%");
    matchGap.textContent = data.score === null ? "可自动比对的信息不足，请逐项核对。"
        : data.score === 100 ? "可识别的要求都有相关证据，请再核对资格条件。" : `距完整覆盖还差 ${100 - data.score} 分`;
    const summary = document.querySelector("#match-summary");
    summary.replaceChildren();
    for (const [label, items, color] of [["简历已体现", data.strengths, "strength"], ["优先补充", data.missing, "missing"]]) {
        if (!items.length) continue;
        const line = matchText("p", "", color);
        line.append(matchText("strong", label), ...items.map(term => matchText("span", term)));
        summary.append(line);
    }
    matchGroups.replaceChildren(...data.groups.map((group) => {
        const row = document.createElement("li");
        const percent = Math.round(group.coverage * 100);
        const progress = document.createElement("progress");
        progress.max = 100;
        progress.value = percent;
        progress.setAttribute("aria-label", group.label);
        row.append(matchText("span", group.label), progress, matchText("span", `${percent}%`));
        return row;
    }));
    matchGatesSection.hidden = !data.gates.length;
    matchGates.replaceChildren(...data.gates.map((row) => renderMatchEvidence(row, Number(Boolean(row.evidence.length)))));
    matchEvidenceSection.hidden = !data.criteria.length;
    const orderedCriteria = [...data.criteria].sort((first, second) => first.coverage - second.coverage);
    matchEvidence.replaceChildren(...orderedCriteria.map((row) => renderMatchEvidence(row, row.coverage)));
    matchSuggestionsSection.hidden = !data.suggestions.length;
    matchSuggestions.replaceChildren(...data.suggestions.map((item) => {
        const row = document.createElement("li");
        row.append(matchText("strong", item.area), matchText("p", item.requirement, "match-note"));
        if (item.original) row.append(matchText("p", `简历原文 · ${item.original}`, "match-note"));
        if (item.draft) {
            const copy = matchText("button", "复制改写", "copy");
            copy.type = "button";
            copy.onclick = async () => {
                try {
                    await navigator.clipboard.writeText(item.draft);
                    copy.textContent = "已复制";
                } catch { copy.textContent = "请选中文字复制"; }
            };
            row.append(matchText("p", item.draft, "draft"), copy);
        }
        row.append(matchText("p", item.question));
        return row;
    }));
    matchResult.hidden = false;
    matchResumeLink.textContent = "编辑简历并重新匹配";
    matchResumeLink.hidden = false;
}

async function loadMatch() {
    matchRequest?.abort();
    matchRequest = new AbortController();
    const { signal } = matchRequest;
    analyzeResume.disabled = true;
    analyzeResume.textContent = "分析中…";
    matchResult.hidden = matchResumeLink.hidden = true;
    matchStatus.textContent = "正在分析简历…";
    try {
        const url = matchUrl;
        const data = await fetchJson(url, signal, {
            method: "POST",
            body: new URLSearchParams({ csrf_token: csrfToken, rules_only: "1" }),
        });
        if (signal.aborted) return;
        renderMatch(data);
        if (!matchHelp || !data.suggestions.length) {
            matchStatus.textContent = "分析完成，已显示规则建议。";
            return;
        }
        matchStatus.textContent = "匹配分析已完成，正在生成改写建议…";
        const refined = await fetchJson(url, signal, {
            method: "POST",
            body: new URLSearchParams({ csrf_token: csrfToken }),
        });
        if (signal.aborted) return;
        renderMatch(refined);
        if (refined.suggestion_source === "llm") {
            matchStatus.textContent = refined.suggestions.some((item) => item.draft)
                ? "分析完成。请核对改写草稿后再更新简历。" : "分析完成。";
        } else {
            matchStatus.textContent = refined.suggestion_source === "fallback"
                ? "模型建议暂时不可用，已显示规则建议。" : "分析完成，已显示规则建议。";
        }
    } catch (error) {
        if (signal.aborted) return;
        if (matchResult.hidden) {
            matchStatus.textContent = error.message;
            if (error.code === "resume_required") {
                matchResumeLink.textContent = "上传或填写简历";
                matchResumeLink.hidden = false;
            }
        } else {
            matchStatus.textContent = "模型建议暂时不可用，已显示规则建议。";
        }
    } finally {
        if (!signal.aborted) {
            analyzeResume.disabled = false;
            analyzeResume.textContent = matchResult.hidden ? "分析岗位匹配度" : "重新分析";
        }
    }
}

form.addEventListener("submit", (event) => {
    event.preventDefault();
    filters = new URLSearchParams();
    for (const [key, value] of new FormData(form)) {
        if (value.trim()) filters.set(key, value.trim());
    }
    for (const chip of cityChips) {
        chip.setAttribute("aria-pressed", String(cityInput.value.trim().replace(/市$/, "") === chip.dataset.city));
    }
    for (const chip of skillChips) {
        if (chip.getAttribute("aria-pressed") === "true") filters.append("skill", chip.textContent);
    }
    syncCompanies();
    loadJobs(1);
});
for (const chip of skillChips) {
    chip.onclick = () => {
        chip.setAttribute("aria-pressed", String(chip.getAttribute("aria-pressed") !== "true"));
        form.requestSubmit();
    };
}
form.addEventListener("reset", () => {
    for (const chip of skillChips) chip.setAttribute("aria-pressed","false");
    requestAnimationFrame(() => form.requestSubmit());
});
form.addEventListener("change", (event) => {
    if (event.target.matches("select")) form.requestSubmit();
});
for (const chip of cityChips) {
    chip.addEventListener("click", () => {
        cityInput.value = chip.getAttribute("aria-pressed") === "true" ? "" : chip.dataset.city;
        form.requestSubmit();
    });
}
retry.addEventListener("click", () => {
    loadCompanies();
    loadJobs(currentPage);
});
function goToPage(page) {
    loadJobs(page);
    document.querySelector(".results").scrollIntoView();
}
previous.addEventListener("click", () => goToPage(currentPage - 1));
next.addEventListener("click", () => goToPage(currentPage + 1));
analyzeResume.addEventListener("click", loadMatch);
dialog.addEventListener("close", () => {
    detailRequest?.abort();
    matchRequest?.abort();
    const url = new URL(location.href);
    if (url.searchParams.has("match_job_id")) {
        url.searchParams.delete("match_source");
        url.searchParams.delete("match_job_id");
        history.replaceState(history.state, "", url);
    }
});

document.addEventListener("DOMContentLoaded", () => {
    loadCompanies();
    loadJobs(1);
    if (matchSource && matchJobId) {
        loadDetail({ source: matchSource, source_job_id: matchJobId }, { resumeAnalysis: resumeMatch === "1" });
    }
});
