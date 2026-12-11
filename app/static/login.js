const password = document.querySelector('#login-password');
const toggle = document.querySelector('.password-toggle');

if (password && toggle) {
    toggle.hidden = false;
    toggle.setAttribute('aria-label', '显示密码');
    toggle.addEventListener('click', () => {
        const reveal = password.type === 'password';
        password.type = reveal ? 'text' : 'password';
        toggle.textContent = reveal ? '隐藏' : '显示';
        toggle.setAttribute('aria-label', reveal ? '隐藏密码' : '显示密码');
    });
}
