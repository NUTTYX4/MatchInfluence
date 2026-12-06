import { forwardRef, useEffect, useRef, useState, type ButtonHTMLAttributes, type HTMLAttributes, type ReactNode } from 'react';
import { CloseIcon } from './Icons';

/* 1–5. Material Surface Primitives */
export function GlassSubtle({ className = '', children, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return <div className={`lg-glass-subtle ${className}`.trim()} {...rest}>{children}</div>;
}

export function GlassFloating({ className = '', children, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return <div className={`lg-glass-floating ${className}`.trim()} {...rest}>{children}</div>;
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

/* 7. GlassSegmentedControl */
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
  return (
    <div className={`lg-segmented ${className}`.trim()} role="group" aria-label={ariaLabel}>
      {options.map((opt) => {
        const active = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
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
  return <div className={`lg-toolbar ${className}`.trim()} {...rest}>{children}</div>;
}

/* 9. GlassPopover */
export interface GlassPopoverProps {
  trigger: ReactNode;
  children: (close: () => void) => ReactNode;
  align?: 'left' | 'right';
  ariaLabel: string;
}

export function GlassPopover({ trigger, children, align = 'right', ariaLabel }: GlassPopoverProps) {
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', onPointerDown);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('mousedown', onPointerDown);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [open]);

  return (
    <div className="lg-popover" ref={containerRef}>
      <div onClick={() => setOpen((prev) => !prev)}>{trigger}</div>
      {open && (
        <div
          className={`lg-popover-panel ${align === 'left' ? 'align-left' : ''}`}
          role="dialog"
          aria-label={ariaLabel}
        >
          {children(() => setOpen(false))}
        </div>
      )}
    </div>
  );
}

/* 10. GlassSheet (Floating Glass Drawer on Desktop, Bottom Sheet on Mobile) */
export interface GlassSheetProps {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  subtitle?: ReactNode;
  footer?: ReactNode;
  children: ReactNode;
}

export function GlassSheet({ open, onClose, title, subtitle, footer, children }: GlassSheetProps) {
  const closeBtnRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    const previouslyFocused = document.activeElement as HTMLElement | null;
    closeBtnRef.current?.focus();

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('keydown', onKeyDown);
      previouslyFocused?.focus?.();
    };
  }, [open, onClose]);

  if (!open) return null;

  return (
    <>
      <div className="lg-sheet-backdrop" onClick={onClose} aria-hidden="true" />
      <aside className="lg-sheet" role="dialog" aria-modal="true" aria-label={typeof title === 'string' ? title : 'Details'}>
        <div className="lg-sheet-head">
          <div style={{ minWidth: 0 }}>
            <div className="text-headline-md">{title}</div>
            {subtitle ? <div className="text-body-sm text-muted" style={{ marginTop: 2 }}>{subtitle}</div> : null}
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
        <div className="lg-sheet-body">{children}</div>
        {footer ? <div className="lg-sheet-foot">{footer}</div> : null}
      </aside>
    </>
  );
}
