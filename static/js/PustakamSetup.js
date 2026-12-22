/* Pustakam (पुस्तकम्) — setup page: detects whether this device trusts the certificate.
   The requests below only succeed when the browser accepts the https connection. The
   IP address is tried too, to tell "certificate missing" from "name not found". */
(() => {
    const box = document.getElementById('setup-state');
    const base = box.dataset.https, byAddress = box.dataset.httpsIp;

    async function trusted(url) {
        // Opened over https after tapping through the warning: the request would succeed
        // without the certificate, so ask in a way that cannot be tapped through
        if (new URL(url).origin === location.origin) return P.certificateInstalled().catch(() => false);
        try {
            await fetch(`${url}/api/version`, { mode: 'no-cors', cache: 'no-store', credentials: 'omit', signal: AbortSignal.timeout(8000) });
            return true;
        } catch (e) { return false; }
    }

    async function check() {
        const [name, address] = await Promise.all([trusted(base), byAddress ? trusted(byAddress) : false]);
        if (name) {
            box.textContent = 'This device is ready. Opening Pustakam…';
            box.className = 'alert alert-ok';
            window.location.replace(`${base}/`);
            return;
        }
        if (address) {
            box.textContent = `The certificate works, but this device cannot find ${new URL(base).hostname}. Turn off any VPN and “Private DNS”, then come back to this page, or use the numeric address in step 4.`;
            box.className = 'alert alert-error';
            return;
        }
        box.textContent = 'This device does not trust the certificate yet. Follow the steps below.';
        box.className = 'alert alert-error';
    }

    document.addEventListener('visibilitychange', () => { if (!document.hidden) check(); });
    check();
})();
