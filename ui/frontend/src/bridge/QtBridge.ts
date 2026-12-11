import type {
  AssistantState,
  BridgeEvent,
  DocArtifact,
  FileAnalysisResult,
  FilePayload,
  FridayBridge,
  InstalledAppItem,
  MobileDispatchEntry,
  ReminderItem,
  ViewMode,
} from "./types";

interface QtBackendObject {
  dispatch_command?: (payloadJson: string) => Promise<string> | string;
  set_view_mode?: (mode: string) => void;
  set_always_on_top?: (enabled: boolean) => void;
  minimize_window?: () => void;
  close_window?: () => void;
  start_drag?: () => void;
  bridge_event?: {
    connect: (cb: (eventJson: string) => void) => void;
  };
}

interface QWebChannelInstance {
  objects: {
    fridayBridge?: QtBackendObject;
  };
}

declare global {
  interface Window {
    qt?: {
      webChannelTransport?: unknown;
    };
    QWebChannel?: new (
      transport: unknown,
      callback: (channel: QWebChannelInstance) => void
    ) => void;
  }
}

export function isQtWebChannelAvailable(): boolean {
  return Boolean(
    typeof window !== "undefined" &&
      window.qt?.webChannelTransport &&
      window.QWebChannel
  );
}

/**
 * QtBridge connects to PySide6's QWebChannel (`fridayBridge` object)
 * for native window management and future Phase 2 Python backend wiring.
 * When `dispatch_command` is not yet wired on the Python side (UI-First phase),
 * it delegates domain simulation to the injected fallback bridge.
 */
export class QtBridge implements FridayBridge {
  public readonly kind = "qt" as const;
  private listeners = new Set<(event: BridgeEvent) => void>();
  private qtObj: QtBackendObject | null = null;
  private readyPromise: Promise<QtBackendObject | null>;
  private fallback: FridayBridge;

  constructor(fallback: FridayBridge) {
    this.fallback = fallback;
    this.fallback.onEvent((ev) => this.emit(ev));

    this.readyPromise = new Promise((resolve) => {
      if (!isQtWebChannelAvailable() || !window.QWebChannel) {
        resolve(null);
        return;
      }
      new window.QWebChannel(window.qt!.webChannelTransport, (channel) => {
        const obj = channel.objects.fridayBridge ?? null;
        this.qtObj = obj;
        if (obj?.bridge_event) {
          obj.bridge_event.connect((eventJson: string) => {
            try {
              const parsed = JSON.parse(eventJson) as BridgeEvent;
              this.emit(parsed);
            } catch {
              // Ignore malformed backend event
            }
          });
        }
        resolve(obj);
      });
    });
  }

  public isDesktopShell(): boolean {
    return true;
  }

  public onEvent(listener: (event: BridgeEvent) => void): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  private emit(event: BridgeEvent): void {
    for (const listener of this.listeners) {
      listener(event);
    }
  }

  private async invokeBackend<T>(
    action: string,
    payload: unknown,
    fallbackFn: () => Promise<T>
  ): Promise<T> {
    const obj = this.qtObj ?? (await this.readyPromise);
    if (obj?.dispatch_command) {
      try {
        const raw = await obj.dispatch_command(
          JSON.stringify({ action, payload })
        );
        if (raw) {
          const parsed = JSON.parse(raw) as {
            handled?: boolean;
            result?: T;
          };
          if (parsed.handled && parsed.result !== undefined) {
            return parsed.result;
          }
        }
      } catch {
        // Fall back to mock simulation if Python handler is not wired yet
      }
    }
    return fallbackFn();
  }

  // Auth
  public verifyPassphrase(phrase: string) {
    return this.invokeBackend("verifyPassphrase", { phrase }, () =>
      this.fallback.verifyPassphrase(phrase)
    );
  }

  public triggerVoiceAuth() {
    return this.invokeBackend("triggerVoiceAuth", {}, () =>
      this.fallback.triggerVoiceAuth()
    );
  }

  public lockAssistant() {
    return this.invokeBackend("lockAssistant", {}, () =>
      this.fallback.lockAssistant()
    );
  }

  // Voice & Console
  public toggleListening() {
    return this.invokeBackend("toggleListening", {}, () =>
      this.fallback.toggleListening()
    );
  }

  public sendTextCommand(command: string) {
    return this.invokeBackend("sendTextCommand", { command }, () =>
      this.fallback.sendTextCommand(command)
    );
  }

  public setDemoState(state: AssistantState) {
    this.fallback.setDemoState(state);
  }

  // PC & App Control
  public listApps(): Promise<InstalledAppItem[]> {
    return this.invokeBackend("listApps", {}, () => this.fallback.listApps());
  }

  public refreshApps() {
    return this.invokeBackend("refreshApps", {}, () =>
      this.fallback.refreshApps()
    );
  }

  public setVolume(level: number) {
    return this.invokeBackend("setVolume", { level }, () =>
      this.fallback.setVolume(level)
    );
  }

  public toggleMute() {
    return this.invokeBackend("toggleMute", {}, () =>
      this.fallback.toggleMute()
    );
  }

  public setBrightness(level: number) {
    return this.invokeBackend("setBrightness", { level }, () =>
      this.fallback.setBrightness(level)
    );
  }

  public openSettings(section: string) {
    return this.invokeBackend("openSettings", { section }, () =>
      this.fallback.openSettings(section)
    );
  }

  public openFolder(folder: string) {
    return this.invokeBackend("openFolder", { folder }, () =>
      this.fallback.openFolder(folder)
    );
  }

  public launchApp(appName: string) {
    return this.invokeBackend("launchApp", { appName }, () =>
      this.fallback.launchApp(appName)
    );
  }

  public focusApp(appName: string) {
    return this.invokeBackend("focusApp", { appName }, () =>
      this.fallback.focusApp(appName)
    );
  }

  public openRecentDocs() {
    return this.invokeBackend("openRecentDocs", {}, () =>
      this.fallback.openRecentDocs()
    );
  }

  public takeScreenshot() {
    return this.invokeBackend("takeScreenshot", {}, () =>
      this.fallback.takeScreenshot()
    );
  }

  public executePowerAction(
    action: "lock" | "sleep" | "restart" | "shutdown"
  ) {
    return this.invokeBackend("executePowerAction", { action }, () =>
      this.fallback.executePowerAction(action)
    );
  }

  public confirmPending(accept: boolean): Promise<void> {
    return this.invokeBackend("confirmPending", { accept }, () =>
      this.fallback.confirmPending(accept)
    );
  }

  // Reminders
  public listReminders(): Promise<ReminderItem[]> {
    return this.invokeBackend("listReminders", {}, () =>
      this.fallback.listReminders()
    );
  }

  public addReminder(
    text: string,
    targetOrMinutes: string | number
  ): Promise<ReminderItem> {
    return this.invokeBackend(
      "addReminder",
      { text, targetOrMinutes },
      () => this.fallback.addReminder(text, targetOrMinutes)
    );
  }

  public deleteReminder(id: string): Promise<void> {
    return this.invokeBackend("deleteReminder", { id }, () =>
      this.fallback.deleteReminder(id)
    );
  }

  public simulateFireReminder(id: string): Promise<void> {
    return this.fallback.simulateFireReminder(id);
  }

  // File Analyzer & Docs
  public analyzeLocalFile(payload: FilePayload): Promise<FileAnalysisResult> {
    return this.invokeBackend("analyzeLocalFile", payload, () =>
      this.fallback.analyzeLocalFile(payload)
    );
  }

  public generateDocument(topic: string): Promise<DocArtifact> {
    return this.invokeBackend("generateDocument", { topic }, () =>
      this.fallback.generateDocument(topic)
    );
  }

  public appendDocument(content: string): Promise<DocArtifact | null> {
    return this.invokeBackend("appendDocument", { content }, () =>
      this.fallback.appendDocument(content)
    );
  }

  // Mobile & Calls
  public sendToMobile(payload: {
    text?: string;
    filename?: string;
  }): Promise<MobileDispatchEntry> {
    return this.invokeBackend("sendToMobile", payload, () =>
      this.fallback.sendToMobile(payload)
    );
  }

  public simulateIncomingCall(callerName?: string) {
    return this.fallback.simulateIncomingCall(callerName);
  }

  public answerCall() {
    return this.invokeBackend("answerCall", {}, () =>
      this.fallback.answerCall()
    );
  }

  public declineCall() {
    return this.invokeBackend("declineCall", {}, () =>
      this.fallback.declineCall()
    );
  }

  // Native Desktop Shell Window Controls
  public setViewMode(mode: ViewMode): void {
    this.qtObj?.set_view_mode?.(mode);
    this.emit({ type: "viewModeChanged", mode });
  }

  public setAlwaysOnTop(enabled: boolean): void {
    this.qtObj?.set_always_on_top?.(enabled);
    this.emit({
      type: "toast",
      toast: {
        tone: "info",
        title: enabled ? "Window pinned on top" : "Always-on-top disabled",
      },
    });
  }

  public minimizeWindow(): void {
    this.qtObj?.minimize_window?.();
  }

  public closeWindow(): void {
    this.qtObj?.close_window?.();
  }

  public startWindowDrag(): void {
    this.qtObj?.start_drag?.();
  }

  public openFullscreenOverlay(title: string, content: string): Promise<void> {
    return this.invokeBackend("openFullscreen", { title, content }, async () => {
      this.emit({ type: "fullscreen", title, content });
    });
  }
}
