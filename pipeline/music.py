"""Background music.

If you drop your own royalty-free tracks (for example from the YouTube Audio Library) into
assets/music/<channel id>/ or assets/music/<mood>/, one of them is picked each day.
Otherwise a fresh copyright-free bed is synthesised here, so no track can ever trigger a
Content ID claim. Each channel has its own mood, and the day's date changes key, tempo and melody.
"""
import glob
import os
import random
import wave

import numpy as np

from .common import MUSIC_DIR

SR = 44100
NOTE = {n: i for i, n in enumerate(["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"])}


def hz(semitones_from_a4):
    return 440.0 * 2 ** (semitones_from_a4 / 12)


def midi_hz(m):
    return hz(m - 69)


def env_adsr(n, a=0.01, d=0.1, s=0.6, r=0.2):
    a_n, d_n, r_n = int(a * SR), int(d * SR), int(r * SR)
    s_n = max(0, n - a_n - d_n - r_n)
    e = np.concatenate([
        np.linspace(0, 1, max(a_n, 1)), np.linspace(1, s, max(d_n, 1)),
        np.full(s_n, s), np.linspace(s, 0, max(r_n, 1))])
    return e[:n] if len(e) >= n else np.pad(e, (0, n - len(e)))


def tone(freq, dur, harmonics=(1.0,), decay=None, vibrato=0.0, phase_seed=0):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = freq * (1 + vibrato * np.sin(2 * np.pi * 5.2 * t))
    ph = 2 * np.pi * np.cumsum(f) / SR
    out = np.zeros(n)
    for k, amp in enumerate(harmonics, 1):
        out += amp * np.sin(k * ph + phase_seed * k)
    if decay:
        out *= np.exp(-t / decay)
    return out


def lowpass(x, cutoff):
    # simple FFT low-pass, fine for offline use
    spec = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(len(x), 1 / SR)
    spec *= 1 / (1 + (freqs / cutoff) ** 4)
    return np.fft.irfft(spec, len(x))


def reverb(x, seconds=2.2, mix=0.3, rnd=None):
    rnd = rnd or np.random.default_rng(0)
    n = int(seconds * SR)
    ir = rnd.standard_normal(n) * np.exp(-np.arange(n) / (SR * seconds / 6))
    ir /= np.sqrt((ir ** 2).sum())
    size = 1 << int(np.ceil(np.log2(len(x) + n)))
    wet = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(ir, size), size)[: len(x)]
    return (1 - mix) * x + mix * wet * 0.6


def add(buf, sig, at):
    i = int(at * SR)
    if i >= len(buf):
        return
    j = min(len(buf), i + len(sig))
    buf[i:j] += sig[: j - i]


def kick(dur=0.5):
    t = np.arange(int(dur * SR)) / SR
    f = 50 + 90 * np.exp(-t * 30)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 7)


def noise_hit(dur, decay, rnd, cutoff=None):
    n = int(dur * SR)
    x = rnd.standard_normal(n) * np.exp(-np.arange(n) / (decay * SR))
    return lowpass(x, cutoff) if cutoff else x


MINOR_PROG = [[0, 3, 7], [-4, 0, 3], [3, 7, 10], [-2, 2, 5]]   # i VI III VII
MAJOR_PROG = [[0, 4, 7], [7, 11, 14], [9, 12, 16], [5, 9, 12]]  # I V vi IV


def pad_layer(length, root, prog, bar, rnd, cutoff=1800, harm=(1, .5, .33, .25, .2)):
    buf = np.zeros(int(length * SR))
    t, i = 0.0, 0
    while t < length:
        chord = prog[i % len(prog)]
        for st in chord:
            for detune in (-0.06, 0.06):
                s = tone(midi_hz(root + st + detune), bar * 1.15, harm, phase_seed=rnd.uniform(0, 6))
                add(buf, s * env_adsr(len(s), a=bar * 0.3, d=0.2, s=0.8, r=bar * 0.4) * 0.05, t)
        t += bar
        i += 1
    return lowpass(buf, cutoff)


def mood_epic(length, rnd):
    root = 36 + rnd.integers(0, 6)
    bpm = rnd.uniform(78, 92)
    beat = 60 / bpm
    buf = pad_layer(length, root + 12, MINOR_PROG, beat * 8, rnd, cutoff=1400)
    for b in range(int(length / beat) + 1):
        tb = b * beat
        if b % 4 in (0, 2) or b % 8 == 7:
            add(buf, kick(0.9) * 0.55 + noise_hit(0.9, 0.12, rnd, 300) * 0.12, tb)
        if b % 4 == 3:
            add(buf, noise_hit(0.5, 0.06, rnd, 2500) * 0.12, tb + beat * 0.5)
    # low ostinato
    for b in np.arange(0, length / (beat / 2)):
        st = MINOR_PROG[int(b // 16) % 4][0]
        s = tone(midi_hz(root + st), beat / 2 * 0.9, (1, .6, .3), decay=0.25)
        add(buf, s * 0.07, b * beat / 2)
    return reverb(buf, 2.5, 0.35, rnd)


def mood_emotional(length, rnd):
    root = 57 + rnd.integers(-3, 3)
    bpm = rnd.uniform(64, 74)
    beat = 60 / bpm
    buf = pad_layer(length, root - 12, MINOR_PROG, beat * 4, rnd, cutoff=1100) * 0.7
    piano = (1, .45, .25, .12, .06)
    for b in np.arange(0, length / (beat / 2)):
        chord = MINOR_PROG[int(b // 8) % 4]
        st = (chord + [chord[0] + 12])[int(b) % 4]
        s = tone(midi_hz(root + st), 2.5, piano, decay=0.9)
        add(buf, s * env_adsr(len(s), a=0.005, d=0.1, s=0.9, r=0.4) * 0.07, b * beat / 2)
    return reverb(buf, 3.0, 0.45, rnd)


def mood_quiz(length, rnd):
    root = 60 + rnd.integers(-2, 4)
    bpm = rnd.uniform(112, 124)
    beat = 60 / bpm
    buf = pad_layer(length, root - 12, MAJOR_PROG, beat * 8, rnd, cutoff=2200) * 0.5
    pluck = (1, .3, .5, .1)
    pattern = [0, 2, 1, 2, 0, 2, 1, 0]
    for b in np.arange(0, length / (beat / 2)):
        chord = MAJOR_PROG[int(b // 16) % 4]
        s = tone(midi_hz(root + chord[pattern[int(b) % 8]]), 0.4, pluck, decay=0.12)
        add(buf, s * 0.08, b * beat / 2)
    for b in np.arange(0, length / beat):
        add(buf, kick(0.4) * 0.35, b * beat)
        add(buf, noise_hit(0.08, 0.015, rnd) * 0.06, b * beat + beat / 2)
        if int(b) % 2 == 1:
            add(buf, noise_hit(0.25, 0.05, rnd, 4000) * 0.12, b * beat)
    return reverb(buf, 1.2, 0.2, rnd)


def mood_ambient(length, rnd):
    root = 50 + rnd.integers(-3, 3)
    bar = rnd.uniform(6, 8)
    prog = [[0, 7, 14, 16], [-3, 4, 12, 14], [5, 12, 16, 19], [2, 9, 14, 17]]
    buf = pad_layer(length, root, prog, bar, rnd, cutoff=1600, harm=(1, .4, .2, .1))
    for t in np.arange(0, length, bar / 2):
        note = root + 24 + [0, 2, 4, 7, 9][rnd.integers(0, 5)]
        s = tone(midi_hz(note), 3.0, (1, .2), decay=1.2)
        add(buf, s * 0.025, t + rnd.uniform(0, 0.5))
    return reverb(buf, 4.0, 0.55, rnd)


def mood_indian(length, rnd):
    sa = 50 + rnd.integers(-2, 3)  # tonic
    bpm = rnd.uniform(84, 96)
    beat = 60 / bpm
    buf = np.zeros(int(length * SR))
    # tanpura: Pa Sa Sa Sa(low), each plucked string rings with many harmonics
    harm = (1, .8, .6, .5, .4, .3, .25, .2, .15, .1)
    t = 0.0
    while t < length:
        for k, st in enumerate([7 - 12, 0, 0, -12]):
            s = tone(midi_hz(sa + st), 4.0, harm, decay=1.8, phase_seed=rnd.uniform(0, 6))
            add(buf, lowpass(s, 2500) * 0.035, t + k * 1.1)
        t += 4.4
    # tabla-ish: dha (low bend + ring), na (high ring), teentaal-like 16 beat cycle
    theka = "DdDDdNNdNDDdDddD"
    for b in np.arange(0, length / (beat / 2)):
        ch = theka[int(b) % 16]
        tb = b * beat / 2
        if ch == "D":
            tt = np.arange(int(0.5 * SR)) / SR
            low = np.sin(2 * np.pi * np.cumsum(90 + 60 * np.exp(-tt * 25)) / SR) * np.exp(-tt * 9)
            add(buf, low * 0.22 + tone(midi_hz(sa + 12), 0.5, (1, .5), decay=0.12) * 0.06, tb)
        elif ch == "N":
            add(buf, tone(midi_hz(sa + 24), 0.4, (1, .3, .2), decay=0.08) * 0.07, tb)
        else:
            add(buf, noise_hit(0.1, 0.02, rnd, 3000) * 0.05, tb)
    # bansuri-like melody on a Yaman / Bilawal scale, random walk
    scale = [0, 2, 4, 6, 7, 9, 11, 12, 14] if rnd.random() < 0.5 else [0, 2, 4, 5, 7, 9, 11, 12, 14]
    idx, t = 4, 2 * beat * 4
    while t < length - 2:
        dur = beat * rnd.choice([1, 1, 2, 2, 3, 4])
        idx = int(np.clip(idx + rnd.choice([-2, -1, -1, 0, 1, 1, 2]), 0, len(scale) - 1))
        s = tone(midi_hz(sa + 12 + scale[idx]), dur, (1, .15, .05), vibrato=0.004)
        s = s * env_adsr(len(s), a=0.08, d=0.1, s=0.8, r=0.2) * 0.07
        s += noise_hit(dur, dur, rnd, 6000)[: len(s)] * 0.004
        add(buf, s, t)
        t += dur + (beat if rnd.random() < 0.25 else 0)
    return reverb(buf, 2.8, 0.4, rnd)


MOODS = {"epic": mood_epic, "emotional": mood_emotional, "quiz": mood_quiz, "ambient": mood_ambient, "indian": mood_indian}


def write_wav(path, x):
    x = x / (np.max(np.abs(x)) + 1e-9) * 0.8
    fade = int(1.5 * SR)
    x[-fade:] *= np.linspace(1, 0, fade)
    x[: int(0.3 * SR)] *= np.linspace(0, 1, int(0.3 * SR))
    pcm = (x * 32767).astype(np.int16)
    stereo = np.stack([pcm, pcm], axis=1)
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(stereo.tobytes())


def music_for(channel, length, seed, out_path):
    """Return a path to a music file at least `length` seconds long (looped later if shorter)."""
    rnd = random.Random(seed)
    for folder in (channel["id"], channel.get("music_mood", "")):
        files = sorted(glob.glob(os.path.join(MUSIC_DIR, folder, "*.mp3")) + glob.glob(os.path.join(MUSIC_DIR, folder, "*.wav")))
        if folder and files:
            return rnd.choice(files)
    fn = MOODS.get(channel.get("music_mood"), mood_ambient)
    write_wav(out_path, fn(length + 2, np.random.default_rng(seed)))
    return out_path
