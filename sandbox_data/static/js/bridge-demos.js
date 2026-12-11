/* A popup transports completion only. Authentication is validated by the backend. */
(() => {
  'use strict';
  const complete = document.querySelector('[data-wallet-complete]');
  if (complete) {
    if (window.opener) {
      window.opener.postMessage({type: 'wallet-demo-complete', flow: complete.dataset.flow,
        result: complete.dataset.result}, window.location.origin);
    }
    return;
  }
  document.querySelectorAll('[data-wallet-demo]').forEach(form => {
    const button = form.querySelector('[data-popup]');
    let submitting = false;
    const status = form.parentElement.querySelector('[data-popup-status]');
    form.addEventListener('submit', event => {
      if (submitting) {event.preventDefault(); return;}
      submitting = true;
      form.querySelectorAll('button').forEach(item => {item.disabled = true;});
      status.textContent = 'Opening verification. Use Cancel and return to application to stop an attempt.';
    });
    window.addEventListener('pageshow', () => {
      submitting = false;
      form.querySelectorAll('button').forEach(item => {item.disabled = false;});
    });
    if (!button) return;
    let cleanup = () => {};
    button.addEventListener('click', () => {
      if (button.disabled || submitting) return;
      cleanup();
      const flow = Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, '0')).join('');
      const name = 'wallet_demo_' + flow;
      const popup = window.open('about:blank', name, 'popup,width=620,height=780');
      if (!popup) {
        status.textContent = 'Popup blocked. Continuing in this window.';
        form.elements.mode.value = 'redirect';
        form.elements.flow.value = '';
        form.removeAttribute('target');
        submitting = true;
        form.querySelectorAll('button').forEach(item => {item.disabled = true;});
        form.submit();
        return;
      }
      let timer;
      const onMessage = event => {
        const data = event.data;
        if (event.origin !== window.location.origin || event.source !== popup ||
            !data || data.type !== 'wallet-demo-complete' || data.flow !== flow ||
            typeof data.result !== 'string' || !/^[A-Za-z0-9_-]{43}$/.test(data.result)) return;
        cleanup();
        popup.close();
        // This resource checks the initiating browser and serves only backend-validated results.
        window.location.assign(form.dataset.walletDemo + '/result/' + data.result);
      };
      const expiry = window.setTimeout(() => {
        cleanup();
        status.textContent = 'This attempt has expired. Start a new verification.';
      }, 300000);
      cleanup = () => {
        window.removeEventListener('message', onMessage);
        window.clearInterval(timer);
        window.clearTimeout(expiry);
        submitting = false;
        form.querySelectorAll('button').forEach(item => {item.disabled = false;});
      };
      window.addEventListener('message', onMessage);
      timer = window.setInterval(() => {
        if (popup.closed) {
          cleanup();
          status.textContent = 'Popup closed. You can start again.';
        }
      }, 500);
      form.target = name;
      form.elements.mode.value = 'popup';
      form.elements.flow.value = flow;
      submitting = true;
      form.querySelectorAll('button').forEach(item => {item.disabled = true;});
      form.submit();
      form.removeAttribute('target');
      form.elements.mode.value = 'redirect';
      form.elements.flow.value = '';
    });
    window.addEventListener('pagehide', () => cleanup());
  });
})();
