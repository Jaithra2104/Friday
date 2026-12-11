import React from "react";
import { X } from "lucide-react";
import { AudioSpectrum } from "./components/hud/AudioSpectrum";
import { CompactOrbView } from "./components/hud/CompactOrbView";
import { TopBar } from "./components/hud/TopBar";
import { VoiceConsole } from "./components/hud/VoiceConsole";
import { AuthGateOverlay } from "./components/overlays/AuthGateOverlay";
import { ConfirmPowerModal } from "./components/overlays/ConfirmPowerModal";
import { FullscreenResponseModal } from "./components/overlays/FullscreenResponseModal";
import { IncomingCallBanner } from "./components/overlays/IncomingCallBanner";
import { CoreDiagnosticsHUD } from "./components/panels/CoreDiagnosticsHUD";
import { TacticalCommsHUD } from "./components/panels/TacticalCommsHUD";
import { ReactorCanvas } from "./components/reactor/ReactorCanvas";
import { FridayProvider, useFridayStore } from "./state/useFridayStore";

const FridayWorkspace: React.FC = () => {
  const {
    bridge,
    state,
    statusText,
    audioLevel,
    viewMode,
    intentTelemetry,
    toasts,
    dismissToast,
  } = useFridayStore();

  const handleCoreClick = React.useCallback(() => {
    void bridge.toggleListening();
  }, [bridge]);

  if (viewMode === "compact") {
    return (
      <div className="app-root compact-mode">
        <CompactOrbView />
        <AuthGateOverlay />
        <FullscreenResponseModal />
        <ConfirmPowerModal />
      </div>
    );
  }

  return (
    <div className={`app-root deck-mode state-${state}`}>
      <div className="hud-grid-bg" aria-hidden="true" />
      <TopBar />

      <main className="deck-layout">
        {/* Left Flank: Pure Holographic Tactical Telemetry */}
        <CoreDiagnosticsHUD />

        {/* Center Stage: 3D Holographic Arc Reactor + Reactive Waveform + Console */}
        <section className="center-stage">
          <div className={`reactor-stage hud-card state-${state}`}>
            <div className="hud-corner tl" />
            <div className="hud-corner tr" />
            <div className="hud-corner bl" />
            <div className="hud-corner br" />

            <div className="reactor-hud-meta">
              <span>MARK II // QUANTUM ARC CORE</span>
              <span>CLICK CORE TO ENGAGE // DRAG TO ORBIT</span>
            </div>

            <div className="reactor-viewport">
              {/* Sci-fi Reticle Overlay around Reactor */}
              <div className="holographic-reticle-overlay" aria-hidden="true">
                <div className="reticle-ring outer-ring" />
                <div className="reticle-ring inner-ring" />
                <div className="reticle-axis axis-x" />
                <div className="reticle-axis axis-y" />
                <div className="reticle-tag deg-0">000°</div>
                <div className="reticle-tag deg-90">090°</div>
                <div className="reticle-tag deg-180">180°</div>
                <div className="reticle-tag deg-270">270°</div>
              </div>

              <ReactorCanvas
                state={state}
                audioLevel={audioLevel}
                onCoreClick={handleCoreClick}
              />
            </div>

            <div className="reactor-footer">
              <AudioSpectrum level={audioLevel} state={state} bars={36} />
              <div className="reactor-status-line">
                <span className={`status-indicator state-${state}`} />
                <p title={statusText}>{statusText}</p>
              </div>

              <div className="intent-pipeline-strip">
                <span>
                  <b>INTENT</b> {intentTelemetry.intent}
                </span>
                <span>
                  <b>ACTION</b> {intentTelemetry.action}
                </span>
                <span
                  className={
                    intentTelemetry.ok === true
                      ? "ok"
                      : intentTelemetry.ok === false
                        ? "err"
                        : ""
                  }
                >
                  <b>RESULT</b> {intentTelemetry.result}
                </span>
              </div>
            </div>
          </div>

          <VoiceConsole />
        </section>

        {/* Right Flank: Holographic Directive Feed & Live Stream */}
        <TacticalCommsHUD />
      </main>

      {/* Overlays & Toasts */}
      <IncomingCallBanner />
      <AuthGateOverlay />
      <FullscreenResponseModal />
      <ConfirmPowerModal />

      {toasts.length > 0 && (
        <div className="toast-stack" aria-live="polite">
          {toasts.map((t) => (
            <div key={t.id} className={`hud-toast tone-${t.tone}`}>
              <div className="toast-copy">
                <strong>{t.title}</strong>
                {t.detail && <span>{t.detail}</span>}
              </div>
              <button
                type="button"
                className="toast-close"
                onClick={() => dismissToast(t.id)}
                aria-label="Dismiss notification"
              >
                <X size={13} />
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

export const App: React.FC = () => (
  <FridayProvider>
    <FridayWorkspace />
  </FridayProvider>
);

export default App;
