import { useEffect } from 'react';

/**
 * Hidden SVG filter definitions for localized optical Liquid Glass refraction.
 * Applied progressively in Chromium engines on background pseudo-layers only,
 * so foreground typography and icons remain razor-sharp.
 * Non-Chromium engines (WebKit/Safari, Firefox) cleanly fall back to standard
 * frosted backdrop-filter blur + saturation.
 */
export function LiquidGlassFilters() {
  useEffect(() => {
    if (typeof document === 'undefined' || typeof navigator === 'undefined') return;
    const ua = navigator.userAgent || '';
    const isChromium = /Chrome\/|Chromium\/|Edg\//.test(ua) && !/OPR\/.*Mini/.test(ua);
    if (isChromium) {
      document.documentElement.dataset.refraction = 'supported';
    } else {
      delete document.documentElement.dataset.refraction;
    }
  }, []);

  return (
    <svg
      width="0"
      height="0"
      aria-hidden="true"
      focusable="false"
      style={{ position: 'absolute', width: 0, height: 0, overflow: 'hidden', pointerEvents: 'none' }}
    >
      <defs>
        {/* Subtle perimeter/surface refraction for floating glass bars & panels */}
        <filter id="lg-refract-subtle" x="-8%" y="-8%" width="116%" height="116%" colorInterpolationFilters="sRGB">
          <feTurbulence
            type="fractalNoise"
            baseFrequency="0.012 0.018"
            numOctaves={2}
            seed={11}
            result="refractNoise"
          />
          <feGaussianBlur in="refractNoise" stdDeviation="3.5" result="smoothNoise" />
          <feDisplacementMap
            in="SourceGraphic"
            in2="smoothNoise"
            scale={9}
            xChannelSelector="R"
            yChannelSelector="G"
          />
        </filter>

        {/* Tactile optical lens refraction for the shared moving selection pill */}
        <filter id="lg-refract-lens" x="-12%" y="-12%" width="124%" height="124%" colorInterpolationFilters="sRGB">
          <feTurbulence
            type="fractalNoise"
            baseFrequency="0.018 0.026"
            numOctaves={2}
            seed={23}
            result="lensNoise"
          />
          <feGaussianBlur in="lensNoise" stdDeviation="2.8" result="smoothLens" />
          <feDisplacementMap
            in="SourceGraphic"
            in2="smoothLens"
            scale={12}
            xChannelSelector="R"
            yChannelSelector="G"
          />
        </filter>
      </defs>
    </svg>
  );
}
