# Render the 42-second walkthrough

From the repository root, install the existing `playwright-core` dependency with `npm install --omit=dev`. Use Node 18.3+ with `util.parseArgs`, installed Chrome/Edge or a Playwright-compatible Chromium. Add an FFmpeg build with libx264 and AAC to PATH, supply `--ffmpeg`, or place it at `dist/preview/tools/ffmpeg.exe`. The renderer launches its own headless browser and blocks external page requests. No portal login, screen capture, AI API or cloud account is used.

```powershell
node scripts/preview-video/render.mjs --stills
node scripts/preview-video/render.mjs
node scripts/preview-video/render.mjs --browser "D:\tools\chrome.exe" --ffmpeg "D:\tools\ffmpeg.exe" --bgm "D:\audio\bed.mp3" --voiceover "D:\audio\en.mp3"
```

- `docs/assets/preview-poster.png` is the opening frame. Commit it with this directory.
- `dist/preview/scene-0.png` through `scene-6.png` and `keyframes.png` are for review. The sheet includes both the sign-in transition and the clash.
- `dist/preview/mmu-academic-agent-preview.mp4` is the final 1080p30 H.264/AAC video. Generated media stays out of Git. The local soundtrack uses original synthesized notes and UI cues. An external bed replaces the notes. A supplied voice automatically ducks the bed.
- If FFmpeg is unavailable the renderer still produces the poster, keyframes and audio. Run `node scripts/preview-video/render.mjs --frames` to generate the JPEG sequence and print the matching PowerShell encode command. With the default score and settings the equivalent command is

```powershell
ffmpeg -y -framerate 30 -i "dist/preview/frames/%05d.jpg" -i "dist/preview/mix.wav" -t 42 -c:v libx264 -crf 16 -pix_fmt yuv420p -c:a aac -b:a 192k -movflags +faststart "dist/preview/mmu-academic-agent-preview.mp4"
```

Edit [storyboard.json](storyboard.json), [direction](STYLE.md) and [production notes](production-pack.md) together. Verify every caption against the CLI. Identical inputs and the same browser, fonts and codec versions give consistent framing. Windows Segoe UI and Consolas are the reference fonts.

## Publish separately

Drag the final MP4 into a GitHub issue or pull request editor in the intended repository. Wait for the upload to finish, copy the generated `https://github.com/user-attachments/assets/…` URL and paste it on its own line in the README preview block. Keep the poster as a fallback. Check playback in a rendered README before publishing the edit. Uploads share the file externally and require maintainer approval.
