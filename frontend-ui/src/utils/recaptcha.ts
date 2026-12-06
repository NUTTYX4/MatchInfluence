/**
 * Google reCAPTCHA v3 client loader & token acquisition helper (EXT-02).
 * Acquires a fresh single-use action-bound token immediately before each submit
 * so expired or previously submitted tokens are automatically renewed.
 */

declare global {
  interface Window {
    grecaptcha?: {
      ready: (cb: () => void) => void;
      execute: (siteKey: string, options: { action: string }) => Promise<string>;
    };
  }
}

let loadedSiteKey: string | null = null;
let loadPromise: Promise<void> | null = null;

export function loadRecaptchaV3(siteKey: string): Promise<void> {
  if (!siteKey) {
    return Promise.reject(new Error('reCAPTCHA site key is not configured.'));
  }
  if (typeof window === 'undefined') {
    return Promise.reject(new Error('reCAPTCHA requires a browser environment.'));
  }
  if (window.grecaptcha && loadedSiteKey === siteKey) {
    return Promise.resolve();
  }
  if (loadPromise && loadedSiteKey === siteKey) {
    return loadPromise;
  }

  loadedSiteKey = siteKey;
  loadPromise = new Promise<void>((resolve, reject) => {
    const existing = document.querySelector<HTMLScriptElement>('script[data-recaptcha-v3="true"]');
    if (existing) {
      if (window.grecaptcha) {
        resolve();
        return;
      }
      existing.addEventListener('load', () => resolve(), { once: true });
      existing.addEventListener('error', () => reject(new Error('Failed to load Google reCAPTCHA script.')), { once: true });
      return;
    }

    const script = document.createElement('script');
    script.src = `https://www.google.com/recaptcha/api.js?render=${encodeURIComponent(siteKey)}`;
    script.async = true;
    script.defer = true;
    script.dataset.recaptchaV3 = 'true';
    script.onload = () => resolve();
    script.onerror = () => {
      script.remove();
      loadPromise = null;
      loadedSiteKey = null;
      reject(new Error('Failed to load Google reCAPTCHA v3 script. Please check network or ad-blocker settings and retry.'));
    };
    document.head.appendChild(script);
  });

  return loadPromise;
}

export async function acquireRecaptchaToken(siteKey: string, action: 'login' | 'register'): Promise<string> {
  await loadRecaptchaV3(siteKey);
  return new Promise<string>((resolve, reject) => {
    if (!window.grecaptcha) {
      reject(new Error('reCAPTCHA provider is unavailable.'));
      return;
    }
    window.grecaptcha.ready(() => {
      window.grecaptcha!
        .execute(siteKey, { action })
        .then((token) => {
          if (!token) {
            reject(new Error('reCAPTCHA returned an empty token. Please retry.'));
          } else {
            resolve(token);
          }
        })
        .catch(() => reject(new Error('reCAPTCHA challenge failed. Please try again.')));
    });
  });
}
