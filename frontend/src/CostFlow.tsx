import { useEffect, useState } from "react";
import { flowStages } from "./logic";
import type { BatchView } from "./types";

/** Motion is removed for users who ask for reduced motion, including the SMIL dots that CSS cannot stop. */
export function usePrefersReducedMotion(): boolean {
  const query = "(prefers-reduced-motion: reduce)";
  const [reduced, setReduced] = useState(() => typeof window !== "undefined" && typeof window.matchMedia === "function"
    && window.matchMedia(query).matches);
  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return undefined;
    const media = window.matchMedia(query);
    const listener = () => setReduced(media.matches);
    media.addEventListener("change", listener);
    return () => media.removeEventListener("change", listener);
  }, []);
  return reduced;
}

const NODE_X = [250, 390, 530, 670, 810];
const NODE_WIDTH = 124;

/** Animated flow from raw usage events to attributed cost. Figures come from the last batch. */
export default function CostFlow({ batch, busy }: { batch: BatchView | null; busy: boolean }) {
  const stages = flowStages(batch);
  const reduced = usePrefersReducedMotion();
  const live = busy || batch !== null;
  return (
    <figure className={`flow-figure ${busy ? "is-busy" : ""}`} aria-label="Cost flow from raw usage events to attributed cost">
      <svg viewBox="0 0 960 250" role="img" aria-labelledby="cost-flow-title" className="cost-flow">
        <title id="cost-flow-title">Usage events are ingested, priced by version, attributed and aggregated</title>
        {[["input tokens", 40], ["tool calls", 100], ["compute seconds", 160]].map(([label, y]) => (
          <g key={label as string}>
            <rect x={20} y={Number(y) - 14} width={150} height={28} rx={14} className="flow-chip" />
            <text x={95} y={Number(y) + 4} textAnchor="middle" className="flow-chip-text">{label}</text>
            <path d={`M 170 ${y} C 205 ${y}, 205 125, 232 125`} className="flow-wire" />
          </g>
        ))}
        {stages.map((stage, index) => {
          const x = NODE_X[index] - 62;
          return (
            <g key={stage.id} className={`flow-node ${live ? "is-live" : ""}`} style={{ animationDelay: `${index * 0.18}s` }}>
              <rect x={x} y={92} width={NODE_WIDTH} height={92} rx={12} />
              <text x={NODE_X[index]} y={114} textAnchor="middle" className="flow-title">{stage.title}</text>
              {stage.figures.slice(0, 3).map((figure, lineIndex) => (
                <text key={figure + lineIndex} x={NODE_X[index]} y={136 + lineIndex * 16} textAnchor="middle" className="flow-figure-text">
                  {figure}
                </text>
              ))}
              {index < stages.length - 1 && (
                <line x1={NODE_X[index] + 62} y1={138} x2={NODE_X[index + 1] - 62} y2={138} className="flow-wire" />
              )}
            </g>
          );
        })}
        {!reduced && live && [0, 1, 2].map((lane) => (
          <circle key={lane} r={5} className="flow-packet" cy={0} cx={0}>
            <animateMotion dur="3.2s" begin={`${lane * 0.9}s`} repeatCount="indefinite"
              path={`M 170 ${40 + lane * 60} C 205 ${40 + lane * 60}, 205 125, 232 125 L 920 138`} />
          </circle>
        ))}
        <text x={480} y={230} textAnchor="middle" className="flow-caption">
          Duplicates stop at ingest. Every accepted event is priced once, attributed once, and added once.
        </text>
      </svg>
    </figure>
  );
}
