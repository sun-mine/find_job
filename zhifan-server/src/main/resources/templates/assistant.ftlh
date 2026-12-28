<#import "design.ftlh" as ui>
<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>网申助手 · 互联网招聘</title>
<link rel="stylesheet" href="/static/jobs.css?v=assistant1">
<style>
main.page{max-width:920px;margin:22px auto 64px}
.sky{padding:34px;border-radius:20px}
.sky p{max-width:420px;margin:10px 0 22px}
.sky a{position:relative}
section{margin-top:18px;padding:26px 32px;background:white;border-radius:16px;border:1px solid var(--line)}
section p,li{margin-top:12px;line-height:1.85}
ol{padding-left:22px}
code{color:var(--blue);font-size:14px;overflow-wrap:anywhere}
@media(max-width:760px){.scenery{display:none}.sky,section{padding:20px}.sky h1{font-size:26px}}
</style></head>
<body>
<header class="topbar"><div class="login-nav"><@ui.brand/><a href="/">返回岗位</a></div></header>
<main class="page">
<div class="sky"><@ui.scenery/>
<h1>网申助手</h1>
<p>在招聘官网旁打开自己的简历，先核对，再填写。支持桌面版 Chrome 和 Edge。</p>
<a class="button button-primary" download href="/static/find-job-extension.zip?v=1.1.1">下载浏览器插件 · 1.1.1</a></div>
<section><h2>安装到浏览器</h2>
<ol>
<li>下载并解压到固定目录，保留包含 <code>manifest.json</code> 的文件夹。</li>
<li>在 Chrome 地址栏输入 <code>chrome://extensions</code>，或在 Edge 输入 <code>edge://extensions</code>。</li>
<li>开启开发者模式，选择「加载已解压的扩展程序」，选中刚才的文件夹。安装后刷新岗位页和已打开的招聘官网。升级时请先用新版解压文件更新原目录，在扩展管理页点击网申助手的「重新加载」，然后刷新两个网页。</li>
</ol></section>
<section><h2>第一次填写</h2>
<ol>
<li>登录本站，在<a href="/resume">我的简历</a>中保存个人资料，然后打开岗位详情，点击「带简历前往」。请保持本站标签页打开。</li>
<li>在公司官网登录，进入简历编辑页。若侧栏未出现，点击工具栏的网申助手图标。</li>
<li>选择「读取我的简历并预览」，核对版本，编辑并勾选需要填写的项目。打开编辑表单后会自动扫描。如果看到「待指定输入框」，点击「定位」，核对蓝框位置后选择对应的简历内容。手动修改预览后，添加新的经历栏或切换步骤请点击「重新识别」。</li>
<li>性别可在预览中单次选择。需要下次复用时，展开「补充网申资料」，选择性别并保存到账号。插件不会猜测性别，官网已有选择时会保留。</li>
<li>检查官网内容并手动提交。在侧栏确认已提交后，进度会同步到<a href="/#board">投递工作台</a>。</li>
</ol></section>
<section><h2>支持范围和数据使用</h2>
<p>腾讯、百度、字节跳动、美团、滴滴、小红书、哔哩哔哩、网易、京东和快手。直接打开支持的官网也能填写，岗位关联、AI 草稿和进度同步需从本站带简历前往。</p>
<p>插件根据标签识别页面中的标准输入框、下拉框和文件框。支持同源嵌入表单和部分可编辑文本区。特殊选择器、只读组件和外部嵌入页面需手动选择或使用「复制简历内容到特殊控件」。插件不会点击最终提交。部分官网会在字段变化时自动保存，附件请单独勾选并确认。</p>
<p>简历在侧栏临时使用，断开连接可清除预览。仅主动保存的补充资料会写回本站，清空简历时同步删除。点击 AI 起草会把问题、岗位要求和相关简历片段发给模型，核实后再使用。</p></section>
</main></body></html>
