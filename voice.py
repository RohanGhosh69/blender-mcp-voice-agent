import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel

SAMPLE_RATE = 16000
model = WhisperModel("base.en", device="cpu", compute_type="int8")


def record_and_transcribe() -> str:
    input("Press ENTER to start speaking...")
    chunks = []

    def callback(indata, frames, time, status):
        chunks.append(indata.copy())

    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=callback):
        input("Recording... press ENTER to stop.")

    if not chunks:
        return ""

    audio = np.concatenate(chunks, axis=0).squeeze()
    segments, _ = model.transcribe(audio, beam_size=1)
    return " ".join(seg.text.strip() for seg in segments).strip()