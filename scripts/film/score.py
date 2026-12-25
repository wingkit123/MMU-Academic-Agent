"""Mix 48 kHz stems against measured speech. All time references include the opening still."""
from pathlib import Path
import json
import numpy as np
from scipy.signal import resample_poly
import soundfile as sf

root = Path(__file__).resolve().parents[2]
out = root / "dist/preview/film"
rows = json.loads((out/'lines.json').read_text(encoding='utf8'))
fps, rate = 60, 48000
frame = 40
scenes = []
for _i, r in enumerate(rows):
    if not scenes or scenes[-1]['id'] != r['scene']:
        if scenes:
            frame += 45
            scenes[-1]['end'] = frame
            frame += 16
        scenes.append(dict(id=r['scene'], start=frame-16 if scenes else 0))
    r['start'] = frame
    frame += int(np.ceil(r['length']*fps))
    r['end'] = frame
    frame += 36
frames = int(np.ceil((frame+95)/60))*60
scenes[-1]['end'] = frames
assert 6000 <= frames <= 7200
(out/'manifest.json').write_text(json.dumps(dict(fps=fps,frames=frames,scenes=scenes,lines=rows),indent=2,ensure_ascii=False), encoding='utf8')

def stamp(f):
    secs, ms = divmod(round(f*1000/fps),1000)
    return f'00:{secs//60:02}:{secs%60:02},{ms:03}'

for lang in ('en','zh'):
    (out/f'{lang}.srt').write_text(''.join(f"{i+1}\n{stamp(r['start'])} --> {stamp(r['end']+12)}\n{r[lang]}\n\n" for i,r in enumerate(rows)), encoding='utf8')
shots = ['Compare the dates','Separate the portals','Orbit the chip','Trace the AI branch','Slide the due date','Fan out the class cards','Reveal Windows actions','Swap tutorial blocks','Split local outputs','Pull back to the marks']
table = ['| Time | Shot | Narration | Screen |','|---|---|---|---|']
for r in rows:
    shot = shots[next(i for i,s in enumerate(scenes) if s['id']==r['scene'])]
    table.append(f"| {stamp(r['start'])} – {stamp(r['end'])} | {shot} | {r['en']} | {r['label']} |")
(out/'script_table.md').write_text('\n'.join(table)+'\n',encoding='utf8')
size = frames * 800
voice, bed, fx, duck = np.zeros((4,size),dtype=np.float32)
rng = np.random.default_rng(704)
for i,r in enumerate(rows):
    y,sr = sf.read(out/f'line{i}.wav')
    y = resample_poly(y,2,1)
    a = r['start']*800
    voice[a:a+len(y)] = .65*np.tanh(y*.17/np.std(y))
    duck[max(0,a-3600):a+len(y)+4800] = 1

def note(bus, at, hz, length, level, decay=3, sweep=0, pan=0):
    a = round(at*rate)
    if a < 0 or a>=size: return
    t = np.arange(min(size-a,round(length*rate)))/rate
    wave = np.sin(2*np.pi*(hz*t + sweep*(1-np.exp(-t*28))))
    if not hz: wave = rng.normal(size=len(t))
    bus[a:a+len(t)] += level*wave*np.exp(-t*decay)*np.minimum(1,t*190)*np.minimum(1,(length-t)*18)

chords = [(146.83,220,277.18,329.63),(110,164.81,246.94,277.18),(130.81,196,246.94,329.63),(98,146.83,220,293.66)]
for beat in range(frames//30):
    tm = beat/2
    ch = chords[(beat//8)%4]
    if beat%8==0:
        for h in ch:
            note(bed,tm,h,4.4,.024,.34)
            note(bed,tm,h*1.003,4.2,.014,.43)
    if beat%8 in (0,3,4,6):
        note(bed,tm,69,.34,.14,15,2.9)
        note(bed,tm,ch[0]/2,.8,.061,4)
    if beat%8 in (2,6): note(bed,tm,0,.13,.027,27)
    note(bed,tm+.25,0,.065,.012,46)
    note(bed,tm+[0,.25,0,0][beat%4],ch[[1,2,3,2,0,2,3,1][beat%8]]*2,.85,.043,5)
for s in scenes[1:]:
    t = s['start']/fps
    for j,h in enumerate((880,1318.51,1760)):
        note(fx,t-.14+j*.12,h,1.2,.041/(j+1),5)
    note(fx,t,96,.6,.16,9,3)
    if s['id'] in ('hero','calendar'):
        a=int(t*rate)
        bed[a-11520:a] *= np.linspace(1,0,11520)**8
        fx[a-9000:a] = 0
for r in rows:
    note(fx,r['start']/fps+.04,740,.145,.022,21)
from scipy.ndimage import uniform_filter1d
duck = uniform_filter1d(duck,size=11000)
bed *= np.minimum(1,np.arange(size)[::-1]/(rate*2))
for name,y in [('music',bed),('speech',voice),('foley',fx)]:
    sf.write(out/f'{name}.wav',y,rate,subtype='PCM_24')
music = bed*(1-.684*duck)
stereo = np.stack([voice+music+fx,voice+music*.84+np.roll(music,720)*.16+fx*.88+np.roll(fx,1060)*.12],axis=1)
sf.write(out/'mix.wav',stereo,rate,subtype='FLOAT')
print(frames/fps, scenes)
