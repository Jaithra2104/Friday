import React from "react";
import {
  Activity,
  Cpu,
  Database,
  Radio,
  ShieldCheck,
  Volume2,
  VolumeX,
  Zap,
} from "lucide-react";
import { useFridayStore } from "../../state/useFridayStore";

export const CoreDiagnosticsHUD: React.FC = () => {
  const { bridge, telemetry, unlocked } = useFridayStore();

  const cpuPercent = Math.min(100, Math.max(0, telemetry.cpuLoad || 18));
  const memPercent = Math.min(100, Math.max(0, telemetry.memoryPercent || 42));
  const volPercent = Math.min(100, Math.max(0, telemetry.volume || 65));

  return (
    <aside className="hud-card diagnostics-panel">
      <div className="hud-corner tl" />
      <div className="hud-corner tr" />
      <div className="hud-corner bl" />
      <div className="hud-corner br" />

      {/* Header */}
      <div className="card-header sci-fi-header">
        <div className="card-title">
          <Activity size={14} className="hud-glow-icon" />
          <span>TACTICAL TELEMETRY</span>
        </div>
        <span className="card-subtitle-tag">MARK II</span>
      </div>

      <div className="diagnostics-scroll-area">
        {/* Metric 1: Quantum Processing Core */}
        <div className="diag-block">
          <div className="diag-header-row">
            <span className="diag-title">
              <Cpu size={12} />
              <span>NEURAL PROCESSOR</span>
            </span>
            <span className="diag-val mono-glow">{cpuPercent}%</span>
          </div>

          <div className="diag-arc-bar">
            <div
              className="diag-arc-fill primary"
              style={{ width: `${cpuPercent}%` }}
            />
          </div>

          <div className="diag-subline">
            <span>THREAD STATUS</span>
            <span className="active-tag">OPTIMAL</span>
          </div>
        </div>

        {/* Metric 2: Synaptic Memory Buffer */}
        <div className="diag-block">
          <div className="diag-header-row">
            <span className="diag-title">
              <Database size={12} />
              <span>SYNAPTIC BUFFER</span>
            </span>
            <span className="diag-val mono-glow">{memPercent}%</span>
          </div>

          <div className="diag-arc-bar">
            <div
              className="diag-arc-fill secondary"
              style={{ width: `${memPercent}%` }}
            />
          </div>

          <div className="diag-subline">
            <span>DYNAMIC ALLOCATION</span>
            <span className="active-tag">SYNCHRONIZED</span>
          </div>
        </div>

        {/* Metric 3: Acoustic Waveform & Sensitivity */}
        <div className="diag-block">
          <div className="diag-header-row">
            <span className="diag-title">
              <Radio size={12} />
              <span>ACOUSTIC MATRIX</span>
            </span>
            <span className="diag-val mono-glow">
              {telemetry.muted ? "MUTED" : `${volPercent}%`}
            </span>
          </div>

          <div className="diag-segmented-meter">
            {Array.from({ length: 12 }, (_, i) => {
              const active = !telemetry.muted && (i / 12) * 100 <= volPercent;
              return (
                <span
                  key={i}
                  className={`segment-cell ${active ? "active" : ""}`}
                />
              );
            })}
          </div>

          <div className="diag-subline">
            <span>MIC RECEIVER</span>
            <span className={telemetry.micAvailable ? "active-tag" : "alert-tag"}>
              {telemetry.micAvailable ? "ACTIVE (16 kHz)" : "OFFLINE"}
            </span>
          </div>
        </div>

        {/* Metric 4: Biometric Voiceprint & Security */}
        <div className="diag-block">
          <div className="diag-header-row">
            <span className="diag-title">
              <ShieldCheck size={12} />
              <span>BIOMETRIC MATRIX</span>
            </span>
            <span className="diag-status-badge ok">ENROLLED</span>
          </div>

          <div className="biometric-spec-card">
            <div className="spec-item">
              <span className="k">OPERATOR</span>
              <span className="v">AUTHORIZED</span>
            </div>
            <div className="spec-item">
              <span className="k">FEATURE DIMS</span>
              <span className="v">40-DIM ACOUSTIC</span>
            </div>
            <div className="spec-item">
              <span className="k">SECURITY GATE</span>
              <span className="v">{unlocked ? "DISENGAGED" : "LOCKED"}</span>
            </div>
          </div>
        </div>

        {/* Subsystems Matrix */}
        <div className="diag-block subsystems-block">
          <div className="diag-header-row">
            <span className="diag-title">
              <Zap size={12} />
              <span>SUBSYSTEM LINK</span>
            </span>
          </div>

          <div className="subsystems-grid">
            <div className="subsystem-item">
              <span className="dot ok" />
              <span>WIN 11 AUTOMATION</span>
            </div>
            <div className="subsystem-item">
              <span className="dot ok" />
              <span>VOICE VERIFIER</span>
            </div>
            <div className="subsystem-item">
              <span className="dot ok" />
              <span>SYSTEM TRAY HOST</span>
            </div>
            <div className="subsystem-item">
              <span className="dot ok" />
              <span>SPEECH SYNTH SAPI5</span>
            </div>
          </div>
        </div>
      </div>

      {/* Footer controls */}
      <div className="diagnostics-footer">
        <button
          type="button"
          className="hud-pill-action"
          onClick={() => void bridge.toggleMute()}
          title="Toggle Audio Mute"
        >
          {telemetry.muted ? <VolumeX size={12} /> : <Volume2 size={12} />}
          <span>{telemetry.muted ? "UNMUTE" : "MUTE AUDIO"}</span>
        </button>

        <button
          type="button"
          className="hud-pill-action recal-btn"
          onClick={() => void bridge.sendTextCommand("recalibrate voice")}
          title="Recalibrate Voice Profile"
        >
          <span>RECALIBRATE VOICE</span>
        </button>
      </div>
    </aside>
  );
};
