"""Talking, animated Sikiboo Reels (1080x1920, 30 fps, H.264 + AAC).

usage: python3 tools/make_voice_reel.py reel_spec.json OUT_DIR [--no-voice]

Voice: Google Gemini TTS (free tier), key read ONLY from the env var GEMINI_API_KEY
and sent ONLY in the x-goog-api-key header (never printed or written anywhere).
The whole script is generated in ONE request (one line per sentence), split into
per-line clips with ffmpeg silencedetect, measured with ffprobe; those durations
drive caption + animation timing. If the key is missing, the host is blocked or the
quota is used up, the Reel is still made (captions, motion, music, SFX) without voice
and the reason is written to OUT_DIR/NAME_voice.txt ("NO VOICE: <reason>").

Spec (JSON):
{ "name": "r16_memorised", "tag": "IELTS SPEAKING", "voice": "Puck", "seed": 5,
  "scenes": [
    {"type": "hook",  "icon": "mic", "head": "মুখস্থ answer<br>= <em>score কমে!</em>",
     "lines": [{"say": "spoken line", "emo": "surprised"}]},
    {"type": "point", "num": "01", "icon": "ear", "title": "Examiner ঠিকই বোঝে",
     "cards": [{"kind": "bad", "text": "...", "at": 0}, {"kind": "good", "text": "...", "at": 1}],
     "lines": [...]},
    {"type": "check", "icon": "list", "title": "...", "items": ["...", "..."], "lines": [...]},
    {"type": "counter", "icon": "clock", "to": 365, "suffix": "", "label": "...", "lines": [...]},
    {"type": "end", "icon": "bubble", "question": "...", "lines": [...]} ] }
Check items appear one per line (item i at line min(i, n-1)) unless "at" lists are given.
Icons: mic, ear, bubble, paper, pen, target, clock, headphones, book, calendar, list, student, bulb.
"""
import base64, json, math, os, re, subprocess, sys, wave, tempfile, urllib.request, urllib.error
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
W, H, FPS = 1080, 1920, 30
SR = 44100
TTS_MODELS = ["gemini-3.1-flash-tts-preview", "gemini-2.5-flash-preview-tts"]
STYLE = ("Young, friendly Bangladeshi IELTS teacher talking to one student like a friend; "
         "natural Dhaka Bangla accent; {emo}; natural pauses; not a newsreader.")


def sh(cmd, **kw):
    return subprocess.run(cmd, shell=isinstance(cmd, str), check=True, capture_output=True, text=True, **kw)


def ffdur(path):
    return float(sh(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path]).stdout.strip())


def est_dur(text):
    """Reading/speaking time for a line when there is no voice."""
    return 0.9 + 0.058 * len(text)


# ---------------------------------------------------------------- voice (Gemini TTS)
def gemini_tts(lines, voice, out_wav):
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise RuntimeError("GEMINI_API_KEY not set")
    body_lines = "\n".join(f"[{l.get('emo','warm')}] {l['say']}" for l in lines)
    prompt = (STYLE.format(emo="emotion changes per line as marked in [brackets]; do not read the brackets aloud")
              + " Language: Bengali (Bangladesh), with English IELTS terms said naturally. "
              "Pause about half a second between lines.\n\n" + body_lines)
    last = None
    for model in TTS_MODELS:
        req = {"contents": [{"parts": [{"text": prompt}]}],
               "generationConfig": {"responseModalities": ["AUDIO"],
                                    "speechConfig": {"languageCode": "bn-BD",
                                                     "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}}
        r = urllib.request.Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            data=json.dumps(req).encode(), headers={"Content-Type": "application/json", "x-goog-api-key": key})
        try:
            with urllib.request.urlopen(r, timeout=180) as resp:
                d = json.load(resp)
            part = d["candidates"][0]["content"]["parts"][0]["inlineData"]
            pcm = base64.b64decode(part["data"])
            rate = int(re.search(r"rate=(\d+)", part.get("mimeType", "rate=24000")).group(1))
            with wave.open(out_wav, "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm)
            return model
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code} from {model}" + (" (free quota used up)" if e.code == 429 else "")
            if e.code == 429:
                break
        except Exception as e:  # network blocked, bad response, ...
            last = f"{type(e).__name__} calling {model}"
    raise RuntimeError(last or "TTS failed")


def split_voice(full_wav, lines, outdir, name):
    """Cut one TTS take into per-line clips at the N-1 longest silences."""
    n = len(lines)
    err = subprocess.run(["ffmpeg", "-i", full_wav, "-af", "silencedetect=noise=-35dB:d=0.25", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", err)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", err)]
    total = ffdur(full_wav)
    gaps = [(e - s, (s + e) / 2) for s, e in zip(starts, ends) if 0.15 < s and e < total - 0.15]
    cuts = sorted(m for _, m in sorted(gaps, reverse=True)[: n - 1])
    if len(cuts) != n - 1:  # fall back to text-length proportional cuts
        w = np.cumsum([len(l["say"]) for l in lines]); cuts = list(w[:-1] / w[-1] * total)
    bounds = [0.0] + cuts + [total]
    clips = []
    for i in range(n):
        p = os.path.join(outdir, f"{name}_line{i}.wav")
        sh(["ffmpeg", "-y", "-loglevel", "error", "-i", full_wav, "-ss", f"{bounds[i]:.3f}", "-to", f"{bounds[i+1]:.3f}",
            "-af", "silenceremove=start_periods=1:start_threshold=-40dB,areverse,silenceremove=start_periods=1:start_threshold=-40dB,areverse",
            "-ar", str(SR), "-ac", "1", p])
        clips.append(p)
    return clips


def check_voice(clips, lines):
    for c, l in zip(clips, lines):
        d = ffdur(c)
        exp = est_dur(l["say"]) - 0.6
        stats = subprocess.run(["ffmpeg", "-i", c, "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True).stderr
        mean = float(re.search(r"mean_volume: (-?[\d.]+)", stats).group(1))
        peak = float(re.search(r"max_volume: (-?[\d.]+)", stats).group(1))
        if mean < -45:
            return f"line '{l['say'][:20]}…' is silent"
        if peak >= -0.05:
            return f"line '{l['say'][:20]}…' is clipped"
        if not (0.4 * exp < d < 2.5 * exp + 1):
            return f"line '{l['say'][:20]}…' is {d:.1f}s, expected about {exp:.1f}s"
    return None


# ---------------------------------------------------------------- timeline
def build_timeline(spec, line_durs, gap=0.35):
    t = 0.25  # hook text is on screen from frame 1; voice starts after a tiny breath
    tl = {"scenes": [], "lines": [], "sfx": []}
    li = 0
    for si, sc in enumerate(spec["scenes"]):
        s0 = 0.0 if si == 0 else t - 0.15
        lstarts = []
        for l in sc["lines"]:
            d = line_durs[li]
            tl["lines"].append({"start": t, "end": t + d, "say": l["say"], "scene": si})
            lstarts.append(t); t += d + gap; li += 1
        tl["scenes"].append({"start": s0, "end": t - gap + 0.15, "lstarts": lstarts})
    tl["total"] = t + 0.6
    # SFX events
    ev = tl["sfx"]
    ev.append(("riser", 0.0)); ev.append(("pop", 0.55))
    for si, sc in enumerate(spec["scenes"]):
        S = tl["scenes"][si]; ls = S["lstarts"]
        if si: ev.append(("whoosh", S["start"] - 0.1))
        if sc["type"] == "point":
            ev.append(("pop", S["start"] + 0.35))
            for c in sc.get("cards", []):
                at = ls[min(c.get("at", 0), len(ls) - 1)] + 0.2
                c["_t"] = at; ev.append(("buzz" if c["kind"] == "bad" else "ding", at))
        elif sc["type"] == "check":
            ats = sc.get("at") or [min(i, len(ls) - 1) for i in range(len(sc["items"]))]
            sc["_t"] = []
            for i, a in enumerate(ats):
                base = ls[a] + 0.25 + (0.45 * sum(1 for j in ats[:i] if j == a))
                sc["_t"].append(base); ev.append(("ding", base))
        elif sc["type"] == "counter":
            ev.append(("pop", S["start"] + 0.3)); ev.append(("ding", S["start"] + 1.8))
        elif sc["type"] == "end":
            ev.append(("pop", S["start"] + 0.3)); ev.append(("pop", S["start"] + 1.2))
    return tl


# ---------------------------------------------------------------- SVG icons (drawn, no emoji)
P = "#6a00ff"; D = "#1a0a7a"; Y = "#ffd34d"
ICONS = {
 "mic": f"<rect x='75' y='20' width='70' height='120' rx='35' fill='{P}'/><path d='M50 105a60 60 0 0 0 120 0' stroke='{D}' stroke-width='12' fill='none'/><rect x='104' y='165' width='12' height='30' fill='{D}'/><rect x='70' y='192' width='80' height='12' rx='6' fill='{D}'/><circle cx='95' cy='50' r='9' fill='#fff' opacity='.5'/>",
 "ear": f"<circle cx='110' cy='110' r='90' fill='#ece5ff'/><path d='M80 150c0-30 50-30 50-70a40 40 0 0 0-80 0' stroke='{P}' stroke-width='16' fill='none' stroke-linecap='round'/><path d='M80 150q0 25 25 25' stroke='{P}' stroke-width='16' fill='none' stroke-linecap='round'/><path d='M150 60q25 35 0 75M170 45q40 50 0 105' stroke='{Y}' stroke-width='10' fill='none' stroke-linecap='round'/>",
 "bubble": f"<path d='M20 40q0-25 25-25h130q25 0 25 25v80q0 25-25 25H90l-40 40v-40H45q-25 0-25-25z' fill='{P}'/><circle cx='70' cy='80' r='12' fill='#fff'/><circle cx='110' cy='80' r='12' fill='#fff'/><circle cx='150' cy='80' r='12' fill='#fff'/>",
 "paper": f"<rect x='40' y='15' width='140' height='185' rx='14' fill='#fff' stroke='{P}' stroke-width='8'/><rect x='62' y='50' width='96' height='10' rx='5' fill='{P}'/><rect x='62' y='80' width='96' height='8' rx='4' fill='#c9b8ff'/><rect x='62' y='105' width='80' height='8' rx='4' fill='#c9b8ff'/><rect x='62' y='130' width='96' height='8' rx='4' fill='#c9b8ff'/><path d='M120 170l15 15 30-35' stroke='#18b26b' stroke-width='10' fill='none' stroke-linecap='round'/>",
 "pen": f"<path d='M40 180l20-60 100-100 40 40-100 100z' fill='{P}'/><path d='M40 180l20-60 40 40z' fill='{Y}'/><path d='M140 40l40 40' stroke='{D}' stroke-width='10'/><rect x='30' y='195' width='160' height='10' rx='5' fill='#c9b8ff'/>",
 "target": f"<circle cx='110' cy='110' r='90' fill='{P}'/><circle cx='110' cy='110' r='62' fill='#fff'/><circle cx='110' cy='110' r='36' fill='{P}'/><circle cx='110' cy='110' r='12' fill='{Y}'/><path d='M110 110l70-70' stroke='{D}' stroke-width='9' stroke-linecap='round'/><path d='M170 30l20 0 0 20' stroke='{D}' stroke-width='9' fill='none'/>",
 "clock": f"<circle cx='110' cy='115' r='88' fill='#fff' stroke='{P}' stroke-width='14'/><path d='M110 115V60M110 115l40 25' stroke='{D}' stroke-width='12' stroke-linecap='round'/><circle cx='110' cy='115' r='9' fill='{Y}'/><rect x='92' y='5' width='36' height='18' rx='6' fill='{P}'/>",
 "headphones": f"<path d='M35 130a75 75 0 0 1 150 0' stroke='{D}' stroke-width='16' fill='none'/><rect x='20' y='115' width='45' height='75' rx='18' fill='{P}'/><rect x='155' y='115' width='45' height='75' rx='18' fill='{P}'/><path d='M90 140l15-25 15 50 15-25' stroke='{Y}' stroke-width='8' fill='none' stroke-linecap='round'/>",
 "book": f"<path d='M110 50q-40-25-90-15v140q50-10 90 15z' fill='{P}'/><path d='M110 50q40-25 90-15v140q-50-10-90 15z' fill='{D}'/><path d='M40 70q30-5 55 8M40 100q30-5 55 8M125 78q25-13 55-8M125 108q25-13 55-8' stroke='#fff' stroke-width='6' opacity='.6' fill='none'/>",
 "calendar": f"<rect x='25' y='35' width='170' height='160' rx='18' fill='#fff' stroke='{P}' stroke-width='10'/><rect x='25' y='35' width='170' height='45' rx='18' fill='{P}'/><rect x='60' y='15' width='14' height='40' rx='7' fill='{D}'/><rect x='146' y='15' width='14' height='40' rx='7' fill='{D}'/><text x='110' y='170' font-family='Poppins' font-weight='800' font-size='70' text-anchor='middle' fill='{D}'>2027</text>",
 "list": f"<rect x='30' y='20' width='160' height='185' rx='16' fill='#fff' stroke='{P}' stroke-width='8'/><path d='M55 65l12 12 22-24M55 115l12 12 22-24M55 165l12 12 22-24' stroke='#18b26b' stroke-width='9' fill='none' stroke-linecap='round'/><rect x='105' y='62' width='65' height='10' rx='5' fill='#c9b8ff'/><rect x='105' y='112' width='65' height='10' rx='5' fill='#c9b8ff'/><rect x='105' y='162' width='65' height='10' rx='5' fill='#c9b8ff'/>",
 "student": f"<circle cx='110' cy='60' r='38' fill='#f0c29b'/><path d='M72 52q38-45 76 0q-5-30-38-32q-33 2-38 32z' fill='{D}'/><path d='M40 210q0-90 70-90t70 90z' fill='{P}'/><rect x='60' y='150' width='100' height='60' rx='8' fill='#dcd2ff'/><circle cx='110' cy='180' r='8' fill='{P}'/>",
 "bulb": f"<path d='M110 20a65 65 0 0 0-38 118v22h76v-22a65 65 0 0 0-38-118z' fill='{Y}'/><rect x='78' y='168' width='64' height='14' rx='7' fill='{D}'/><rect x='86' y='188' width='48' height='14' rx='7' fill='{D}'/><path d='M95 120l15-30 15 30' stroke='#c98a00' stroke-width='7' fill='none'/>",
}
XSVG = "<svg viewBox='0 0 40 40' width='64' height='64'><circle cx='20' cy='20' r='19' fill='#ff4d6d'/><path d='M13 13l14 14M27 13L13 27' stroke='#fff' stroke-width='5' stroke-linecap='round'/></svg>"
VSVG = "<svg viewBox='0 0 40 40' width='64' height='64'><circle cx='20' cy='20' r='19' fill='#18b26b'/><path d='M11 21l6 6 12-13' stroke='#fff' stroke-width='5' fill='none' stroke-linecap='round'/></svg>"


def icon(name, size=260):
    return f"<svg class=ico viewBox='0 0 220 220' width='{size}' height='{size}'>{ICONS.get(name, ICONS['bulb'])}</svg>"


CSS = """
@font-face{font-family:'Hind Siliguri';src:url('file://%(F)s/HindSiliguri-SemiBold.ttf');font-weight:600}
@font-face{font-family:'Hind Siliguri';src:url('file://%(F)s/HindSiliguri-Bold.ttf');font-weight:700}
@font-face{font-family:'Poppins';src:url('file://%(F)s/Poppins-Bold.ttf');font-weight:700}
@font-face{font-family:'Poppins';src:url('file://%(F)s/Poppins-ExtraBold.ttf');font-weight:800}
*{margin:0;padding:0;box-sizing:border-box}
body{width:1080px;height:1920px;overflow:hidden;font-family:'Poppins','Hind Siliguri',sans-serif;color:#fff;
 background:linear-gradient(160deg,#12054f 0%,#3a0ca3 45%,#6a00ff 100%)}
.blob{position:absolute;border-radius:50%;filter:blur(6px)}
#b1{width:700px;height:700px;background:radial-gradient(#8f4dff,transparent 70%);left:-250px;top:300px;opacity:.55}
#b2{width:600px;height:600px;background:radial-gradient(#ff5fd2,transparent 70%);right:-260px;top:1000px;opacity:.28}
.dots{position:absolute;inset:0;background-image:radial-gradient(rgba(255,255,255,.10) 2px,transparent 2px);background-size:46px 46px}
#prog{position:absolute;left:60px;right:60px;top:206px;height:12px;border-radius:6px;background:rgba(255,255,255,.18);overflow:hidden}
#bar{height:100%;width:0;background:linear-gradient(90deg,#ffd34d,#ff8ad8);border-radius:6px}
#top{position:absolute;left:60px;right:60px;top:236px;display:flex;justify-content:space-between;align-items:center}
.tag{background:#fff;color:#3a0ca3;font-weight:800;font-size:32px;padding:10px 26px;border-radius:40px;letter-spacing:1px}
#logo{height:64px;background:#fff;border-radius:40px;padding:8px 22px;box-sizing:content-box}
.scene{position:absolute;left:0;top:330px;width:1080px;height:1010px;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:0 70px;opacity:0}
.ico{filter:drop-shadow(0 18px 30px rgba(0,0,0,.30))}
.icowrap{background:rgba(255,255,255,.95);border-radius:50%;width:330px;height:330px;display:flex;align-items:center;justify-content:center;box-shadow:0 20px 60px rgba(0,0,0,.25)}
.head{font-family:'Hind Siliguri','Poppins';font-weight:700;font-size:118px;line-height:1.18;text-align:center;margin-top:50px;text-shadow:0 6px 20px rgba(0,0,0,.3)}
.head em,.title em{font-style:normal;color:#ffd34d}
.num{font-family:'Poppins';font-weight:800;font-size:64px;background:#ffd34d;color:#2a0a80;width:120px;height:120px;border-radius:50%;display:flex;align-items:center;justify-content:center;box-shadow:0 10px 30px rgba(0,0,0,.25)}
.prow{display:flex;align-items:center;gap:30px;width:100%}
.title{font-family:'Hind Siliguri','Poppins';font-weight:700;font-size:72px;line-height:1.2;flex:1}
.card{width:100%;margin-top:34px;border-radius:30px;padding:26px 30px;display:flex;gap:24px;align-items:center;background:#fff;color:#1b0b52;
 font-family:'Hind Siliguri','Poppins';font-weight:600;font-size:50px;line-height:1.3;box-shadow:0 14px 40px rgba(0,0,0,.25);opacity:0}
.card.bad{border-left:14px solid #ff4d6d}.card.good{border-left:14px solid #18b26b}
.card svg{flex:none}
.items{width:100%;margin-top:30px;display:flex;flex-direction:column;gap:22px}
.it{display:flex;gap:24px;align-items:center;background:rgba(255,255,255,.12);border:3px solid rgba(255,255,255,.25);border-radius:26px;padding:20px 26px;
 font-family:'Hind Siliguri','Poppins';font-weight:600;font-size:50px;line-height:1.25}
.box{flex:none;width:64px;height:64px;border-radius:16px;border:5px solid #fff;display:flex;align-items:center;justify-content:center}
.it.on{background:#fff;color:#1b0b52;border-color:#fff}.it.on .box{background:#18b26b;border-color:#18b26b}
.big{font-family:'Poppins';font-weight:800;font-size:250px;line-height:1;color:#ffd34d;margin-top:40px;text-shadow:0 10px 30px rgba(0,0,0,.3)}
.lbl{font-family:'Hind Siliguri';font-weight:700;font-size:58px;text-align:center;line-height:1.3;margin-top:20px}
.q{background:#fff;color:#1b0b52;border-radius:36px;padding:40px 44px;font-family:'Hind Siliguri','Poppins';font-weight:700;font-size:60px;line-height:1.3;text-align:center;margin-top:40px;box-shadow:0 20px 50px rgba(0,0,0,.3);position:relative}
.q:after{content:'';position:absolute;left:120px;bottom:-40px;border:22px solid transparent;border-top:26px solid #fff}
.follow{margin-top:70px;background:#ffd34d;color:#2a0a80;font-weight:800;font-size:52px;padding:22px 50px;border-radius:60px;font-family:'Hind Siliguri','Poppins';box-shadow:0 12px 30px rgba(0,0,0,.3)}
#cap{position:absolute;left:60px;right:60px;bottom:330px;min-height:120px;background:rgba(10,2,40,.72);border-radius:30px;padding:22px 30px;
 font-family:'Hind Siliguri','Poppins';font-weight:700;font-size:50px;line-height:1.38;text-align:center;border:3px solid rgba(255,255,255,.15)}
#cap span{display:inline-block;margin:0 6px;opacity:.45}
#cap span.done{opacity:1}
#cap span.now{opacity:1;color:#2a0a80;background:#ffd34d;border-radius:12px;padding:0 10px;transform:scale(1.08)}
"""

JS = r"""
const TL = __TL__;
const scenes=[...document.querySelectorAll('.scene')];
function eo(x){x=Math.min(1,Math.max(0,x));return 1-Math.pow(1-x,3)}
function eb(x){x=Math.min(1,Math.max(0,x));const c=1.70158;return 1+(c+1)*Math.pow(x-1,3)+c*Math.pow(x-1,2)}
function pop(el,t0,t){const k=(t-t0)/0.35; if(k<=0){el.style.opacity=0;el.style.transform='scale(.6)';return}
  el.style.opacity=Math.min(1,k*2.5); el.style.transform='scale('+(0.6+0.4*eb(k))+')'}
function seek(t){
  document.getElementById('bar').style.width=(100*Math.min(1,t/TL.total))+'%';
  document.getElementById('b1').style.transform=`translate(${40*Math.sin(t*.6)}px,${60*Math.cos(t*.4)}px)`;
  document.getElementById('b2').style.transform=`translate(${50*Math.cos(t*.5)}px,${40*Math.sin(t*.7)}px)`;
  scenes.forEach((el,i)=>{const S=TL.scenes[i]; const a=t-S.start, b=S.end-t; let op=0,tr='';
    if(i==0 && t<S.end){op=1; tr='scale('+(0.94+0.06*eo(t/0.5))+')'}
    else if(a>=0 && b>-0.3){ const kin=eo(a/0.45), kout=b<0?eo(-b/0.3):0; op=kin*(1-kout);
      tr = (i%2? `translateX(${(1-kin)*300 - kout*200}px)` : `scale(${0.85+0.15*kin+kout*0.1})`) }
    if(i==scenes.length-1 && a>=0){op=Math.max(op,eo(a/0.45))}
    el.style.opacity=op; el.style.transform=tr;
    const ico=el.querySelector('.icowrap,.ico'); if(ico) ico.style.transform=`translateY(${12*Math.sin(t*2.2)}px) rotate(${3*Math.sin(t*1.3)}deg)`;
    el.querySelectorAll('[data-pop]').forEach(e=>pop(e,+e.dataset.pop,t));
    el.querySelectorAll('.it').forEach(e=>{const on=t>=+e.dataset.on; e.classList.toggle('on',on); const k=(t-(+e.dataset.on))/0.3;
       e.style.transform= on? `scale(${1+0.06*Math.max(0,1-k)})`:'scale(1)'; e.querySelector('.box').innerHTML= on? '<svg viewBox="0 0 40 40" width="44"><path d="M8 21l8 8 16-17" stroke="#fff" stroke-width="6" fill="none" stroke-linecap="round"/></svg>':''});
    el.querySelectorAll('.big[data-to]').forEach(e=>{const k=eo((t-S.start-0.3)/1.5); e.textContent=Math.round(k*(+e.dataset.to))+(e.dataset.suf||'')});
    const f=el.querySelector('.follow'); if(f&&a>1.2) f.style.transform=`scale(${1+0.05*Math.sin((a-1.2)*5)})`;
  });
  // captions: current line, word-by-word highlight weighted by word length
  const cap=document.getElementById('cap'); let L=null;
  for(const l of TL.lines){ if(t>=l.start-0.25 && t<l.end+0.3) L=l }
  if(!L){cap.style.opacity=0;return} cap.style.opacity=1;
  if(cap.dataset.line!=L.start){cap.dataset.line=L.start; cap.innerHTML=L.say.split(/\s+/).map(w=>`<span>${w}</span>`).join(' ')}
  const sp=[...cap.children]; const lens=sp.map(s=>s.textContent.length+2); const tot=lens.reduce((x,y)=>x+y,0);
  const k=(t-L.start)/(L.end-L.start)*tot; let acc=0;
  sp.forEach((s,i)=>{const st=acc; acc+=lens[i]; s.className = k>=acc? 'done' : (k>=st? 'now':'')});
}
"""


def scene_html(sc, S, i):
    ic = sc.get("icon", "bulb")
    if sc["type"] == "hook":
        b = f"<div class=icowrap>{icon(ic, 240)}</div><div class=head>{sc['head']}</div>"
    elif sc["type"] == "point":
        b = (f"<div class=prow><div class=num data-pop='{S['start']+0.3:.2f}'>{sc['num']}</div>"
             f"<div class=title>{sc['title']}</div>{icon(ic, 200)}</div>")
        for c in sc.get("cards", []):
            b += f"<div class='card {c['kind']}' data-pop='{c['_t']:.2f}'>{XSVG if c['kind']=='bad' else VSVG}<div>{c['text']}</div></div>"
    elif sc["type"] == "check":
        b = f"<div class=prow><div class=title>{sc['title']}</div>{icon(ic, 180)}</div><div class=items>"
        b += "".join(f"<div class=it data-on='{tt:.2f}'><div class=box></div><div>{x}</div></div>" for x, tt in zip(sc["items"], sc["_t"]))
        b += "</div>"
    elif sc["type"] == "counter":
        b = (f"<div class=icowrap>{icon(ic, 220)}</div><div class=big data-to='{sc['to']}' data-suf='{sc.get('suffix','')}'>0</div>"
             f"<div class=lbl>{sc['label']}</div>")
    else:  # end
        b = (f"<div class=icowrap data-pop='{S['start']+0.2:.2f}'>{icon(ic, 220)}</div>"
             f"<div class=q data-pop='{S['start']+0.3:.2f}'>{sc['question']}</div>"
             f"<div class=follow data-pop='{S['start']+1.2:.2f}'>Sikiboo follow করুন</div>")
    return f"<div class=scene id=s{i}>{b}</div>"


def build_html(spec, tl):
    css = CSS.replace('%(F)s', os.path.join(ROOT, 'tools/fonts'))
    sc = "".join(scene_html(s, tl["scenes"][i], i) for i, s in enumerate(spec["scenes"]))
    js = JS.replace("__TL__", json.dumps({"scenes": tl["scenes"], "lines": tl["lines"], "total": tl["total"]}))
    return (f"<html><head><meta charset=utf-8><style>{css}</style></head><body>"
            f"<div class=dots></div><div id=b1 class=blob></div><div id=b2 class=blob></div>"
            f"<div id=prog><div id=bar></div></div><div id=top><div class=tag>{spec['tag']}</div>"
            f"<img id=logo src='file://{ROOT}/tools/logo_word_t.png'></div>{sc}<div id=cap></div><script>{js}</script></body></html>")


def film(html_path, out_mp4, total):
    from playwright.sync_api import sync_playwright
    n = int(math.ceil(total * FPS))
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS), "-c:v", "mjpeg", "-i", "-",
                           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS), out_mp4],
                          stdin=subprocess.PIPE)
    with sync_playwright() as p:
        br = p.chromium.launch(); pg = br.new_page(viewport={"width": W, "height": H})
        pg.goto("file://" + html_path); pg.evaluate("document.fonts.ready"); pg.wait_for_timeout(400)
        for f in range(n):  # step the page clock one frame at a time
            pg.evaluate(f"seek({f / FPS:.4f})")
            ff.stdin.write(pg.screenshot(type="jpeg", quality=90))
        br.close()
    ff.stdin.close(); ff.wait()


# ---------------------------------------------------------------- sound
def sfx_track(events, total, path, seed=3):
    rng = np.random.default_rng(seed); N = int(total * SR); mix = np.zeros(N)
    def add(t0, sig):
        s = int(max(0, t0) * SR); e = min(N, s + len(sig))
        if e > s: mix[s:e] += sig[: e - s]
    for kind, t0 in events:
        if kind == "whoosh":
            L = int(0.55 * SR); x = np.linspace(0, 1, L); n = np.convolve(rng.standard_normal(L), np.ones(10) / 10, "same")
            add(t0 - 0.2, 0.22 * np.sin(np.pi * x) ** 2 * n)
        elif kind == "pop":
            L = int(0.09 * SR); tt = np.arange(L) / SR
            add(t0, 0.28 * np.exp(-tt * 45) * np.sin(2 * np.pi * (900 - 4000 * tt) * tt))
        elif kind == "ding":
            L = int(0.7 * SR); tt = np.arange(L) / SR
            add(t0, 0.13 * np.exp(-tt * 6) * (np.sin(2 * np.pi * 1320 * tt) + 0.5 * np.sin(2 * np.pi * 1980 * tt)))
        elif kind == "buzz":
            L = int(0.28 * SR); tt = np.arange(L) / SR
            add(t0, 0.10 * np.exp(-tt * 6) * np.sign(np.sin(2 * np.pi * 150 * tt)))
        elif kind == "riser":
            L = int(0.65 * SR); tt = np.arange(L) / SR; x = tt / tt[-1]
            n = np.convolve(rng.standard_normal(L), np.ones(4) / 4, "same")
            add(t0, 0.18 * x ** 2 * (n + np.sin(2 * np.pi * (200 + 900 * x) * tt)))
    mix = np.clip(mix, -0.95, 0.95)
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((mix * 32767).astype("<i2").tobytes())


def mix_audio(tl, music, sfx, voice_clips, out_wav, tmp):
    inputs = ["-i", music, "-i", sfx]; parts = []
    if voice_clips:
        # place each line clip at its start time
        for i, (c, l) in enumerate(zip(voice_clips, tl["lines"])):
            inputs += ["-i", c]; parts.append(f"[{i+2}]adelay={int(l['start']*1000)}|{int(l['start']*1000)},aformat=channel_layouts=mono[v{i}]")
        nv = len(voice_clips)
        g = ";".join(parts) + ";" + "".join(f"[v{i}]" for i in range(nv)) + f"amix=inputs={nv}:normalize=0,apad[voice];"
        g += "[voice]asplit[vk][vo];[0]volume=0.30[mu];[mu][vk]sidechaincompress=threshold=0.02:ratio=10:attack=15:release=350[duck];"
        g += "[vo]volume=1.6[vl];[1]volume=0.8[sf];[vl][duck][sf]amix=inputs=3:normalize=0:duration=first[m];"
    else:
        g = "[0]volume=0.45[mu];[1]volume=1.0[sf];[mu][sf]amix=inputs=2:normalize=0:duration=first[m];"
    g += f"[m]atrim=0:{tl['total']:.2f},loudnorm=I=-14:TP=-1.5:LRA=11,aresample={SR}[out]"
    sh(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", g, "-map", "[out]", "-ac", "2", out_wav])


def main():
    spec_path, out = sys.argv[1], sys.argv[2]; no_voice = "--no-voice" in sys.argv
    spec = json.load(open(spec_path)); name = spec["name"]
    os.makedirs(out, exist_ok=True); tmp = tempfile.mkdtemp(prefix=name + "_")
    lines = [l for s in spec["scenes"] for l in s["lines"]]
    clips, reason = None, "voice disabled (--no-voice)" if no_voice else None
    if not no_voice:
        for attempt in range(2):
            try:
                full = os.path.join(tmp, "voice_full.wav")
                model = gemini_tts(lines, spec.get("voice", "Puck"), full)
                clips = split_voice(full, lines, tmp, name)
                bad = check_voice(clips, lines)
                if bad:
                    clips = None; reason = f"voice check failed: {bad}"; continue
                print(f"{name}: voice OK ({model}, {spec.get('voice','Puck')})"); break
            except Exception as e:
                reason = str(e); clips = None
                if "429" in reason or "blocked" in reason.lower() or "URLError" in reason or "not set" in reason:
                    break
    durs = [ffdur(c) for c in clips] if clips else [est_dur(l["say"]) for l in lines]
    tl = build_timeline(spec, durs)
    html = os.path.join(tmp, "reel.html"); open(html, "w").write(build_html(spec, tl))
    silent = os.path.join(tmp, "video.mp4"); film(html, silent, tl["total"])
    music = os.path.join(tmp, "music.wav")
    sh(["python3", os.path.join(ROOT, "tools/make_music.py"), music, f"{tl['total']+0.5:.2f}", "", str(spec.get("seed", 7))])
    sfx = os.path.join(tmp, "sfx.wav"); sfx_track(tl["sfx"], tl["total"] + 0.5, sfx, spec.get("seed", 7))
    mixed = os.path.join(tmp, "mix.wav"); mix_audio(tl, music, sfx, clips, mixed, tmp)
    final = os.path.join(out, name + ".mp4")
    sh(["ffmpeg", "-y", "-loglevel", "error", "-i", silent, "-i", mixed, "-map", "0:v", "-map", "1:a", "-c:v", "copy",
        "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", final])
    status = "VOICE" if clips else f"NO VOICE: {reason}"
    open(os.path.join(out, name + "_voice.txt"), "w").write(status + "\n")
    # QC stills: hook, each scene, ending
    qc = os.path.join(tmp, "qc"); os.makedirs(qc, exist_ok=True)
    times = [0.1] + [min(s["end"] - 0.2, s["start"] + 2.0) for s in tl["scenes"][1:]] + [tl["total"] - 0.3]
    for i, tt in enumerate(times):
        sh(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{tt:.2f}", "-i", final, "-frames:v", "1", "-vf", "scale=540:-1", f"{qc}/{name}_{i}.jpg"])
    print(json.dumps({"name": name, "duration": round(tl["total"], 2), "status": status, "qc": qc,
                      "lines": [[round(l["start"], 2), round(l["end"], 2)] for l in tl["lines"]]}))


if __name__ == "__main__":
    main()
