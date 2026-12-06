import { useState, type PointerEvent } from 'react';

interface HairlineIllustrationProps {
  variant: 'auth' | 'brief' | 'matching' | 'empty';
  className?: string;
}

/**
 * Restrained isometric Hairline illustration in Serene Logic Lavender (#847796 / #5A4E6B)
 * and Charcoal (#252833). Responds gently to pointer/touch movement and honors reduced motion.
 */
export function HairlineIllustration({ variant, className = '' }: HairlineIllustrationProps) {
  const [offset, setOffset] = useState({ x: 0, y: 0 });

  const handleMove = (e: PointerEvent<HTMLDivElement>) => {
    if (
      typeof window !== 'undefined' &&
      (window.matchMedia('(prefers-reduced-motion: reduce)').matches ||
        document.documentElement.dataset.motion === 'reduced')
    ) {
      return;
    }
    const rect = e.currentTarget.getBoundingClientRect();
    const dx = ((e.clientX - rect.left) / rect.width - 0.5) * 8;
    const dy = ((e.clientY - rect.top) / rect.height - 0.5) * 6;
    setOffset({ x: dx, y: dy });
  };

  const reset = () => setOffset({ x: 0, y: 0 });

  const topTransform = `translate(${offset.x.toFixed(1)}, ${offset.y.toFixed(1)})`;
  const midTransform = `translate(${(offset.x * 0.45).toFixed(1)}, ${(offset.y * 0.45).toFixed(1)})`;

  return (
    <div
      className={className}
      onPointerMove={handleMove}
      onPointerLeave={reset}
      style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center', touchAction: 'manipulation' }}
      aria-hidden="true"
    >
      <svg width="184" height="122" viewBox="-92 -61 184 122" style={{ overflow: 'visible', maxWidth: '100%' }}>
        {/* Base isometric plate */}
        <polygon
          points="0,-12 64,18 0,48 -64,18"
          fill="rgba(230, 214, 250, 0.28)"
          stroke="rgba(37, 40, 51, 0.24)"
          strokeWidth="1.2"
          strokeLinejoin="round"
        />

        {/* Mid layer */}
        <g transform={midTransform} style={{ transition: 'transform 220ms cubic-bezier(0.22, 1, 0.36, 1)' }}>
          <polygon
            points="0,-28 60,1 0,30 -60,1"
            fill="rgba(255, 255, 255, 0.72)"
            stroke="#252833"
            strokeWidth="1.35"
            strokeLinejoin="round"
          />
          {variant === 'auth' && (
            <>
              <line x1="-26" y1="2" x2="18" y2="-10" stroke="rgba(90, 78, 107, 0.45)" strokeWidth="1.2" strokeLinecap="round" />
              <line x1="-16" y1="10" x2="28" y2="-2" stroke="rgba(90, 78, 107, 0.35)" strokeWidth="1.2" strokeLinecap="round" />
            </>
          )}
          {variant === 'brief' && (
            <>
              <line x1="-30" y1="0" x2="24" y2="-14" stroke="#847796" strokeWidth="1.3" strokeLinecap="round" />
              <line x1="-20" y1="8" x2="32" y2="-6" stroke="rgba(37, 40, 51, 0.35)" strokeWidth="1.2" strokeLinecap="round" />
            </>
          )}
          {variant === 'matching' && (
            <>
              <circle cx="-22" cy="2" r="3.2" fill="#e6d6fa" stroke="#5a4e6b" strokeWidth="1.3" />
              <circle cx="0" cy="-8" r="3.2" fill="#e6d6fa" stroke="#5a4e6b" strokeWidth="1.3" />
              <circle cx="24" cy="4" r="3.2" fill="#e6d6fa" stroke="#5a4e6b" strokeWidth="1.3" />
              <polyline points="-19,1 -2,-7 21,3" fill="none" stroke="#847796" strokeWidth="1.3" />
            </>
          )}
          {variant === 'empty' && (
            <circle cx="0" cy="1" r="11" fill="none" stroke="rgba(90, 78, 107, 0.42)" strokeWidth="1.3" strokeDasharray="3 3" />
          )}
        </g>

        {/* Top floating lavender focal plane */}
        <g transform={topTransform} style={{ transition: 'transform 220ms cubic-bezier(0.22, 1, 0.36, 1)' }}>
          <polygon
            points="0,-46 44,-25 0,-4 -44,-25"
            fill="rgba(230, 214, 250, 0.46)"
            stroke="#5a4e6b"
            strokeWidth="1.6"
            strokeLinejoin="round"
          />
          <circle cx="0" cy="-25" r="3.2" fill="#5a4e6b" />
        </g>
      </svg>
    </div>
  );
}
