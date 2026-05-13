#!/usr/bin/env python3
"""
Fetch Bilibili subtitles from a URL, BV id, or search query.

Authentication:
  BILI_COOKIE='SESSDATA=...' ./bili_subtitle.py BVxxxx --list
  ./bili_subtitle.py BVxxxx --sessdata '<value>' -f srt -o subtitle.srt
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


API_VIEW = "https://api.bilibili.com/x/web-interface/view"
API_PLAYER = "https://api.bilibili.com/x/player/wbi/v2"
API_SEARCH = "https://api.bilibili.com/x/web-interface/search/type"
WEB_SEARCH = "https://search.bilibili.com/all"

SOURCE_HUMAN = "human"
SOURCE_AI = "ai"
SOURCE_UNKNOWN = "unknown"


class BiliError(RuntimeError):
    pass


class AuthRequired(BiliError):
    pass


def has_bvid(value: str) -> bool:
    return bool(re.search(r"(BV[0-9A-Za-z]+)", value))


def parse_bvid(value: str) -> str:
    match = re.search(r"(BV[0-9A-Za-z]+)", value.strip())
    if match:
        return match.group(1)
    raise BiliError("Could not find a BVID.")


def parse_page(value: str, explicit_page: int | None) -> int:
    if explicit_page:
        return explicit_page
    parsed = urllib.parse.urlparse(value)
    query = urllib.parse.parse_qs(parsed.query)
    try:
        return max(int((query.get("p") or ["1"])[0]), 1)
    except ValueError:
        return 1


def build_cookie(args: argparse.Namespace) -> str:
    if args.cookie:
        return args.cookie.strip()
    if args.sessdata:
        return f"SESSDATA={args.sessdata.strip()}"
    return os.environ.get("BILI_COOKIE", "").strip()


def request_json(url: str, cookie: str = "", referer: str = "") -> dict[str, Any]:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
        ),
        "Accept": "application/json, text/plain, */*",
        "Origin": "https://www.bilibili.com",
        "Referer": referer or "https://www.bilibili.com/",
    }
    if cookie:
        headers["Cookie"] = cookie

    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            charset = resp.headers.get_content_charset() or "utf-8"
            return json.loads(resp.read().decode(charset, errors="replace"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise BiliError(f"HTTP {exc.code} from {url}: {body[:300]}") from exc
    except urllib.error.URLError as exc:
        raise BiliError(f"Network error while requesting {url}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise BiliError(f"Response is not valid JSON from {url}") from exc


def request_text(url: str, cookie: str = "", referer: str = "") -> str:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Referer": referer or "https://www.bilibili.com/",
    }
    if cookie:
        headers["Cookie"] = cookie

    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            charset = resp.headers.get_content_charset() or "utf-8"
            return resp.read().decode(charset, errors="replace")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise BiliError(f"HTTP {exc.code} from {url}: {body[:300]}") from exc
    except urllib.error.URLError as exc:
        raise BiliError(f"Network error while requesting {url}: {exc}") from exc


def check_bili_response(data: dict[str, Any], label: str) -> dict[str, Any]:
    code = data.get("code")
    if code not in (0, None):
        message = data.get("message") or data.get("msg") or "unknown error"
        if code in (-101, -102, -400, -403) or any(
            keyword in str(message).lower()
            for keyword in ("login", "cookie", "csrf", "账号", "登录", "权限", "未登录")
        ):
            raise AuthRequired(f"{label} requires a valid Bilibili login cookie: code={code}, message={message}")
        raise BiliError(f"{label} failed: code={code}, message={message}")
    return data


def clean_html(value: str) -> str:
    value = re.sub(r"<[^>]+>", "", value)
    return value.replace("&quot;", '"').replace("&amp;", "&").strip()


def search_video(query: str, cookie: str, index: int) -> tuple[str, dict[str, Any]]:
    params = urllib.parse.urlencode(
        {"search_type": "video", "keyword": query, "page": 1}
    )
    try:
        data = check_bili_response(
            request_json(f"{API_SEARCH}?{params}", cookie),
            "Search video",
        ).get("data") or {}
        results = data.get("result") or []
        if results:
            if index < 1 or index > len(results):
                raise BiliError(f"Search result index {index} is out of range 1..{len(results)}")
            result = results[index - 1]
            bvid = result.get("bvid") or parse_bvid(result.get("arcurl") or "")
            result["title"] = clean_html(result.get("title") or "")
            return bvid, result
    except BiliError:
        # Bilibili's JSON search API often returns -412 for command-line clients.
        # The public search page is less strict and still includes BV ids in HTML.
        pass

    html_params = urllib.parse.urlencode({"keyword": query})
    html = request_text(f"{WEB_SEARCH}?{html_params}", cookie)
    pattern = re.compile(
        r'<a href="//www\.bilibili\.com/video/(BV[0-9A-Za-z]+)/"[^>]*>.*?'
        r'<img[^>]+alt="([^"]*)"',
        re.S,
    )
    results = [
        {"bvid": bvid, "title": clean_html(title)}
        for bvid, title in pattern.findall(html)
    ]

    if not results:
        # Last-resort fallback: return BV ids in page order even if the title pattern changes.
        seen = []
        for bvid in re.findall(r"BV[0-9A-Za-z]+", html):
            if bvid not in seen:
                seen.append(bvid)
        results = [{"bvid": bvid, "title": ""} for bvid in seen]

    if not results:
        raise BiliError(f"No Bilibili video search results for: {query}")
    if index < 1 or index > len(results):
        raise BiliError(f"Search result index {index} is out of range 1..{len(results)}")
    return results[index - 1]["bvid"], results[index - 1]


def get_video_info(bvid: str, page: int, cookie: str) -> dict[str, Any]:
    url = f"{API_VIEW}?{urllib.parse.urlencode({'bvid': bvid, 'p': page})}"
    data = check_bili_response(request_json(url, cookie), "Fetch video info").get("data")
    if not data:
        raise BiliError("Video info response has no data.")

    pages = data.get("pages") or []
    if pages:
        page_index = max(page - 1, 0)
        if page_index >= len(pages):
            raise BiliError(f"Page {page} does not exist. Video has {len(pages)} page(s).")
        page_info = pages[page_index]
        data["cid"] = page_info.get("cid")
        data["page_title"] = page_info.get("part") or data.get("title") or bvid

    if not data.get("aid") or not data.get("cid"):
        raise BiliError("Could not resolve aid/cid from video info.")
    return data


def parse_number(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(str(value).strip())
    except ValueError:
        return None


def subtitle_hint_keys(subtitle: dict[str, Any]) -> list[str]:
    keys: list[str] = []
    if subtitle.get("id_str"):
        keys.append(f"id_str:{subtitle['id_str']}")
    if subtitle.get("id") is not None:
        keys.append(f"id:{subtitle['id']}")
    if subtitle.get("lan") and subtitle.get("type") is not None:
        keys.append(f"lan_type:{subtitle['lan']}|{subtitle['type']}")
    if subtitle.get("lan"):
        keys.append(f"lan:{subtitle['lan']}")
    return keys


def attach_source_hints(
    subtitles: list[dict[str, Any]], reference_list: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    hint_map: dict[str, dict[str, Any]] = {}
    for item in reference_list:
        for key in subtitle_hint_keys(item):
            hint_map[key] = item

    result = []
    for subtitle in subtitles:
        item = dict(subtitle)
        item["source_hint"] = next(
            (hint_map[key] for key in subtitle_hint_keys(subtitle) if key in hint_map),
            None,
        )
        result.append(item)
    return result


def detect_source_by_fields(subtitle: dict[str, Any] | None) -> str:
    if not subtitle:
        return SOURCE_UNKNOWN

    if subtitle.get("source") in {SOURCE_HUMAN, SOURCE_AI, SOURCE_UNKNOWN}:
        return subtitle["source"]

    type_num = parse_number(subtitle.get("type"))
    if type_num == 1:
        return SOURCE_AI
    if type_num == 0:
        return SOURCE_HUMAN

    for field in ("ai_status", "ai_type"):
        value = parse_number(subtitle.get(field))
        if value is not None and value > 0:
            return SOURCE_AI

    lan = str(subtitle.get("lan") or "").lower()
    if lan.startswith("ai-"):
        return SOURCE_AI

    subtitle_url = str(subtitle.get("subtitle_url") or "").lower()
    if (
        "aisubtitle.hdslb.com" in subtitle_url
        or "/ai_subtitle/" in subtitle_url
        or "/aisubtitle/" in subtitle_url
    ):
        return SOURCE_AI

    for field in ("is_ai", "is_ai_subtitle", "is_machine"):
        value = subtitle.get(field)
        if isinstance(value, bool):
            return SOURCE_AI if value else SOURCE_HUMAN
        if value is not None:
            numeric = parse_number(value)
            if numeric is not None:
                return SOURCE_AI if numeric > 0 else SOURCE_HUMAN
    return SOURCE_UNKNOWN


def subtitle_source(subtitle: dict[str, Any]) -> str:
    source = detect_source_by_fields(subtitle)
    if source != SOURCE_UNKNOWN:
        return source
    return detect_source_by_fields(subtitle.get("source_hint"))


def get_subtitle_list(
    aid: int, cid: int, cookie: str, view_subtitles: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    query = urllib.parse.urlencode({"aid": aid, "cid": cid})
    data = check_bili_response(
        request_json(f"{API_PLAYER}?{query}", cookie),
        "Fetch subtitle list",
    ).get("data")
    subtitles = (((data or {}).get("subtitle") or {}).get("subtitles")) or []
    subtitles = attach_source_hints(subtitles, view_subtitles)

    normalized = []
    for subtitle in subtitles:
        item = dict(subtitle)
        item["source"] = subtitle_source(item)
        normalized.append(item)

    order = {SOURCE_HUMAN: 0, SOURCE_UNKNOWN: 1, SOURCE_AI: 2}
    return [
        item
        for _, item in sorted(
            enumerate(normalized),
            key=lambda pair: (order.get(pair[1].get("source"), 1), pair[0]),
        )
    ]


def choose_subtitle(
    subtitles: list[dict[str, Any]], lang: str | None, prefer_ai: bool
) -> dict[str, Any]:
    if not subtitles:
        raise BiliError("This video page has no subtitles.")

    if lang:
        matches = [s for s in subtitles if s.get("lan") == lang or s.get("lan_doc") == lang]
        if not matches:
            available = ", ".join(f"{s.get('lan')}({s.get('lan_doc') or '-'})" for s in subtitles)
            raise BiliError(f"Language '{lang}' not found. Available: {available}")
        if prefer_ai:
            return next((s for s in matches if s.get("source") == SOURCE_AI), matches[0])
        return next((s for s in matches if s.get("source") == SOURCE_HUMAN), matches[0])

    if prefer_ai:
        return next((s for s in subtitles if s.get("source") == SOURCE_AI), subtitles[0])

    return (
        next((s for s in subtitles if s.get("lan") == "zh-CN" and s.get("source") == SOURCE_HUMAN), None)
        or next((s for s in subtitles if s.get("source") == SOURCE_HUMAN), None)
        or next((s for s in subtitles if s.get("lan") == "zh-CN" and s.get("source") == SOURCE_UNKNOWN), None)
        or next((s for s in subtitles if s.get("lan") == "ai-zh"), None)
        or next((s for s in subtitles if s.get("lan") == "zh-CN"), None)
        or subtitles[0]
    )


def normalize_subtitle_url(url: str) -> str:
    if url.startswith("//"):
        return "https:" + url
    return url


def get_subtitle_body(subtitle_url: str) -> list[dict[str, Any]]:
    data = request_json(normalize_subtitle_url(subtitle_url))
    body = data.get("body")
    if not isinstance(body, list):
        raise BiliError("Subtitle JSON has no body list.")
    return body


def format_timestamp(seconds: float, srt: bool = False) -> str:
    ms_total = max(round(seconds * 1000), 0)
    hours, remainder = divmod(ms_total, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    secs, millis = divmod(remainder, 1000)
    if srt:
        return f"{hours:02}:{minutes:02}:{secs:02},{millis:03}"
    if hours:
        return f"{hours:02}:{minutes:02}:{secs:02}"
    return f"{minutes:02}:{secs:02}"


def render_txt(body: list[dict[str, Any]], show_time: bool) -> str:
    lines = []
    for item in body:
        content = str(item.get("content") or "").strip()
        if not content:
            continue
        if show_time:
            lines.append(f"[{format_timestamp(float(item.get('from') or 0))}] {content}")
        else:
            lines.append(content)
    return "\n".join(lines) + "\n"


def render_srt(body: list[dict[str, Any]]) -> str:
    blocks = []
    for index, item in enumerate(body, 1):
        content = str(item.get("content") or "").strip()
        if not content:
            continue
        start = float(item.get("from") or 0)
        end = float(item.get("to") or start + 2)
        blocks.append(
            f"{index}\n"
            f"{format_timestamp(start, srt=True)} --> {format_timestamp(end, srt=True)}\n"
            f"{content}"
        )
    return "\n\n".join(blocks) + "\n"


def safe_filename(value: str) -> str:
    value = re.sub(r"[\\/:*?\"<>|]+", "_", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value[:120] or "bilibili-subtitle"


def build_output_path(
    output: str | None,
    output_dir: str | None,
    video_info: dict[str, Any],
    fmt: str,
) -> Path | None:
    if output_dir:
        title = video_info.get("page_title") or video_info.get("title") or "bilibili-subtitle"
        return Path(output_dir) / f"{safe_filename(title)}.{fmt}"
    if not output:
        return None
    path = Path(output)
    if path.is_dir():
        title = video_info.get("page_title") or video_info.get("title") or "bilibili-subtitle"
        return path / f"{safe_filename(title)}.{fmt}"
    return path


def write_output(
    text: str,
    output: str | None,
    output_dir: str | None,
    video_info: dict[str, Any],
    fmt: str,
) -> Path | None:
    path = build_output_path(output, output_dir, video_info, fmt)
    if not path:
        print(text, end="")
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def render_output(
    fmt: str,
    body: list[dict[str, Any]],
    selected: dict[str, Any],
    video_info: dict[str, Any],
    bvid: str,
    page: int,
    with_time: bool,
) -> str:
    if fmt == "json":
        return json.dumps(
            {
                "video": {
                    "bvid": bvid,
                    "aid": video_info.get("aid"),
                    "cid": video_info.get("cid"),
                    "title": video_info.get("title"),
                    "page_title": video_info.get("page_title"),
                    "page": page,
                },
                "subtitle": selected,
                "body": body,
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n"
    if fmt == "srt":
        return render_srt(body)
    return render_txt(body, with_time)


def print_subtitle_list(subtitles: list[dict[str, Any]]) -> None:
    if not subtitles:
        print("No subtitles found.")
        return
    for index, item in enumerate(subtitles, 1):
        print(
            f"{index}. lan={item.get('lan') or '-'} "
            f"name={item.get('lan_doc') or '-'} "
            f"source={item.get('source') or SOURCE_UNKNOWN} "
            f"id={item.get('id_str') or item.get('id') or '-'}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Fetch subtitles from a Bilibili URL, BV id, or search query."
    )
    parser.add_argument("video", help="Bilibili video URL, BV id, or search query")
    parser.add_argument("-p", "--page", type=int, help="Page number for multi-part videos")
    parser.add_argument("-l", "--lang", help="Subtitle language, e.g. zh-CN or ai-zh")
    parser.add_argument("--prefer-ai", action="store_true", help="Prefer AI subtitles")
    parser.add_argument("--list", action="store_true", help="List available subtitles only")
    parser.add_argument("--search", action="store_true", help="Treat input as a Bilibili search query")
    parser.add_argument("--search-index", type=int, default=1, help="1-based search result index")
    parser.add_argument("-f", "--format", choices=("txt", "srt", "json"), default="json")
    parser.add_argument("-o", "--output", help="Output file or directory")
    parser.add_argument("--output-dir", help="Directory to write auto-named output files")
    parser.add_argument("--all-formats", action="store_true", help="Write json, txt, and srt")
    parser.add_argument("--with-time", action="store_true", help="Include timestamps in txt")
    parser.add_argument("--cookie", help="Raw Cookie header, e.g. 'SESSDATA=...'")
    parser.add_argument("--sessdata", help="Bilibili SESSDATA value")
    args = parser.parse_args()

    cookie = build_cookie(args)

    try:
        if args.search or not has_bvid(args.video):
            bvid, result = search_video(args.video, cookie, args.search_index)
            print(f"Selected search result: {result.get('title') or bvid} ({bvid})", file=sys.stderr)
            input_value = bvid
        else:
            bvid = parse_bvid(args.video)
            input_value = args.video

        page = parse_page(input_value, args.page)
        video_info = get_video_info(bvid, page, cookie)
        subtitles = get_subtitle_list(
            int(video_info["aid"]),
            int(video_info["cid"]),
            cookie,
            (video_info.get("subtitle") or {}).get("list") or [],
        )

        if not subtitles and not cookie:
            raise AuthRequired("No subtitles were visible without login. A valid SESSDATA may be required.")

        if args.list:
            print_subtitle_list(subtitles)
            return 0

        selected = choose_subtitle(subtitles, args.lang, args.prefer_ai)
        body = get_subtitle_body(selected["subtitle_url"])

        formats = ["json", "txt", "srt"] if args.all_formats else [args.format]
        for fmt in formats:
            text = render_output(fmt, body, selected, video_info, bvid, page, args.with_time)
            path = write_output(text, args.output, args.output_dir, video_info, fmt)
            if path:
                print(f"Wrote {path}")
        return 0
    except AuthRequired as exc:
        print(f"SESSDATA_REQUIRED: {exc}", file=sys.stderr)
        return 2
    except BiliError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
