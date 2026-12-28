<#import "design.ftlh" as ui>
<!doctype html>
<html lang="zh-CN">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>我的简历 · 互联网招聘</title>
    <link rel="stylesheet" href="/static/jobs.css?v=daily2">
</head>
<body>
    <div class="topbar"><div class="page login-nav"><@ui.brand/><span class="account-name">${username}</span></div></div>
    <main class="page resume-page">
        <header class="page-heading">
            <p><a class="button button-secondary" href="/#versions">简历版本、AI 优化与导出</a> <a class="button button-secondary" href="/assistant">网申助手下载</a></p>
            <div class="page-heading-row">
                <h1>我的简历</h1>
                <a class="button button-secondary" href="/${matchQuery}">${matching?then('返回岗位详情','返回岗位列表')}</a>
            </div>
            <#if matching>
            <p>上传简历或手动填写经历、技能和教育信息。保存后会返回岗位详情并开始匹配。</p>
            <#if aiEnabled>
            <p>生成建议时会向模型发送岗位要求和相关简历片段。</p>
            </#if>
            </#if>
        </header>

        <#if getMethod>
            <#list messages as message>
            <p class="resume-notice" role="status">${message}</p>
            </#list>
        </#if>
        <#if error?has_content>
        <p class="login-error" role="alert">${error}</p>
        </#if>
        <#if attachment?has_content>
        <p class="resume-notice">已保存附件 <a href="/resume/attachment" download>${attachment}</a></p>
        </#if>
        <#if preview && !error?has_content>
        <p class="resume-notice" role="status">${versionPreview?then("版本已载入。","解析完成。")}请核对和补充下方信息，确认后保存。</p>
        </#if>
        <#if !preview>
        <form class="resume-card" method="post" enctype="multipart/form-data" action="/resume/parse${matchQuery}">
            <input type="hidden" name="csrf_token" value="${csrf_token}">
            <input type="hidden" name="version" value="${version}">
            <h2><@ui.icon key="upload"/>导入简历</h2>
            <p class="resume-help">请在 24 小时内确认导入。确认保存后，以简历姓名和唯一编号保存原件，替换旧附件。手动填写或粘贴文字会保留已有附件。</p>
            <div class="resume-inputs">
                <label class="filter" for="resume-file">
                    <span>上传文件</span>
                    <input id="resume-file" name="resume_file" type="file" accept=".pdf,.docx,.txt" aria-describedby="resume-file-help">
                    <small id="resume-file-help">PDF（可选中文字）、DOCX 或 TXT，最大 5 MB。</small>
                </label>
                <label class="filter" for="resume-text">
                    <span>或粘贴简历文字</span>
                    <textarea id="resume-text" name="resume_text" rows="3" maxlength="${max_text_chars}">${pasted}</textarea>
                </label>
            </div>
            <button class="button button-primary" type="submit">解析简历</button>
        </form>
        </#if>

        <form class="resume-editor" method="post" action="/resume/save${matchQuery}" autocomplete="off">
            <input type="hidden" name="csrf_token" value="${csrf_token}">
            <input type="hidden" name="version" value="${version}">
            <input type="hidden" name="upload_token" value="${upload_token}">
            <section class="resume-card" aria-labelledby="personal-heading">
                <h2 id="personal-heading"><@ui.icon key="resume"/>个人信息</h2>
                <div class="resume-inputs">
                    <#list personal_fields as key, labels>
                    <label class="filter" for="resume-${key}">
                        <span>${labels}<#if key == 'name' && upload_token?has_content>（用于附件命名，必填）</#if></span>
                        <input<#if key == 'name' && upload_token?has_content> required</#if> id="resume-${key}" name="${key}" value="${fields[key]!""}"
                               maxlength="255"<#if key == 'email' || key == 'phone'> inputmode="${(key == 'email')?then('email','tel')}"</#if>>
                    </label>
                    </#list>
                </div>
            </section>
            <section class="resume-card" aria-labelledby="experience-heading">
                <h2 id="experience-heading"><@ui.icon key="case"/>经历与技能</h2>
                <p class="resume-help" id="resume-entry-help">同一栏内可用空行分隔多条内容。</p>
                <div class="resume-inputs">
                    <#list section_fields as key, labels>
                    <label class="filter" for="resume-${key}">
                        <span>${labels}</span>
                        <textarea id="resume-${key}" name="${key}" rows="5" maxlength="${max_text_chars}" aria-describedby="resume-entry-help">${fields[key]!""}</textarea>
                    </label>
                    </#list>
                </div>
            </section>
            <div class="resume-actions">
                <button class="button button-primary" type="submit">${matching?then('保存并分析匹配度','保存简历')}</button>
                <#if preview>
                <button class="button button-secondary" type="submit" formnovalidate formaction="/resume/cancel${matchQuery}">取消导入</button>
                </#if>
                <button class="button danger" id="clear-open" type="button">清空内容</button>
            </div>
        </form>
        <dialog id="clear-dialog" aria-labelledby="clear-title">
            <h2 id="clear-title">确定清空简历吗？</h2>
            <p>将永久删除当前账号的简历信息、网申补充资料、全部简历版本、模拟面试记录、学习计划、岗位推荐消息、已保存的附件和临时上传文件。本页未保存的修改也会丢失。账号会保留。</p>
            <form method="post" action="/resume/clear${matchQuery}">
                <input type="hidden" name="csrf_token" value="${csrf_token}">
                <input type="hidden" name="version" value="${version}">
                <button class="button button-secondary" type="button" id="clear-cancel" autofocus>取消</button>
                <button class="button danger" name="confirm" value="clear" type="submit">确认清空</button>
            </form>
        </dialog>
        <script>
            const confirmClear = document.querySelector('#clear-dialog');
            document.querySelector('#clear-open').onclick = () => confirmClear.showModal();
            document.querySelector('#clear-cancel').onclick = () => confirmClear.close();
        </script>
    </main>
</body>
</html>
