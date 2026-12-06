import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useSpringRect } from '../hooks/useSpringRect';
import {
  AnalyticsIcon,
  BriefsIcon,
  CloseIcon,
  CreatorsIcon,
  LogoutIcon,
  SearchIcon,
  SettingsIcon,
  SparkIcon,
} from './ui/Icons';
import { getPreferences, savePreferences } from '../utils/preferences';

interface CommandPaletteProps {
  open: boolean;
  onClose: () => void;
  onLogout: () => void;
}

interface CommandItem {
  id: string;
  label: string;
  group: 'Navigation' | 'Preferences' | 'Account';
  shortcut?: string;
  icon: React.ReactNode;
  run: () => void;
}

function isReducedMotion(): boolean {
  if (typeof window === 'undefined') return true;
  return (
    window.matchMedia('(prefers-reduced-motion: reduce)').matches ||
    document.documentElement.dataset.motion === 'reduced'
  );
}

export function CommandPalette({ open, onClose, onLogout }: CommandPaletteProps) {
  const navigate = useNavigate();
  const [mounted, setMounted] = useState(open);
  const [closing, setClosing] = useState(false);
  const [query, setQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let timer = 0;
    if (open) {
      setClosing(false);
      setMounted(true);
      setQuery('');
      setActiveIndex(0);
      timer = window.setTimeout(() => inputRef.current?.focus(), 20);
    } else if (mounted) {
      if (isReducedMotion()) {
        setMounted(false);
        setClosing(false);
      } else {
        setClosing(true);
        timer = window.setTimeout(() => {
          setMounted(false);
          setClosing(false);
        }, 170);
      }
    }
    return () => window.clearTimeout(timer);
  }, [open, mounted]);

  const items: CommandItem[] = useMemo(
    () => [
      { id: 'nav-brief', label: 'Shape a Campaign Brief', group: 'Navigation', shortcut: 'G B', icon: <SparkIcon />, run: () => navigate('/') },
      { id: 'nav-creators', label: 'Creator Discovery & Matching', group: 'Navigation', shortcut: 'G C', icon: <CreatorsIcon />, run: () => navigate('/creators') },
      { id: 'nav-history', label: 'Campaign History (My Briefs)', group: 'Navigation', shortcut: 'G H', icon: <BriefsIcon />, run: () => navigate('/briefs') },
      { id: 'nav-analytics', label: 'Campaign Analytics', group: 'Navigation', shortcut: 'G A', icon: <AnalyticsIcon />, run: () => navigate('/analytics') },
      { id: 'nav-settings', label: 'Settings & Profile', group: 'Navigation', shortcut: 'G S', icon: <SettingsIcon />, run: () => navigate('/settings') },
      {
        id: 'pref-motion',
        label: 'Toggle Reduced Motion',
        group: 'Preferences',
        icon: <SettingsIcon />,
        run: () => {
          const cur = getPreferences();
          savePreferences({ ...cur, motionPreference: cur.motionPreference === 'reduced' ? 'system' : 'reduced' });
        },
      },
      {
        id: 'pref-glass',
        label: 'Toggle Reduced Transparency',
        group: 'Preferences',
        icon: <SettingsIcon />,
        run: () => {
          const cur = getPreferences();
          savePreferences({ ...cur, transparencyPreference: cur.transparencyPreference === 'reduced' ? 'system' : 'reduced' });
        },
      },
      { id: 'acct-logout', label: 'Sign Out', group: 'Account', icon: <LogoutIcon />, run: onLogout },
    ],
    [navigate, onLogout],
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return items;
    return items.filter((item) => item.label.toLowerCase().includes(q) || item.group.toLowerCase().includes(q));
  }, [items, query]);

  const activeId = filtered[activeIndex]?.id ?? '';
  const { rect } = useSpringRect(listRef, activeId, 'data-cmd-id');

  useEffect(() => {
    if (!mounted || closing) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onClose();
      } else if (e.key === 'ArrowDown') {
        e.preventDefault();
        setActiveIndex((prev) => (filtered.length ? (prev + 1) % filtered.length : 0));
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        setActiveIndex((prev) => (filtered.length ? (prev - 1 + filtered.length) % filtered.length : 0));
      } else if (e.key === 'Enter' && filtered[activeIndex]) {
        e.preventDefault();
        filtered[activeIndex].run();
        onClose();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [mounted, closing, filtered, activeIndex, onClose]);

  if (!mounted) return null;

  return (
    <div className={`cmd-overlay ${closing ? 'closing' : ''}`} onClick={onClose} role="presentation">
      <div
        className={`cmd-dialog ${closing ? 'closing' : ''}`}
        role="dialog"
        aria-modal="true"
        aria-label="Command palette"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="cmd-search-row">
          <SearchIcon style={{ width: 17, height: 17, color: 'var(--color-primary-dim)', flexShrink: 0 }} />
          <input
            ref={inputRef}
            type="text"
            className="cmd-input"
            placeholder="Jump to screen or run an action..."
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setActiveIndex(0);
            }}
            aria-label="Search commands"
          />
          <button
            type="button"
            className="lg-btn lg-btn-ghost lg-btn-sm"
            onClick={onClose}
            aria-label="Close command palette"
            style={{ padding: '0 8px' }}
          >
            <CloseIcon />
          </button>
        </div>

        <div className="cmd-list" ref={listRef} role="listbox" aria-label="Available commands">
          {rect.ready && filtered.length > 0 && (
            <span
              aria-hidden="true"
              className={`cmd-active-lens ${rect.moving ? 'in-flight' : ''}`}
              style={{
                transform: `translate3d(${rect.x.toFixed(2)}px, ${rect.y.toFixed(2)}px, 0)`,
                width: `${rect.width.toFixed(2)}px`,
                height: `${rect.height.toFixed(2)}px`,
              }}
            />
          )}
          {filtered.length === 0 ? (
            <div className="cmd-empty text-body-sm text-muted">No matching commands found.</div>
          ) : (
            filtered.map((item, idx) => (
              <button
                key={item.id}
                type="button"
                data-cmd-id={item.id}
                role="option"
                aria-selected={idx === activeIndex}
                className={`cmd-item ${idx === activeIndex ? 'active' : ''}`}
                onMouseEnter={() => setActiveIndex(idx)}
                onClick={() => {
                  item.run();
                  onClose();
                }}
              >
                <span className="cmd-item-icon">{item.icon}</span>
                <span className="cmd-item-label">{item.label}</span>
                <span className="cmd-item-meta">{item.shortcut || item.group}</span>
              </button>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
