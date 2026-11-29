import { ReactNode, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

interface View { s: number; tx: number; ty: number }

interface Props {
  src: string;
  width: number; // largura natural da imagem (px)
  height: number;
  /** Conteúdo SVG em coordenadas de imagem; recebe a escala atual para manter tamanho constante na tela. */
  overlay: (scale: number) => ReactNode;
  /** Toque simples (sem arrastar) em coordenadas de imagem. */
  onTap?: (x: number, y: number, scale: number) => void;
}

const MAX_SCALE = 8; // até 8 px de tela por px da imagem original

/** Visualizador com zoom por pinça/roda e arraste, sobre a foto em resolução original. */
export default function ZoomCanvas({ src, width, height, overlay, onTap }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const [view, setView] = useState<View>({ s: 0, tx: 0, ty: 0 });
  const viewRef = useRef(view);
  viewRef.current = view;
  const fitScale = useRef(1);
  const pointers = useRef(new Map<number, { x: number; y: number }>());
  const gesture = useRef<{
    tap: { x: number; y: number; t: number } | null;
    moved: boolean;
    pinched: boolean;
    last: { x: number; y: number } | null;
    pinch: { dist: number; mid: { x: number; y: number }; view: View } | null;
  }>({ tap: null, moved: false, pinched: false, last: null, pinch: null });

  const clampScale = (s: number) => Math.min(Math.max(s, fitScale.current * 0.5), MAX_SCALE);

  const fit = useCallback(() => {
    const el = box.current;
    if (!el || !width || !height) return;
    const { clientWidth: cw, clientHeight: ch } = el;
    const s = Math.min(cw / width, ch / height);
    fitScale.current = s;
    setView({ s, tx: (cw - width * s) / 2, ty: (ch - height * s) / 2 });
  }, [width, height]);

  useLayoutEffect(() => { fit(); }, [fit]);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(() => fit());
    ro.observe(el);
    return () => ro.disconnect();
  }, [fit]);

  const local = (e: { clientX: number; clientY: number }) => {
    const r = box.current!.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  };

  const zoomAt = useCallback((factor: number, at: { x: number; y: number }) => {
    const v = viewRef.current;
    const s = clampScale(v.s * factor);
    const ix = (at.x - v.tx) / v.s;
    const iy = (at.y - v.ty) / v.s;
    setView({ s, tx: at.x - ix * s, ty: at.y - iy * s });
  }, []);

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      zoomAt(Math.exp(-e.deltaY * 0.0015), local(e));
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [zoomAt]);

  function startPinch() {
    const [a, b] = Array.from(pointers.current.values());
    gesture.current.pinch = {
      dist: Math.hypot(a.x - b.x, a.y - b.y) || 1,
      mid: { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 },
      view: viewRef.current,
    };
    gesture.current.pinched = true;
  }

  function onPointerDown(e: React.PointerEvent) {
    (e.target as Element).setPointerCapture?.(e.pointerId);
    const p = local(e);
    pointers.current.set(e.pointerId, p);
    const g = gesture.current;
    if (pointers.current.size === 1) {
      g.tap = { ...p, t: performance.now() };
      g.moved = false;
      g.pinched = false;
      g.last = p;
    } else if (pointers.current.size === 2) {
      startPinch();
    }
  }

  function onPointerMove(e: React.PointerEvent) {
    if (!pointers.current.has(e.pointerId)) return;
    const p = local(e);
    pointers.current.set(e.pointerId, p);
    const g = gesture.current;
    if (pointers.current.size >= 2 && g.pinch) {
      const [a, b] = Array.from(pointers.current.values());
      const dist = Math.hypot(a.x - b.x, a.y - b.y) || 1;
      const mid = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
      const v0 = g.pinch.view;
      const s = clampScale(v0.s * (dist / g.pinch.dist));
      const ix = (g.pinch.mid.x - v0.tx) / v0.s;
      const iy = (g.pinch.mid.y - v0.ty) / v0.s;
      setView({ s, tx: mid.x - ix * s, ty: mid.y - iy * s });
      return;
    }
    if (g.last) {
      if (g.tap && Math.hypot(p.x - g.tap.x, p.y - g.tap.y) > 8) g.moved = true;
      if (g.moved) {
        const dx = p.x - g.last.x;
        const dy = p.y - g.last.y;
        setView((v) => ({ ...v, tx: v.tx + dx, ty: v.ty + dy }));
      }
      g.last = p;
    }
  }

  function onPointerUp(e: React.PointerEvent) {
    const g = gesture.current;
    const had = pointers.current.size;
    pointers.current.delete(e.pointerId);
    if (had === 1 && g.tap && !g.moved && !g.pinched && performance.now() - g.tap.t < 500) {
      const v = viewRef.current;
      const x = (g.tap.x - v.tx) / v.s;
      const y = (g.tap.y - v.ty) / v.s;
      if (x >= 0 && y >= 0 && x <= width && y <= height) onTap?.(x, y, v.s);
    }
    if (pointers.current.size === 1) {
      // Fim da pinça: continua arrastando com o dedo restante, sem gerar toque.
      g.pinch = null;
      g.last = Array.from(pointers.current.values())[0];
      g.moved = true;
    } else if (pointers.current.size === 0) {
      g.pinch = null;
      g.last = null;
      g.tap = null;
    }
  }

  const center = () => {
    const el = box.current!;
    return { x: el.clientWidth / 2, y: el.clientHeight / 2 };
  };

  return (
    <div
      ref={box}
      className="relative h-full w-full touch-none select-none overflow-hidden bg-black"
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
    >
      {view.s > 0 && (
        <div
          className="absolute left-0 top-0 origin-top-left"
          style={{ width, height, transform: `translate(${view.tx}px, ${view.ty}px) scale(${view.s})`, willChange: "transform" }}
        >
          <img src={src} width={width} height={height} alt="" draggable={false}
            className="pointer-events-none block max-w-none" style={{ width, height }} />
          <svg className="pointer-events-none absolute left-0 top-0" width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
            {overlay(view.s)}
          </svg>
        </div>
      )}
      <div className="absolute right-2 top-2 flex flex-col gap-2" onPointerDown={(e) => e.stopPropagation()}>
        <button className="h-10 w-10 rounded-full bg-slate-900/80 text-xl" onClick={() => zoomAt(1.6, center())} aria-label="Aproximar">+</button>
        <button className="h-10 w-10 rounded-full bg-slate-900/80 text-xl" onClick={() => zoomAt(1 / 1.6, center())} aria-label="Afastar">−</button>
        <button className="h-10 w-10 rounded-full bg-slate-900/80 text-xs" onClick={fit} aria-label="Ajustar">⤢</button>
      </div>
      <div className="pointer-events-none absolute left-2 top-2 rounded bg-slate-900/70 px-2 py-0.5 text-[10px] text-slate-300">
        {Math.round(view.s * 100)}%
      </div>
    </div>
  );
}
