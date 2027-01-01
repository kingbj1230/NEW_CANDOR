/* Basic consent: no Google tag or analytics ping until an explicit choice.
 * Only anonymous, query/fragment-free landing and methodology pages qualify.
 * Keep this separate from the existing Vercel/ad review snippets. */
(function () {
    'use strict';
    const KEY = 'candora_analytics_consent_v1';
    const PREFIX = 'candora_ga4';
    const TTL = 90 * 24 * 60 * 60;
    const PAGES = {'/': 'Candora', '/methodology': 'Candora 평가 기준'};
    const banner = document.querySelector('[data-analytics-banner]');
    const id = banner?.dataset.gaId || '';
    const validId = /^G-[A-Z0-9]{10}$/.test(id);
    let stopped = false, started = false, checking = false;
    const disableKey = 'ga-disable-' + id;
    if (validId) window[disableKey] = true;

    function readChoice() {
        try {
            const value = JSON.parse(localStorage.getItem(KEY));
            if (value && ['granted', 'denied'].includes(value.choice) && Number.isFinite(value.until) && value.until > Date.now()) return value.choice;
        } catch (_) { /* inaccessible or corrupt storage: never load the tag */ }
        return '';
    }
    function writeChoice(choice) {
        try { localStorage.setItem(KEY, JSON.stringify({choice, until: Date.now() + TTL * 1000})); }
        catch (_) { return false; }
        return readChoice() === choice;
    }
    function clearAnalyticsCookies() {
        // Own cookie prefix only. Do not touch the session or other services' cookies.
        try {
            for (const item of document.cookie.split(';')) {
                const name = item.trim().split('=')[0];
                if (!/^candora_ga4_ga(?:_[A-Z0-9]+)?$/i.test(name)) continue;
                for (const domain of ['', '; Domain=candora.kr', '; Domain=.candora.kr']) {
                    document.cookie = name + '=; Max-Age=0; Path=/; SameSite=Lax; Secure' + domain;
                }
            }
        } catch (_) { /* storage may be blocked */ }
    }
    function hasAuthState() {
        if (!window.APP_CONTEXT || window.APP_CONTEXT.userId || window.APP_CONTEXT.email || window.APP_CONTEXT.isAdmin) return true;
        try {
            for (let i = 0; i < localStorage.length; i++) {
                if (/^sb-.+-auth-token(?:\..*)?$/.test(localStorage.key(i) || '')) return true;
            }
        } catch (_) { return true; }
        return false;
    }
    function eligible() {
        return validId && !stopped && window.location.protocol === 'https:' &&
            window.location.hostname === 'www.candora.kr' &&
            Object.prototype.hasOwnProperty.call(PAGES, window.location.pathname) &&
            !window.location.search && !window.location.hash && !hasAuthState() &&
            !document.querySelector('#authModalBackdrop:not([hidden]), #feedbackModal:not([hidden])');
    }
    function stop() {
        stopped = true;
        if (validId) window[disableKey] = true;
    }
    async function start() {
        if (started || checking || !eligible() || readChoice() !== 'granted') return;
        checking = true;
        // Public CDN HTML may be shared. Verify the current server session before
        // loading a third-party SDK; fail closed if this no-store check fails.
        try {
            const response = await fetch('/auth/session', {credentials: 'same-origin', cache: 'no-store', redirect: 'error'});
            if (!response.ok) throw new Error('session check failed');
            const auth = await response.json();
            if (auth.logged_in !== false || auth.user_id || auth.email || auth.is_admin) { stop(); return; }
        } catch (_) { stop(); return; }
        finally { checking = false; }
        if (!eligible() || readChoice() !== 'granted') return;
        started = true;
        const location = 'https://www.candora.kr' + window.location.pathname;
        const title = PAGES[window.location.pathname];
        const config = {
            send_page_view: false,
            page_location: location,
            page_title: title,
            page_referrer: '',
            ignore_referrer: true,
            allow_google_signals: false,
            allow_ad_personalization_signals: false,
            cookie_prefix: PREFIX,
            cookie_domain: 'none',
            cookie_expires: TTL,
            cookie_update: false,
            cookie_flags: 'SameSite=Lax;Secure'
        };
        // Only after affirmative consent. Ads storage, personalization and user data stay denied.
        window[disableKey] = false;
        window.dataLayer = window.dataLayer || [];
        function gtag() { window.dataLayer.push(arguments); }
        gtag('consent', 'default', {analytics_storage: 'granted', ad_storage: 'denied', ad_user_data: 'denied', ad_personalization: 'denied'});
        // Set the privacy, cookie and page-view controls globally before tag initialization.
        // The destination config alone did not reliably prevent duplicate automatic hits in live QA.
        gtag('set', {...config, restricted_data_processing: true});
        gtag('js', new Date());
        gtag('config', id, config);
        gtag('event', 'page_view', {send_to: id, page_location: location, page_title: title, page_referrer: '', ignore_referrer: true});
        const script = document.createElement('script');
        script.async = true;
        script.referrerPolicy = 'no-referrer';
        script.src = 'https://www.googletagmanager.com/gtag/js?id=' + encodeURIComponent(id);
        document.head.appendChild(script);
    }
    function render() {
        const choice = readChoice();
        if (banner) banner.hidden = !!choice || !eligible();
        for (const status of document.querySelectorAll('[data-analytics-status]')) {
            status.textContent = choice === 'granted' ? '현재: 분석 동의' : choice === 'denied' ? '현재: 분석 거부' : '현재: 선택하지 않음 (GA4 분석 안 함)';
        }
    }
    document.addEventListener('click', function (event) {
        const button = event.target.closest('[data-analytics-choice]');
        if (!button) {
            // Do not continue tracking after login/report entry points or search interaction.
            if (event.target.closest('#btnOpenLogin, #feedbackFabBtn, [data-feedback-open], #siteSearchForm, #v3HomeSearchInput, .quick-chips, #authModal, #feedbackModal, [data-auth-nav="in"]')) stop();
            return;
        }
        const choice = button.dataset.analyticsChoice;
        if (!['granted', 'denied'].includes(choice)) return;
        if (choice === 'denied') { stop(); clearAnalyticsCookies(); }
        if (!writeChoice(choice)) {
            stop();
            for (const status of document.querySelectorAll('[data-analytics-status]')) status.textContent = '선택을 저장할 수 없어 분석을 사용하지 않습니다.';
            if (banner) banner.hidden = true;
            return;
        }
        render();
        if (choice === 'granted') start();
    }, true);
    document.addEventListener('focusin', function(event) {
        if (event.target.closest('#siteSearchForm, #v3HomeSearchInput, .quick-chips, #authModal, #feedbackModal')) stop();
    });
    window.addEventListener('storage', function(event) {
        if (event.key === null || event.key === KEY || /^sb-.+-auth-token(?:\..*)?$/.test(event.key || '')) {
            if (readChoice() !== 'granted' || hasAuthState()) { stop(); if (readChoice() !== 'granted') clearAnalyticsCookies(); }
            render();
        }
    });
    window.addEventListener('hashchange', stop);
    window.addEventListener('popstate', stop);
    window.addEventListener('pageshow', function(event) { if (event.persisted && (readChoice() !== 'granted' || !eligible())) stop(); render(); });
    // Only allow one intentional page_view on the initial page. Never restart on history changes.
    if (readChoice() !== 'granted') clearAnalyticsCookies();
    render();
    start();
})();
