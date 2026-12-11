import React from "react";
import { Lock, Maximize2, Mic, MicOff, PhoneCall } from "lucide-react";
import { useFridayStore } from "../../state/useFridayStore";
import { ReactorCanvas } from "../reactor/ReactorCanvas";
import { AudioSpectrum } from "./AudioSpectrum";

export const CompactOrbView: React.FC = () => {
  const {
    bridge,
    state,
    statusText,
    audioLevel,
    incomingCall,
    toggleViewMode,
    openFullscreen,
    transcript,
  } = useFridayStore();

  const latestReply = [...transcript]
    .reverse()
    .find((m) => m.role === "friday");

  return (
    <div
      className={`compact-orb-shell state-${state}`}
      onMouseDown={(e) => {
        if ((e.target as HTMLElement).closest("button")) return;
        bridge.startWindowDrag();
      }}
    >
      <div className="compact-header">
        <span className={`state-badge state-${state}`}>
          {state.toUpperCase()}
        </span>
        <div className="compact-actions">
          <button
            type="button"
            className="hud-icon-btn"
            onClick={() =>
              openFullscreen(
                latestReply?.detailTitle ?? "F.R.I.D.A.Y.",
                latestReply?.detailContent ??
                  latestReply?.text ??
                  "Ready, sir."
              )
            }
            title="Expand last response"
          >
            <Maximize2 size={13} />
          </button>
          <button
            type="button"
            className="hud-icon-btn"
            onClick={() => void bridge.lockAssistant()}
            title="Lock Assistant"
          >
            <Lock size={13} />
          </button>
          <button
            type="button"
            className="hud-icon-btn active"
            onClick={toggleViewMode}
            title="Expand to Command Deck"
          >
            <span>DECK</span>
          </button>
        </div>
      </div>

      <div className="compact-reactor-wrap">
        <ReactorCanvas
          state={state}
          audioLevel={audioLevel}
          compact
          onCoreClick={() => void bridge.toggleListening()}
        />
      </div>

      <AudioSpectrum level={audioLevel} state={state} bars={20} />

      <div className="compact-status-box">
        <p className="compact-status-text">{statusText}</p>
      </div>

      {incomingCall && (
        <div className="compact-call-pill">
          <PhoneCall size={13} />
          <span>{incomingCall.callerName}</span>
          <button
            type="button"
            className="mini-pill-btn accept"
            onClick={() => void bridge.answerCall()}
          >
            Pick Up
          </button>
          <button
            type="button"
            className="mini-pill-btn reject"
            onClick={() => void bridge.declineCall()}
          >
            Decline
          </button>
        </div>
      )}

      <div className="compact-footer">
        <button
          type="button"
          className={`compact-mic-btn ${state === "listening" ? "active" : ""}`}
          onClick={() => void bridge.toggleListening()}
        >
          {state === "listening" ? <Mic size={15} /> : <MicOff size={15} />}
          <span>
            {state === "listening" ? "Listening..." : "Tap Core or Speak"}
          </span>
        </button>
      </div>
    </div>
  );
};
