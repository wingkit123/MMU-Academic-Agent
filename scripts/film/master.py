import json
import os
import numpy as np
from pathlib import Path
import re
import subprocess
import sys
from faster_whisper import WhisperModel

root = Path(__file__).resolve().parents[2]
out = root/'dist/preview/film'
ff = out.parent/'tools/ffmpeg.exe'
os.environ['PATH'] = os.pathsep.join([str(ff.parent),str(out/'node_modules/@ffprobe-installer/win32-x64'),os.environ['PATH']])
data = json.loads((out/'manifest.json').read_text(encoding='utf8'))
final = out/'MMU-Academic-Agent.mp4'
files = []
for scene in data['scenes']:
    name = scene['id']+'.mp4'
    assert (out/(name+'.ok')).read_text() == str(scene['end']-scene['start'])
    files.append(f"file '{name}'")
(out/'cuts.txt').write_text('\n'.join(files)+'\n')
norm = 'loudnorm=I=-14:TP=-1.6:LRA=9'
log = subprocess.run([ff,'-i',out/'mix.wav','-af',norm+':print_format=json','-f','null','-'],
                     check=True,capture_output=True,text=True).stderr
stats = json.loads(log[log.rindex('{'):log.rindex('}')+1])
for key in ['I','TP','LRA','thresh']:
    norm += ':measured_'+key+'='+stats['input_'+key.lower()]
norm += ':offset='+stats['target_offset']+':linear=true'
subprocess.run([ff,'-loglevel','error','-y','-f','concat','-safe','1','-i',out/'cuts.txt','-i',out/'mix.wav',
                '-map','0:v','-map','1:a','-af',norm,'-ar','48000','-c:a','aac','-b:a','224k','-vf','scale=in_range=full:out_range=tv,format=yuv420p','-color_range','tv',
                '-c:v','libx264','-crf','15','-preset','veryfast','-threads','6',
                '-movflags','+faststart',final],check=True)
subprocess.run([ff,'-loglevel','error','-xerror','-i',final,'-f','null','-'],check=True)
qa = out/'qa'
qa.mkdir(exist_ok=True)
skill = Path.home()/'.codex/skills/vibe-knowledge-video/scripts'
if (skill/'verify_video.py').exists():
    subprocess.run([sys.executable,skill/'verify_video.py','--video',final,'--out-dir',qa,
                    '--expect-width','1920','--expect-height','1080'],check=True)
else:
    subprocess.run([ff,'-y','-loglevel','error','-i',final,'-vf','fps=1/7,scale=480:270,tile=4x4',
                    '-frames:v','1',qa/'contact_sheet.jpg'],check=True)
spec = json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',final]))
video, audio = spec['streams']
assert (video['width'],video['height'],video['pix_fmt'],video['r_frame_rate']) == (1920,1080,'yuv420p','60/1')
assert int(video['nb_frames']) == data['frames']
assert (audio['codec_name'],audio['channels'],audio['sample_rate']) == ('aac',2,'48000')
audit = subprocess.run([ff,'-i',final,'-af','loudnorm=print_format=json','-vf',
                        'blackdetect=d=0.4:pix_th=0.08,freezedetect=n=-60dB:d=3','-f','null','-'],
                       capture_output=True, text=True, check=True).stderr
levels = json.loads(audit[audit.rindex('{'):audit.rindex('}')+1])
assert abs(float(levels['input_i']) + 14) <= .5 and float(levels['input_tp']) <= -1
assert 'black_start:' not in audit and 'freeze_start:' not in audit
model = WhisperModel('base.en',device='cpu',compute_type='int8',download_root=str(out/'asr'))
pcm = subprocess.check_output([ff,'-loglevel','error','-i',final,'-vn','-ac','1','-ar','16000','-f','f32le','-'])
segments,_ = model.transcribe(np.frombuffer(pcm,dtype='<f4').copy(), language='en',word_timestamps=True,beam_size=3)
words = [w for s in segments for w in s.words]
report = []
for r in data['lines']:
    spoken = ''.join(w.word for w in words if r['start']/60-.3 <= (w.start+w.end)/2 <= r['end']/60+.3)
    report.append([r['en'],spoken])
(qa/'speech.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf8')
assert all(re.search('[a-zA-Z]',v) for _,v in report), 'missing narration'
(qa/'delivery.json').write_text(json.dumps(dict(frames=data['frames'], seconds=data['frames']/60,
    spoken_cues=len(report), lufs=levels['input_i'], true_peak=levels['input_tp'],
    video=video['codec_name'], audio=audio['codec_name'], fps=60, format=video['pix_fmt'],
    black_or_frozen=False),indent=2))
print(len(report),'cues with speech', final.stat().st_size, 'bytes')
