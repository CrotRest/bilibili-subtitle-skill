---
name: bilibili-subtitle
description: Fetch and save Bilibili video subtitles from a Bilibili URL, BV id, or search query. Use this skill whenever the user asks to extract, download, crawl, fetch, save, convert, or summarize Bilibili/B站/哔哩哔哩 subtitles, captions, transcripts, AI subtitles, or video text稿, especially when they provide a Bilibili link and want local txt/srt/json files.
---

# Bilibili Subtitle

Use this skill to turn a Bilibili video URL, BV id, or search query into local subtitle files.

## Core Tool

Run the bundled script:

```bash
python3 /Users/dogurisp/.hermes/skills/bilibili-subtitle/scripts/bili_subtitle.py <video-or-query> [options]
```

The script follows the same API path as the Bili-Subtitle extension:

1. Resolve `bvid/page` via `https://api.bilibili.com/x/web-interface/view`.
2. Fetch subtitles via `https://api.bilibili.com/x/player/wbi/v2`.
3. Download `subtitle_url` JSON.
4. Render structured `json` by default, with `txt` or `srt` only when requested.

## Authentication

Some Bilibili subtitles only appear when logged in. Do not store the user's `SESSDATA` in the skill or in code.

Preferred temporary usage:

```bash
BILI_COOKIE='SESSDATA=<value>' python3 /Users/dogurisp/.hermes/skills/bilibili-subtitle/scripts/bili_subtitle.py <video> --list
```

If the user provides `SESSDATA` in the current conversation, pass it with `--sessdata` for that one command only. Do not echo it back in final answers.

`SESSDATA` expires. If the script exits with code `2` or prints `SESSDATA_REQUIRED`, stop the extraction flow and ask the user for a fresh `SESSDATA` value. Do not keep retrying with the old value. Explain briefly that the copied login cookie has expired or is missing, then ask the user to paste a new value from Edge/Chrome DevTools:

1. Open `https://www.bilibili.com`.
2. Open DevTools -> Application -> Cookies -> `https://www.bilibili.com`.
3. Copy the `Value` of `SESSDATA`.

After the user provides the new value, rerun the command with `--sessdata '<new value>'` or `BILI_COOKIE='SESSDATA=<new value>'`.

## Workflow

1. If the user provides a Bilibili URL or `BV...` id, use it directly.
2. If the user provides a title/search phrase, run with `--search` or let the script auto-search.
3. Run `--list` first to see available subtitle tracks.
   - If this returns `SESSDATA_REQUIRED`, ask the user for fresh `SESSDATA` before continuing.
4. Prefer Chinese subtitles:
   - `zh-CN` if present
   - `ai-zh` if only AI Chinese subtitles exist
   - otherwise the first available track
5. Save `json` by default. It is the best format for agent processing because it preserves video metadata, subtitle track metadata, timestamps, and content.
6. Save `txt` only when the user explicitly asks for readable text, transcript text, 文稿, 纯文本, notes, or summary input.
7. Save `srt` only when the user explicitly asks for subtitles for a player, editing software, 剪辑, 字幕文件, or `.srt`.
8. If the user asks for all formats, use `--all-formats`.
9. Verify output is non-empty with `wc -l` and preview the first lines with `sed -n '1,12p'`.

## Common Commands

List subtitle tracks:

```bash
python3 /Users/dogurisp/.hermes/skills/bilibili-subtitle/scripts/bili_subtitle.py "https://www.bilibili.com/video/BVxxxx" --list
```

Export Chinese subtitles as JSON, the default:

```bash
python3 /Users/dogurisp/.hermes/skills/bilibili-subtitle/scripts/bili_subtitle.py "https://www.bilibili.com/video/BVxxxx" -l ai-zh -o "video.json"
```

Use an output directory with an auto-generated filename:

```bash
python3 /Users/dogurisp/.hermes/skills/bilibili-subtitle/scripts/bili_subtitle.py "https://www.bilibili.com/video/BVxxxx" --output-dir "./bili-subtitles"
```

Export all formats only when requested:

```bash
python3 /Users/dogurisp/.hermes/skills/bilibili-subtitle/scripts/bili_subtitle.py "https://www.bilibili.com/video/BVxxxx" --all-formats --output-dir "./bili-subtitles"
```

Search by title, then export the top result:

```bash
python3 /Users/dogurisp/.hermes/skills/bilibili-subtitle/scripts/bili_subtitle.py "我到36才决定做成年人，是怎么想的？" --search --list
```

## Final Response

Report:

- Which video/BV id was used.
- Which subtitle track was selected.
- Absolute paths to generated files.
- Any limitation, such as no subtitles found or login cookie required.

Do not include full cookie values in the final response.
