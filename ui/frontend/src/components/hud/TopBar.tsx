import React from "react";
import {
  Lock,
  Maximize2,
  Minimize2,
  Minus,
  Pin,
  PinOff,
  Sparkles,
  X,
} from "lucide-react";
import { useFridayStore } from "../../state/useFridayStore";

export const TopBar: React.FC = () => {
  const {
    bridge,
    state,
    telemetry,
    viewMode,
    alwaysOnTop,
    transcript,
    toggleViewMode,
    toggleAlwaysOnTop,
    openFullscreen,
  } = useFridayStore();

  const handleOpenBigScreen = () => {
    const latestReply = [...transcript]
      .reverse()
      .find((m) => m.role === "friday");
    openFullscreen(
      latestReply?.detailTitle ?? "F.R.I.D.A.Y. — TACTICAL LOG",
      latestReply?.detailContent ??
        latestReply?.text ??
        "All holographic subsystems nominal, sir."
    );
  };

  return (
    <header
      className="hud-topbar"
      onMouseDown={(e) => {
        if ((e.target as HTMLElement).closest("button")) return;
        bridge.startWindowDrag();
      }}
    >
      <div className="topbar-left">
        <div className={`brand-dot state-${state}`} />
        <div className="brand-title">
          <span className="brand-name">F.R.I.D.A.Y.</span>
          <span className="brand-version">MARK II HUD</span>
        </div>
        <span className={`state-badge state-${state}`}>
          {state.toUpperCase()}
        </span>
        <span className="meta-pill" title="AI Cortex Active">
          <Sparkles size={12} />
          {telemetry.activeBrain || "GEMINI CORTEX"}
        </span>
      </div>

      <div className="topbar-center">
        <div className="hud-center-tactical">
          <span className="center-tagline">STARK INDUSTRIES // TACTICAL ARCHITECTURE</span>
          <span className="center-coordinates">SPATIAL FIELD 360° • QUANTUM FLUX NOMINAL</span>
        </div>
      </div>

      <div className="topbar-right">
        <button
          type="button"
          className="hud-icon-btn"
          onClick={handleOpenBigScreen}
          title="Open Fullscreen Hologram"
        >
          <Maximize2 size={13} />
          <span>Fullscreen</span>
        </button>

        <button
          type="button"
          className="hud-icon-btn"
          onClick={toggleViewMode}
          title={
            viewMode === "command-deck"
              ? "Switch to Compact Floating Orb"
              : "Switch to Command Deck"
          }
        >
          <Minimize2 size={13} />
          <span>{viewMode === "command-deck" ? "Compact" : "Deck"}</span>
        </button>

        <button
          type="button"
          className="hud-icon-btn"
          onClick={() => void bridge.lockAssistant()}
          title="Engage Voice Security Gate"
        >
          <Lock size={13} />
        </button>

        <button
          type="button"
          className={`hud-icon-btn ${alwaysOnTop ? "active" : ""}`}
          onClick={toggleAlwaysOnTop}
          title="Toggle Always on Top"
        >
          {alwaysOnTop ? <Pin size={13} /> : <PinOff size={13} />}
        </button>

        <button
          type="button"
          className="hud-icon-btn"
          onClick={() => bridge.minimizeWindow()}
          title="Minimize to System Tray"
        >
          <Minus size={13} />
        </button>

        <button
          type="button"
          className="hud-icon-btn danger"
          onClick={() => bridge.closeWindow()}
          title="Close to Tray (Runs in Background)"
        >
          <X size={13} />
        </button>
      </div>
    </header>
  );
};
