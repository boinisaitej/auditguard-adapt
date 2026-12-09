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

export type LiScene = {
  kicker: string;
  title: string;
  bullets: string[];
  stats?: [string, string, string][];
  audio: string;
  seconds: number;
};
export type LiData = { scenes: LiScene[] };

const C = { bg: "#0f172a", panel: "#1e293b", text: "#e2e8f0", muted: "#94a3b8", accent: "#38bdf8", good: "#4ade80" };
const SANS = "'Segoe UI', system-ui, sans-serif";

const useIn = (delay: number) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return spring({ frame: frame - delay, fps, config: { damping: 200 } });
};

const Rise: React.FC<{ delay: number; children: React.ReactNode }> = ({ delay, children }) => {
  const p = useIn(delay);
  return <div style={{ opacity: p, transform: `translateY(${(1 - p) * 40}px)` }}>{children}</div>;
};

const Stats: React.FC<{ rows: [string, string, string][] }> = ({ rows }) => (
  <div style={{ display: "flex", flexDirection: "column", gap: 34, marginTop: 20 }}>
    {rows.map(([label, before, after], i) => (
      <Rise key={label} delay={15 + i * 20}>
        <div style={{ background: C.panel, borderRadius: 28, padding: "30px 40px" }}>
          <div style={{ fontSize: 36, color: C.muted, marginBottom: 10 }}>{label}</div>
          <div style={{ display: "flex", alignItems: "baseline", gap: 30 }}>
            <span style={{ fontSize: 72, color: C.muted, fontWeight: 600 }}>{before}</span>
            <span style={{ fontSize: 60, color: C.accent }}>→</span>
            <span style={{ fontSize: 110, color: C.good, fontWeight: 700 }}>{after}</span>
          </div>
        </div>
      </Rise>
    ))}
  </div>
);

const SceneView: React.FC<{ s: LiScene; index: number; total: number }> = ({ s, index, total }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const dur = Math.round(s.seconds * fps);
  const gap = s.bullets.length ? Math.max(10, Math.floor((dur * 0.55) / s.bullets.length)) : 0;
  const fade = interpolate(frame, [dur - 10, dur], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ background: C.bg, fontFamily: SANS }}>
      <Audio src={staticFile(s.audio)} />
      <AbsoluteFill style={{ padding: "110px 80px", opacity: fade }}>
        <Rise delay={0}>
          <div style={{ color: C.accent, fontSize: 34, fontWeight: 600, letterSpacing: 2 }}>{s.kicker.toUpperCase()}</div>
        </Rise>
        <Rise delay={5}>
          <div style={{ color: "white", fontSize: 84, fontWeight: 700, lineHeight: 1.1, margin: "24px 0 60px" }}>{s.title}</div>
        </Rise>
        {s.stats ? (
          <Stats rows={s.stats} />
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 34 }}>
            {s.bullets.map((b, i) => (
              <Rise key={i} delay={18 + i * gap}>
                <div style={{ display: "flex", gap: 26, fontSize: 50, lineHeight: 1.3, color: C.text }}>
                  <div style={{ width: 18, height: 18, borderRadius: 9, background: C.accent, marginTop: 26, flexShrink: 0 }} />
                  <div>{b}</div>
                </div>
              </Rise>
            ))}
          </div>
        )}
      </AbsoluteFill>
      <div style={{ position: "absolute", bottom: 60, left: 80, right: 80, display: "flex", justifyContent: "space-between", color: C.muted, fontSize: 30 }}>
        <span>AuditGuard-Adapt · built on Adaption</span>
        <span>{index + 1}/{total}</span>
      </div>
      <div style={{ position: "absolute", bottom: 0, left: 0, height: 14, width: `${((index + frame / dur) / total) * 100}%`, background: C.accent }} />
    </AbsoluteFill>
  );
};

export const LinkedIn: React.FC<{ data: LiData | null }> = ({ data }) => {
  const { fps } = useVideoConfig();
  if (!data) return <AbsoluteFill style={{ background: C.bg }} />;
  return (
    <Series>
      {data.scenes.map((s, i) => (
        <Series.Sequence key={i} durationInFrames={Math.round(s.seconds * fps)}>
          <SceneView s={s} index={i} total={data.scenes.length} />
        </Series.Sequence>
      ))}
    </Series>
  );
};
