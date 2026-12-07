// main.js - UI utilities: theme, responsive nav, toasts, password strength/toggle, captcha, wishlist, count-up

(function () {
    const savedTheme = localStorage.getItem('hotel_theme');
    if (savedTheme === 'dark' || savedTheme === 'light') {
        document.documentElement.setAttribute('data-theme', savedTheme);
    }

    document.addEventListener('DOMContentLoaded', function () {
        // 1. Dark Mode Toggle
        const themeButtons = document.querySelectorAll('[data-theme-toggle]');
        function syncThemeLabels() {
            const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
            themeButtons.forEach(function (btn) {
                btn.textContent = isDark ? 'Light Mode' : 'Dark Mode';
                btn.setAttribute('aria-pressed', String(isDark));
            });
        }
        syncThemeLabels();

        themeButtons.forEach(function (btn) {
            btn.addEventListener('click', function () {
                const current = document.documentElement.getAttribute('data-theme');
                const next = current === 'dark' ? 'light' : 'dark';
                document.documentElement.setAttribute('data-theme', next);
                localStorage.setItem('hotel_theme', next);
                syncThemeLabels();
            });
        });

        // 2. Mobile Drawer (Manager sidebar) & Guest Mobile Nav
        const sidebar = document.querySelector('.sidebar');
        const backdrop = document.getElementById('sidebar-backdrop');
        const menuBtn = document.getElementById('mobile-menu-toggle');
        const guestMenuBtn = document.getElementById('guest-mobile-toggle');
        const guestNavLinks = document.getElementById('guest-nav-links');

        function closeAllNavs() {
            if (sidebar) sidebar.classList.remove('open');
            if (backdrop) backdrop.classList.remove('open');
            if (menuBtn) menuBtn.setAttribute('aria-expanded', 'false');
            if (guestNavLinks) guestNavLinks.classList.remove('open');
            if (guestMenuBtn) guestMenuBtn.setAttribute('aria-expanded', 'false');
        }

        if (menuBtn && sidebar) {
            menuBtn.addEventListener('click', function () {
                const isOpen = sidebar.classList.toggle('open');
                if (backdrop) backdrop.classList.toggle('open', isOpen);
                menuBtn.setAttribute('aria-expanded', String(isOpen));
            });
        }
        if (guestMenuBtn && guestNavLinks) {
            guestMenuBtn.addEventListener('click', function () {
                const isOpen = guestNavLinks.classList.toggle('open');
                guestMenuBtn.setAttribute('aria-expanded', String(isOpen));
            });
        }
        if (backdrop) backdrop.addEventListener('click', closeAllNavs);

        // User Dropdown (Guest Navbar)
        const ddBtn = document.getElementById('user-dropdown-btn');
        const ddMenu = document.getElementById('user-dropdown-menu');
        if (ddBtn && ddMenu) {
            ddBtn.addEventListener('click', function (e) {
                e.stopPropagation();
                const open = ddMenu.classList.toggle('open');
                ddBtn.setAttribute('aria-expanded', String(open));
            });
            document.addEventListener('click', function () {
                ddMenu.classList.remove('open');
                ddBtn.setAttribute('aria-expanded', 'false');
            });
        }

        // 3. Dismissible & Auto-Hiding Toasts
        document.querySelectorAll('.toast-close').forEach(function (btn) {
            btn.addEventListener('click', function () {
                const toast = this.closest('.message');
                if (toast) toast.remove();
            });
        });

        // 4. Password Show/Hide & Strength Meter
        document.querySelectorAll('[data-toggle-password]').forEach(function (btn) {
            btn.addEventListener('click', function () {
                const input = document.getElementById(this.getAttribute('data-toggle-password'));
                if (!input) return;
                const isPw = input.type === 'password';
                input.type = isPw ? 'text' : 'password';
                this.textContent = isPw ? 'Hide' : 'Show';
            });
        });

        document.querySelectorAll('[data-strength-target]').forEach(function (input) {
            const bar = document.getElementById(input.getAttribute('data-strength-target'));
            const label = document.getElementById(input.getAttribute('data-strength-label'));
            input.addEventListener('input', function () {
                const v = this.value || '';
                let score = 0;
                if (v.length >= 6) score += 1;
                if (v.length >= 10) score += 1;
                if (/[A-Z]/.test(v) && /[0-9]/.test(v)) score += 1;
                if (/[^A-Za-z0-9]/.test(v)) score += 1;
                const widths = ['0%', '25%', '50%', '75%', '100%'];
                const colors = ['#cbd5e1', '#dc2626', '#d97706', '#2563eb', '#15803d'];
                const texts = ['Enter password', 'Weak', 'Fair', 'Good', 'Strong'];
                if (bar) {
                    bar.style.width = widths[score];
                    bar.style.backgroundColor = colors[score];
                }
                if (label) label.textContent = texts[score];
            });
        });

        // 5. Captcha Refresh + Math Challenge Toggle + Lockout Countdown
        const refreshCaptchaBtn = document.getElementById('refresh-captcha-btn');
        const captchaImg = document.getElementById('captcha-image');
        if (refreshCaptchaBtn && captchaImg) {
            const baseUrl = captchaImg.getAttribute('data-captcha-url') || captchaImg.src.split('?')[0];
            refreshCaptchaBtn.addEventListener('click', function () {
                fetch(baseUrl + '?t=' + Date.now(), { cache: 'no-store' })
                    .then(function (r) { return r.blob(); })
                    .then(function (blob) { captchaImg.src = URL.createObjectURL(blob); })
                    .catch(function () { captchaImg.src = baseUrl + '?t=' + Date.now(); });
            });
        }

        const switchChallengeLink = document.getElementById('switch-challenge-link');
        const imgPanel = document.getElementById('captcha-image-panel');
        const mathPanel = document.getElementById('captcha-math-panel');
        const mathQuestionEl = document.getElementById('math-captcha-question');
        const refreshMathBtn = document.getElementById('refresh-math-btn');

        function loadMathChallenge() {
            if (!switchChallengeLink || !mathQuestionEl) return;
            fetch(switchChallengeLink.getAttribute('data-math-url') + '?t=' + Date.now(), { cache: 'no-store' })
                .then(function (r) { return r.json(); })
                .then(function (data) { mathQuestionEl.textContent = data.question || ''; });
        }

        if (switchChallengeLink && imgPanel && mathPanel) {
            switchChallengeLink.addEventListener('click', function (e) {
                e.preventDefault();
                if (mathPanel.style.display === 'flex') {
                    mathPanel.style.display = 'none';
                    imgPanel.style.display = 'block';
                    if (captchaImg) captchaImg.src = captchaImg.getAttribute('data-captcha-url') + '?t=' + Date.now();
                } else {
                    imgPanel.style.display = 'none';
                    mathPanel.style.display = 'flex';
                    loadMathChallenge();
                }
            });
        }
        if (refreshMathBtn) refreshMathBtn.addEventListener('click', loadMathChallenge);

        const lockoutBanner = document.getElementById('lockout-countdown-banner');
        const lockoutTimerEl = document.getElementById('lockout-timer');
        if (lockoutBanner && lockoutTimerEl) {
            let secs = parseInt(lockoutBanner.getAttribute('data-remaining') || '0', 10);
            if (secs > 0) {
                const interval = setInterval(function () {
                    secs -= 1;
                    if (secs <= 0) {
                        clearInterval(interval);
                        lockoutBanner.remove();
                    } else {
                        lockoutTimerEl.textContent = String(secs);
                    }
                }, 1000);
            }
        }

        // 6. Wishlist Heart Toggle (fetch-based)
        document.querySelectorAll('.wishlist-btn[data-toggle-url]').forEach(function (btn) {
            btn.addEventListener('click', function (e) {
                e.preventDefault();
                const url = this.getAttribute('data-toggle-url');
                const csrf = this.getAttribute('data-csrf') || '';
                const self = this;
                fetch(url, {
                    method: 'POST',
                    headers: {
                        'X-Requested-With': 'XMLHttpRequest',
                        'X-CSRFToken': csrf
                    }
                })
                .then(function (r) { return r.json(); })
                .then(function (data) {
                    self.classList.toggle('saved', Boolean(data.saved));
                    self.setAttribute('aria-pressed', String(Boolean(data.saved)));
                    self.innerHTML = data.saved ? '&#9829;' : '&#9825;';
                });
            });
        });

        // 7. Count-Up Animation for Metric Cards (respects prefers-reduced-motion)
        const reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        if (!reduceMotion) {
            document.querySelectorAll('.stat-value[data-countup]').forEach(function (el) {
                const target = parseInt(el.textContent.trim(), 10);
                if (isNaN(target) || target <= 0) return;
                let cur = 0;
                const step = Math.max(1, Math.ceil(target / 18));
                const timer = setInterval(function () {
                    cur += step;
                    if (cur >= target) {
                        el.textContent = String(target);
                        clearInterval(timer);
                    } else {
                        el.textContent = String(cur);
                    }
                }, 22);
            });
        }

        // 8. Submit Button Loading State (excluding download/bulk or explicit skip)
        document.querySelectorAll('form[method="POST"]').forEach(function (form) {
            form.addEventListener('submit', function () {
                const submitBtn = form.querySelector('button[type="submit"]');
                if (submitBtn && !submitBtn.disabled && submitBtn.hasAttribute('data-loading-text')) {
                    submitBtn.textContent = submitBtn.getAttribute('data-loading-text');
                    submitBtn.disabled = true;
                }
            });
        });

        // 9. Escape closes modals and menus
        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape') {
                closeAllNavs();
                document.querySelectorAll('.modal-overlay.open, .delete-modal-overlay.open').forEach(function (m) {
                    m.classList.remove('open');
                    m.style.display = 'none';
                });
            }
        });
    });
})();
