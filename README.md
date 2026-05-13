# bilibili-subtitle-skill

A Hermes/agent skill for fetching Bilibili subtitles from a video URL, BV id, or search query.

## Contents

- `SKILL.md` — skill behavior and workflow
- `scripts/bili_subtitle.py` — subtitle fetch/export script
- `agents/openai.yaml` — agent interface metadata

## Features

- Accepts Bilibili URL, BV id, or search query
- Lists available subtitle tracks
- Exports `json` by default
- Supports `txt` and `srt`
- Can use temporary `SESSDATA` when subtitles require login

## Usage

```bash
python3 scripts/bili_subtitle.py "https://www.bilibili.com/video/BVxxxx" --list
python3 scripts/bili_subtitle.py "https://www.bilibili.com/video/BVxxxx" --output-dir ./out
```

If subtitles are not visible without login, provide a temporary cookie only for the current command:

```bash
BILI_COOKIE='SESSDATA=<value>' python3 scripts/bili_subtitle.py "https://www.bilibili.com/video/BVxxxx" --list
```

Do not commit personal cookies or tokens.
