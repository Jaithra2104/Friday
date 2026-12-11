import React, { useEffect } from "react";
import { X } from "lucide-react";
import { useFridayStore } from "../../state/useFridayStore";

export const FullscreenResponseModal: React.FC = () => {
  const { fullscreenData, closeFullscreen } = useFridayStore();

  useEffect(() => {
    if (!fullscreenData) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") closeFullscreen();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [fullscreenData, closeFullscreen]);

  if (!fullscreenData) return null;

  return (
    <div
      className="fullscreen-overlay"
      role="dialog"
      aria-modal="true"
      onClick={(e) => {
        if (e.target === e.currentTarget) closeFullscreen();
      }}
    >
      <div className="fullscreen-panel">
        <div className="hud-corner tl" />
        <div className="hud-corner tr" />
        <div className="hud-corner bl" />
        <div className="hud-corner br" />

        <div className="fullscreen-header">
          <span className="fullscreen-title">{fullscreenData.title}</span>
          <button
            type="button"
            className="hud-icon-btn danger"
            onClick={closeFullscreen}
            title="Close (ESC)"
          >
            <X size={16} />
          </button>
        </div>

        <div className="fullscreen-content">
          <pre>{fullscreenData.content}</pre>
        </div>

        <div className="fullscreen-footer">
          <span>Press ESC or click outside to return to HUD</span>
        </div>
      </div>
    </div>
  );
};
