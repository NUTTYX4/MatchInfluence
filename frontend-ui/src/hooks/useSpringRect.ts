import { useCallback, useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react';

export interface LensRect {
  x: number;
  y: number;
  width: number;
  height: number;
  ready: boolean;
  moving: boolean;
}

function isReducedMotionActive(): boolean {
  if (typeof window === 'undefined') return true;
  return (
    window.matchMedia('(prefers-reduced-motion: reduce)').matches ||
    document.documentElement.dataset.motion === 'reduced'
  );
}

/**
 * Velocity-preserving damped harmonic spring (`requestAnimationFrame`) for a shared
 * moving Liquid Glass selection lens. Smoothly handles rapid clicking, mid-flight
 * direction reversals, container resizes, and reduced-motion instant snapping.
 */
export function useSpringRect(
  containerRef: RefObject<HTMLElement | null>,
  activeKey: string,
  selectorPrefix: string = 'data-lens-key',
): { rect: LensRect; refresh: () => void } {
  const [rect, setRect] = useState<LensRect>({
    x: 0,
    y: 0,
    width: 0,
    height: 0,
    ready: false,
    moving: false,
  });

  const physicsRef = useRef({
    x: 0,
    y: 0,
    w: 0,
    h: 0,
    vx: 0,
    vy: 0,
    vw: 0,
    vh: 0,
    tx: 0,
    ty: 0,
    tw: 0,
    th: 0,
    initialized: false,
    rafId: 0 as number,
    lastTime: 0,
  });
  const activeKeyRef = useRef(activeKey);

  const stepSpring = useCallback((now: number) => {
    const p = physicsRef.current;
    const dt = Math.min(0.032, Math.max(0.001, (now - p.lastTime) / 1000));
    p.lastTime = now;

    // Tuned critically/slightly under-damped spring (Apple-like responsive settle, no bouncy wobble)
    const stiffness = 360;
    const damping = 30;

    const ax = stiffness * (p.tx - p.x) - damping * p.vx;
    const ay = stiffness * (p.ty - p.y) - damping * p.vy;
    const aw = stiffness * (p.tw - p.w) - damping * p.vw;
    const ah = stiffness * (p.th - p.h) - damping * p.vh;

    p.vx += ax * dt;
    p.vy += ay * dt;
    p.vw += aw * dt;
    p.vh += ah * dt;

    p.x += p.vx * dt;
    p.y += p.vy * dt;
    p.w += p.vw * dt;
    p.h += p.vh * dt;

    const dist =
      Math.abs(p.tx - p.x) +
      Math.abs(p.ty - p.y) +
      Math.abs(p.tw - p.w) +
      Math.abs(p.th - p.h);
    const speed =
      Math.abs(p.vx) + Math.abs(p.vy) + Math.abs(p.vw) + Math.abs(p.vh);

    if (dist < 0.35 && speed < 4) {
      p.x = p.tx;
      p.y = p.ty;
      p.w = p.tw;
      p.h = p.th;
      p.vx = 0;
      p.vy = 0;
      p.vw = 0;
      p.vh = 0;
      p.rafId = 0;
      setRect({
        x: p.x,
        y: p.y,
        width: Math.max(0, p.w),
        height: Math.max(0, p.h),
        ready: true,
        moving: false,
      });
      return;
    }

    setRect({
      x: p.x,
      y: p.y,
      width: Math.max(0, p.w),
      height: Math.max(0, p.h),
      ready: true,
      moving: speed > 35,
    });
    p.rafId = window.requestAnimationFrame(stepSpring);
  }, []);

  const measureTarget = useCallback(
    (snapImmediately: boolean = false) => {
      const container = containerRef.current;
      if (!container) return;
      const escaped = CSS.escape(activeKeyRef.current);
      const targetEl = container.querySelector<HTMLElement>(`[${selectorPrefix}="${escaped}"]`);
      const p = physicsRef.current;
      if (!targetEl) {
        if (p.rafId) window.cancelAnimationFrame(p.rafId);
        p.rafId = 0;
        p.initialized = false;
        setRect((prev) => ({ ...prev, ready: false, moving: false }));
        return;
      }

      const cBox = container.getBoundingClientRect();
      const tBox = targetEl.getBoundingClientRect();
      const tx = tBox.left - cBox.left + container.scrollLeft - container.clientLeft;
      const ty = tBox.top - cBox.top + container.scrollTop - container.clientTop;
      const tw = tBox.width;
      const th = tBox.height;

      p.tx = tx;
      p.ty = ty;
      p.tw = tw;
      p.th = th;

      if (!p.initialized || snapImmediately || isReducedMotionActive()) {
        if (p.rafId) {
          window.cancelAnimationFrame(p.rafId);
          p.rafId = 0;
        }
        p.x = tx;
        p.y = ty;
        p.w = tw;
        p.h = th;
        p.vx = 0;
        p.vy = 0;
        p.vw = 0;
        p.vh = 0;
        p.initialized = true;
        setRect({ x: tx, y: ty, width: tw, height: th, ready: true, moving: false });
        return;
      }

      if (!p.rafId) {
        p.lastTime = performance.now();
        p.rafId = window.requestAnimationFrame(stepSpring);
      }
    },
    [containerRef, selectorPrefix, stepSpring],
  );

  useLayoutEffect(() => {
    activeKeyRef.current = activeKey;
    measureTarget(false);
  }, [activeKey, measureTarget]);

  useEffect(() => {
    const container = containerRef.current;
    const p = physicsRef.current;
    if (!container) return;
    const ro = new ResizeObserver(() => measureTarget(true));
    ro.observe(container);
    // The lens itself changes dimensions every frame. Observe its targets only.
    container.querySelectorAll(`[${selectorPrefix}]`).forEach((target) => ro.observe(target));
    const onResize = () => measureTarget(true);
    window.addEventListener('resize', onResize, { passive: true });
    return () => {
      ro.disconnect();
      window.removeEventListener('resize', onResize);
      if (p.rafId) {
        window.cancelAnimationFrame(p.rafId);
        p.rafId = 0;
      }
    };
  }, [containerRef, measureTarget, selectorPrefix]);

  const refresh = useCallback(() => measureTarget(true), [measureTarget]);
  return { rect, refresh };
}
