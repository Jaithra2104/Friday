import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { getFridayBridge } from "../bridge";
import type {
  AssistantState,
  DocArtifact,
  FileAnalysisResult,
  FilePayload,
  FridayBridge,
  IncomingCallEvent,
  InstalledAppItem,
  IntentTelemetry,
  MobileDispatchEntry,
  PendingConfirmation,
  ReminderItem,
  SystemTelemetry,
  ToastNotice,
  TranscriptMessage,
  ViewMode,
} from "../bridge/types";

interface FullscreenPayload {
  title: string;
  content: string;
}

interface FridayStoreValue {
  bridge: FridayBridge;
  state: AssistantState;
  statusText: string;
  audioLevel: number;
  unlocked: boolean;
  viewMode: ViewMode;
  alwaysOnTop: boolean;
  telemetry: SystemTelemetry;
  intentTelemetry: IntentTelemetry;
  installedApps: InstalledAppItem[];
  transcript: TranscriptMessage[];
  reminders: ReminderItem[];
  lastAnalysis: FileAnalysisResult | null;
  lastDoc: DocArtifact | null;
  lastScreenshotUrl: string | null;
  mobileLog: MobileDispatchEntry[];
  incomingCall: IncomingCallEvent | null;
  fullscreenData: FullscreenPayload | null;
  pendingPowerAction: "restart" | "shutdown" | null;
  pendingConfirmation: PendingConfirmation | null;
  toasts: ToastNotice[];
  activeRightTab: "reminders" | "analyzer" | "comms";

  setActiveRightTab: (tab: "reminders" | "analyzer" | "comms") => void;
  openFullscreen: (title: string, content: string) => void;
  closeFullscreen: () => void;
  requestPowerConfirm: (action: "restart" | "shutdown") => void;
  cancelPowerConfirm: () => void;
  confirmPowerAction: () => Promise<void>;
  respondPendingConfirm: (accept: boolean) => Promise<void>;
  dismissToast: (id: string) => void;
  toggleViewMode: () => void;
  toggleAlwaysOnTop: () => void;
  markTimingScheduled: (timingId: string) => void;
  setLastAnalysis: React.Dispatch<React.SetStateAction<FileAnalysisResult | null>>;
  setLastDoc: React.Dispatch<React.SetStateAction<DocArtifact | null>>;
  setLastScreenshotUrl: React.Dispatch<React.SetStateAction<string | null>>;
}

const FridayContext = createContext<FridayStoreValue | null>(null);

export const FridayProvider: React.FC<{ children: React.ReactNode }> = ({
  children,
}) => {
  const bridge = useMemo(() => getFridayBridge(), []);

  const [state, setState] = useState<AssistantState>("standby");
  const [statusText, setStatusText] = useState<string>(
    "All holographic subsystems nominal"
  );
  const [audioLevel, setAudioLevel] = useState<number>(0.08);
  const [unlocked, setUnlocked] = useState<boolean>(true);
  const [viewMode, setViewMode] = useState<ViewMode>("command-deck");
  const [alwaysOnTop, setAlwaysOnTop] = useState<boolean>(false);
  const [activeRightTab, setActiveRightTab] = useState<
    "reminders" | "analyzer" | "comms"
  >("reminders");

  const [installedApps, setInstalledApps] = useState<InstalledAppItem[]>([]);
  const [intentTelemetry, setIntentTelemetry] = useState<IntentTelemetry>({
    command: "—",
    intent: "IDLE",
    action: "Awaiting directive",
    result: "Ready",
    ok: null,
  });

  const [telemetry, setTelemetry] = useState<SystemTelemetry>({
    cpuLoad: 18,
    memoryPercent: 44,
    volume: 68,
    muted: false,
    brightness: null,
    city: "Hyderabad",
    activeBrain: "gemini-2.0-flash",
    micAvailable: true,
    watcherActive: true,
  });

  const [transcript, setTranscript] = useState<TranscriptMessage[]>([
    {
      id: "boot-1",
      role: "friday",
      text: "F.R.I.D.A.Y. 2.0 online. Ready for Windows desktop automation and voice directives, sir.",
      timestamp: new Date().toLocaleTimeString([], {
        hour: "2-digit",
        minute: "2-digit",
      }),
      provider: "system",
    },
  ]);

  const [reminders, setReminders] = useState<ReminderItem[]>([]);
  const [lastAnalysis, setLastAnalysis] = useState<FileAnalysisResult | null>(
    null
  );
  const [lastDoc, setLastDoc] = useState<DocArtifact | null>(null);
  const [lastScreenshotUrl, setLastScreenshotUrl] = useState<string | null>(
    null
  );
  const [mobileLog, setMobileLog] = useState<MobileDispatchEntry[]>([]);
  const [incomingCall, setIncomingCall] = useState<IncomingCallEvent | null>(
    null
  );
  const [fullscreenData, setFullscreenData] =
    useState<FullscreenPayload | null>(null);
  const [pendingPowerAction, setPendingPowerAction] = useState<
    "restart" | "shutdown" | null
  >(null);
  const [pendingConfirmation, setPendingConfirmation] =
    useState<PendingConfirmation | null>(null);
  const [toasts, setToasts] = useState<ToastNotice[]>([]);

  const toastTimers = useRef<number[]>([]);

  const pushToast = useCallback((toast: Omit<ToastNotice, "id">) => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    setToasts((prev) => [{ ...toast, id }, ...prev].slice(0, 4));
    const timer = window.setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 3800);
    toastTimers.current.push(timer);
  }, []);

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  useEffect(() => {
    void bridge.listReminders().then(setReminders);
    void bridge.listApps().then(setInstalledApps);

    const unsub = bridge.onEvent((ev) => {
      switch (ev.type) {
        case "state":
          setState(ev.state);
          break;
        case "status":
          setStatusText(ev.text);
          break;
        case "audioLevel":
          setAudioLevel((prev) => {
            const quantized = Math.round(ev.level * 20) / 20;
            return Math.abs(prev - quantized) >= 0.04 ? quantized : prev;
          });
          break;
        case "transcript":
          setTranscript((prev) => [...prev.slice(-24), ev.message]);
          break;
        case "fullscreen":
          setFullscreenData({ title: ev.title, content: ev.content });
          break;
        case "fullscreenClose":
          setFullscreenData(null);
          break;
        case "telemetry":
          setTelemetry((prev) => {
            let changed = false;
            for (const key in ev.patch) {
              if ((prev as any)[key] !== (ev.patch as any)[key]) {
                changed = true;
                break;
              }
            }
            return changed ? { ...prev, ...ev.patch } : prev;
          });
          break;
        case "remindersUpdated":
          setReminders(ev.reminders);
          break;
        case "mobileDispatch":
          setMobileLog((prev) => [ev.entry, ...prev].slice(0, 8));
          break;
        case "incomingCall":
          setIncomingCall(ev.call);
          break;
        case "toast":
          pushToast(ev.toast);
          break;
        case "authChanged":
          setUnlocked(ev.unlocked);
          break;
        case "viewModeChanged":
          setViewMode(ev.mode);
          break;
        case "appsCatalog":
          setInstalledApps(ev.apps);
          break;
        case "confirmRequest":
          setPendingConfirmation(ev.pending);
          break;
        case "intentDetected":
          setIntentTelemetry((prev) => ({
            ...prev,
            command: ev.command,
            intent: ev.intent,
            action: "Processing...",
            result: "In progress",
            ok: null,
          }));
          break;
        case "executionStage":
          setState(ev.state);
          setStatusText(ev.status);
          setIntentTelemetry((prev) => ({
            ...prev,
            intent: ev.intent ?? prev.intent,
            action: ev.action ?? ev.phase ?? prev.action,
            result: ev.status,
            ok: ev.ok ?? prev.ok,
          }));
          break;
        case "emailAlert":
          pushToast({
            tone: ev.email.priority === "high" ? "warning" : "info",
            title: `Email Alert (${ev.email.category.toUpperCase()})`,
            detail: `${ev.email.sender}: ${ev.email.subject}`,
          });
          setStatusText(`New email from ${ev.email.sender}: ${ev.email.subject}`);
          break;
      }
    });

    return () => {
      unsub();
      toastTimers.current.forEach((t) => window.clearTimeout(t));
    };
  }, [bridge, pushToast]);

  const openFullscreen = useCallback(
    (title: string, content: string) => {
      if (bridge.isDesktopShell() && bridge.openFullscreenOverlay) {
        void bridge.openFullscreenOverlay(title, content);
        return;
      }
      setFullscreenData({ title, content });
    },
    [bridge]
  );

  const closeFullscreen = useCallback(() => {
    setFullscreenData(null);
  }, []);

  const requestPowerConfirm = useCallback((action: "restart" | "shutdown") => {
    setPendingPowerAction(action);
  }, []);

  const cancelPowerConfirm = useCallback(() => {
    setPendingPowerAction(null);
  }, []);

  const confirmPowerAction = useCallback(async () => {
    if (!pendingPowerAction) return;
    const action = pendingPowerAction;
    setPendingPowerAction(null);
    await bridge.executePowerAction(action);
  }, [bridge, pendingPowerAction]);

  const respondPendingConfirm = useCallback(
    async (accept: boolean) => {
      setPendingConfirmation(null);
      await bridge.confirmPending(accept);
    },
    [bridge]
  );

  const toggleViewMode = useCallback(() => {
    const next: ViewMode =
      viewMode === "command-deck" ? "compact" : "command-deck";
    setViewMode(next);
    bridge.setViewMode(next);
  }, [bridge, viewMode]);

  const toggleAlwaysOnTop = useCallback(() => {
    const next = !alwaysOnTop;
    setAlwaysOnTop(next);
    bridge.setAlwaysOnTop(next);
  }, [alwaysOnTop, bridge]);

  const markTimingScheduled = useCallback((timingId: string) => {
    setLastAnalysis((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        timings: prev.timings.map((t) =>
          t.id === timingId ? { ...t, scheduled: true } : t
        ),
      };
    });
  }, []);

  const value: FridayStoreValue = {
    bridge,
    state,
    statusText,
    audioLevel,
    unlocked,
    viewMode,
    alwaysOnTop,
    telemetry,
    intentTelemetry,
    installedApps,
    transcript,
    reminders,
    lastAnalysis,
    lastDoc,
    lastScreenshotUrl,
    mobileLog,
    incomingCall,
    fullscreenData,
    pendingPowerAction,
    pendingConfirmation,
    toasts,
    activeRightTab,
    setActiveRightTab,
    openFullscreen,
    closeFullscreen,
    requestPowerConfirm,
    cancelPowerConfirm,
    confirmPowerAction,
    respondPendingConfirm,
    dismissToast,
    toggleViewMode,
    toggleAlwaysOnTop,
    markTimingScheduled,
    setLastAnalysis,
    setLastDoc,
    setLastScreenshotUrl,
  };

  return (
    <FridayContext.Provider value={value}>{children}</FridayContext.Provider>
  );
};

export function useFridayStore(): FridayStoreValue {
  const ctx = useContext(FridayContext);
  if (!ctx) {
    throw new Error("useFridayStore must be used inside FridayProvider");
  }
  return ctx;
}

export async function readBrowserFileToPayload(file: File): Promise<FilePayload> {
  const ext = file.name.split(".").pop()?.toLowerCase() ?? "";
  const isImage =
    file.type.startsWith("image/") ||
    ["png", "jpg", "jpeg", "gif", "webp", "bmp"].includes(ext);

  const isText =
    file.type.startsWith("text/") ||
    [
      "txt",
      "md",
      "csv",
      "json",
      "py",
      "ts",
      "tsx",
      "js",
      "html",
      "xml",
      "log",
      "ini",
      "cfg",
      "yaml",
      "yml",
    ].includes(ext);

  if (isImage) {
    const dataUrl = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result ?? ""));
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(file);
    });
    const base64Data = dataUrl.includes(",") ? dataUrl.split(",")[1] : "";
    return {
      name: file.name,
      mimeType: file.type || `image/${ext}`,
      size: file.size,
      base64Data,
      dataUrl,
    };
  }

  if (isText && file.size <= 512_000) {
    const textContent = await file.text();
    return {
      name: file.name,
      mimeType: file.type || "text/plain",
      size: file.size,
      textContent,
    };
  }

  return {
    name: file.name,
    mimeType: file.type || "application/octet-stream",
    size: file.size,
  };
}
