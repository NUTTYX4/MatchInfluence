import {
  forwardRef,
  useCallback,
  useEffect,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type HTMLAttributes,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
} from 'react';
import { useSpringRect } from '../../hooks/useSpringRect';
import { CloseIcon } from './Icons';

function isReducedMotion(): boolean {
  if (typeof window === 'undefined') return true;
  return (
    window.matchMedia('(prefers-reduced-motion: reduce)').matches ||
    document.documentElement.dataset.motion === 'reduced'
  );
}

/* 1–5. Material Surface Primitives */
export function GlassSubtle({ className = '', children, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return <div className={`lg-glass-subtle ${className}`.trim()} {...rest}>{children}</div>;
}

export function GlassFloating({ className = '', children, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return <div className={`lg-glass-floating lg-refract-surface ${className}`.trim()} {...rest}>{children}</div>;
}

export function GlassElevated({ className = '', children, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return <div className={`lg-glass-elevated ${className}`.trim()} {...rest}>{children}</div>;
}

export function GlassLavenderTint({ className = '', children, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return <div className={`lg-glass-lavender ${className}`.trim()} {...rest}>{children}</div>;
}

export function SolidEditorial({ className = '', children, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return <div className={`lg-solid-editorial ${className}`.trim()} {...rest}>{children}</div>;
}

/* 6. GlassButton */
export interface GlassButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'primary' | 'glass' | 'lavender' | 'ghost' | 'danger';
  size?: 'sm' | 'md' | 'lg';
  isLoading?: boolean;
}

export const GlassButton = forwardRef<HTMLButtonElement, GlassButtonProps>(function GlassButton(
  {
    variant = 'glass',
    size = 'md',
    isLoading = false,
    disabled,
    className = '',
    children,
    type = 'button',
    ...rest
  },
  ref,
) {
  const sizeClass = size === 'sm' ? 'lg-btn-sm' : size === 'lg' ? 'lg-btn-lg' : '';
  return (
    <button
      ref={ref}
      type={type}
      disabled={disabled || isLoading}
      className={`lg-btn lg-btn-${variant} ${sizeClass} ${className}`.trim()}
      {...rest}
    >
      {isLoading ? <span className="lg-spinner" aria-hidden="true" /> : null}
      {children}
    </button>
  );
});

/* 7. GlassSegmentedControl — Genuine Shared Moving Optical Glass Lens */
export interface SegmentedOption<T extends string> {
  value: T;
  label: string;
  icon?: ReactNode;
}

export interface GlassSegmentedControlProps<T extends string> {
  options: SegmentedOption<T>[];
  value: T;
  onChange: (value: T) => void;
  ariaLabel: string;
  className?: string;
}

export function GlassSegmentedControl<T extends string>({
  options,
  value,
  onChange,
  ariaLabel,
  className = '',
}: GlassSegmentedControlProps<T>) {
  const groupRef = useRef<HTMLDivElement>(null);
  const { rect } = useSpringRect(groupRef, value, 'data-lens-key');

  const handleKeyDown = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    const idx = options.findIndex((o) => o.value === value);
    if (idx < 0) return;
    let nextIdx = -1;
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') {
      nextIdx = (idx + 1) % options.length;
    } else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') {
      nextIdx = (idx - 1 + options.length) % options.length;
    } else if (e.key === 'Home') {
      nextIdx = 0;
    } else if (e.key === 'End') {
      nextIdx = options.length - 1;
    }
    if (nextIdx >= 0) {
      e.preventDefault();
      const nextVal = options[nextIdx].value;
      onChange(nextVal);
      const escaped = typeof CSS !== 'undefined' && CSS.escape ? CSS.escape(nextVal) : nextVal;
      groupRef.current?.querySelector<HTMLButtonElement>(`[data-lens-key="${escaped}"]`)?.focus();
    }
  };

  return (
    <div
      ref={groupRef}
      className={`lg-segmented ${rect.ready ? 'lens-ready' : ''} ${className}`.trim()}
      role="group"
      aria-label={ariaLabel}
      onKeyDown={handleKeyDown}
    >
      {rect.ready && (
        <span
          aria-hidden="true"
          className={`lg-optical-lens ${rect.moving ? 'in-flight' : ''}`}
          style={{
            transform: `translate3d(${rect.x.toFixed(2)}px, ${rect.y.toFixed(2)}px, 0) scaleY(${rect.moving ? 1.03 : 1})`,
            width: `${rect.width.toFixed(2)}px`,
            height: `${rect.height.toFixed(2)}px`,
          }}
        />
      )}
      {options.map((opt) => {
        const active = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
            data-lens-key={opt.value}
            className={`lg-seg-item ${active ? 'active' : ''}`}
            aria-pressed={active}
            onClick={() => onChange(opt.value)}
          >
            {opt.icon}
            <span>{opt.label}</span>
          </button>
        );
      })}
    </div>
  );
}

/* 8. GlassToolbar */
export function GlassToolbar({ className = '', children, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return <div className={`lg-toolbar lg-refract-surface ${className}`.trim()} {...rest}>{children}</div>;
}

/* 9. GlassPopover (Coordinated Enter & Exit) */
export interface GlassPopoverProps {
  trigger: ReactNode;
  children: (close: () => void) => ReactNode;
  align?: 'left' | 'right';
  ariaLabel: string;
}

export function GlassPopover({ trigger, children, align = 'right', ariaLabel }: GlassPopoverProps) {
  const [mounted, setMounted] = useState(false);
  const [closing, setClosing] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);
  const closeTimerRef = useRef<number>(0);

  const requestClose = useCallback(() => {
    if (!mounted || closing) return;
    if (isReducedMotion()) {
      setMounted(false);
      setClosing(false);
      return;
    }
    setClosing(true);
    window.clearTimeout(closeTimerRef.current);
    closeTimerRef.current = window.setTimeout(() => {
      setMounted(false);
      setClosing(false);
    }, 160);
  }, [mounted, closing]);

  const toggleOpen = () => {
    if (mounted && !closing) {
      requestClose();
    } else {
      window.clearTimeout(closeTimerRef.current);
      setClosing(false);
      setMounted(true);
    }
  };

  useEffect(() => {
    if (!mounted) return;
    const onPointerDown = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        requestClose();
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') requestClose();
    };
    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [mounted, requestClose]);

  useEffect(() => () => window.clearTimeout(closeTimerRef.current), []);

  return (
    <div className="lg-popover" ref={containerRef}>
      <div onClick={toggleOpen}>{trigger}</div>
      {mounted && (
        <div
          className={`lg-popover-panel ${align === 'left' ? 'align-left' : ''} ${closing ? 'closing' : ''}`}
          role="dialog"
          aria-label={ariaLabel}
        >
          {children(requestClose)}
        </div>
      )}
    </div>
  );
}

/* 10. GlassSheet (Floating Glass Drawer / Mobile Bottom Sheet + Exit Transitions + Focus Trap) */
export interface GlassSheetProps {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  subtitle?: ReactNode;
  footer?: ReactNode;
  children: ReactNode;
}

const FOCUSABLE_SELECTOR =
  'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

export function GlassSheet({ open, onClose, title, subtitle, footer, children }: GlassSheetProps) {
  const [mounted, setMounted] = useState(open);
  const [closing, setClosing] = useState(false);
  const sheetRef = useRef<HTMLElement>(null);
  const closeBtnRef = useRef<HTMLButtonElement>(null);
  const openerRef = useRef<HTMLElement | null>(null);
  // Keep latest content while exit animation finishes so panel never blanks out mid-exit
  const cachedProps = useRef({ title, subtitle, footer, children });
  if (open) {
    cachedProps.current = { title, subtitle, footer, children };
  }

  useEffect(() => {
    let timer = 0;
    if (open) {
      openerRef.current = document.activeElement as HTMLElement | null;
      setClosing(false);
      setMounted(true);
    } else if (mounted) {
      if (isReducedMotion()) {
        setMounted(false);
        setClosing(false);
        openerRef.current?.focus?.();
      } else {
        setClosing(true);
        timer = window.setTimeout(() => {
          setMounted(false);
          setClosing(false);
          openerRef.current?.focus?.();
        }, 215);
      }
    }
    return () => window.clearTimeout(timer);
  }, [open, mounted]);

  useEffect(() => {
    if (!mounted || closing) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const focusTimer = window.setTimeout(() => closeBtnRef.current?.focus(), 15);

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onClose();
        return;
      }
      if (e.key === 'Tab' && sheetRef.current) {
        const focusables = Array.from(
          sheetRef.current.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR),
        );
        if (focusables.length === 0) return;
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };

    document.addEventListener('keydown', onKeyDown);
    return () => {
      window.clearTimeout(focusTimer);
      document.body.style.overflow = prevOverflow;
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [mounted, closing, onClose]);

  if (!mounted) return null;

  const activeContent = open ? { title, subtitle, footer, children } : cachedProps.current;

  return (
    <>
      <div
        className={`lg-sheet-backdrop ${closing ? 'closing' : ''}`}
        onClick={onClose}
        aria-hidden="true"
      />
      <aside
        ref={sheetRef}
        className={`lg-sheet ${closing ? 'closing' : ''}`}
        role="dialog"
        aria-modal="true"
        aria-label={typeof activeContent.title === 'string' ? activeContent.title : 'Details'}
      >
        <div className="lg-sheet-grabber" aria-hidden="true" />
        <div className="lg-sheet-head">
          <div style={{ minWidth: 0 }}>
            <div className="text-headline-md">{activeContent.title}</div>
            {activeContent.subtitle ? (
              <div className="text-body-sm text-muted" style={{ marginTop: 2 }}>
                {activeContent.subtitle}
              </div>
            ) : null}
          </div>
          <GlassButton
            ref={closeBtnRef}
            variant="ghost"
            size="sm"
            onClick={onClose}
            aria-label="Close panel"
            style={{ width: 34, padding: 0 }}
          >
            <CloseIcon />
          </GlassButton>
        </div>
        <div className="lg-sheet-body">{activeContent.children}</div>
        {activeContent.footer ? <div className="lg-sheet-foot">{activeContent.footer}</div> : null}
      </aside>
    </>
  );
}
