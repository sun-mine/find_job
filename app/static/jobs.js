const { jobsUrl, companiesUrl } = document.body.dataset;
const form = document.querySelector("#job-filters");
const companyFilter = document.querySelector("#company-filter");
const cityInput = form.elements.city;
const cityChips = [...document.querySelectorAll(".city-chip")];
const list = document.querySelector("#job-list");
const rowTemplate = document.querySelector("#job-row");
const status = document.querySelector("#job-status");
const retry = document.querySelector("#retry-jobs");
const pagination = document.querySelector("#pagination");
const previous = document.querySelector("#previous-page");
const next = document.querySelector("#next-page");
const pageNumber = document.querySelector("#page-number");
const dialog = document.querySelector("#job-dialog");
const detailTitle = document.querySelector("#detail-title");
const detailMeta = document.querySelector("#detail-meta");
const detailStatus = document.querySelector("#detail-status");
const responsibilitiesSection = document.querySelector("#responsibilities-section");
const requirementsSection = document.querySelector("#requirements-section");
const responsibilities = document.querySelector("#responsibilities");
const requirements = document.querySelector("#requirements");
const officialLink = document.querySelector("#official-job-link");
const numberFormat = new Intl.NumberFormat("zh-CN");

let filters = new URLSearchParams();
let currentPage = 1;
let listRequest;
let detailRequest;

async function fetchJson(url, signal) {
    const response = await fetch(url, { signal, headers: { Accept: "application/json" } });
    if (!response.headers.get("Content-Type")?.includes("application/json")) {
        throw new Error("服务器暂时无法返回数据，请稍后重试。");
    }
    const data = await response.json();
    if (!response.ok) {
        throw new Error(data.error || "请求失败，请稍后重试。");
    }
    return data;
}

function jobMetadata(job) {
    const date = job.published_at ? `${job.published_at} 发布`
        : job.source_updated_at ? `${job.source_updated_at} 更新` : "";
    return [job.company, job.city, job.recruitment_label, job.job_category, date].filter(Boolean).join(" · ");
}

async function loadCompanies() {
    try {
        const { companies } = await fetchJson(companiesUrl);
        const selected = companyFilter.value;
        const options = companies.map((company) => new Option(company, company));
        companyFilter.replaceChildren(new Option("全部公司", ""), ...options);
        companyFilter.value = companies.includes(selected) ? selected : "";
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

        const rows = document.createDocumentFragment();
        for (const job of data.jobs) {
            const row = rowTemplate.content.cloneNode(true);
            row.querySelector(".job-title").textContent = job.title;
            row.querySelector(".job-meta").textContent = jobMetadata(job);
            const button = row.querySelector(".job-detail-button");
            button.setAttribute("aria-label", `查看详情：${job.title}`);
            button.addEventListener("click", () => loadDetail(job));
            rows.append(row);
        }
        list.replaceChildren(rows);
        currentPage = data.page;
        status.textContent = data.total
            ? `共 ${numberFormat.format(data.total)} 个岗位`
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

async function loadDetail(job) {
    detailRequest?.abort();
    detailRequest = new AbortController();
    const { signal } = detailRequest;
    detailTitle.textContent = job.title;
    detailMeta.textContent = jobMetadata(job);
    detailStatus.textContent = "正在加载岗位详情…";
    responsibilitiesSection.hidden = requirementsSection.hidden = officialLink.hidden = true;
    officialLink.removeAttribute("href");
    dialog.showModal();

    try {
        const path = `${encodeURIComponent(job.source)}/${encodeURIComponent(job.source_job_id)}`;
        const detail = await fetchJson(`${jobsUrl}/${path}`, signal);
        if (signal.aborted) return;

        detailTitle.textContent = detail.title;
        detailMeta.textContent = jobMetadata(detail);
        responsibilities.textContent = detail.responsibilities || "";
        requirements.textContent = detail.requirements || "";
        responsibilitiesSection.hidden = !detail.responsibilities;
        requirementsSection.hidden = !detail.requirements;
        detailStatus.textContent = (detail.responsibilities || detail.requirements) ? "" : "暂无岗位描述。";
        if (detail.apply_url) {
            officialLink.href = detail.apply_url;
            officialLink.hidden = false;
        }
    } catch (error) {
        if (!signal.aborted) detailStatus.textContent = error.message;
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
    loadJobs(1);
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
previous.addEventListener("click", () => loadJobs(currentPage - 1));
next.addEventListener("click", () => loadJobs(currentPage + 1));
dialog.addEventListener("close", () => detailRequest?.abort());

loadCompanies();
loadJobs(1);
