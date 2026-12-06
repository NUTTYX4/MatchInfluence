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
 * Development-only Lavender Glass material & primitive showcase (/__showcase).
 */
export function DevShowcase() {
  const [tab, setTab] = useState<'table' | 'grid'>('table');
  const [sheetOpen, setSheetOpen] = useState(false);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
      <header>
        <h1 className="text-headline-lg">Serene Logic: Lavender Glass — Material Showcase (Dev Only)</h1>
        <p className="text-body-sm text-muted" style={{ marginTop: 4 }}>
          Inspect optical depth, frosted surfaces, edge highlights, Hairline SVGs, and interactive states.
        </p>
      </header>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 14 }}>
        <GlassSubtle style={{ padding: 18 }}>
          <strong>GlassSubtle</strong>
          <p className="text-body-sm text-muted" style={{ marginTop: 4 }}>Secondary containers and calm ambient framing.</p>
        </GlassSubtle>
        <GlassFloating style={{ padding: 18 }}>
          <strong>GlassFloating</strong>
          <p className="text-body-sm text-muted" style={{ marginTop: 4 }}>Navigation bars, toolbars, and floating panels.</p>
        </GlassFloating>
        <GlassElevated style={{ padding: 18 }}>
          <strong>GlassElevated</strong>
          <p className="text-body-sm text-muted" style={{ marginTop: 4 }}>Auth card, popovers, and command palette.</p>
        </GlassElevated>
        <GlassLavenderTint style={{ padding: 18 }}>
          <strong>GlassLavenderTint</strong>
          <p className="text-body-sm" style={{ marginTop: 4, color: 'var(--color-on-primary-container)' }}>Brand-tinted highlights and active brief cues.</p>
        </GlassLavenderTint>
        <SolidEditorial style={{ padding: 18 }}>
          <strong>SolidEditorial</strong>
          <p className="text-body-sm text-muted" style={{ marginTop: 4 }}>Opaque high-contrast tables, charts, and forms.</p>
        </SolidEditorial>
      </div>

      <GlassToolbar>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
          <GlassButton variant="primary">Primary Action</GlassButton>
          <GlassButton variant="glass">Glass Button</GlassButton>
          <GlassButton variant="lavender">Lavender Tint</GlassButton>
          <GlassButton variant="ghost">Ghost</GlassButton>
          <GlassButton variant="glass" onClick={() => setSheetOpen(true)}>Open GlassSheet</GlassButton>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
          <GlassSegmentedControl
            ariaLabel="Demo layout toggle"
            value={tab}
            onChange={setTab}
            options={[
              { value: 'table', label: 'Table' },
              { value: 'grid', label: 'Grid' },
            ]}
          />
          <GlassPopover
            ariaLabel="Demo popover"
            trigger={<GlassButton variant="glass" size="sm">Popover</GlassButton>}
          >
            {(close) => (
              <div style={{ padding: 8 }}>
                <p className="text-body-sm">Floating glass menu content.</p>
                <GlassButton variant="primary" size="sm" onClick={close} style={{ marginTop: 8 }}>Done</GlassButton>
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
        title="Creator Dossier Sheet"
        subtitle="Floating glass frame + opaque readable content"
        footer={<GlassButton variant="primary" onClick={() => setSheetOpen(false)}>Close</GlassButton>}
      >
        <p className="text-body-sm">Content inside GlassSheet sits on an opaque white surface for AA+ readability.</p>
      </GlassSheet>
    </div>
  );
}
