<#import "design.ftlh" as ui>
<!doctype html>
<html lang="zh-CN">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>登录 · 互联网招聘</title>
    <link rel="stylesheet" href="/static/jobs.css?v=daily2">
    <script src="/static/login.js" defer></script>
</head>
<body class="login-body">
    <header class="login-nav">
        <@ui.brand/>
    </header>

    <main class="login-main">
        <div class="login-landscape"><@ui.scenery/></div>
        <section class="login-card" aria-labelledby="login-title">
            <h1 id="login-title">账号登录</h1>
            <p class="intro">查看最新技术岗位，了解你的简历与岗位有多匹配。</p>
            <#if error?has_content>
            <p class="login-error" id="login-error" role="alert">${error}</p>
            </#if>
            <#if csrf_token?has_content>
            <form class="login-form" method="post" action="/login"
                  <#if error?has_content>aria-describedby="login-error"</#if>>
                <input type="hidden" name="csrf_token" value="${csrf_token}">
                <label class="filter">
                    <span>用户名</span>
                    <input name="username" type="text" value="${username}" autocomplete="username"
                           autocapitalize="none" maxlength="50" required>
                </label>
                <div class="filter">
                    <label for="login-password">密码</label>
                    <div class="password-field">
                        <input id="login-password" name="password" type="password" autocomplete="current-password" required>
                        <button class="password-toggle" type="button" aria-controls="login-password" hidden>显示</button>
                    </div>
                </div>
                <button class="button button-primary" type="submit">登录</button>
            </form>
            <p class="login-help">还没有账号？ <a href="/register">立即注册</a></p>
            </#if>
        </section>
    </main>
</body>
</html>
