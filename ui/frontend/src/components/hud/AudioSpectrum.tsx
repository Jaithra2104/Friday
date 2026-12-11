import React, { useMemo } from "react";
import type { AssistantState } from "../../bridge/types";

interface AudioSpectrumProps {
  level: number;
  state: AssistantState;
  bars?: number;
}

export const AudioSpectrum: React.FC<AudioSpectrumProps> = ({
  level,
  state,
  bars = 28,
}) => {
  const heights = useMemo(() => {
    const center = (bars - 1) / 2;
    return Array.from({ length: bars }, (_, idx) => {
      const dist = Math.abs(idx - center) / Math.max(1, center);
      const envelope = 1 - dist * 0.65;
      const harmonic =
        0.5 + 0.5 * Math.sin(idx * 0.85 + level * 14.0 + (state === "speaking" ? 1.5 : 0));
      const base = state === "standby" ? 0.14 : state === "thinking" ? 0.3 : 0.18;
      return Math.min(1, Math.max(0.1, base + level * envelope * (0.45 + harmonic * 0.55)));
    });
  }, [bars, level, state]);

  return (
    <div className={`audio-spectrum state-${state}`} aria-hidden="true">
      {heights.map((h, i) => (
        <span
          key={i}
          className="spectrum-bar"
          style={{ height: `${Math.round(h * 100)}%` }}
        />
      ))}
    </div>
  );
};
