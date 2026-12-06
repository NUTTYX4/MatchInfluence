export interface UserPreferences {
  defaultResults: number;
  currency: string;
  prefInstagram: boolean;
  prefYoutube: boolean;
  density: 'Comfortable' | 'Compact';
  motionPreference: 'system' | 'reduced';
  transparencyPreference: 'system' | 'reduced';
}

const STORAGE_KEY = 'matchinfluence_preferences';

export const defaultPreferences: UserPreferences = {
  defaultResults: 15,
  currency: 'USD ($)',
  prefInstagram: true,
  prefYoutube: true,
  density: 'Comfortable',
  motionPreference: 'system',
  transparencyPreference: 'system',
};

export function applyVisualPreferences(prefs: UserPreferences): void {
  if (typeof document === 'undefined') return;
  const root = document.documentElement;
  if (prefs.motionPreference === 'reduced') {
    root.dataset.motion = 'reduced';
  } else {
    delete root.dataset.motion;
  }
  if (prefs.transparencyPreference === 'reduced') {
    root.dataset.transparency = 'reduced';
  } else {
    delete root.dataset.transparency;
  }
  root.dataset.density = prefs.density.toLowerCase();
}

export function getPreferences(): UserPreferences {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored) {
      const parsed = JSON.parse(stored);
      const merged: UserPreferences = {
        defaultResults: typeof parsed.defaultResults === 'number' ? parsed.defaultResults : defaultPreferences.defaultResults,
        currency: typeof parsed.currency === 'string' ? parsed.currency : defaultPreferences.currency,
        prefInstagram: typeof parsed.prefInstagram === 'boolean' ? parsed.prefInstagram : true,
        prefYoutube: typeof parsed.prefYoutube === 'boolean' ? parsed.prefYoutube : true,
        density: parsed.density === 'Compact' ? 'Compact' : 'Comfortable',
        motionPreference: parsed.motionPreference === 'reduced' ? 'reduced' : 'system',
        transparencyPreference: parsed.transparencyPreference === 'reduced' ? 'reduced' : 'system',
      };
      return merged;
    }
  } catch {
    // ignore corrupted storage
  }
  return defaultPreferences;
}

export function savePreferences(prefs: UserPreferences): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs));
    applyVisualPreferences(prefs);
    window.dispatchEvent(new CustomEvent('preferencesUpdated', { detail: prefs }));
  } catch {
    // ignore storage quota error
  }
}

export function formatCurrency(amount: number | null | undefined, currencyPref: string = 'USD ($)'): string {
  if (amount === null || amount === undefined || Number.isNaN(amount)) return '—';
  const symbol = currencyPref.includes('EUR') ? '€' : currencyPref.includes('GBP') ? '£' : currencyPref.includes('INR') ? '₹' : '$';
  return `${symbol}${amount.toLocaleString(undefined, { maximumFractionDigits: 2 })}`;
}
