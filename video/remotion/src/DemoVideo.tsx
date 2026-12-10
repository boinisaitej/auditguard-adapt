import {
  AbsoluteFill,
  Audio,
  Easing,
  interpolate,
  OffthreadVideo,
  Sequence,
  Series,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";

type Caption = { from: number; to: number; text: string };
type Base = { kind: string; audio: string; voice: number; seconds: number; captions: Caption[]; kicker?: string; title?: string };
export type DemoScene = Base & {
  sub?: string;
  seg?: [number, number];
  rate?: number;
  label?: string;
  fast?: boolean;
  steps?: [string, string][];
  cards?: [string, string][];
  metrics?: [string, number, number, number][];
  legend?: string[];
  rows?: [string, string, number][];
  links?: string[];
  counters?: [string, string, string][];
  funnel?: [string, number, string][];
  series?: [string, string][];
  items?: [string, number[]][];
  highlight?: string[];
  unit?: string;
  max?: number;
  note?: string;
  raw?: string;
  json?: string;
  pii?: string[];
};
export type DemoData = { scenes: DemoScene[]; summary: Record<string, unknown>; dir?: string; badges?: string[] };

const C = {
  bg: "#0b1120", panel: "#152036", panel2: "#1e2b45", text: "#e2e8f0", muted: "#94a3b8",
  accent: "#38bdf8", good: "#4ade80", warn: "#facc15", bad: "#f87171", violet: "#a78bfa",
};
const SANS = "'Segoe UI', system-ui, sans-serif";
const MONO = "Consolas, 'Cascadia Code', monospace";

const useSpring = (delay: number, damping = 200) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return spring({ frame: frame - delay, fps, config: { damping } });
};

const Rise: React.FC<{ delay?: number; y?: number; children: React.ReactNode; style?: React.CSSProperties }> = ({
  delay = 0, y = 40, children, style,
}) => {
  const p = useSpring(delay);
  return <div style={{ opacity: p, transform: `translateY(${(1 - p) * y}px)`, ...style }}>{children}</div>;
};

// ------------------------------------------------------------------ background
const Backdrop: React.FC = () => {
  const frame = useCurrentFrame();
  const blob = (x: number, y: number, r: number, color: string, speed: number, phase: number) => {
    const dx = Math.sin(frame / speed + phase) * 120;
    const dy = Math.cos(frame / (speed * 1.3) + phase) * 90;
    return (
      <div style={{
        position: "absolute", left: x + dx - r, top: y + dy - r, width: 2 * r, height: 2 * r, borderRadius: "50%",
        background: `radial-gradient(circle, ${color} 0%, transparent 70%)`, opacity: 0.35, filter: "blur(10px)",
      }} />
    );
  };
  return (
    <AbsoluteFill style={{ background: `linear-gradient(135deg, ${C.bg} 0%, #0f1a33 60%, #0b1120 100%)`, overflow: "hidden" }}>
      {blob(300, 250, 520, "#1d4ed8", 90, 0)}
      {blob(1600, 850, 600, "#0e7490", 110, 2)}
      {blob(1500, 150, 380, "#6d28d9", 130, 4)}
      <AbsoluteFill style={{
        backgroundImage: "linear-gradient(rgba(148,163,184,0.06) 1px, transparent 1px), linear-gradient(90deg, rgba(148,163,184,0.06) 1px, transparent 1px)",
        backgroundSize: "64px 64px", transform: `translateY(${(frame * 0.3) % 64}px)`,
      }} />
    </AbsoluteFill>
  );
};

// ------------------------------------------------------------------ captions
const Captions: React.FC<{ caps: Caption[] }> = ({ caps }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = frame / fps;
  const cur = caps.find((c) => t >= c.from - 0.05 && t <= c.to + 0.35);
  if (!cur) return null;
  const local = (t - cur.from) * fps;
  const p = interpolate(local, [0, 5], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (
    <div style={{ position: "absolute", bottom: 46, left: 0, right: 0, display: "flex", justifyContent: "center", pointerEvents: "none" }}>
      <div style={{
        background: "rgba(2,6,23,0.82)", color: "white", fontFamily: SANS, fontSize: 40, fontWeight: 600, padding: "12px 30px",
        borderRadius: 16, maxWidth: 1500, textAlign: "center", opacity: p, transform: `translateY(${(1 - p) * 10}px)`,
        border: "1px solid rgba(56,189,248,0.25)", boxShadow: "0 10px 40px rgba(0,0,0,0.4)",
      }}>{cur.text}</div>
    </div>
  );
};

const Kicker: React.FC<{ text?: string; title?: string; delay?: number }> = ({ text, title, delay = 0 }) => (
  <div style={{ position: "absolute", top: 80, left: 140, right: 140 }}>
    {text && (
      <Rise delay={delay}>
        <div style={{ color: C.accent, fontSize: 30, fontWeight: 700, letterSpacing: 4 }}>{text.toUpperCase()}</div>
      </Rise>
    )}
    {title && (
      <Rise delay={delay + 5}>
        <div style={{ color: "white", fontSize: 72, fontWeight: 800, marginTop: 10, lineHeight: 1.1 }}>{title}</div>
      </Rise>
    )}
  </div>
);

// ------------------------------------------------------------------ scenes
const Shield: React.FC<{ size: number }> = ({ size }) => {
  const frame = useCurrentFrame();
  const pulse = 1 + Math.sin(frame / 10) * 0.03;
  return (
    <svg width={size} height={size} viewBox="0 0 100 100" style={{ transform: `scale(${pulse})`, filter: "drop-shadow(0 0 30px rgba(56,189,248,0.6))" }}>
      <path d="M50 6 L88 20 V48 C88 72 70 88 50 95 C30 88 12 72 12 48 V20 Z" fill="#0ea5e9" opacity="0.18" stroke={C.accent} strokeWidth="3" />
      <path d="M33 50 L45 62 L68 38" fill="none" stroke={C.good} strokeWidth="7" strokeLinecap="round" strokeLinejoin="round"
        strokeDasharray="60" strokeDashoffset={interpolate(frame, [20, 45], [60, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })} />
    </svg>
  );
};

const Hook: React.FC<{ s: DemoScene }> = ({ s }) => {
  const lines = (s.title ?? "").split("\n");
  return (
    <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", flexDirection: "column", gap: 20 }}>
      <Rise delay={0}><Shield size={190} /></Rise>
      <Rise delay={6}><div style={{ color: C.accent, fontSize: 34, fontWeight: 700, letterSpacing: 6 }}>{s.kicker?.toUpperCase()}</div></Rise>
      {lines.map((l, i) => (
        <Rise key={i} delay={14 + i * 14}>
          <div style={{ color: "white", fontSize: 92, fontWeight: 800, textAlign: "center", lineHeight: 1.08 }}>{l}</div>
        </Rise>
      ))}
      <Rise delay={50}>
        <div style={{ color: C.good, fontSize: 44, fontWeight: 600, marginTop: 16 }}>{s.sub}</div>
      </Rise>
    </AbsoluteFill>
  );
};

const VideoScene: React.FC<{ s: DemoScene; n: number }> = ({ s, n }) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const zoom = interpolate(frame, [0, durationInFrames], [1, 1.035]);
  const enter = useSpring(0);
  const [a] = s.seg ?? [0, 0];
  return (
    <AbsoluteFill style={{ alignItems: "center", paddingTop: 92 }}>
      <div style={{
        width: 1480, borderRadius: 18, overflow: "hidden", boxShadow: "0 30px 90px rgba(0,0,0,0.6), 0 0 0 1px rgba(56,189,248,0.25)",
        transform: `scale(${0.94 + 0.06 * enter})`, opacity: enter, background: "#0f172a",
      }}>
        <div style={{ height: 46, background: "#1e293b", display: "flex", alignItems: "center", gap: 10, padding: "0 18px" }}>
          {["#f87171", "#facc15", "#4ade80"].map((c) => <div key={c} style={{ width: 14, height: 14, borderRadius: 7, background: c }} />)}
          <div style={{ marginLeft: 20, background: "#0f172a", color: C.muted, fontFamily: MONO, fontSize: 20, padding: "5px 18px", borderRadius: 8, flex: 1 }}>
            🔒 localhost:7860 · runs offline on this laptop
          </div>
        </div>
        <div style={{ width: 1480, height: 832, overflow: "hidden" }}>
          <div style={{ transform: `scale(${zoom})`, transformOrigin: "50% 40%" }}>
            <OffthreadVideo src={staticFile("demo/recording.mp4")} trimBefore={Math.round(a * fps)} playbackRate={s.rate ?? 1}
              muted style={{ width: 1480, height: 832 }} />
          </div>
        </div>
      </div>
      <div style={{
        position: "absolute", top: 22, left: 220, background: C.accent, color: "#0b1120", fontWeight: 800, fontSize: 28,
        padding: "8px 22px", borderRadius: 30, transform: `translateX(${(1 - enter) * -40}px)`, opacity: enter,
      }}>{`${n} · ${s.label}`}</div>
      {s.fast && (
        <div style={{
          position: "absolute", top: 22, right: 220, background: C.warn, color: "#0b1120", fontWeight: 800, fontSize: 28,
          padding: "8px 22px", borderRadius: 30, opacity: 0.75 + 0.25 * Math.sin(frame / 6),
        }}>⏩ {Math.round(s.rate ?? 1)}× speed</div>
      )}
    </AbsoluteFill>
  );
};

const Pipeline: React.FC<{ s: DemoScene }> = ({ s }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const steps = s.steps ?? [];
  const per = (s.voice * fps * 0.85) / steps.length;
  const colors = [C.muted, C.accent, C.violet, C.warn, C.good, C.accent];
  const x0 = 150, w = 1620, y = 520;
  const travel = interpolate(frame, [20, s.voice * fps], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (
    <AbsoluteFill>
      <Kicker text={s.kicker} title={s.title} />
      <svg width={1920} height={1080} style={{ position: "absolute" }}>
        <line x1={x0 + 120} y1={y} x2={x0 + w - 120} y2={y} stroke="#334155" strokeWidth={6} strokeLinecap="round" />
        <line x1={x0 + 120} y1={y} x2={x0 + 120 + (w - 240) * travel} y2={y} stroke={C.accent} strokeWidth={6} strokeLinecap="round" />
        <circle cx={x0 + 120 + (w - 240) * travel} cy={y} r={14} fill="white" style={{ filter: "drop-shadow(0 0 12px #38bdf8)" }} />
      </svg>
      {steps.map(([name, desc], i) => {
        const cx = x0 + 120 + ((w - 240) * i) / (steps.length - 1);
        const p = spring({ frame: frame - (10 + i * per), fps, config: { damping: 14, mass: 0.6 } });
        const active = frame >= 10 + i * per;
        return (
          <div key={name} style={{ position: "absolute", left: cx - 130, top: y - 60, width: 260, display: "flex", flexDirection: "column", alignItems: "center" }}>
            <div style={{
              width: 120, height: 120, borderRadius: 60, background: active ? colors[i] : C.panel2, color: "#0b1120",
              display: "flex", alignItems: "center", justifyContent: "center", fontSize: 46, fontWeight: 900,
              transform: `scale(${0.6 + 0.4 * p})`, boxShadow: active ? `0 0 40px ${colors[i]}88` : "none",
            }}>{i + 1}</div>
            <div style={{ opacity: p, transform: `translateY(${(1 - p) * 20}px)`, textAlign: "center", marginTop: 22 }}>
              <div style={{ color: "white", fontSize: 38, fontWeight: 800 }}>{name}</div>
              <div style={{ color: C.muted, fontSize: 25, marginTop: 8, lineHeight: 1.3 }}>{desc}</div>
            </div>
          </div>
        );
      })}
    </AbsoluteFill>
  );
};

const Cards: React.FC<{ s: DemoScene }> = ({ s }) => {
  const { fps } = useVideoConfig();
  const cards = s.cards ?? [];
  const per = (s.voice * fps * 0.8) / cards.length;
  return (
    <AbsoluteFill>
      <Kicker text={s.kicker} title={s.title} />
      <div style={{ position: "absolute", top: 330, left: 140, right: 140, display: "grid", gridTemplateColumns: "1fr 1fr", gap: 36 }}>
        {cards.map(([big, txt], i) => (
          <Rise key={big} delay={10 + i * per} y={60}>
            <div style={{ background: C.panel, borderRadius: 26, padding: "34px 40px", display: "flex", gap: 34, alignItems: "center",
              border: "1px solid rgba(56,189,248,0.18)", height: 230 }}>
              <div style={{ minWidth: 250, flexShrink: 0, fontSize: 80, fontWeight: 900, color: [C.accent, C.good, C.warn, C.violet][i % 4] }}>{big}</div>
              <div style={{ fontSize: 38, color: C.text, lineHeight: 1.3 }}>{txt}</div>
            </div>
          </Rise>
        ))}
      </div>
    </AbsoluteFill>
  );
};

const Bars: React.FC<{ s: DemoScene }> = ({ s }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const metrics = s.metrics ?? [];
  const colors = ["#64748b", C.warn, C.good];
  const per = (s.voice * fps * 0.75) / metrics.length;
  return (
    <AbsoluteFill>
      <Kicker text={s.kicker} title={s.title} />
      <div style={{ position: "absolute", top: 230, right: 140, display: "flex", gap: 34 }}>
        {(s.legend ?? []).map((l, i) => (
          <Rise key={l} delay={8 + i * 4}>
            <div style={{ display: "flex", alignItems: "center", gap: 12, color: C.text, fontSize: 30 }}>
              <div style={{ width: 26, height: 26, borderRadius: 6, background: colors[i] }} />{l}
            </div>
          </Rise>
        ))}
      </div>
      <div style={{ position: "absolute", top: 290, left: 140, right: 140, display: "flex", flexDirection: "column", gap: 26 }}>
        {metrics.map(([name, ...vals], m) => (
          <div key={name}>
            <Rise delay={10 + m * per}><div style={{ color: "white", fontSize: 38, fontWeight: 700, marginBottom: 10 }}>{name}</div></Rise>
            {vals.map((v, i) => {
              const p = interpolate(frame - (18 + m * per + i * 8), [0, 30], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) });
              return (
                <div key={i} style={{ display: "flex", alignItems: "center", gap: 18, height: 38, marginTop: 6 }}>
                  <div style={{ width: (1450 * v * p) / 100, minWidth: v === 0 ? 6 : 0, height: 30, borderRadius: 9, background: colors[i],
                    boxShadow: i === 2 ? "0 0 26px rgba(74,222,128,0.45)" : "none" }} />
                  <div style={{ color: i === 2 ? C.good : C.text, fontSize: 32, fontWeight: i === 2 ? 800 : 600, opacity: p }}>
                    {(v * p).toFixed(1)}%
                  </div>
                </div>
              );
            })}
          </div>
        ))}
      </div>
    </AbsoluteFill>
  );
};

const Platforms: React.FC<{ s: DemoScene }> = ({ s }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const cards = s.cards ?? [];
  const per = (s.voice * fps * 0.8) / cards.length;
  const icon = ["⚙️", "🤗", "📊"];
  const color = [C.violet, C.warn, C.accent];
  return (
    <AbsoluteFill>
      <Kicker text={s.kicker} title={s.title} />
      <div style={{ position: "absolute", top: 360, left: 120, right: 120, display: "flex", gap: 40, alignItems: "stretch" }}>
        {cards.map(([name, txt], i) => {
          const p = spring({ frame: frame - (10 + i * per), fps, config: { damping: 15 } });
          return (
            <div key={name} style={{ flex: 1, opacity: p, transform: `translateY(${(1 - p) * 80}px) scale(${0.9 + 0.1 * p})`,
              background: C.panel, borderRadius: 28, padding: "40px 36px", borderTop: `8px solid ${color[i]}` }}>
              <div style={{ fontSize: 90 }}>{icon[i]}</div>
              <div style={{ color: "white", fontSize: 50, fontWeight: 800, margin: "14px 0" }}>{name}</div>
              <div style={{ color: C.text, fontSize: 31, lineHeight: 1.4, fontFamily: txt.includes("ollama") ? SANS : SANS }}>
                {txt.split(" · ").map((part, k) => (
                  <div key={k} style={part.startsWith("ollama") ? { fontFamily: MONO, fontSize: 23, color: C.good, background: "#0b1120",
                    padding: "10px 14px", borderRadius: 10, marginTop: 14, wordBreak: "break-all" } : {}}>{part}</div>
                ))}
              </div>
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};

const Timing: React.FC<{ s: DemoScene }> = ({ s }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const rows = s.rows ?? [];
  const per = (s.voice * fps * 0.8) / rows.length;
  return (
    <AbsoluteFill>
      <Kicker text={s.kicker} title={s.title} />
      <div style={{ position: "absolute", top: 330, left: 140, right: 140, display: "flex", flexDirection: "column", gap: 26 }}>
        {rows.map(([label, time, frac], i) => {
          const p = interpolate(frame - (10 + i * per), [0, 25], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) });
          const hue = interpolate(frac, [0, 1], [140, 10]);
          return (
            <div key={label} style={{ display: "flex", alignItems: "center", gap: 26, opacity: Math.min(1, p * 2) }}>
              <div style={{ width: 470, color: C.text, fontSize: 34, fontWeight: 600, textAlign: "right" }}>{label}</div>
              <div style={{ flex: 1, height: 58, background: "#0f172a", borderRadius: 14, overflow: "hidden", position: "relative" }}>
                <div style={{ width: `${Math.max(4, frac * 100) * p}%`, height: "100%", borderRadius: 14,
                  background: `linear-gradient(90deg, hsl(${hue + 30} 80% 55%), hsl(${hue} 85% 58%))` }} />
              </div>
              <div style={{ width: 300, color: "white", fontSize: 36, fontWeight: 800 }}>{time}</div>
            </div>
          );
        })}
      </div>
      <Rise delay={s.voice * fps * 0.85}>
        <div style={{ position: "absolute", top: 930, left: 0, right: 0, textAlign: "center", color: C.muted, fontSize: 28 }}>
          Pieces with no personal data and no risk words are skipped, so real runs are often faster.
        </div>
      </Rise>
    </AbsoluteFill>
  );
};

const Outro: React.FC<{ s: DemoScene; badges?: string[] }> = ({ s, badges }) => (
  <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", flexDirection: "column", gap: 18 }}>
    <Rise delay={0}><Shield size={150} /></Rise>
    <Rise delay={6}><div style={{ color: "white", fontSize: 100, fontWeight: 900 }}>{s.title}</div></Rise>
    <Rise delay={12}><div style={{ color: C.accent, fontSize: 32, fontWeight: 700, letterSpacing: 3 }}>{s.kicker?.toUpperCase()}</div></Rise>
    <div style={{ marginTop: 30, display: "flex", flexDirection: "column", gap: 16, alignItems: "center" }}>
      {(s.links ?? []).map((l, i) => (
        <Rise key={l} delay={24 + i * 10}>
          <div style={{ fontFamily: MONO, fontSize: 34, color: C.text, background: C.panel, padding: "12px 30px", borderRadius: 14 }}>{l}</div>
        </Rise>
      ))}
    </div>
    <Rise delay={60}>
      <div style={{ display: "flex", gap: 24, marginTop: 30 }}>
        {(badges ?? ["Open weights", "Fully offline", "Fine-tuned with Adaption"]).map((t) => (
          <div key={t} style={{ border: `2px solid ${C.good}`, color: C.good, borderRadius: 40, padding: "10px 26px", fontSize: 30, fontWeight: 700 }}>{t}</div>
        ))}
      </div>
    </Rise>
  </AbsoluteFill>
);


// ------------------------------------------------------------------ hackathon scenes
const colorOf = (k: string) => (C as Record<string, string>)[k] ?? k;
const fmtNum = (v: number, target: string) => {
  const dec = (target.split(".")[1] ?? "").replace(/[^0-9]/g, "").length;
  const num = v.toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec });
  return target.replace(/[\d,]+(\.\d+)?/, num);
};

const Counters: React.FC<{ s: DemoScene }> = ({ s }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const items = s.counters ?? [];
  const per = (s.voice * fps * 0.8) / items.length;
  const cols = items.length > 4 ? 3 : 2;
  return (
    <AbsoluteFill>
      <Kicker text={s.kicker} title={s.title} />
      <div style={{ position: "absolute", top: 330, left: 140, right: 140, display: "grid", gridTemplateColumns: `repeat(${cols}, 1fr)`, gap: 34 }}>
        {items.map(([value, label, color], i) => {
          const start = 10 + i * per;
          const p = spring({ frame: frame - start, fps, config: { damping: 16 } });
          const count = interpolate(frame - start, [0, 35], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) });
          const target = parseFloat(value.replace(/,/g, "").match(/[\d.]+/)?.[0] ?? "0");
          const shown = /\d/.test(value) ? fmtNum(target * count, value) : value;
          const c = colorOf(color);
          return (
            <div key={i} style={{ opacity: p, transform: `translateY(${(1 - p) * 60}px) scale(${0.92 + 0.08 * p})`, background: C.panel,
              borderRadius: 26, padding: "30px 36px", borderLeft: `10px solid ${c}`, boxShadow: `0 0 ${30 * p}px ${c}33` }}>
              <div style={{ fontSize: 92, fontWeight: 900, color: c, fontVariantNumeric: "tabular-nums" }}>{shown}</div>
              <div style={{ fontSize: 33, color: C.text, lineHeight: 1.3, marginTop: 6 }}>{label}</div>
            </div>
          );
        })}
      </div>
      {s.note && (
        <Rise delay={s.voice * fps * 0.85}>
          <div style={{ position: "absolute", top: 885, left: 0, right: 0, textAlign: "center", color: C.muted, fontSize: 28 }}>{s.note}</div>
        </Rise>
      )}
    </AbsoluteFill>
  );
};

const Funnel: React.FC<{ s: DemoScene }> = ({ s }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const stages = s.funnel ?? [];
  const max = Math.max(...stages.map((x) => x[1]));
  const per = (s.voice * fps * 0.8) / stages.length;
  const colors = [C.muted, C.violet, C.accent, C.warn, C.good];
  return (
    <AbsoluteFill>
      <Kicker text={s.kicker} title={s.title} />
      <div style={{ position: "absolute", top: 320, left: 140, right: 140, display: "flex", flexDirection: "column", gap: 22 }}>
        {stages.map(([label, value, note], i) => {
          const start = 10 + i * per;
          const p = interpolate(frame - start, [0, 30], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) });
          const w = Math.max(0.06, value / max);
          return (
            <div key={label} style={{ display: "flex", alignItems: "center", gap: 28, opacity: Math.min(1, p * 2) }}>
              <div style={{ width: 380, textAlign: "right", color: "white", fontSize: 36, fontWeight: 800 }}>{label}</div>
              <div style={{ flex: 1, position: "relative", height: 92 }}>
                <div style={{ width: `${w * 100 * p}%`, height: "100%", borderRadius: 18,
                  background: `linear-gradient(90deg, ${colors[i % colors.length]}cc, ${colors[i % colors.length]})`,
                  boxShadow: `0 0 30px ${colors[i % colors.length]}44`, display: "flex", alignItems: "center", paddingLeft: 26 }}>
                  <span style={{ color: "#0b1120", fontSize: 46, fontWeight: 900, fontVariantNumeric: "tabular-nums" }}>
                    {Math.round(value * p).toLocaleString("en-US")}
                  </span>
                </div>
              </div>
              <div style={{ width: 430, color: C.muted, fontSize: 27, lineHeight: 1.25 }}>{note}</div>
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};

const HBars: React.FC<{ s: DemoScene }> = ({ s }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const items = s.items ?? [];
  const series = s.series ?? [["", "accent"]];
  const max = s.max ?? Math.max(...items.flatMap((x) => x[1]));
  const hl = new Set(s.highlight ?? []);
  const rowH = Math.min(62, 560 / items.length);
  const barH = Math.max(12, (rowH - 14) / series.length);
  const per = (s.voice * fps * 0.45) / series.length;
  const pulse = 0.55 + 0.45 * Math.sin(frame / 7);
  return (
    <AbsoluteFill>
      <Kicker text={s.kicker} title={s.title} />
      <div style={{ position: "absolute", top: 236, right: 140, display: "flex", gap: 30 }}>
        {series.filter(([n]) => n).map(([n, c], i) => (
          <Rise key={n} delay={8 + i * per}>
            <div style={{ display: "flex", alignItems: "center", gap: 12, color: C.text, fontSize: 29 }}>
              <div style={{ width: 24, height: 24, borderRadius: 6, background: colorOf(c) }} />{n}
            </div>
          </Rise>
        ))}
      </div>
      <div style={{ position: "absolute", top: 300, left: 140, right: 140 }}>
        {items.map(([label, vals], r) => {
          const isHl = hl.has(label);
          return (
            <div key={label} style={{ display: "flex", alignItems: "center", height: rowH, gap: 22, borderRadius: 12,
              background: isHl ? `rgba(248,113,113,${0.10 + 0.08 * pulse})` : "transparent", padding: "0 12px",
              outline: isHl ? `2px solid rgba(248,113,113,${0.5 * pulse + 0.3})` : "none" }}>
              <div style={{ width: 330, color: isHl ? C.bad : C.text, fontSize: Math.min(32, rowH * 0.55), fontWeight: isHl ? 900 : 600, textAlign: "right" }}>{label}</div>
              <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 4 }}>
                {vals.map((v, k) => {
                  const p = interpolate(frame - (12 + k * per + r * 2), [0, 28], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) });
                  const c = colorOf(series[k]?.[1] ?? "accent");
                  return (
                    <div key={k} style={{ display: "flex", alignItems: "center", gap: 14, height: barH }}>
                      <div style={{ width: `${(v / max) * 82 * p}%`, minWidth: 4, height: barH - 2, borderRadius: 7, background: c,
                        boxShadow: k === vals.length - 1 ? `0 0 18px ${c}66` : "none" }} />
                      <div style={{ color: k === vals.length - 1 ? "white" : C.muted, fontSize: Math.min(28, barH + 6), fontWeight: 700, opacity: p, fontVariantNumeric: "tabular-nums" }}>
                        {(v * p).toFixed(s.unit === "%" ? 1 : 0)}{s.unit ?? ""}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          );
        })}
      </div>
      {s.note && (
        <Rise delay={s.voice * fps * 0.7}>
          <div style={{ position: "absolute", top: 875, left: 140, right: 140, textAlign: "center", color: C.warn, fontSize: 30, fontWeight: 700 }}>{s.note}</div>
        </Rise>
      )}
    </AbsoluteFill>
  );
};

const JsonScene: React.FC<{ s: DemoScene }> = ({ s }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const raw = s.raw ?? "";
  const json = s.json ?? "";
  const pii = s.pii ?? [];
  const scanT = interpolate(frame, [15, 15 + fps * 2.5], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const chars = Math.round(interpolate(frame, [fps * 2.5, s.voice * fps * 0.85], [0, json.length], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }));
  const parts: { t: string; hit: boolean }[] = [];
  let rest = raw;
  while (rest) {
    let best = -1, hit = "";
    for (const p of pii) { const i = rest.indexOf(p); if (i >= 0 && (best < 0 || i < best)) { best = i; hit = p; } }
    if (best < 0) { parts.push({ t: rest, hit: false }); break; }
    if (best > 0) parts.push({ t: rest.slice(0, best), hit: false });
    parts.push({ t: hit, hit: true });
    rest = rest.slice(best + hit.length);
  }
  const colorize = (line: string) => {
    const m = line.match(/^(\s*)("[^"]+")(:\s*)(.*)$/);
    if (!m) return <span>{line}</span>;
    const val = m[4];
    const vc = val.includes("REDACTED") ? C.good : val.startsWith('"') ? "#fda4af" : C.warn;
    return <span>{m[1]}<span style={{ color: C.accent }}>{m[2]}</span>{m[3]}<span style={{ color: vc }}>{val}</span></span>;
  };
  const panel: React.CSSProperties = { background: "#0b1222", borderRadius: 22, padding: "26px 30px", fontFamily: MONO, fontSize: 25,
    lineHeight: 1.45, whiteSpace: "pre-wrap", wordBreak: "break-word", border: "1px solid rgba(148,163,184,0.2)", height: 620, overflow: "hidden" };
  return (
    <AbsoluteFill>
      <Kicker text={s.kicker} title={s.title} />
      <div style={{ position: "absolute", top: 300, left: 110, right: 110, display: "flex", gap: 34 }}>
        <Rise delay={4} style={{ flex: 1 }}>
          <div style={{ color: C.bad, fontSize: 28, fontWeight: 800, marginBottom: 12 }}>INPUT · raw incident log</div>
          <div style={{ ...panel, color: C.text, position: "relative" }}>
            {parts.map((p, i) => p.hit
              ? <span key={i} style={{ background: `rgba(248,113,113,${0.45 * scanT})`, color: scanT > 0.5 ? "#fecaca" : C.text, borderRadius: 4 }}>{p.t}</span>
              : <span key={i}>{p.t}</span>)}
            <div style={{ position: "absolute", left: 0, right: 0, top: `${scanT * 100}%`, height: 4, background: C.accent,
              boxShadow: "0 0 24px #38bdf8", opacity: scanT < 1 ? 1 : 0 }} />
          </div>
        </Rise>
        <Rise delay={12} style={{ flex: 1.15 }}>
          <div style={{ color: C.good, fontSize: 28, fontWeight: 800, marginBottom: 12 }}>OUTPUT · strict JSON, nothing leaves the laptop</div>
          <div style={{ ...panel, color: C.text }}>
            {json.slice(0, chars).split("\n").map((l, i) => <div key={i}>{colorize(l)}</div>)}
            <span style={{ background: C.accent, opacity: frame % 20 < 10 ? 1 : 0 }}>&nbsp;</span>
          </div>
        </Rise>
      </div>
    </AbsoluteFill>
  );
};

// ------------------------------------------------------------------ composition
const SceneView: React.FC<{ s: DemoScene; index: number; total: number; videoNo: number; dir: string }> = ({ s, index, total, videoNo, dir }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const dur = Math.round(s.seconds * fps);
  const out = interpolate(frame, [dur - 12, dur], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const inn = interpolate(frame, [0, 10], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const lead = s.kind === "hook" ? 12 : 4;
  const body =
    s.kind === "hook" ? <Hook s={s} /> :
    s.kind === "video" ? <VideoScene s={s} n={videoNo} /> :
    s.kind === "pipeline" ? <Pipeline s={s} /> :
    s.kind === "cards" ? <Cards s={s} /> :
    s.kind === "bars" ? <Bars s={s} /> :
    s.kind === "platforms" ? <Platforms s={s} /> :
    s.kind === "timing" ? <Timing s={s} /> :
    s.kind === "counters" ? <Counters s={s} /> :
    s.kind === "funnel" ? <Funnel s={s} /> :
    s.kind === "hbars" ? <HBars s={s} /> :
    s.kind === "json" ? <JsonScene s={s} /> : <Outro s={s} />;
  return (
    <AbsoluteFill style={{ fontFamily: SANS }}>
      <Audio src={staticFile(`${dir}/whoosh.wav`)} volume={0.35} />
      <Sequence from={lead}>
        <Audio src={staticFile(s.audio)} />
        <Captions caps={s.captions} />
      </Sequence>
      <AbsoluteFill style={{ opacity: Math.min(out, inn), transform: `scale(${0.985 + 0.015 * inn})` }}>{body}</AbsoluteFill>
      <div style={{ position: "absolute", top: 0, left: 0, height: 6, width: `${((index + frame / dur) / total) * 100}%`,
        background: `linear-gradient(90deg, ${C.accent}, ${C.good})` }} />
    </AbsoluteFill>
  );
};

export const DemoVideo: React.FC<{ data: DemoData | null }> = ({ data }) => {
  const { fps } = useVideoConfig();
  if (!data) return <AbsoluteFill style={{ background: C.bg }} />;
  let v = 0;
  const videoNos = data.scenes.map((s) => (s.kind === "video" ? ++v : 0));
  return (
    <AbsoluteFill>
      <Backdrop />
      <Audio src={staticFile(`${data.dir ?? "demo"}/pad.wav`)} volume={0.55} />
      <Series>
        {data.scenes.map((s, i) => (
          <Series.Sequence key={i} durationInFrames={Math.round(s.seconds * fps)}>
            <SceneView s={s} index={i} total={data.scenes.length} videoNo={videoNos[i]} dir={data.dir ?? "demo"} />
          </Series.Sequence>
        ))}
      </Series>
    </AbsoluteFill>
  );
};
