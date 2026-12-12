import json
from pathlib import Path
import subprocess
import sys

out = Path(__file__).resolve().parents[2]/'dist/preview/film'
helper = Path.home()/'.codex/skills/vibe-knowledge-video/scripts/analyze_bgm.py'
if helper.exists():
    subprocess.run([sys.executable, helper, '--bgm', out/'music.wav', '--fps','60', '--out',out/'beatmap.json'],check=True)
else:
    import librosa
    y, sr = librosa.load(out/'music.wav')
    _, frames = librosa.beat.beat_track(y=y, sr=sr)
    times = librosa.frames_to_time(frames, sr=sr)
    (out/'beatmap.json').write_text(json.dumps({'beats':[{'frame':round(float(t)*60)} for t in times]}))
