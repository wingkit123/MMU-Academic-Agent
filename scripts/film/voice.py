import json
from pathlib import Path
import subprocess
import numpy as np
import soundfile as sf
from kokoro_onnx import Kokoro

here = Path(__file__).resolve().parent
out = here.parents[1] / 'dist/preview/film'
probe = out / 'node_modules/@ffprobe-installer/win32-x64/ffprobe.exe'
k = Kokoro(str(out/'kokoro-v1.0.onnx'), str(out/'voices-v1.0.bin'))
rows = []
for i, line in enumerate((here/'story.txt').read_text(encoding='utf8').splitlines()):
    scene, en, zh, label = line.split('|')
    text = en.replace('eBwise','E Bee Wise').replace('CLiC','Click').replace('MMU','M M U').replace('MCP','M C P')
    path = out / f'line{i}.wav'
    samples, rate = k.create(text,voice='af_heart',speed=1.01)
    assert rate == 24000 and np.std(samples) > .01
    sf.write(path,samples,rate)
    length = float(subprocess.check_output([probe,'-v','error','-show_entries','format=duration','-of','csv=p=0',path]))
    rows.append(dict(scene=scene,en=en,zh=zh,label=label,length=length))
    print(i, length, flush=True)
(out/'lines.json').write_text(json.dumps(rows,ensure_ascii=False),encoding='utf8')
print(sum(r['length'] for r in rows))
