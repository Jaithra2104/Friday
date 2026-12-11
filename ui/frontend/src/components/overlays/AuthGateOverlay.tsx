import React, { useState } from "react";
import { Lock, Mic, ShieldCheck } from "lucide-react";
import { useFridayStore } from "../../state/useFridayStore";

export const AuthGateOverlay: React.FC = () => {
  const { bridge, unlocked } = useFridayStore();
  const [phrase, setPhrase] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (unlocked) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!phrase.trim()) return;
    setBusy(true);
    setError(null);
    const res = await bridge.verifyPassphrase(phrase);
    if (!res.ok) setError(res.message);
    setPhrase("");
    setBusy(false);
  };

  const handleVoiceDemo = async () => {
    setBusy(true);
    setError(null);
    await bridge.triggerVoiceAuth();
    setBusy(false);
  };

  return (
    <div className="hud-overlay-backdrop" role="dialog" aria-modal="true">
      <div className="hud-modal auth-modal">
        <div className="hud-corner tl" />
        <div className="hud-corner tr" />
        <div className="hud-corner bl" />
        <div className="hud-corner br" />

        <div className="auth-icon-ring">
          <Lock size={28} />
        </div>
        <h2>F.R.I.D.A.Y. SECURITY GATE</h2>
        <p className="auth-subtitle">
          Offline Vosk passphrase verification required. Say or enter{" "}
          <code>hello friday</code> to authorize.
        </p>

        <form className="auth-form" onSubmit={(e) => void handleSubmit(e)}>
          <input
            type="password"
            className="hud-input"
            value={phrase}
            onChange={(e) => setPhrase(e.target.value)}
            placeholder='Enter passphrase ("hello friday")...'
            autoFocus
          />
          <button
            type="submit"
            className="hud-action-btn primary"
            disabled={busy}
          >
            <ShieldCheck size={15} />
            <span>Authorize</span>
          </button>
        </form>

        {error && <p className="auth-error">{error}</p>}

        <button
          type="button"
          className="hud-action-btn wide"
          onClick={() => void handleVoiceDemo()}
          disabled={busy}
        >
          <Mic size={15} />
          <span>{busy ? "Verifying Voice..." : "Simulate Voice Passphrase"}</span>
        </button>
      </div>
    </div>
  );
};
