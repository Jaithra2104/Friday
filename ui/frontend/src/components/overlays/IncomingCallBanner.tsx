import React from "react";
import { Phone, PhoneOff } from "lucide-react";
import { useFridayStore } from "../../state/useFridayStore";

export const IncomingCallBanner: React.FC = () => {
  const { bridge, incomingCall } = useFridayStore();

  if (!incomingCall) return null;

  return (
    <div className="call-banner" role="alert">
      <div className="call-pulse" />
      <div className="call-info">
        <span className="call-kicker">
          {incomingCall.sourceApp.toUpperCase()} • INCOMING CALL
        </span>
        <strong>{incomingCall.callerName}</strong>
      </div>
      <div className="call-actions">
        <button
          type="button"
          className="call-btn accept"
          onClick={() => void bridge.answerCall()}
        >
          <Phone size={14} />
          <span>Pick Up</span>
        </button>
        <button
          type="button"
          className="call-btn reject"
          onClick={() => void bridge.declineCall()}
        >
          <PhoneOff size={14} />
          <span>Decline</span>
        </button>
      </div>
    </div>
  );
};
