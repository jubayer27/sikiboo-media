"""Generate an original, royalty-free lo-fi music bed with transition whooshes.
usage: python3 make_music.py out.wav duration_s transition_times_comma_sep [seed]
"""
import sys, numpy as np, wave
SR = 44100
out, dur = sys.argv[1], float(sys.argv[2])
trans = [float(t) for t in sys.argv[3].split(",")] if len(sys.argv) > 3 and sys.argv[3] else []
rng = np.random.default_rng(int(sys.argv[4]) if len(sys.argv) > 4 else 7)
N = int(SR * dur); t = np.arange(N) / SR
mix = np.zeros(N)
bpm = 92; beat = 60 / bpm; bar = beat * 4
def note(m): return 440 * 2 ** ((m - 69) / 12)
prog = [[57, 60, 64], [53, 57, 60], [48, 52, 55], [55, 59, 62]]  # Am F C G
# pads
for i in range(int(dur / bar) + 1):
    s = int(i * bar * SR); e = min(N, int((i + 1) * bar * SR))
    if s >= N: break
    tt = np.arange(e - s) / SR
    env = np.minimum(1, tt / 0.4) * np.minimum(1, (bar - tt) / 0.4)
    for m in prog[i % 4]:
        f = note(m)
        mix[s:e] += 0.05 * env * (np.sin(2*np.pi*f*tt) + 0.3*np.sin(2*np.pi*2*f*tt + 0.5) + 0.15*np.sin(2*np.pi*(f*1.003)*tt))
    # bass
    f = note(prog[i % 4][0] - 12)
    for b in range(4):
        bs = s + int(b * beat * SR); be = min(e, bs + int(beat * 0.9 * SR))
        if bs >= N: break
        bt = np.arange(be - bs) / SR
        mix[bs:be] += 0.12 * np.exp(-bt * 3) * np.sin(2*np.pi*f*bt)
    # pluck arpeggio (8ths)
    arp = prog[i % 4] + [prog[i % 4][1] + 12]
    for k in range(8):
        ps = s + int(k * beat / 2 * SR); pe = min(N, ps + int(0.5 * SR))
        if ps >= N: break
        pt = np.arange(pe - ps) / SR
        f = note(arp[k % 4] + 12)
        mix[ps:pe] += 0.045 * np.exp(-pt * 7) * (np.sin(2*np.pi*f*pt) + 0.4*np.sin(2*np.pi*2*f*pt))
# drums
nb = int(dur / beat) + 1
for b in range(nb):
    s = int(b * beat * SR)
    if s >= N: break
    if b % 2 == 0:  # kick
        L = min(N - s, int(0.3 * SR)); kt = np.arange(L) / SR
        mix[s:s+L] += 0.35 * np.exp(-kt * 14) * np.sin(2*np.pi*(50 + 90*np.exp(-kt*30))*kt)
    else:  # snare-ish
        L = min(N - s, int(0.2 * SR)); kt = np.arange(L) / SR
        mix[s:s+L] += 0.10 * np.exp(-kt * 20) * rng.standard_normal(L)
    for h in (0, 0.5):  # hats
        hs = s + int(h * beat * SR); L = min(N - hs, int(0.05 * SR))
        if L > 0:
            n = rng.standard_normal(L); n = np.diff(np.concatenate([[0], n]))
            mix[hs:hs+L] += 0.03 * np.exp(-np.arange(L)/SR * 60) * n
# whooshes
for tr in trans:
    c = int(tr * SR); L = int(0.7 * SR); s = max(0, c - L // 2); e = min(N, s + L)
    n = rng.standard_normal(e - s); x = np.linspace(0, 1, e - s)
    n = np.convolve(n, np.ones(8) / 8, mode="same")
    mix[s:e] += 0.18 * np.sin(np.pi * x) ** 2 * n
# fade in/out, normalise
mix *= np.minimum(1, t / 0.5) * np.minimum(1, (dur - t) / 1.2)
mix = np.tanh(mix * 1.2); mix /= np.max(np.abs(mix)) + 1e-9; mix *= 0.89
st = np.stack([mix, np.roll(mix, 12)], 1)
with wave.open(out, "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((st * 32767).astype("<i2").tobytes())
print("wrote", out)
