import React, { useEffect, useRef } from "react";
import { Sparkles, Terminal, Volume2 } from "lucide-react";
import { useFridayStore } from "../../state/useFridayStore";

const SCI_FI_DIRECTIVES = [
  "Friday, open WhatsApp",
  "Launch Google Chrome",
  "Open Visual Studio Code",
  "What is the time?",
  "Open Downloads folder",
  "Take a screenshot",
  "Set volume to 80%",
];

export const TacticalCommsHUD: React.FC = () => {
  const { bridge, transcript, state } = useFridayStore();
  const transcriptEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    transcriptEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [transcript]);

  const handleSendPrompt = (directive: string) => {
    void bridge.sendTextCommand(directive);
  };

  return (
    <aside className="hud-card comms-feed-panel">
      <div className="hud-corner tl" />
      <div className="hud-corner tr" />
      <div className="hud-corner bl" />
      <div className="hud-corner br" />

      {/* Header */}
      <div className="card-header sci-fi-header">
        <div className="card-title">
          <Terminal size={14} className="hud-glow-icon" />
          <span>DIRECTIVE STREAM</span>
        </div>
        <span className="card-subtitle-tag live-tag">LIVE HUD</span>
      </div>

      {/* Live Transcript Stream */}
      <div className="comms-transcript-list" role="log" aria-live="polite">
        {transcript.map((msg) => {
          const isFriday = msg.role === "friday";
          return (
            <div
              key={msg.id}
              className={`comms-card ${isFriday ? "role-friday" : "role-user"}`}
            >
              <div className="comms-meta-row">
                <span className="comms-role-badge">
                  {isFriday ? "F.R.I.D.A.Y." : "OPERATOR"}
                </span>
                <span className="comms-timestamp">{msg.timestamp}</span>
              </div>
              <p className="comms-body">{msg.text}</p>
              {isFriday && state === "speaking" && (
                <div className="comms-speaking-bar">
                  <Volume2 size={11} className="spin-slow" />
                  <span>TRANSMITTING AUDIO</span>
                </div>
              )}
            </div>
          );
        })}
        <div ref={transcriptEndRef} />
      </div>

      {/* Quick Voice Directives */}
      <div className="quick-directives-section">
        <div className="directives-label">
          <Sparkles size={11} />
          <span>VOICE DIRECTIVE SUGGESTIONS</span>
        </div>
        <div className="directives-pills-row">
          {SCI_FI_DIRECTIVES.map((d) => (
            <button
              key={d}
              type="button"
              className="directive-pill"
              onClick={() => handleSendPrompt(d)}
              title={`Execute: "${d}"`}
            >
              <span>{d}</span>
            </button>
          ))}
        </div>
      </div>

      {/* Footer status */}
      <div className="comms-footer-status">
        <span className="status-blink-dot" />
        <span>NEURAL COGNITION MATRIX // STANDBY FOR VOICE</span>
      </div>
    </aside>
  );
};
