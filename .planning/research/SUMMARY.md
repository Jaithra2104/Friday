# Domain & Architecture Research Summary

**Researched:** 2026-11-28
**Scope:** Windows PySide6 + pyttsx3 (SAPI5) threading, cross-thread Qt file dialogs, safe Python math evaluation, and atomic JSON persistence for a voice-driven desktop assistant.

---

## 1. Windows `pyttsx3` / SAPI5 Multi-Thread Safety

- **Problem**: Windows SAPI5 uses COM (`STA` apartment threading). Calling `pyttsx3.init()` on the main thread and invoking `runAndWait()` concurrently from `voice_loop`, `background_tasks`, `threading.Timer`, and `notification_watcher` raises `RuntimeError: run loop already started` or COM errors (`CO_E_NOTINITIALIZED` / `RPC_E_WRONG_THREAD`).
- **Recommended Pattern**:
  - Isolate `pyttsx3.init('sapi5')` inside a single dedicated daemon `SpeechWorker` thread.
  - Call `pythoncom.CoInitialize()` at thread entry and `pythoncom.CoUninitialize()` in `finally:` on thread exit.
  - Route all `speak(text, wait=True)` calls through a `queue.Queue` of `(text, done_event)` tuples.
  - **Voice-assistant nuance**: When `voice_loop` calls `speak()`, `wait=True` blocks on `done_event.wait()` so the microphone does not immediately record F.R.I.D.A.Y.'s own TTS output during `listen()`. Background callers (reminders, call alerts) can either queue cleanly behind active speech or pass `wait=False` without colliding on `runAndWait()`.

## 2. PySide6 Cross-Thread UI Updates & `QFileDialog`

- **Problem**: `HologramUI` mutates widget state (`self.state`, `self.full_text`, `self.text_index`) directly from worker threads while `_animate()` reads it on the Qt main thread. Additionally, `verify_voice()` blocks the main thread before `app.exec()`, freezing the Qt event loop during startup. And `file_analyzer.py` integration requires opening a file picker (`QFileDialog`) when triggered by `voice_loop`.
- **Recommended Pattern**:
  - Give `HologramUI` a `QObject` `_Signals` bridge (matching `FullscreenUI`'s existing `_Signals` pattern in `fullscreen_ui.py`) emitting `state_signal(str)` and `status_signal(str)` connected via `Qt.QueuedConnection` (default for cross-thread signals).
  - Run `verify_voice()` in a startup worker thread (or `QThread`) *after* `app.exec()` begins, updating `HologramUI` via signals and starting `voice_loop` upon auth success.
  - For `QFileDialog` triggered from `voice_loop`: emit a `request_file_dialog` signal carrying a `threading.Event` and mutable result holder (or `QMutex`/`QWaitCondition`); the main-thread slot invokes `QFileDialog.getOpenFileName(...)`, stores the path, and signals the worker to resume.

## 3. Safe Math Evaluation (Replacing `eval()`)

- **Problem**: `friday.pyw:evaluate_math()` uses regex character filtering + `eval()`, allowing DoS expressions (`9**9**9`), bitwise XOR misinterpretation of `^`, and `"x"` → `"*"` corruption inside words.
- **Recommended Pattern**:
  - Parse arithmetic expressions with Python stdlib `ast.parse(expr, mode="eval")` and recursively evaluate only whitelisted AST nodes (`ast.Expression`, `ast.Constant` for `int`/`float`, `ast.BinOp` with `Add`/`Sub`/`Mult`/`Div`/`Mod`/`Pow`, `ast.UnaryOp` with `UAdd`/`USub`).
  - Guard `Pow` exponents/magnitudes (e.g., reject `abs(exp) > 1000` or `abs(base) > 1e6`) and handle `ZeroDivisionError` gracefully.
  - Replace `"x"` only as a standalone token (`\bx\b`) or between digits (`(?<=\d)\s*x\s*(?=\d)`), and map `^` to `**` before parsing.

## 4. Atomic Persistence & Process Lifecycle

- **Atomic JSON (`reminder_store.py`)**: Write JSON to a temporary file in the same directory (`tempfile.NamedTemporaryFile(..., dir=..., delete=False)`), flush + `os.fsync()`, and `os.replace(tmp_path, REMINDERS_FILE)` inside `_lock` to prevent truncated files on crash.
- **ID Generation (`reminder_store.py`)**: Replace millisecond timestamp strings (`f"{timestamp:.3f}"`) with `uuid.uuid4().hex[:12]` so rapid additions never collide.
- **Graceful Shutdown**: Replace `os._exit(0)` in `friday.pyw` with setting `assistant_running = False`, stopping `notification_watcher`/`SpeechWorker`, and invoking a main-thread Qt `quit_signal` (`QApplication.quit()`).

---
*Research completed: 2026-11-28*
