import React, { useEffect } from "react";
import { AlertTriangle } from "lucide-react";
import { useFridayStore } from "../../state/useFridayStore";

export const ConfirmPowerModal: React.FC = () => {
  const {
    pendingPowerAction,
    cancelPowerConfirm,
    confirmPowerAction,
    pendingConfirmation,
    respondPendingConfirm,
  } = useFridayStore();

  const active = Boolean(pendingPowerAction || pendingConfirmation);

  useEffect(() => {
    if (!active) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (pendingPowerAction) cancelPowerConfirm();
        if (pendingConfirmation) void respondPendingConfirm(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [
    active,
    pendingPowerAction,
    pendingConfirmation,
    cancelPowerConfirm,
    respondPendingConfirm,
  ]);

  if (!active) return null;

  const title = pendingConfirmation
    ? `CONFIRM ${pendingConfirmation.label.toUpperCase()}`
    : `CONFIRM ${pendingPowerAction?.toUpperCase()}`;

  const body = pendingConfirmation
    ? `FRIDAY is awaiting confirmation to ${pendingConfirmation.label}. Proceed?`
    : `Are you sure you want to execute ${pendingPowerAction} on this Windows PC?`;

  return (
    <div className="hud-overlay-backdrop" role="dialog" aria-modal="true">
      <div className="hud-modal confirm-modal">
        <AlertTriangle size={28} className="warn-icon" />
        <h3>{title}</h3>
        <p>{body}</p>
        <div className="confirm-actions">
          <button
            type="button"
            className="hud-action-btn"
            onClick={() => {
              if (pendingPowerAction) cancelPowerConfirm();
              if (pendingConfirmation) void respondPendingConfirm(false);
            }}
          >
            Cancel
          </button>
          <button
            type="button"
            className="hud-action-btn danger"
            onClick={() => {
              if (pendingPowerAction) void confirmPowerAction();
              if (pendingConfirmation) void respondPendingConfirm(true);
            }}
          >
            Confirm
          </button>
        </div>
      </div>
    </div>
  );
};
