<#import "design.ftlh" as ui>
<!doctype html>
<html lang="zh-CN">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>互联网招聘</title>
    <link rel="stylesheet" href="/static/jobs.css?v=smart261226b">
    <script src="/static/jobs.js?v=smart261226b" defer></script>
    <link rel="stylesheet" href="/static/career.css?v=zhifan4">
    <script src="/static/career.js?v=zhifan4" defer></script>
</head>
<body data-logo-url="/static/logos/" data-jobs-url="/api/jobs" data-companies-url="/api/jobs/companies"
      <#if matching>data-match-source="${matchSource}" data-match-job-id="${matchId}"
      data-resume-match="${resume_match?then('1','0')}"</#if>>
    <header class="topbar">
        <div class="page navigation">
            <@ui.brand/>
            <#if demo><small>模拟数据</small></#if>
            <#if tunnel><small>已连接业务库</small></#if>
            <nav aria-label="主导航">
                <a href="#jobs" aria-current="page">找岗位</a>
                <a href="#recommend">为我推荐</a>
                <a href="#market">招聘风向标</a>
                <a href="#board">投递工作台</a>
                <a href="/resume">我的简历</a>
                <a href="#practice">AI 面试</a>
                <a href="#inbox">个人中心<span id="unread" hidden></span></a>
                <#if superadmin><a href="/admin">账号管理</a></#if>
            </nav>
            <form class="account-actions" method="post" action="/logout">
                <span class="avatar">${avatar}</span>
                <span class="account-name">${username}</span>
                <input type="hidden" name="csrf_token" value="${csrf_token}">
                <button type="submit" aria-label="退出登录" title="退出登录"><@ui.icon key="exit"/><span>退出登录</span></button>
            </form>
        </div>
    </header>
    <main class="page jobs-page">
        <div class="sky">
            <@ui.scenery/>
            <h1>发现技术岗位</h1>
            <p>实习、校招和社招<span>每天中午 12 点更新</span></p>
        </div>
        <div class="smart-link"><a href="#smart">智能求职助手 →</a><span>用一句话找岗位，查看简历匹配与面试建议</span></div>
        <form id="job-filters" class="filters" role="search" aria-label="筛选岗位">
            <div class="search-fields">
                <label><@ui.icon key="search"/>
                    <input name="q" type="search" aria-label="关键词" placeholder="岗位、公司或技能" maxlength="80">
                </label>
                <label><@ui.icon key="case"/>
                    <select name="type" aria-label="招聘类型">
                        <option value="">全部类型</option>
                        <#list recruitment_types as value, label>
                        <option value="${value}">${label}</option>
                        </#list>
                    </select>
                </label>
                <label><@ui.icon key="company"/>
                    <select name="company" id="company-filter" aria-label="公司">
                        <option value="">全部公司</option>
                    </select>
                </label>
                <label><@ui.icon key="city"/>
                    <input name="city" type="search" aria-label="工作地点" placeholder="工作地点" maxlength="80">
                </label>
                <button class="button button-primary" type="submit">搜索</button>
            </div>
            <div class="popular-cities" role="group" aria-label="热门城市">
                <span>热门城市</span>
                <#list popular_cities as city>
                <button class="city-chip" type="button" data-city="${city}" aria-pressed="false">${city}</button>
                </#list>
                <button type="reset" id="reset">重置筛选</button>
            </div>
            <div class="popular-cities skill-bar" role="group" aria-label="技能筛选">
                <span>岗位技能</span>
                <#list ['Java','Python','C++','Go','SQL','Redis','MySQL','Spring Boot','大模型','Agent','RAG','PyTorch','Docker'] as name>
                <button class="city-chip skill-chip" type="button" aria-pressed="false">${name}</button>
                </#list>
                <small>多选需同时包含</small>
            </div>
        </form>
        <div class="workspace">
            <div class="side">
                <aside class="daily-panel">
                    <h2><@ui.icon key="calendar"/>每日新增</h2>
                    <div id="daily-bars"></div>
                    <label>选择日期 <input id="added" name="added" type="date" form="job-filters"></label>
                    <small>按北京时间统计全站首次收录的岗位。</small>
                </aside>
                <aside class="company-panel">
                    <h2><@ui.icon key="company"/>按公司找岗位</h2>
                    <div id="companies"></div>
                </aside>
            </div>
            <section class="results" aria-label="岗位列表">
                <div class="results-header">
                    <button type="button" id="show-all" disabled>全部岗位</button>
                    <button type="button" id="show-today" disabled>今日新增 <span id="today-count"></span></button>
                    <p id="job-status" role="status">正在加载岗位…</p>
                    <button id="retry-jobs" class="button button-secondary" type="button" hidden>重新加载</button>
                </div>
                <ul id="job-list" class="job-list" aria-busy="true"></ul>
                <nav id="pagination" class="pagination" aria-label="分页" hidden>
                    <button id="previous-page" class="button button-secondary" type="button">上一页</button>
                    <span id="page-number"></span>
                    <button id="next-page" class="button button-secondary" type="button">下一页</button>
                </nav>
            </section>
        </div>
        <noscript>请启用 JavaScript 以加载岗位。</noscript>
    </main>

    <main class="page hub" id="career" hidden></main>
    <dialog id="edit-track" aria-labelledby="edit-title"></dialog>
    <div id="toast" role="status" hidden></div>
    <template id="job-row">
        <li class="job-row">
            <span class="company-logo"></span>
            <div class="job-info">
                <h2 class="job-title"></h2>
                <p class="job-meta">
                    <span class="employer"></span>
                    <span class="location"><@ui.icon key="city"/><span></span></span>
                    <span class="channel"></span>
                    <span class="new" hidden>今日新增</span>
                </p>
                <div class="job-tags"></div>
            </div>
            <button class="save-job" type="button" disabled>收藏</button>
            <div class="job-end">
                <button class="job-detail-button" type="button">查看详情 <@ui.icon key="arrow"/></button>
                <span class="job-date"></span>
            </div>
        </li>
    </template>

    <dialog id="job-dialog" aria-labelledby="detail-title">
        <header class="dialog-header">
            <span id="detail-logo" class="company-logo" hidden></span>
            <div>
                <h2 id="detail-title">岗位详情</h2>
                <p id="detail-meta" class="job-meta"></p>
            </div>
            <form method="dialog">
                <button class="close" type="submit" autofocus aria-label="关闭"><@ui.icon key="close"/></button>
            </form>
        </header>
        <div class="dialog-content">
            <p id="detail-status" role="status"></p>
            <section id="job-match-section" class="job-match" aria-labelledby="job-match-heading" hidden>
                <div class="match-tools">
                    <div>
                    <h3 id="job-match-heading"><@ui.icon key="spark"/>简历匹配分析</h3>
                <#if aiEnabled>
                <p id="match-help" class="match-note">生成建议时会将岗位要求和相关简历片段发送给 AI。</p>
                </#if>
                    </div>
                <button id="analyze-resume" class="button button-primary" type="button"<#if aiEnabled> aria-describedby="match-help"</#if>>分析岗位匹配度</button>
                </div>
                <p id="match-status" class="match-note" role="status"></p>
                <a id="match-resume-link" class="button button-secondary" href="/resume" hidden>打开我的简历</a>
                <div id="match-result" class="match-result" hidden>
                    <div class="scoreboard">
                        <div class="score-label"><p id="match-score" class="match-score"></p>
                        <p id="match-gap" class="match-note"></p>
                        </div>
                        <ul id="match-groups" class="match-groups"></ul>
                    </div>
                    <div id="match-summary"></div>
                    <p class="match-note">按必需技能 40%、相关经历 30%、岗位职责 20%、加分项 10% 加权。仅计算能比对的项目，未出现的类别会按比例分配权重。资格条件请单独核对。</p>
                    <section id="match-gates-section" hidden>
                        <h4>资格条件核对</h4>
                        <ul id="match-gates" class="match-items"></ul>
                    </section>
                    <section id="match-suggestions-section" hidden>
                        <h4>简历修改建议</h4>
                        <ol id="match-suggestions" class="match-items"></ol>
                    </section>
                    <details id="match-evidence-section">
                        <summary>逐条匹配依据</summary>
                        <ul id="match-evidence" class="match-items"></ul>
                    </details>
                </div>
            </section>
            <section id="responsibilities-section" hidden>
                <h3>岗位职责</h3>
                <p id="responsibilities" class="job-description"></p>
            </section>
            <section id="requirements-section" hidden>
                <h3>任职要求</h3>
                <p id="requirements" class="job-description"></p>
            </section>
        </div>
        <footer>
            <a id="assistant-help" href="/assistant" target="_blank" rel="noopener">网申助手</a>
            <button id="detail-save" class="save-job" type="button" hidden>收藏</button>
            <a id="official-job-link" class="button button-secondary" target="_blank" rel="noopener noreferrer" hidden>前往招聘官网</a>
        </footer>
    </dialog>
</body>
</html>
