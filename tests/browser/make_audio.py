"""Fake-microphone audio for tests/browser/hands_free.js: a quiet room, a street, and speech-like sound."""
import math
import random
import struct
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
RATE = 48000


def write(name, parts, background=0.002):
    frames = []
    for kind, secs in parts:
        for i in range(int(RATE * secs)):
            v = background * (random.random() - 0.5)
            if kind == "speech":                       # a voice-like mix with a syllable rhythm
                env = 0.6 + 0.4 * math.sin(2 * math.pi * 4 * i / RATE)
                v += env * (0.2 * math.sin(2 * math.pi * 180 * i / RATE) + 0.09 * math.sin(2 * math.pi * 520 * i / RATE))
            frames.append(struct.pack("<h", int(max(-1, min(1, v)) * 32767)))
    with wave.open(str(HERE / name), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(frames))


write("speech.wav", [("quiet", 0.8), ("speech", 1.2), ("quiet", 6.0)])
write("silent.wav", [("quiet", 12.0)])
write("street.wav", [("quiet", 0.8), ("speech", 1.3), ("quiet", 6.0)], background=0.06)
print("wrote speech.wav, silent.wav, street.wav")
