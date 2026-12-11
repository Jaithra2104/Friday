export type AssistantState =
  | "locked"
  | "standby"
  | "listening"
  | "thinking"
  | "speaking"
  | "alert";

export type ViewMode = "command-deck" | "compact";

export type AIProvider =
  | "gemini-2.0-flash"
  | "groq-llama3"
  | "wikipedia"
  | "system";

export interface TranscriptMessage {
  id: string;
  role: "user" | "friday" | "system";
  text: string;
  timestamp: string;
  provider?: AIProvider;
  detailTitle?: string;
  detailContent?: string;
}

export interface ReminderItem {
  id: string;
  text: string;
  target: string; // YYYY-MM-DD HH:mm
  sent: boolean;
  createdAt?: string;
}

export interface DetectedTiming {
  id: string;
  line: string;
  suggestedText: string;
  suggestedTarget: string; // YYYY-MM-DD HH:mm
  priority: 1 | 2 | 3;
  scheduled?: boolean;
}

export interface FileAnalysisResult {
  id: string;
  fileName: string;
  fileType: "text" | "pdf" | "docx" | "excel" | "csv" | "image";
  sizeLabel: string;
  previewText?: string;
  previewImageUrl?: string;
  summary: string;
  keyPoints: string[];
  timings: DetectedTiming[];
  actionItems: string[];
  fullReport: string;
}

export interface DocArtifact {
  id: string;
  title: string;
  filename: string;
  markdown: string;
  createdAt: string;
}

export interface MobileDispatchEntry {
  id: string;
  kind: "text" | "file" | "reminder";
  targetLabel: string;
  telegramOk: boolean;
  emailOk: boolean;
  message: string;
  timestamp: string;
}

export interface IncomingCallEvent {
  id: string;
  callerName: string;
  sourceApp: string;
  timestamp: string;
}

export interface InstalledAppItem {
  name: string;
  norm_name: string;
  launch_type: string;
  target: string;
  source: string;
}

export interface IntentTelemetry {
  command: string;
  intent: string;
  action: string;
  result: string;
  ok: boolean | null;
}

export interface PendingConfirmation {
  intent: string;
  label: string;
  entities?: Record<string, unknown>;
}

export interface SystemTelemetry {
  cpuLoad: number;
  memoryPercent: number;
  volume: number;
  muted: boolean;
  brightness?: number | null;
  city: string;
  activeBrain: AIProvider;
  micAvailable: boolean;
  watcherActive: boolean;
}

export interface ToastNotice {
  id: string;
  tone: "info" | "success" | "warning" | "error";
  title: string;
  detail?: string;
}

export interface FilePayload {
  name: string;
  mimeType: string;
  size: number;
  textContent?: string;
  base64Data?: string;
  dataUrl?: string;
}

export type BridgeEvent =
  | { type: "state"; state: AssistantState }
  | { type: "status"; text: string }
  | { type: "audioLevel"; level: number }
  | { type: "transcript"; message: TranscriptMessage }
  | { type: "fullscreen"; title: string; content: string }
  | { type: "fullscreenClose" }
  | { type: "telemetry"; patch: Partial<SystemTelemetry> }
  | { type: "remindersUpdated"; reminders: ReminderItem[] }
  | { type: "mobileDispatch"; entry: MobileDispatchEntry }
  | { type: "incomingCall"; call: IncomingCallEvent | null }
  | { type: "toast"; toast: Omit<ToastNotice, "id"> }
  | { type: "authChanged"; unlocked: boolean }
  | { type: "viewModeChanged"; mode: ViewMode }
  | {
      type: "intentDetected";
      command: string;
      intent: string;
      entities?: Record<string, unknown>;
    }
  | {
      type: "executionStage";
      state: AssistantState;
      status: string;
      phase?: string;
      intent?: string;
      action?: string;
      ok?: boolean;
    }
  | { type: "appsCatalog"; apps: InstalledAppItem[] }
  | { type: "confirmRequest"; pending: PendingConfirmation | null }
  | {
      type: "emailAlert";
      email: {
        sender: string;
        subject: string;
        category: string;
        priority: string;
        snippet: string;
      };
    };

export interface FridayBridge {
  readonly kind: "qt" | "mock";
  isDesktopShell(): boolean;
  onEvent(listener: (event: BridgeEvent) => void): () => void;

  // Auth
  verifyPassphrase(phrase: string): Promise<{ ok: boolean; message: string }>;
  triggerVoiceAuth(): Promise<void>;
  lockAssistant(): Promise<void>;

  // Voice & Command Console
  toggleListening(): Promise<void>;
  sendTextCommand(command: string): Promise<void>;
  setDemoState(state: AssistantState): void;

  // PC & App Control
  listApps(): Promise<InstalledAppItem[]>;
  refreshApps(): Promise<{ ok: boolean; count: number; apps: InstalledAppItem[] }>;
  launchApp(appName: string): Promise<{ ok: boolean; message: string }>;
  focusApp(appName: string): Promise<{ ok: boolean; message: string }>;
  setVolume(level: number): Promise<void>;
  toggleMute(): Promise<void>;
  setBrightness(level: number): Promise<void>;
  openSettings(section: string): Promise<{ ok: boolean; message: string }>;
  openFolder(folder: string): Promise<{ ok: boolean; message: string }>;
  openRecentDocs(): Promise<{ ok: boolean; message: string }>;
  takeScreenshot(): Promise<{
    ok: boolean;
    path: string;
    previewDataUrl?: string;
  }>;
  executePowerAction(
    action: "lock" | "sleep" | "restart" | "shutdown"
  ): Promise<{ ok: boolean; message: string }>;
  confirmPending(accept: boolean): Promise<void>;

  // Reminders
  listReminders(): Promise<ReminderItem[]>;
  addReminder(text: string, targetOrMinutes: string | number): Promise<ReminderItem>;
  deleteReminder(id: string): Promise<void>;
  simulateFireReminder(id: string): Promise<void>;

  // File Analyzer & Documents
  analyzeLocalFile(payload: FilePayload): Promise<FileAnalysisResult>;
  generateDocument(topic: string): Promise<DocArtifact>;
  appendDocument(content: string): Promise<DocArtifact | null>;

  // Mobile & Phone Link
  sendToMobile(payload: {
    text?: string;
    filename?: string;
  }): Promise<MobileDispatchEntry>;
  simulateIncomingCall(callerName?: string): Promise<void>;
  answerCall(): Promise<void>;
  declineCall(): Promise<void>;

  // Desktop Shell Window Controls
  setViewMode(mode: ViewMode): void;
  setAlwaysOnTop(enabled: boolean): void;
  minimizeWindow(): void;
  closeWindow(): void;
  startWindowDrag(): void;
  openFullscreenOverlay?: (title: string, content: string) => Promise<void>;
}
