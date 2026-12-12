# Publishing the Wiki

Maintainers only. Enable GitHub Wiki, create its first page and clone `https://github.com/wingkit123/MMU-Academic-Agent.wiki.git` into a clean, up-to-date sibling directory named `MMU-Academic-Agent.wiki`. From the project root copy the reviewed Markdown files with `Copy-Item .\docs\wiki\*.md ..\MMU-Academic-Agent.wiki\`. Check for unrelated edits and stale pages. Publish only after approval.

```powershell
git -C ..\MMU-Academic-Agent.wiki add -- "*.md"
git -C ..\MMU-Academic-Agent.wiki commit -m "Update student guides"
git -C ..\MMU-Academic-Agent.wiki push origin HEAD
```

Check Home and sidebar navigation in GitHub after publication. This process leaves unrelated Wiki pages intact.
