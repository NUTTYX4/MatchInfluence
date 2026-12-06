import { useState } from 'react';
import {
  GlassButton,
  GlassElevated,
  GlassFloating,
  GlassLavenderTint,
  GlassPopover,
  GlassSegmentedControl,
  GlassSheet,
  GlassSubtle,
  GlassToolbar,
  SolidEditorial,
} from '../components/ui/GlassPrimitives';
import { HairlineIllustration } from '../components/ui/HairlineIllustration';

/**
 * Development-only Lavender Liquid Glass material, refraction & spring-lens showcase (/__showcase).
 */
export function DevShowcase() {
  const [lensVal, setLensVal] = useState<'overview' | 'creators' | 'analytics' | 'settings'>('overview');
  const [sheetOpen, setSheetOpen] = useState(false);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 22 }}>
      <header>
        <h1 className="text-headline-lg">Serene Logic: Lavender Liquid Glass — Optical Showcase (Dev)</h1>
        <p className="text-body-sm text-muted" style={{ marginTop: 4 }}>
          Verify translucent color transmission, localized SVG refraction, masked specular rims, and velocity-preserving spring lens physics.
        </p>
      </header>

      {/* Patterned Oatmeal-Lavender Refraction Test Bed */}
      <div
        style={{
          position: 'relative',
          padding: 28,
          borderRadius: 'var(--radius-xl)',
          overflow: 'hidden',
          background:
            'repeating-linear-gradient(125deg, #e6d6fa 0px, #e6d6fa 28px, #eee0d5 28px, #eee0d5 56px, #faf9f5 56px, #faf9f5 84px)',
          border: '1px solid var(--color-border-hairline)',
        }}
      >
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))', gap: 16 }}>
          <GlassSubtle style={{ padding: 18 }}>
            <strong>GlassSubtle</strong>
            <p className="text-body-sm" style={{ marginTop: 4 }}>
              48%–28% translucent gradient + specular rim over striped substrate.
            </p>
          </GlassSubtle>
          <GlassFloating style={{ padding: 18 }}>
            <strong>GlassFloating + Refraction</strong>
            <p className="text-body-sm" style={{ marginTop: 4 }}>
              Localized SVG displacement refraction + 180% backdrop saturation.
            </p>
          </GlassFloating>
          <GlassElevated style={{ padding: 18 }}>
            <strong>GlassElevated</strong>
            <p className="text-body-sm" style={{ marginTop: 4 }}>
              Deep optical shadow + crisp AA+ charcoal typography.
            </p>
          </GlassElevated>
          <GlassLavenderTint style={{ padding: 18 }}>
            <strong>GlassLavenderTint</strong>
            <p className="text-body-sm" style={{ marginTop: 4 }}>
              Lavender-transmitting brand accent layer.
            </p>
          </GlassLavenderTint>
        </div>
      </div>

      <GlassToolbar>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center' }}>
          <strong style={{ fontSize: '0.85rem', paddingLeft: 4 }}>Moving Optical Lens:</strong>
          <GlassSegmentedControl
            ariaLabel="Optical lens stress test"
            value={lensVal}
            onChange={setLensVal}
            options={[
              { value: 'overview', label: 'Overview' },
              { value: 'creators', label: 'Creator Matrix' },
              { value: 'analytics', label: 'Telemetry' },
              { value: 'settings', label: 'Preferences' },
            ]}
          />
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
          <GlassButton variant="primary" onClick={() => setSheetOpen(true)}>
            Open Coordinated GlassSheet
          </GlassButton>
          <GlassPopover
            ariaLabel="Optical popover"
            trigger={<GlassButton variant="glass">GlassPopover</GlassButton>}
          >
            {(close) => (
              <div style={{ padding: 8, display: 'flex', flexDirection: 'column', gap: 8 }}>
                <p className="text-body-sm">Coordinated spring entrance and smooth exit.</p>
                <GlassButton variant="primary" size="sm" onClick={close}>Dismiss</GlassButton>
              </div>
            )}
          </GlassPopover>
        </div>
      </GlassToolbar>

      <SolidEditorial style={{ padding: 20, display: 'flex', flexWrap: 'wrap', gap: 24, justifyContent: 'space-around' }}>
        <HairlineIllustration variant="auth" />
        <HairlineIllustration variant="brief" />
        <HairlineIllustration variant="matching" />
        <HairlineIllustration variant="empty" />
      </SolidEditorial>

      <GlassSheet
        open={sheetOpen}
        onClose={() => setSheetOpen(false)}
        title="Optical Glass Frame + Opaque Reading Sheet"
        subtitle="Includes focus trap, Escape dismissal, and exit transition"
        footer={<GlassButton variant="primary" onClick={() => setSheetOpen(false)}>Close Sheet</GlassButton>}
      >
        <p className="text-body-sm">
          Notice how the outer frame transmits background hues while this inner reading surface stays opaque white for effortless reading.
        </p>
      </GlassSheet>
    </div>
  );
}
