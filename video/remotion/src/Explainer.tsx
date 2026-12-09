import {
  AbsoluteFill,
  Audio,
  interpolate,
  Series,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

export type Scene = {
  kicker: string;
  title: string;
  bullets: string[];
  code?: string;
  flow?: string[];
  chart?: boolean;
  audio: string;
  seconds: number;
  caption: string;
};
export type ChartRow = { label: string; base: number | null; tuned: number | null };
export type VideoData = { scenes: Scene[]; chart: ChartRow[] | null };

const C = {
  bg: "#0f172a",
  panel: "#1e293b",
  text: "#e2e8f0",
  muted: "#94a3b8",
  accent: "#38bdf8",
  good: "#4ade80",
};
const SANS = "'Segoe UI', system-ui, sans-serif";
const MONO = "Consolas, 'Cascadia Mono', monospace";

/** 0 -> 1 spring that starts `delay` frames into the scene. */
const useIn = (delay: number) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return spring({ frame: frame - delay, fps, config: { damping: 200 } });
};

const Rise: React.FC<{ delay: number; children: React.ReactNode; style?: React.CSSProperties }> = ({
  delay,
  children,
  style,
}) => {
  const p = useIn(delay);
  return <div style={{ opacity: p, transform: `translateY(${(1 - p) * 30}px)`, ...style }}>{children}</div>;
};

const Bullets: React.FC<{ items: string[]; start: number; gap: number }> = ({ items, start, gap }) => (
  <div style={{ display: "flex", flexDirection: "column", gap: 26 }}>
    {items.map((b, i) => (
      <Rise key={i} delay={start + i * gap}>
        <div style={{ display: "flex", gap: 22, fontSize: 38, lineHeight: 1.35, color: C.text }}>
          <div style={{ width: 13, height: 13, borderRadius: 7, background: C.accent, marginTop: 20, flexShrink: 0 }} />
          <div>{b}</div>
        </div>
      </Rise>
    ))}
  </div>
);

const Flow: React.FC<{ steps: string[] }> = ({ steps }) => (
  <div style={{ display: "flex", alignItems: "center", gap: 14, marginBottom: 50 }}>
    {steps.map((s, i) => {
      const p = useIn(12 + i * 8);
      return (
        <div key={i} style={{ display: "flex", alignItems: "center", gap: 14, flex: 1 }}>
          <div
            style={{
              flex: 1,
              transform: `scale(${0.6 + 0.4 * p})`,
              opacity: p,
              border: `3px solid ${C.accent}`,
              background: C.panel,
              borderRadius: 18,
              padding: "22px 10px",
              textAlign: "center",
              fontSize: 28,
              fontWeight: 600,
              color: C.text,
            }}
          >
            {s}
          </div>
          {i < steps.length - 1 && <div style={{ color: C.accent, fontSize: 40, opacity: p }}>→</div>}
        </div>
      );
    })}
  </div>
);

const Code: React.FC<{ text: string }> = ({ text }) => {
  const frame = useCurrentFrame();
  const lines = text.split("\n");
  return (
    <Rise delay={10} style={{ flex: 1 }}>
      <div
        style={{
          background: C.panel,
          borderRadius: 22,
          padding: "30px 34px",
          fontFamily: MONO,
          fontSize: 26,
          lineHeight: 1.4,
          color: C.text,
          whiteSpace: "pre",
          minHeight: 600,
        }}
      >
        {lines.map((l, i) => (
          // type the panel in, one line every 3 frames
          <div key={i} style={{ opacity: frame > 15 + i * 3 ? 1 : 0, color: l.trimStart().startsWith("#") ? "#a5f3fc" : C.text }}>
            {l || " "}
          </div>
        ))}
      </div>
    </Rise>
  );
};

const Chart: React.FC<{ rows: ChartRow[] | null }> = ({ rows }) => {
  const frame = useCurrentFrame();
  if (!rows) {
    return (
      <div style={{ marginTop: 120, background: C.panel, borderRadius: 24, padding: 80, textAlign: "center", fontSize: 52, color: C.muted }}>
        Final exam running: numbers fill in automatically
      </div>
    );
  }
  const Bar: React.FC<{ v: number | null; color: string; delay: number }> = ({ v, color, delay }) => {
    const grow = interpolate(frame, [delay, delay + 40], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
    const pct = (v ?? 0) * grow;
    return (
      <div style={{ display: "flex", alignItems: "center", gap: 18, height: 44 }}>
        <div style={{ width: `${Math.max(pct, 0.5) * 9}px`, height: 40, borderRadius: 8, background: color }} />
        <div style={{ fontSize: 30, fontWeight: 600, color: C.text }}>{v == null ? "n/a" : `${pct.toFixed(1)}%`}</div>
      </div>
    );
  };
  return (
    <div style={{ marginTop: 10 }}>
      <div style={{ display: "flex", gap: 40, fontSize: 26, color: C.text, marginLeft: 620, marginBottom: 26 }}>
        <span><span style={{ display: "inline-block", width: 26, height: 26, background: C.muted, borderRadius: 6, marginRight: 12, verticalAlign: -4 }} />Qwen3.5-4B base (4-bit)</span>
        <span><span style={{ display: "inline-block", width: 26, height: 26, background: C.good, borderRadius: 6, marginRight: 12, verticalAlign: -4 }} />AuditGuard-Adapt-4B (4-bit)</span>
      </div>
      {rows.map((r, i) => (
        <Rise key={r.label} delay={10 + i * 25}>
          <div style={{ display: "flex", alignItems: "center", marginBottom: 34 }}>
            <div style={{ width: 620, fontSize: 36, color: C.text }}>{r.label}</div>
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <Bar v={r.base} color={C.muted} delay={15 + i * 25} />
              <Bar v={r.tuned} color={C.good} delay={30 + i * 25} />
            </div>
          </div>
        </Rise>
      ))}
    </div>
  );
};

const SceneView: React.FC<{ s: Scene; index: number; total: number; chart: ChartRow[] | null }> = ({ s, index, total, chart }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const dur = Math.round(s.seconds * fps);
  // spread the bullets over the first ~60% of the narration so they appear as they are spoken
  const gap = s.bullets.length ? Math.max(8, Math.floor((dur * 0.6) / s.bullets.length)) : 0;
  const fadeOut = interpolate(frame, [dur - 12, dur], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const progress = interpolate(frame, [0, dur], [index / total, (index + 1) / total], { extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ background: C.bg, fontFamily: SANS }}>
      <Audio src={staticFile(s.audio)} />
      <AbsoluteFill style={{ padding: "60px 80px", opacity: fadeOut }}>
        <Rise delay={0}>
          <div style={{ color: C.accent, fontSize: 30, fontWeight: 600, letterSpacing: 2 }}>{s.kicker.toUpperCase()}</div>
        </Rise>
        <Rise delay={5}>
          <div style={{ color: "white", fontSize: 72, fontWeight: 700, marginBottom: 46 }}>{s.title}</div>
        </Rise>
        {s.chart ? (
          <Chart rows={chart} />
        ) : s.code ? (
          <div style={{ display: "flex", gap: 60 }}>
            <div style={{ width: 860 }}>
              <Bullets items={s.bullets} start={15} gap={gap} />
            </div>
            <Code text={s.code} />
          </div>
        ) : (
          <>
            {s.flow && <Flow steps={s.flow} />}
            <Bullets items={s.bullets} start={s.flow ? 15 + s.flow.length * 8 : 15} gap={gap} />
          </>
        )}
      </AbsoluteFill>
      <div style={{ position: "absolute", bottom: 40, right: 80, color: C.muted, fontSize: 26 }}>
        AuditGuard-Adapt · {index + 1}/{total}
      </div>
      <div style={{ position: "absolute", bottom: 0, left: 0, height: 12, width: "100%", background: C.panel }}>
        <div style={{ height: 12, width: `${progress * 100}%`, background: C.accent }} />
      </div>
    </AbsoluteFill>
  );
};

export const Explainer: React.FC<{ data: VideoData | null }> = ({ data }) => {
  const { fps } = useVideoConfig();
  if (!data) return <AbsoluteFill style={{ background: C.bg }} />;
  return (
    <Series>
      {data.scenes.map((s, i) => (
        <Series.Sequence key={i} durationInFrames={Math.round(s.seconds * fps)}>
          <SceneView s={s} index={i} total={data.scenes.length} chart={data.chart} />
        </Series.Sequence>
      ))}
    </Series>
  );
};
