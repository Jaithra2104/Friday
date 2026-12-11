"""
speaker_verifier.py — Acoustic speaker verification, enrollment & voiceprint matcher.

Provides:
  1. Acoustic feature extraction (MFCCs, spectral centroid, spectral rolloff, zero-crossing rate)
  2. Voice Activity Detection (VAD) and ambient noise thresholding
  3. Secure voice enrollment and profile persistence (`speaker_profile.json`)
  4. Cosine & Euclidean similarity scoring against the enrolled user
  5. Configurable confidence thresholds to reject background chatter and other speakers
"""

from __future__ import annotations

import json
import logging
import math
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple, Union

import numpy as np

_logger = logging.getLogger("Friday.SpeakerVerifier")

PROFILE_PATH = Path(__file__).resolve().parent / "speaker_profile.json"
DEFAULT_THRESHOLD = 0.70
SAMPLE_RATE = 16000
FRAME_SIZE = 512
HOP_SIZE = 256
N_MFCC = 16
N_MELS = 26


def _hz_to_mel(hz: float) -> float:
    return 2595.0 * np.log10(1.0 + hz / 700.0)


def _mel_to_hz(mel: float) -> float:
    return 700.0 * (10.0 ** (mel / 2595.0) - 1.0)


def _create_mel_filterbank(num_filters: int, n_fft: int, sample_rate: int) -> np.ndarray:
    low_mel = _hz_to_mel(80.0)
    high_mel = _hz_to_mel(sample_rate / 2.0)
    mel_points = np.linspace(low_mel, high_mel, num_filters + 2)
    hz_points = _mel_to_hz(mel_points)
    bins = np.floor((n_fft + 1) * hz_points / sample_rate).astype(int)

    fbank = np.zeros((num_filters, n_fft // 2 + 1))
    for m in range(1, num_filters + 1):
        f_m_minus = bins[m - 1]
        f_m = bins[m]
        f_m_plus = bins[m + 1]

        if f_m > f_m_minus:
            fbank[m - 1, f_m_minus:f_m] = (np.arange(f_m_minus, f_m) - f_m_minus) / (f_m - f_m_minus)
        if f_m_plus > f_m:
            fbank[m - 1, f_m:f_m_plus] = (f_m_plus - np.arange(f_m, f_m_plus)) / (f_m_plus - f_m)

    return fbank


def _build_dct_ortho_matrix(n: int) -> np.ndarray:
    """Precompute Type-II orthonormal DCT matrix matching scipy.fft.dct(type=2, norm='ortho')."""
    k = np.arange(n)[:, None]
    i = np.arange(n)[None, :]
    mat = np.cos(np.pi * (2.0 * i + 1.0) * k / (2.0 * n))
    mat[0, :] *= np.sqrt(1.0 / n)
    mat[1:, :] *= np.sqrt(2.0 / n)
    return mat


_MEL_FBANK = _create_mel_filterbank(N_MELS, FRAME_SIZE, SAMPLE_RATE)
_DCT_MATRIX = _build_dct_ortho_matrix(N_MELS)


@dataclass
class SpeakerProfile:
    user_name: str = "Authorized Operator"
    enrolled_at: str = ""
    sample_count: int = 0
    embedding_mean: List[float] = field(default_factory=list)
    embedding_std: List[float] = field(default_factory=list)
    threshold: float = DEFAULT_THRESHOLD
    noise_floor: float = 0.015

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "SpeakerProfile":
        return cls(
            user_name=data.get("user_name", "Authorized Operator"),
            enrolled_at=data.get("enrolled_at", ""),
            sample_count=data.get("sample_count", 0),
            embedding_mean=data.get("embedding_mean", []),
            embedding_std=data.get("embedding_std", []),
            threshold=float(data.get("threshold", DEFAULT_THRESHOLD)),
            noise_floor=float(data.get("noise_floor", 0.015)),
        )


class SpeakerVerifier:
    """Acoustic feature extractor and speaker verification engine."""

    def __init__(self, profile_path: Optional[Path] = None, threshold: float = DEFAULT_THRESHOLD) -> None:
        self.profile_path = profile_path or PROFILE_PATH
        self.threshold = threshold
        self.profile: Optional[SpeakerProfile] = None
        self.load_profile()

    def is_enrolled(self) -> bool:
        return self.profile is not None and len(self.profile.embedding_mean) > 0

    def load_profile(self) -> bool:
        if not self.profile_path.exists():
            self.profile = None
            return False
        try:
            with open(self.profile_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.profile = SpeakerProfile.from_dict(data)
            self.threshold = self.profile.threshold
            _logger.info("Loaded speaker profile for '%s' (samples: %d)", self.profile.user_name, self.profile.sample_count)
            return True
        except Exception as e:
            _logger.warning("Failed to load speaker profile: %s", e)
            self.profile = None
            return False

    def save_profile(self) -> bool:
        if self.profile is None:
            return False
        try:
            with open(self.profile_path, "w", encoding="utf-8") as f:
                json.dump(self.profile.to_dict(), f, indent=2)
            return True
        except Exception as e:
            _logger.error("Failed to save speaker profile: %s", e)
            return False

    def reset_profile(self) -> bool:
        self.profile = None
        try:
            if self.profile_path.exists():
                os.remove(self.profile_path)
            return True
        except Exception as e:
            _logger.error("Failed to delete speaker profile: %s", e)
            return False

    def pcm_to_float(self, raw_bytes: bytes) -> np.ndarray:
        """Convert 16-bit signed PCM audio bytes to float32 in [-1.0, 1.0]."""
        audio = np.frombuffer(raw_bytes, dtype=np.int16).astype(np.float32)
        if len(audio) == 0:
            return audio
        max_val = np.max(np.abs(audio))
        if max_val > 0:
            audio = audio / 32768.0
        return audio

    def resample_if_needed(self, audio: np.ndarray, orig_sr: int) -> np.ndarray:
        if orig_sr == SAMPLE_RATE or len(audio) == 0:
            return audio
        num_target_samples = int(len(audio) * float(SAMPLE_RATE) / float(orig_sr))
        if num_target_samples <= 0:
            return audio
        x_old = np.linspace(0.0, 1.0, len(audio), endpoint=False)
        x_new = np.linspace(0.0, 1.0, num_target_samples, endpoint=False)
        return np.interp(x_new, x_old, audio).astype(audio.dtype)

    def compute_vad_mask(self, audio: np.ndarray, energy_threshold: float = 0.012) -> np.ndarray:
        """Frame-level energy voice activity detection mask."""
        if len(audio) < FRAME_SIZE:
            return np.ones(1, dtype=bool)

        num_frames = 1 + (len(audio) - FRAME_SIZE) // HOP_SIZE
        mask = np.zeros(num_frames, dtype=bool)

        for i in range(num_frames):
            frame = audio[i * HOP_SIZE : i * HOP_SIZE + FRAME_SIZE]
            rms = np.sqrt(np.mean(frame ** 2) + 1e-9)
            if rms > energy_threshold:
                mask[i] = True

        return mask

    def extract_features(
        self,
        audio: np.ndarray,
        sample_rate: int = SAMPLE_RATE,
        apply_vad: bool = True,
    ) -> Optional[np.ndarray]:
        """
        Extract a robust fixed-length acoustic feature vector (embedding):
          - 16 MFCC means + 16 MFCC stds
          - Spectral centroid mean + std
          - Spectral rolloff mean + std
          - Zero-Crossing Rate mean + std
          - Pitch (F0) estimate mean + std
        Total length: 32 + 2 + 2 + 2 + 2 = 40 dimensions.
        """
        audio = self.resample_if_needed(audio, sample_rate)
        if len(audio) < FRAME_SIZE:
            return None

        # Pre-emphasis
        audio = np.append(audio[0], audio[1:] - 0.97 * audio[:-1])

        num_frames = 1 + (len(audio) - FRAME_SIZE) // HOP_SIZE
        if num_frames < 2:
            return None

        window = np.hanning(FRAME_SIZE)
        half_n = FRAME_SIZE // 2 + 1
        freqs = np.linspace(0, SAMPLE_RATE / 2.0, half_n)

        mfccs = []
        centroids = []
        rolloffs = []
        zcrs = []
        pitches = []

        # Dynamic energy threshold
        frame_energies = [np.sqrt(np.mean(audio[i * HOP_SIZE : i * HOP_SIZE + FRAME_SIZE] ** 2) + 1e-9) for i in range(num_frames)]
        med_energy = float(np.median(frame_energies))
        vad_thresh = max(0.008, med_energy * 0.45)

        for i in range(num_frames):
            frame = audio[i * HOP_SIZE : i * HOP_SIZE + FRAME_SIZE]
            rms = frame_energies[i]
            if apply_vad and rms < vad_thresh:
                continue

            # Zero-crossing rate
            zcr = 0.5 * np.mean(np.abs(np.diff(np.sign(frame))))
            zcrs.append(zcr)

            # Windowed FFT magnitude spectrum
            windowed = frame * window
            fft_mag = np.abs(np.fft.rfft(windowed, n=FRAME_SIZE))
            power_spec = (fft_mag ** 2) / FRAME_SIZE

            # Spectral Centroid
            sum_mag = np.sum(fft_mag) + 1e-9
            sc = np.sum(freqs * fft_mag) / sum_mag
            centroids.append(sc)

            # Spectral Rolloff (85% energy)
            cum_power = np.cumsum(power_spec)
            cutoff = 0.85 * cum_power[-1]
            ro_idx = np.searchsorted(cum_power, cutoff)
            rolloffs.append(freqs[min(ro_idx, len(freqs) - 1)])

            # Mel filterbank -> log energy -> DCT -> MFCCs
            mel_energies = np.dot(_MEL_FBANK, power_spec)
            mel_energies = np.maximum(mel_energies, 1e-10)
            log_mel = np.log(mel_energies)
            # Discrete Cosine Transform (type-II, ortho)
            mfcc_frame = np.dot(_DCT_MATRIX, log_mel)[:N_MFCC]
            mfccs.append(mfcc_frame)

            # Fast pitch estimate via normalized autocorrelation
            corr = np.correlate(frame, frame, mode="full")
            corr = corr[len(corr) // 2 :]
            # Search between 70 Hz (lag 228) and 350 Hz (lag 45)
            min_lag = int(SAMPLE_RATE / 350.0)
            max_lag = int(SAMPLE_RATE / 70.0)
            if max_lag < len(corr) and np.max(corr[min_lag:max_lag]) > 0.15 * corr[0]:
                peak_lag = min_lag + np.argmax(corr[min_lag:max_lag])
                pitches.append(SAMPLE_RATE / float(peak_lag))
            else:
                pitches.append(0.0)

        if len(mfccs) < 2:
            return None

        mfccs_arr = np.array(mfccs)
        mfcc_mean = np.mean(mfccs_arr, axis=0)
        mfcc_std = np.std(mfccs_arr, axis=0)

        c_mean = float(np.mean(centroids))
        c_std = float(np.std(centroids))
        r_mean = float(np.mean(rolloffs))
        r_std = float(np.std(rolloffs))
        z_mean = float(np.mean(zcrs))
        z_std = float(np.std(zcrs))
        voiced_pitches = [p for p in pitches if p > 50.0]
        p_mean = float(np.mean(voiced_pitches)) if voiced_pitches else 120.0
        p_std = float(np.std(voiced_pitches)) if voiced_pitches else 20.0

        vector = np.concatenate([
            mfcc_mean,
            mfcc_std,
            np.array([c_mean / 4000.0, c_std / 2000.0]),
            np.array([r_mean / 6000.0, r_std / 3000.0]),
            np.array([z_mean * 10.0, z_std * 10.0]),
            np.array([p_mean / 300.0, p_std / 150.0]),
        ])
        return vector

    def enroll_audio(
        self,
        samples: List[Union[np.ndarray, bytes]],
        sample_rate: int = SAMPLE_RATE,
        user_name: str = "Authorized Operator",
    ) -> Tuple[bool, str]:
        """Enroll the user using 2-5 voice samples."""
        vectors: List[np.ndarray] = []

        for sample in samples:
            if isinstance(sample, bytes):
                float_audio = self.pcm_to_float(sample)
            else:
                float_audio = sample
            vec = self.extract_features(float_audio, sample_rate=sample_rate)
            if vec is not None:
                vectors.append(vec)

        if len(vectors) < 1:
            return False, "Could not extract voice features from the provided samples. Please speak louder and clearer."

        vec_arr = np.array(vectors)
        mean_vec = np.mean(vec_arr, axis=0).tolist()
        std_vec = np.std(vec_arr, axis=0).tolist() if len(vectors) > 1 else [0.1] * len(mean_vec)

        self.profile = SpeakerProfile(
            user_name=user_name,
            enrolled_at=time.strftime("%Y-%m-%d %H:%M:%S"),
            sample_count=len(vectors),
            embedding_mean=mean_vec,
            embedding_std=std_vec,
            threshold=self.threshold,
        )
        self.save_profile()
        return True, f"Voice profile enrolled successfully with {len(vectors)} sample(s)."

    def enroll_from_microphone(
        self,
        num_samples: int = 3,
        sample_duration: float = 3.5,
        progress_callback: Optional[callable] = None,
        user_name: str = "Authorized Operator",
    ) -> Tuple[bool, str]:
        """Record live calibration samples from microphone and enroll."""
        try:
            import pyaudio
        except ImportError:
            return False, "pyaudio is required for microphone enrollment."

        p = pyaudio.PyAudio()
        collected_pcm: List[bytes] = []

        try:
            for s_idx in range(num_samples):
                if progress_callback:
                    progress_callback(f"Recording sample {s_idx + 1} of {num_samples}... Speak now.")
                stream = p.open(
                    format=pyaudio.paInt16,
                    channels=1,
                    rate=SAMPLE_RATE,
                    input=True,
                    frames_per_buffer=1024,
                )
                frames = []
                num_chunks = int(SAMPLE_RATE / 1024 * sample_duration)
                for _ in range(num_chunks):
                    data = stream.read(1024, exception_on_overflow=False)
                    frames.append(data)
                stream.stop_stream()
                stream.close()
                collected_pcm.append(b"".join(frames))
                time.sleep(0.4)
        except Exception as e:
            return False, f"Microphone error during enrollment: {e}"
        finally:
            try:
                p.terminate()
            except Exception:
                pass

        return self.enroll_audio(collected_pcm, sample_rate=SAMPLE_RATE, user_name=user_name)

    def verify_speaker(
        self,
        audio_input: Union[np.ndarray, bytes],
        sample_rate: int = SAMPLE_RATE,
        threshold: Optional[float] = None,
    ) -> Tuple[bool, float, str]:
        """
        Verify incoming voice against the enrolled profile.
        Returns: (is_authorized, confidence_score, explanation)
        """
        if not self.is_enrolled():
            # If no profile enrolled, default open/allow with notice
            return True, 1.0, "No enrolled voice profile — open authorization mode."

        if isinstance(audio_input, bytes):
            audio = self.pcm_to_float(audio_input)
        else:
            audio = audio_input

        if len(audio) == 0:
            return False, 0.0, "Empty audio input."

        # Quick energy check
        rms = float(np.sqrt(np.mean(audio ** 2) + 1e-9))
        if rms < 0.005:
            return False, 0.0, "Input audio is too faint or silent."

        query_vec = self.extract_features(audio, sample_rate=sample_rate)
        if query_vec is None:
            return False, 0.0, "Insufficient voiced frames to compute voiceprint."

        enrolled_mean = np.array(self.profile.embedding_mean)

        # 1. Cosine similarity
        dot = np.dot(query_vec, enrolled_mean)
        norm_q = np.linalg.norm(query_vec)
        norm_e = np.linalg.norm(enrolled_mean)
        if norm_q < 1e-9 or norm_e < 1e-9:
            return False, 0.0, "Invalid feature norm."

        cos_sim = dot / (norm_q * norm_e)

        # 2. Weighted distance on MFCC mean components (first 16 components)
        mfcc_diff = np.abs(query_vec[:16] - enrolled_mean[:16])
        mfcc_dist = float(np.mean(mfcc_diff))
        mfcc_score = max(0.0, 1.0 - (mfcc_dist / 32.0))

        # Combined confidence score normalized to [0.0, 1.0]
        # Cosine sim is typically ~0.85-0.98 for same speaker, <0.70 for different
        normalized_cos = max(0.0, min(1.0, (cos_sim - 0.50) / 0.50))

        # Check pitch difference penalty
        enrolled_pitch = enrolled_mean[-2] * 300.0
        query_pitch = query_vec[-2] * 300.0
        pitch_penalty = 1.0
        if enrolled_pitch > 60.0 and query_pitch > 60.0:
            pitch_diff = abs(query_pitch - enrolled_pitch)
            if pitch_diff > 45.0:
                pitch_penalty = max(0.40, 1.0 - ((pitch_diff - 45.0) / 120.0))

        confidence = float((0.70 * normalized_cos + 0.30 * mfcc_score) * pitch_penalty)
        confidence = max(0.0, min(1.0, confidence))

        req_thresh = threshold if threshold is not None else self.threshold
        authorized = confidence >= req_thresh

        reason = (
            f"Authorized speaker matched ({self.profile.user_name}) with {int(confidence * 100)}% confidence."
            if authorized
            else f"Voice did not match enrolled profile ({int(confidence * 100)}% vs required {int(req_thresh * 100)}%)."
        )

        return authorized, confidence, reason


# Global shared verifier singleton
_DEFAULT_VERIFIER = SpeakerVerifier()


def get_speaker_verifier() -> SpeakerVerifier:
    global _DEFAULT_VERIFIER
    return _DEFAULT_VERIFIER


def verify_speaker_audio(
    audio_data: Union[np.ndarray, bytes],
    sample_rate: int = SAMPLE_RATE,
    threshold: Optional[float] = None,
) -> Tuple[bool, float, str]:
    return get_speaker_verifier().verify_speaker(audio_data, sample_rate, threshold)
