"""
voice_engine.py — Thread-safe Windows SAPI5 TTS worker + SpeechRecognition capture.

Reuses `voice_auth.verify_voice()` (no duplicate auth engine) and provides:
  - Dedicated COM-initialized `SpeechWorker` thread (`pythoncom.CoInitialize`)
  - Serialized `speak(text, wait=True)` queue preventing concurrent `runAndWait()` crashes
  - Resilient `listen_once()` handling `OSError`, `WaitTimeoutError`, and `UnknownValueError`
  - Continuous background `VoiceAssistantLoop` with pause/resume for voice auth lock
"""

from __future__ import annotations

import queue
import threading
import time
from typing import Callable, Optional

import pyttsx3
import speech_recognition as sr

import speaker_verifier
import voice_auth


class SpeechWorker:
    """Dedicated single-thread Windows SAPI5 pyttsx3 worker with COM STA init."""

    def __init__(self, event_callback: Optional[Callable[[dict], None]] = None) -> None:
        self._queue: queue.Queue[Optional[tuple[str, threading.Event]]] = queue.Queue()
        self._event_cb = event_callback
        self._stop_event = threading.Event()
        self._ready_event = threading.Event()
        self._is_speaking = False
        self._thread = threading.Thread(target=self._run, name="FridaySpeechWorker", daemon=True)
        self._thread.start()

    @property
    def is_speaking(self) -> bool:
        return self._is_speaking or not self._queue.empty()

    def set_event_callback(self, cb: Optional[Callable[[dict], None]]) -> None:
        self._event_cb = cb

    def _emit(self, payload: dict) -> None:
        if self._event_cb:
            try:
                self._event_cb(payload)
            except Exception:
                pass

    def _run(self) -> None:
        coinit = False
        try:
            import pythoncom

            pythoncom.CoInitialize()
            coinit = True
        except Exception:
            pass

        engine = None
        try:
            try:
                engine = pyttsx3.init("sapi5")
            except Exception:
                engine = pyttsx3.init()
            engine.setProperty("rate", 165)
            try:
                voices = engine.getProperty("voices")
                female = [v for v in voices if "female" in v.name.lower()]
                if female:
                    engine.setProperty("voice", female[0].id)
                elif voices:
                    engine.setProperty("voice", voices[0].id)
            except Exception as e:
                print(f"[TTS] Voice selection warning: {e}")
        except Exception as e:
            print(f"[TTS] Engine init error: {e}")
        finally:
            self._ready_event.set()

        try:
            while not self._stop_event.is_set():
                item = self._queue.get()
                if item is None:
                    self._queue.task_done()
                    break
                text, done_event = item
                try:
                    self._is_speaking = True
                    self._emit({"type": "state", "state": "speaking"})
                    self._emit({"type": "status", "text": text})
                    self._emit({"type": "audioLevel", "level": 0.72})
                    print(f"Friday: {text}")
                    if engine is not None and text.strip():
                        engine.say(text)
                        engine.runAndWait()
                except Exception as e:
                    print(f"[TTS] Speak error: {e}")
                finally:
                    # Echo settling delay so microphone doesn't capture speaker tail
                    time.sleep(0.35)
                    self._is_speaking = False
                    self._emit({"type": "audioLevel", "level": 0.08})
                    self._emit({"type": "state", "state": "standby"})
                    done_event.set()
                    self._queue.task_done()
        finally:
            if coinit:
                try:
                    import pythoncom

                    pythoncom.CoUninitialize()
                except Exception:
                    pass

    def speak(self, text: str, wait: bool = True) -> None:
        if self._stop_event.is_set():
            return
        done = threading.Event()
        self._queue.put((text, done))
        if wait:
            done.wait(timeout=35.0)

    def stop(self) -> None:
        self._stop_event.set()
        self._queue.put(None)
        self._thread.join(timeout=2.0)


class VoiceEngine:
    """Coordinates voice passphrase authentication, speech recognition, and TTS."""

    def __init__(self, event_callback: Optional[Callable[[dict], None]] = None) -> None:
        self._event_cb = event_callback
        self.tts = SpeechWorker(event_callback=event_callback)
        self._recognizer = sr.Recognizer()
        self._running = False
        self._unlocked = False
        self._listening_enabled = True
        self._listen_thread: Optional[threading.Thread] = None
        self._on_command: Optional[Callable[[str], None]] = None
        self._manual_listen_lock = threading.Lock()

    def set_event_callback(self, cb: Optional[Callable[[dict], None]]) -> None:
        self._event_cb = cb
        self.tts.set_event_callback(cb)

    @property
    def is_speaking(self) -> bool:
        return self.tts.is_speaking

    def _emit(self, payload: dict) -> None:
        if self._event_cb:
            try:
                self._event_cb(payload)
            except Exception:
                pass

    def speak(self, text: str, wait: bool = True) -> None:
        if text:
            try:
                import message_summarizer

                spoken = message_summarizer.sanitize_links(text)
            except Exception:
                spoken = text
            if spoken:
                self.tts.speak(spoken, wait=wait)

    def run_voice_auth(self, max_cycles: int = 0) -> bool:
        """
        Run existing Vosk passphrase verification (`"hello friday"`).
        max_cycles=0 retries until unlocked or stopped.
        """
        self._emit({"type": "state", "state": "locked"})
        self._emit({"type": "status", "text": 'Say "hello friday" to unlock...'})
        self.speak("Please say your passphrase to continue.", wait=True)

        cycles = 0
        while not self._unlocked and self._running:
            try:
                ok = voice_auth.verify_voice()
            except OSError as e:
                print(f"[VOICE AUTH] Microphone unavailable: {e}")
                self._emit({"type": "telemetry", "patch": {"micAvailable": False}})
                self._emit({"type": "status", "text": "Microphone unavailable — enter passphrase in UI"})
                return False
            except Exception as e:
                print(f"[VOICE AUTH] Error: {e}")
                time.sleep(1.0)
                ok = False

            if ok:
                self._unlocked = True
                self._emit({"type": "authChanged", "unlocked": True})
                self._emit({"type": "status", "text": "Authenticated. All systems online."})
                self.speak("Welcome back sir. How can I help you?", wait=True)
                return True

            cycles += 1
            if max_cycles and cycles >= max_cycles:
                return False
            self._emit({"type": "state", "state": "alert"})
            self._emit({"type": "status", "text": "Access denied. Please try again."})
            self.speak("Access denied. Please try again.", wait=True)
            time.sleep(0.6)
        return self._unlocked

    def unlock_by_text(self, phrase: str) -> bool:
        if "hello friday" in phrase.lower() or phrase.strip().lower() == "friday":
            self._unlocked = True
            self._emit({"type": "authChanged", "unlocked": True})
            self.speak("Welcome back sir. How can I help you?", wait=False)
            return True
        return False

    def lock(self) -> None:
        self._unlocked = False
        self._emit({"type": "authChanged", "unlocked": False})
        self._emit({"type": "state", "state": "locked"})
        self._emit({"type": "status", "text": "Security gate engaged"})

    def set_listening_enabled(self, enabled: bool) -> None:
        self._listening_enabled = enabled
        self._emit(
            {
                "type": "state",
                "state": "standby" if not enabled else "listening",
            }
        )
        self._emit(
            {
                "type": "status",
                "text": "Continuous mic active" if enabled else "Microphone paused",
            }
        )

    def listen_once(
        self,
        timeout: float = 5.0,
        phrase_time_limit: float = 8.0,
        verify_speaker: bool = True,
    ) -> str:
        """Listen for a single utterance via Google Speech Recognition with speaker verification."""
        if self.is_speaking:
            time.sleep(0.2)
            return ""

        with self._manual_listen_lock:
            if self.is_speaking:
                return ""
            try:
                with sr.Microphone() as source:
                    self._recognizer.adjust_for_ambient_noise(source, duration=0.4)
                    self._emit({"type": "state", "state": "listening"})
                    self._emit({"type": "status", "text": "Listening..."})
                    self._emit({"type": "audioLevel", "level": 0.45})
                    audio = self._recognizer.listen(
                        source,
                        timeout=timeout,
                        phrase_time_limit=phrase_time_limit,
                    )
            except sr.WaitTimeoutError:
                self._emit({"type": "audioLevel", "level": 0.08})
                self._emit({"type": "state", "state": "standby"})
                return ""
            except OSError as e:
                print(f"[MIC] Microphone error: {e}")
                self._emit({"type": "telemetry", "patch": {"micAvailable": False}})
                self._emit({"type": "audioLevel", "level": 0.08})
                self._emit({"type": "state", "state": "standby"})
                time.sleep(2.0)
                return ""

            # ── Speaker Verification Gate ───────────────────────────────────
            if verify_speaker:
                try:
                    raw_pcm = audio.get_raw_data(convert_rate=16000, convert_width=2)
                    authorized, confidence, reason = speaker_verifier.verify_speaker_audio(raw_pcm)
                    if not authorized:
                        print(f"[SPEAKER VERIFIER] Non-authorized voice ({int(confidence * 100)}%): {reason}")
                        self._emit({"type": "status", "text": f"Ignored non-enrolled voice ({int(confidence * 100)}%)"})
                        self._emit({"type": "state", "state": "standby"})
                        return ""
                except Exception as e:
                    print(f"[SPEAKER VERIFIER] Verification error: {e}")

            try:
                self._emit({"type": "state", "state": "thinking"})
                self._emit({"type": "status", "text": "Transcribing voice input..."})
                command = self._recognizer.recognize_google(audio).lower()
                print(f"You: {command}")
                self._emit({"type": "telemetry", "patch": {"micAvailable": True}})
                return command
            except sr.UnknownValueError:
                self._emit({"type": "state", "state": "standby"})
                return ""
            except Exception as e:
                print(f"[STT] Recognition error: {e}")
                self._emit({"type": "state", "state": "standby"})
                time.sleep(1.0)
                return ""
            finally:
                self._emit({"type": "audioLevel", "level": 0.08})

    def start(self, command_callback: Callable[[str], None], require_auth: bool = True) -> None:
        if self._running:
            return
        self._running = True
        self._on_command = command_callback

        def _worker() -> None:
            if require_auth:
                self.run_voice_auth()
            else:
                self._unlocked = True
                self._emit({"type": "authChanged", "unlocked": True})
                self.speak("Hello sir, I am Friday. All systems are online.", wait=True)

            while self._running:
                if not self._unlocked or not self._listening_enabled or self.is_speaking:
                    time.sleep(0.25)
                    continue
                cmd = self.listen_once()
                if cmd and self._on_command:
                    try:
                        self._on_command(cmd)
                    except Exception as e:
                        print(f"[VOICE LOOP] Command error: {e}")

        self._listen_thread = threading.Thread(target=_worker, name="FridayVoiceLoop", daemon=True)
        self._listen_thread.start()

    def is_speaker_enrolled(self) -> bool:
        return speaker_verifier.get_speaker_verifier().is_enrolled()

    def enroll_voice_profile(self, user_name: str = "Authorized Operator") -> tuple[bool, str]:
        """Interactive voice enrollment: records 3 calibration samples and builds voiceprint."""
        self.speak("Voice enrollment initiated. Please speak naturally after each prompt.", wait=True)
        self._emit({"type": "state", "state": "listening"})
        self._emit({"type": "status", "text": "Enrolling voiceprint (sample 1 of 3)..."})

        def _progress(msg: str) -> None:
            self._emit({"type": "status", "text": msg})
            print(f"[VOICE ENROLL] {msg}")

        ok, msg = speaker_verifier.get_speaker_verifier().enroll_from_microphone(
            num_samples=3,
            sample_duration=3.0,
            progress_callback=_progress,
            user_name=user_name,
        )

        self._emit({"type": "state", "state": "standby"})
        if ok:
            self.speak("Voice profile enrolled successfully, sir. Voice authentication is now active.", wait=True)
        else:
            self.speak("Voice enrollment could not be completed. Please try again in a quiet room.", wait=True)
        return ok, msg

    def recalibrate_voice_profile(self) -> tuple[bool, str]:
        speaker_verifier.get_speaker_verifier().reset_profile()
        return self.enroll_voice_profile()

    def stop(self) -> None:
        self._running = False
        self.tts.stop()
