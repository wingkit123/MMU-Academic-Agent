# One report, two dates

A 110-second English product film for MMU students. The portals and student examples are illustrated with fictional data. The planner is in Alpha. See [evidence](FACTS.md) and [direction](TREATMENT.md).

The MP4 is a local build artifact, excluded from Git. The published copy is the `preview-film.mp4` asset on the v0.3.1 GitHub Release; upload a new render there instead of committing it. Open **dist/preview/film/MMU-Academic-Agent.mp4** after rendering. The movie includes English captions. Load **zh.srt** in your player for Chinese translation. **en.srt**, **script_table.md**, **manifest.json**, the original music and separate narration are in the same directory. The existing teaser uses a separate [42-second renderer](../preview-video/README.md).

## Reproduce on Windows

Use the project root. Install the normal project Node dependencies first. Video tools stay outside the student environment. Use an isolated Chromium executable and FFmpeg with libx264 at `dist/preview/tools/ffmpeg.exe`. Set MMU_PREVIEW_BROWSER to your Chromium executable if the default Playwright 1254 location differs.

```powershell
$d = 'dist/preview/film'
uv venv --python 3.12 "$d/env"
$py = "$d/env/Scripts/python.exe"
uv pip install --python $py kokoro-onnx==0.6.1 numpy==2.5.5 soundfile==0.14.0 scipy==1.18.1 librosa==1.0.1 faster-whisper==1.2.1
npm install --prefix $d --ignore-scripts --no-fund --no-audit three@0.187.0 @ffprobe-installer/win32-x64@5.1.0
```

Place both [Kokoro ONNX model files](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0) in that directory. The SHA-256 digests of the build inputs are listed below.

| File | SHA-256 |
| --- | --- |
| kokoro-v1.0.onnx | 7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5 |
| voices-v1.0.bin | bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d |

The original build uses the local vibe-knowledge-video skill for beat analysis and quality checks. Use its scripts when available. The repository also includes a standalone verification path. The first ASR run downloads the public faster-whisper base.en model. No student data is needed.

```powershell
& $py scripts/film/voice.py
& $py scripts/film/score.py
& $py scripts/film/beats.py
node scripts/film/render.mjs --proof
# Inspect the PNGs before rendering all scenes.
node scripts/film/render.mjs
& $py scripts/film/master.py
```

Review the contact sheet and the transcript against the intended speech. The opening still is held for 30 frames inside the shared 60 fps timeline. The movie does not need an additional cover prepended. To refresh the README images, use FFmpeg to export the generated hero-brand.png and cover.png as hero-v2.jpg and film-poster.jpg respectively at quality 2.

For a purely visual edit, set SCENES to a comma-separated list of scene IDs, render those scenes, clear SCENES and remaster. After timing changes, regenerate everything. The visual engine uses Three.js with local textures, Playwright and native geometry. The audio uses the af_heart voice and a seeded, original score. No cloud generation, portal login or account access is involved.

The workflow draws on [lemo-opuscar](https://github.com/lemomo-ai/lemo-opuscar) and [vibe-knowledge](https://github.com/andyhuo520/vibe-knowledge). The [MCP logo](https://github.com/modelcontextprotocol/docs/tree/main/logo) identifies the interface. Project and integration names are used for identification.
