<#import "design.ftlh" as ui>
<!doctype html>
<html lang="zh-CN">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>${registering?then('注册','账号管理')} · 互联网招聘</title>
    <link rel="stylesheet" href="/static/jobs.css?v=daily2">
</head>
<body class="login-body">
    <header class="login-nav">
        <@ui.brand/>
        <#if registering><a class="button button-secondary" href="/login">返回登录</a>
        <#else><a class="button button-secondary" href="/">返回岗位</a></#if>
    </header>
    <main class="login-main">
        <div class="login-landscape"><@ui.scenery/></div>
        <section class="login-card" aria-labelledby="admin-title">
            <h1 id="admin-title">${registering?then('注册普通账号','开通普通账号')}</h1>
            <p class="intro">${registering?then('注册后将自动登录，进入岗位列表。','新账号可查看岗位、管理自己的简历和分析匹配度。')}</p>
            <#if error?has_content>
            <p class="login-error" role="alert">${error}</p>
            <#elseif !registering && created>
            <p class="resume-notice" role="status">普通账号已创建。</p>
            </#if>
            <form class="login-form" method="post" action="${registering?then("/register","/admin")}">
                <input type="hidden" name="csrf_token" value="${csrf_token}">
                <label class="filter">
                    <span>用户名</span>
                    <input name="username" value="${username}" autocomplete="username" autocapitalize="none"
                           maxlength="${username_limit}" required>
                </label>
                <label class="filter">
                    <span>密码</span>
                    <input name="password" type="password" autocomplete="new-password" required>
                </label>
                <label class="filter">
                    <span>确认密码</span>
                    <input name="password_confirmation" type="password" autocomplete="new-password" required>
                </label>
                <button class="button button-primary" type="submit">${registering?then('注册并登录','创建账号')}</button>
            </form>
        </section>
    </main>
</body>
</html>
