import sys
import os
import webbrowser
import threading
import csv
import re
import random
import json
import time

AIO_PATH = os.path.abspath('./sd-webui-prompt-all-in-one/')
sys.path.append(AIO_PATH)

from dotenv import load_dotenv
import uvicorn
try:
    import gradio as gr
    from gradio import Blocks
except ImportError:
    gr = None
    Blocks = None
from fastapi import FastAPI, Response, HTTPException, Depends, UploadFile, File, Form
from fastapi.staticfiles import StaticFiles
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.requests import Request
from typing import Optional, Dict, Any
try:
    from scripts.on_app_started import on_app_started
    from modules.script_callbacks import app_started_callback
except ImportError:
    # Standalone mode - mock SD webui callbacks
    def on_app_started(*args, **kwargs):
        pass
    def app_started_callback(*args, **kwargs):
        pass

import secrets
import install
import reverse_prompt

# ===== Danbooru Tag Search Data =====
TAG_DATA = []
TAG_DATA_LOADED = False

def load_tag_data():
    global TAG_DATA, TAG_DATA_LOADED
    csv_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'danbooru.zh_CN.csv')
    if not os.path.exists(csv_path):
        print(f"[TagSearch] WARNING: {csv_path} not found")
        return
    try:
        with open(csv_path, encoding='utf-8-sig') as f:
            reader = csv.reader(f)
            for row in reader:
                if len(row) >= 2:
                    en = row[0].strip()
                    zh = row[1].strip()
                    if en and zh:
                        TAG_DATA.append((en, zh))
        TAG_DATA_LOADED = True
        print(f"[TagSearch] Loaded {len(TAG_DATA)} tags")
    except Exception as e:
        print(f"[TagSearch] ERROR: {e}")

# ===== Character Search Data =====
CHARACTER_DATA = {}
CHARACTER_NAMES = []  # (name_lower, char_tag, type) type: 'name'|'name_zh'|'tag'
SERIES_INDEX = {}     # series_tag -> [char_tags]
TAG_INDEX = {}        # tag -> [char_tags]
TAG_FREQ = {}         # tag -> frequency count (across all characters)
ZH_TO_EN_TAG = {}     # 中文标签名 -> 英文标签名 (用于特征搜索)
CHARACTER_DATA_LOADED = False

# ===== Alias Data =====
ALIAS_MAP = {}        # alias_lower → target_tag
TARGET_ALIASES = {}   # target_tag → [aliases]

def load_aliases():
    global ALIAS_MAP, TARGET_ALIASES
    alias_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'aliases.csv')
    if not os.path.exists(alias_path):
        print(f"[Alias] WARNING: {alias_path} not found, aliases disabled")
        return
    try:
        with open(alias_path, encoding='utf-8-sig') as f:
            reader = csv.reader(f)
            for row in reader:
                if len(row) >= 2:
                    alias = row[0].strip()
                    target = row[1].strip()
                    if alias and target:
                        ALIAS_MAP[alias.lower()] = target
                        if target not in TARGET_ALIASES:
                            TARGET_ALIASES[target] = []
                        TARGET_ALIASES[target].append(alias)
        print(f"[Alias] Loaded {len(ALIAS_MAP)} aliases")
    except Exception as e:
        print(f"[Alias] ERROR: {e}")

def resolve_alias(q):
    """解析查询中的别名 -> 返回 [(alias, target), ...] 用于 tag 模式"""
    q_lower = q.lower()
    results = []
    for alias, target in ALIAS_MAP.items():
        if q_lower in alias:
            results.append((alias, target))
    return results

def resolve_series_alias(q):
    """解析查询中匹配系列标签的别名 -> 返回 [target_series, ...]"""
    q_lower = q.lower()
    matched = set()
    for alias, target in ALIAS_MAP.items():
        if q_lower in alias and target in SERIES_INDEX:
            matched.add(target)
    return list(matched)

def load_character_data():
    global CHARACTER_DATA, CHARACTER_NAMES, SERIES_INDEX, TAG_INDEX, ZH_TO_EN_TAG, CHARACTER_DATA_LOADED
    char_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'characters.txt')
    if not os.path.exists(char_path):
        print(f"[CharacterSearch] WARNING: {char_path} not found")
        return

    tag_zh_map = {en: zh for en, zh in TAG_DATA}
    # 有些 tag 用空格分隔（如 "blue eyes"），CSV 里用下划线（"blue_eyes"），双向索引
    tag_zh_map_extra = {}

    # Build Chinese → English reverse mapping for feature search
    ZH_TO_EN_TAG = {}
    for en, zh in TAG_DATA:
        if zh:
            ZH_TO_EN_TAG[zh.lower()] = en
    for en, zh in TAG_DATA:
        en_space = en.replace('_', ' ')
        if en_space != en:
            tag_zh_map_extra[en_space] = zh

    try:
        skipped_invalid = 0      # 缺少必要字段（<4列）
        loaded_no_tags = 0       # 有4列但没有属性标签
        with open(char_path, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                parts = [p.strip() for p in line.split(',')]
                # 至少需要4列：char_tag, series, char_name, series_name
                if len(parts) < 4:
                    skipped_invalid += 1
                    continue

                char_tag = parts[0]
                series = parts[1]
                char_name = parts[2]
                series_name = parts[3]
                # 过滤空字符串（末尾空逗号产生的 ""），保留真实标签
                tags = [t for t in parts[4:] if t]
                if not tags:
                    loaded_no_tags += 1

                name_zh = tag_zh_map.get(char_tag, '')
                series_zh = tag_zh_map.get(series, '')

                CHARACTER_DATA[char_tag] = {
                    'tag': char_tag,
                    'name': char_name,
                    'series': series,
                    'series_name': series_name,
                    'tags': tags,
                    'tags_zh': [tag_zh_map.get(t) or tag_zh_map_extra.get(t) or tag_zh_map.get(t.replace(' ', '_')) or '' for t in tags],
                    'name_zh': name_zh,
                    'series_zh': series_zh,
                }

                # Name index
                CHARACTER_NAMES.append((char_name.lower(), char_tag, 'name'))
                if name_zh:
                    CHARACTER_NAMES.append((name_zh.lower(), char_tag, 'name_zh'))
                CHARACTER_NAMES.append((char_tag.lower(), char_tag, 'tag'))

                # Series index
                if series not in SERIES_INDEX:
                    SERIES_INDEX[series] = []
                SERIES_INDEX[series].append(char_tag)

                # Tag frequency (count across all characters)
                for tag in tags:
                    freq_key = tag.lower()
                    TAG_FREQ[freq_key] = TAG_FREQ.get(freq_key, 0) + 1

                # Tag index (index both space and underscore versions)
                for tag in tags:
                    tag_key = tag.lower()
                    # Add space version
                    if tag_key not in TAG_INDEX:
                        TAG_INDEX[tag_key] = []
                    TAG_INDEX[tag_key].append(char_tag)
                    # Also add underscore version (for queries like 'blue_eyes')
                    tag_key_underscore = tag_key.replace(' ', '_')
                    if tag_key_underscore not in TAG_INDEX:
                        TAG_INDEX[tag_key_underscore] = []
                    TAG_INDEX[tag_key_underscore].append(char_tag)

        CHARACTER_DATA_LOADED = True
        print(f"[CharacterSearch] Loaded {len(CHARACTER_DATA)} characters ({loaded_no_tags} without attribute tags, {skipped_invalid} invalid lines skipped)")
        print(f"[CharacterSearch] Series index: {len(SERIES_INDEX)} series")
        print(f"[CharacterSearch] Tag index: {len(TAG_INDEX)} unique tags")
    except Exception as e:
        print(f"[CharacterSearch] ERROR: {e}")

def char_to_dict(char_tag):
    """Convert character data to API response dict."""
    char = CHARACTER_DATA[char_tag]
    return {
        "tag": char['tag'],
        "name": char['name'],
        "name_zh": char['name_zh'],
        "series": char['series'],
        "series_name": char['series_name'],
        "series_zh": char['series_zh'],
        "tags": char['tags'],
        "tags_zh": char.get('tags_zh', []),
    }

# =====

if __name__ == "__main__":
    # Auto-update guard: set AUTO_UPDATE=0 in .env to skip dependency checks
    if os.environ.get('AUTO_UPDATE', '') != '0':
        install.run()
    else:
        print("[SKIP] AUTO_UPDATE=0, skipping install.run()")

    load_dotenv()
    app_port = int(os.environ.get('APP_PORT', 17860))
    app = FastAPI()

    # CORS — 允许 ComfyUI 前端跨域访问 API（内嵌 iframe 模式 + 独立窗口）
    # 本地开发环境：允许所有 localhost/127.0.0.1 来源
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

    # 允许 ComfyUI 内嵌 iframe
    @app.middleware("http")
    async def allow_iframe(request: Request, call_next):
        response = await call_next(request)
        # 移除默认的 sameorigin 限制，允许 ComfyUI 内嵌
        if "x-frame-options" in response.headers:
            del response.headers["x-frame-options"]
        # CSP: 允许同源和 localhost 任意端口的内嵌
        response.headers["Content-Security-Policy"] = "frame-ancestors 'self' http://127.0.0.1:* http://localhost:*;"
        return response

    # 健康检查端点（JS 扩展用于快速检测 API 是否存活）
    @app.get("/api/health")
    async def health_check():
        return {"status": "ok", "version": "2.0.0", "service": "prompt-all-in-one"}

    app_username = os.environ.get('APP_USERNAME')
    app_password = os.environ.get('APP_PASSWORD')
    if app_username and app_password and app_username != '' and app_password != '':
        security = HTTPBasic()
        @app.middleware("http")
        async def authenticate(request: Request, call_next):
            try:
                credentials: HTTPBasicCredentials = await security(request)
                if not (secrets.compare_digest(credentials.username, app_username) and secrets.compare_digest(credentials.password, app_password)):
                    return Response("Unauthorized", status_code=401, headers={"WWW-Authenticate": "Basic"})
                return await call_next(request)
            except:
                return Response("Unauthorized", status_code=401, headers={"WWW-Authenticate": "Basic"})

    @app.get("/sd-webui-prompt-all-in-one-js")
    async def sd_webui_prompt_all_in_one_js():
        js = ''
        for file in os.listdir(os.path.join(AIO_PATH, 'javascript')):
            if file.endswith('.js'):
                with open(os.path.join(AIO_PATH, 'javascript', file), 'r', encoding='utf-8') as f:
                    js += f.read() + '\n'
        return Response(content=js, media_type="application/javascript")

    # ===== Tag Search API (legacy - called by tag-search.js) =====
    @app.get("/api/tag-search")
    async def tag_search(q: str = "", limit: int = 50):
        """Search danbooru tags by English or Chinese text."""
        if not TAG_DATA_LOADED:
            return JSONResponse({"error": "Tag data not loaded"}, status_code=500)

        if not q or len(q.strip()) < 1:
            return {"results": [], "total": 0, "query": q}

        q = q.strip()
        limit = min(max(limit, 1), 200)
        is_chinese = bool(re.search(r'[\u4e00-\u9fff\u3400-\u4dbf]', q))
        q_lower = q.lower()

        results = []
        for en, zh in TAG_DATA:
            matched = False
            if is_chinese:
                if q_lower in zh.lower():
                    matched = True
            else:
                if q_lower in en.lower().replace(' ', '_'):
                    matched = True

            if matched:
                results.append({"en": en, "zh": zh})
                if len(results) >= limit:
                    break

        return {"results": results, "total": len(results), "query": q}

    # ===== Unified Search API =====
    @app.get("/api/search")
    async def unified_search(
        q: str = "",
        mode: str = "tag",      # tag | character | series | feature | combined
        submode: str = "fuzzy", # fuzzy | exact (for character/combined mode)
        series: str = "",       # pre-filter by series (fuzzy match)
        feature: str = "",      # comma-separated feature tags (for combined mode)
        exclude_no_tags: bool = False,  # hide characters without attribute tags
        page: int = 1,
        per_page: int = 100
    ):
        """Unified search API supporting multiple search modes.

        Modes:
        - tag: Search danbooru tags (English/Chinese)
        - character: Search characters by name/tag (optionally filtered by series)
        - series: Search characters by series name
        - feature: Search characters by tags (multiple tags supported, comma-separated)
        - combined: Server-side intersection of name + series + feature (no truncation)

        exclude_no_tags: When true, filters out characters that have no attribute tags
                         (only char_tag + series_tag, no feature tags like 1girl, blue_eyes, etc.)
        """
        page = max(1, page)
        per_page = min(max(per_page, 10), 200)
        offset = (page - 1) * per_page

        # Combined mode handles empty query gracefully (each field is optional)
        if mode != "combined":
            if not q or len(q.strip()) < 1:
                return {"results": [], "total": 0, "page": page, "per_page": per_page, "total_pages": 0, "mode": mode, "query": q}

            q = q.strip()

        if mode == "tag":
            return search_tags(q, offset, per_page)
        elif mode == "character":
            return search_characters(q, submode, offset, per_page, series, exclude_no_tags)
        elif mode == "series":
            return search_series(q, offset, per_page, exclude_no_tags)
        elif mode == "feature":
            return search_feature(q, offset, per_page)
        elif mode == "combined":
            return search_combined(q.strip() if q else "", submode, series, feature, offset, per_page, exclude_no_tags)
        else:
            return JSONResponse({"error": f"Unknown mode: {mode}"}, status_code=400)

    def search_tags(q, offset, per_page):
        if not TAG_DATA_LOADED:
            return JSONResponse({"error": "Tag data not loaded"}, status_code=500)

        is_chinese = bool(re.search(r'[\u4e00-\u9fff\u3400-\u4dbf]', q))
        q_lower = q.lower()

        results = []
        seen = set()
        for en, zh in TAG_DATA:
            matched = False
            if is_chinese:
                if q_lower in zh.lower():
                    matched = True
            else:
                if q_lower in en.lower().replace(' ', '_'):
                    matched = True

            if matched:
                key = en
                if key not in seen:
                    seen.add(key)
                    results.append({"en": en, "zh": zh})

        # 别名解析：查询命中别名时，追加目标标签
        alias_matches = resolve_alias(q)
        for alias, target in alias_matches:
            if target not in seen:
                seen.add(target)
                zh_trans = ''
                for tag_en, tag_zh in TAG_DATA:
                    if tag_en == target:
                        zh_trans = tag_zh
                        break
                results.append({"en": target, "zh": zh_trans, "matched_via_alias": alias})

        total = len(results)
        paginated = results[offset:offset + per_page]

        return {
            "results": paginated,
            "total": total,
            "page": (offset // per_page) + 1,
            "per_page": per_page,
            "total_pages": (total + per_page - 1) // per_page,
            "mode": "tag",
            "query": q
        }

    def search_characters(q, submode, offset, per_page, series="", exclude_no_tags=False):
        if not CHARACTER_DATA_LOADED:
            return JSONResponse({"error": "Character data not loaded"}, status_code=500)

        q_lower = q.lower()

        # Pre-compute matching series if series filter is provided
        matching_series_chars = None  # None means no series filter
        if series and series.strip():
            series_lower = series.strip().lower()
            matching_series_chars = set()

            # 检查别名：系列筛选词命中别名时解析为目标系列
            series_aliases = resolve_series_alias(series.strip())
            for target in series_aliases:
                if target in SERIES_INDEX:
                    matching_series_chars.update(SERIES_INDEX[target])

            for series_tag, char_tags in SERIES_INDEX.items():
                series_name = CHARACTER_DATA[char_tags[0]]['series_name'].lower() if char_tags else ''
                series_zh = CHARACTER_DATA[char_tags[0]]['series_zh'].lower() if char_tags else ''
                if series_lower in series_tag.lower() or series_lower in series_name or series_lower in series_zh:
                    matching_series_chars.update(char_tags)

        seen = set()
        results = []

        for name_lower, char_tag, _ in CHARACTER_NAMES:
            if char_tag in seen:
                continue

            # Series pre-filter: skip characters not in matching series
            if matching_series_chars is not None and char_tag not in matching_series_chars:
                continue

            # Exclude characters without attribute tags
            if exclude_no_tags and not CHARACTER_DATA[char_tag]['tags']:
                continue

            matched = False
            if submode == "exact":
                if name_lower == q_lower:
                    matched = True
            else:
                if q_lower in name_lower:
                    matched = True

            if matched:
                seen.add(char_tag)
                results.append(char_to_dict(char_tag))

        total = len(results)
        paginated = results[offset:offset + per_page]

        return {
            "results": paginated,
            "total": total,
            "page": (offset // per_page) + 1,
            "per_page": per_page,
            "total_pages": (total + per_page - 1) // per_page,
            "mode": "character",
            "query": q,
            "submode": submode
        }

    def search_series(q, offset, per_page, exclude_no_tags=False):
        if not CHARACTER_DATA_LOADED:
            return JSONResponse({"error": "Character data not loaded"}, status_code=500)

        q_lower = q.lower()
        results = []
        seen = set()
        matched_series = set()

        # Search in series names (常规匹配)
        for series_tag, char_tags in SERIES_INDEX.items():
            series_lower = series_tag.lower()
            series_name = CHARACTER_DATA[char_tags[0]]['series_name'].lower()
            series_zh = CHARACTER_DATA[char_tags[0]]['series_zh'].lower()

            if q_lower in series_lower or q_lower in series_name or q_lower in series_zh:
                matched_series.add(series_tag)

        # 别名解析：查询命中别名时加入对应系列
        for target in resolve_series_alias(q):
            matched_series.add(target)

        for series_tag in matched_series:
            for char_tag in SERIES_INDEX.get(series_tag, []):
                if char_tag not in seen:
                    # Exclude characters without attribute tags
                    if exclude_no_tags and not CHARACTER_DATA[char_tag]['tags']:
                        continue
                    seen.add(char_tag)
                    results.append(char_to_dict(char_tag))

        total = len(results)
        paginated = results[offset:offset + per_page]

        return {
            "results": paginated,
            "total": total,
            "page": (offset // per_page) + 1,
            "per_page": per_page,
            "total_pages": (total + per_page - 1) // per_page,
            "mode": "series",
            "query": q
        }

    def search_feature(q, offset, per_page):
        if not CHARACTER_DATA_LOADED:
            return JSONResponse({"error": "Character data not loaded"}, status_code=500)

        # Parse multiple tags (comma-separated)
        raw_tags = [t.strip() for t in q.split(',') if t.strip()]
        if not raw_tags:
            return {"results": [], "total": 0, "page": 1, "per_page": per_page, "total_pages": 0, "mode": "feature", "query": q}

        # Translate Chinese tags to English for lookup (含别名解析)
        search_tags = []
        for tag in raw_tags:
            tag_lower = tag.lower()
            # 别名解析优先
            if tag_lower in ALIAS_MAP:
                search_tags.append(ALIAS_MAP[tag_lower])
                continue
            is_chinese = bool(re.search(r'[\u4e00-\u9fff\u3400-\u4dbf]', tag_lower))
            if is_chinese and tag_lower in ZH_TO_EN_TAG:
                search_tags.append(ZH_TO_EN_TAG[tag_lower])
            else:
                search_tags.append(tag_lower)

        # Find characters that have ALL specified tags
        candidate_sets = []
        for tag in search_tags:
            chars_with_tag = set(TAG_INDEX.get(tag, []))
            candidate_sets.append(chars_with_tag)

        if not candidate_sets:
            return {"results": [], "total": 0, "page": 1, "per_page": per_page, "total_pages": 0, "mode": "feature", "query": q}

        # Intersection of all sets
        result_chars = candidate_sets[0]
        for s in candidate_sets[1:]:
            result_chars = result_chars.intersection(s)

        results = [char_to_dict(tag) for tag in result_chars]

        total = len(results)
        paginated = results[offset:offset + per_page]

        return {
            "results": paginated,
            "total": total,
            "page": (offset // per_page) + 1,
            "per_page": per_page,
            "total_pages": (total + per_page - 1) // per_page,
            "mode": "feature",
            "query": q,
            "matched_tags": search_tags
        }

    def search_combined(q, submode, series, feature, offset, per_page, exclude_no_tags=False):
        """Server-side intersection: name + series + feature, avoids client-side per_page truncation."""
        if not CHARACTER_DATA_LOADED:
            return JSONResponse({"error": "Character data not loaded"}, status_code=500)

        candidate_sets = []

        # 1. Name filter (linear scan CHARACTER_NAMES, same as search_characters)
        if q and q.strip():
            q_lower = q.strip().lower()
            name_chars = set()
            for name_lower, char_tag, _ in CHARACTER_NAMES:
                if submode == "exact":
                    if name_lower == q_lower:
                        name_chars.add(char_tag)
                else:
                    if q_lower in name_lower:
                        name_chars.add(char_tag)
            candidate_sets.append(name_chars)

        # 2. Series filter (same logic as search_series)
        if series and series.strip():
            series_lower = series.strip().lower()
            series_chars = set()

            # Resolve aliases
            for target in resolve_series_alias(series.strip()):
                if target in SERIES_INDEX:
                    series_chars.update(SERIES_INDEX[target])

            # Substring match on series tag/name/zh
            for series_tag, char_tags in SERIES_INDEX.items():
                series_name = CHARACTER_DATA[char_tags[0]]['series_name'].lower() if char_tags else ''
                series_zh = CHARACTER_DATA[char_tags[0]]['series_zh'].lower() if char_tags else ''
                if series_lower in series_tag.lower() or series_lower in series_name or series_lower in series_zh:
                    series_chars.update(char_tags)

            candidate_sets.append(series_chars)

        # 3. Feature filter (same logic as search_feature, comma-separated AND)
        if feature and feature.strip():
            raw_tags = [t.strip() for t in feature.split(',') if t.strip()]
            feature_chars = None
            for tag in raw_tags:
                tag_lower = tag.lower()
                # Resolve alias
                if tag_lower in ALIAS_MAP:
                    tag_lower = ALIAS_MAP[tag_lower]
                # Translate Chinese tag to English
                is_chinese = bool(re.search(r'[\u4e00-\u9fff\u3400-\u4dbf]', tag_lower))
                if is_chinese and tag_lower in ZH_TO_EN_TAG:
                    tag_lower = ZH_TO_EN_TAG[tag_lower]

                chars_with_tag = set(TAG_INDEX.get(tag_lower, []))
                if feature_chars is None:
                    feature_chars = chars_with_tag
                else:
                    feature_chars = feature_chars.intersection(chars_with_tag)

            if feature_chars is not None:
                candidate_sets.append(feature_chars)

        # Intersect all candidate sets
        if not candidate_sets:
            return {"results": [], "total": 0, "page": 1, "per_page": per_page,
                    "total_pages": 0, "mode": "combined", "query": q, "series": series, "feature": feature}

        result_chars = candidate_sets[0]
        for s in candidate_sets[1:]:
            result_chars = result_chars.intersection(s)

        # Build results, optionally excluding no-tag characters
        results = []
        for tag in result_chars:
            if exclude_no_tags and not CHARACTER_DATA[tag]['tags']:
                continue
            results.append(char_to_dict(tag))

        # Sort by name for stable pagination
        results.sort(key=lambda x: x['name'])

        total = len(results)
        paginated = results[offset:offset + per_page]

        return {
            "results": paginated,
            "total": total,
            "page": (offset // per_page) + 1,
            "per_page": per_page,
            "total_pages": max((total + per_page - 1) // per_page, 1),
            "mode": "combined",
            "query": q,
            "series": series,
            "feature": feature
        }

    # ===== Autocomplete API =====
    @app.get("/api/autocomplete")
    async def tag_autocomplete(q: str = ""):
        """Autocomplete for txt2img prompt. Returns top 100 most frequently used tags matching query."""
        if not q or len(q.strip()) < 1:
            return {"results": [], "total": 0, "query": q}
        
        if not TAG_DATA_LOADED:
            return {"results": [], "total": 0, "query": q, "error": "Tag data not loaded"}
        
        q = q.strip().lower()
        is_chinese = bool(re.search(r'[\u4e00-\u9fff\u3400-\u4dbf]', q))
        
        matches = []
        for en, zh in TAG_DATA:
            if is_chinese:
                if q in zh.lower():
                    freq = TAG_FREQ.get(en.lower(), 0)
                    matches.append((en, zh, freq))
            else:
                if q in en.lower():
                    freq = TAG_FREQ.get(en.lower(), 0)
                    matches.append((en, zh, freq))
        
        # Sort by frequency descending, take top 100
        matches.sort(key=lambda x: x[2], reverse=True)
        top = matches[:100]
        
        return {
            "results": [{"en": en, "zh": zh, "freq": freq} for en, zh, freq in top],
            "total": len(matches),
            "query": q
        }

    # ===== LLM Configuration =====
    llm_api_key = os.environ.get('LLM_API_KEY', '')
    llm_api_base = os.environ.get('LLM_API_BASE', 'https://api.deepseek.com/v1')
    llm_model = os.environ.get('LLM_MODEL', 'deepseek-chat')

    # ===== Random Tag Extraction API =====
    @app.get("/api/random-tags")
    async def random_tags(count: int = 10, weighted: bool = False, lang: str = "en", nsfw: bool = False, structured: bool = False, character_gender: str = "any"):
        """Randomly extract N tags from the built-in Danbooru tag dictionary.

        Args:
            count: Number of tags to return (1-100, default 10)
            weighted: If true, weight by character frequency (default false)
            lang: Output language - "en" (English only), "zh" (Chinese only), "both" (both)
            nsfw: If true, bias toward NSFW/mature content tags
            structured: If true, structured sampling (角色50%/姿势20%/服装20%/背景10%)
            character_gender: "any" (no filter), "female" (1girl only), "male" (1boy only), "none" (no characters)
        """
        if not TAG_DATA_LOADED:
            return JSONResponse({"error": "Tag data not loaded"}, status_code=500)

        count = min(max(count, 1), 100)

        # ===== Character gender filter =====
        MALE_KW = {'1boy', 'male_focus', 'yaoi', 'shota', 'bara', 'muscular_male',
                   'penis', 'erection', 'testicles', 'futanari', 'dickgirl',
                   'boy', 'man', 'male', 'guy', 'gentleman'}
        FEMALE_KW = {'1girl', 'female_focus', 'yuri', 'loli', 'milf', 'gyaru',
                     'pussy', 'vagina', 'clitoris', 'breasts', 'nipples',
                     'girl', 'woman', 'female', 'lady', 'maiden', 'waifu'}
        CHAR_COUNT_KW = {'1girl', '1boy', '2girls', '2boys', '3girls', '3boys',
                         'multiple_girls', 'multiple_boys', 'solo', 'no_humans'}

        def _has_kw(tag_text, kw_set):
            """Word-boundary match: split tag into words and check set intersection."""
            words = set(tag_text.lower().replace('_', ' ').split())
            return bool(words & kw_set)

        if character_gender == 'female':
            tag_pool = [(en, zh) for en, zh in TAG_DATA if not _has_kw(en, MALE_KW)]
        elif character_gender == 'male':
            tag_pool = [(en, zh) for en, zh in TAG_DATA if not _has_kw(en, FEMALE_KW)]
        elif character_gender == 'none':
            tag_pool = [(en, zh) for en, zh in TAG_DATA
                        if not _has_kw(en, CHAR_COUNT_KW | MALE_KW | FEMALE_KW)]
        else:
            tag_pool = TAG_DATA

        # NSFW 模式：倾向于成人内容标签
        if nsfw:
            nsfw_keywords = [
                'breasts', 'nipples', 'nude', 'sex', 'penis', 'pussy', 'ass',
                'cum', 'fellatio', 'cunnilingus', 'masturbation', 'bondage',
                'bdsm', 'lingerie', 'underwear', 'panties', 'bra', 'thong',
                'cleavage', 'underboob', 'sideboob', 'navel', 'thighs',
                'bikini', 'swimsuit', 'topless', 'bottomless', 'naked',
                'erection', 'vaginal', 'anal', 'oral', 'doggystyle',
                'missionary', 'cowgirl_position', 'fingering', 'handjob',
                'paizuri', 'tentacles', 'rape', 'futanari', 'yaoi', 'yuri',
                'hetero', 'group_sex', 'threesome', 'orgasm', 'ahegao',
                'blush', 'embarrassed', 'seductive', 'tongue_out', 'saliva',
                'sweat', 'bed', 'lingerie', 'stockings', 'garter', 'corset',
                'leotard', 'bodysuit', 'miniskirt', 'thighhighs', 'bare_legs',
                'bikini_armor', 'micro_bikini', 'string_bikini', 'slingshot_swimsuit',
                'spread_legs', 'legs_up', 'arching', 'presenting', 'bent_over',
                'from_behind', 'upskirt', 'pantyshot', 'underwear_only',
            ]
            nsfw_pool = [(en, zh) for en, zh in TAG_DATA
                         if any(kw in en.lower().replace('_', ' ') for kw in nsfw_keywords)]
            # 至少保留一些普通标签混入
            if len(nsfw_pool) > count * 3:
                tag_pool = nsfw_pool
            else:
                # NSFW标签不够，混合使用（保留性别过滤）
                tag_pool = nsfw_pool + tag_pool

        if not TAG_DATA:
            return JSONResponse({"error": "Tag data is empty"}, status_code=500)

        # ---- 结构化抽取：按分类权重 ----
        if structured:
            # 标签分类关键词（与 reverse_prompt._SUBCATEGORY_RULES 一致）
            CHAR_KW = ['hair','eyes','eyebrow','eyelash','blush','smile','grin','fang',
                       'breasts','chest','hips','waist','navel','thigh','leg','arm',
                       'hand','finger','skin','muscular','slim','curvy','petite',
                       'tail','wings','horn','ear','halo','ahoge','ponytail','twintail',
                       'braid','bun','glasses','eyepatch','mole','freckle','scar',
                       'tattoo','lip','makeup','lipstick','expression','looking',
                       '1girl','1boy','solo','looking_at','closed_eye','open_mouth',
                       'tongue','teeth','saliva','sweat','tear','crying','angry',
                       'surprised','shocked','sleepy','serious','smug','pout',
                       'furrowed','wince','embarrassed','nervous','seductive',
                       'blank_eye','empty_eye','glowing_eye','sparkling_eye',
                       'head','face','body','figure',]
            POSE_KW = ['standing','sitting','lying','kneeling','squatting','crouch',
                       'walking','running','jumping','floating','flying','falling',
                       'sleeping','resting','bending','stretching','dancing',
                       'reaching','pointing','waving','holding','grabbing',
                       'carrying','lifting','pulling','pushing','throwing',
                       'arms_up','hands_up','arms_behind','crossed_arms',
                       'hands_on_hip','hand_on_own','finger_to_mouth',
                       'legs_up','leg_up','legs_apart','legs_together',
                       'crossed_leg','spread_leg','knee_up','knees_up',
                       'on_back','on_stomach','on_side','on_bed','on_chair',
                       'all_fours','spread_arm','straddl','upside-down',
                       'from_behind','from_above','from_below','from_side',
                       'profile','close-up','full_body','upper_body','lower_body',
                       'portrait','dutch_angle','cowboy_shot','wide_shot',
                       'pose','action','dynamic','looking_back','looking_up',
                       'looking_down','looking_to_the_side','facing',
                       'hand_up','one_hand','arms_at_side','knee','squat',]
            CLOTH_KW = ['dress','shirt','skirt','pants','shorts','jeans','jacket','coat',
                        'sweater','hoodie','vest','suit','uniform','school_uniform',
                        'serafuku','sailor','blazer','cardigan','tank_top','crop_top',
                        'bodysuit','leotard','swimsuit','bikini','underwear','bra',
                        'panties','thong','lingerie','kimono','yukata','hakama',
                        'maid','nurse','police','military','armor','helmet',
                        'crown','tiara','apron','cheerleader','hat','cap','beret',
                        'ribbon','bow','bowtie','necktie','scarf','belt','gloves',
                        'socks','thighhighs','kneehighs','pantyhose','stockings',
                        'fishnet','shoes','boots','heels','sandals','slippers',
                        'bag','backpack','jewelry','necklace','choker','earrings',
                        'bracelet','ring','watch','piercing','weapon','sword',
                        'gun','shield','staff','wand','umbrella','parasol',
                        'hair_ornament','hairband','hairclip','hairpin','hair_ribbon',
                        'cloak','cape','robe','hood','sleeve','collar','frill',]
            BG_KW = ['background','sky','_sky','cloud','scenery','landscape','cityscape',
                     'outdoor','indoor','room','bedroom','classroom','bathroom',
                     'building','house','school','street','road','path','bridge',
                     'garden','park','forest','mountain','ocean','beach','river',
                     'lake','field','grass','tree','flower','water','night','day',
                     'sunset','sunrise','rain','snow','underwater','space',
                     'window','door','wall','floor','ceiling','bed','chair',
                     'table','desk','bookshelf','lamp','lighting','dark',
                     'gradient','blurry','depth_of_field','lens_flare',
                     'border','simple_background','white_background',
                     'black_background','grey_background','blue_background',
                     'pink_background','red_background','green_background',
                     'close-up','cowboy_shot','wide_shot','dutch_angle',
                     'from_above','from_below','from_side','from_behind',
                     'out_of_frame','head_out_of_frame','feet_out_of_frame',]

            def _classify(en_tag):
                t = en_tag.lower().replace('_',' ')
                for kw in CHAR_KW:
                    if kw in t: return 'character'
                for kw in POSE_KW:
                    if kw in t: return 'pose'
                for kw in CLOTH_KW:
                    if kw in t: return 'clothing'
                for kw in BG_KW:
                    if kw in t: return 'background'
                return 'other'

            # 分类标签池
            pools = {'character': [], 'pose': [], 'clothing': [], 'background': [], 'other': []}
            for en, zh in tag_pool:
                cat = _classify(en)
                pools[cat].append((en, zh))

            # 按权重分配抽取数量：角色50%/姿势20%/服装20%/背景+镜头10%
            weights_pct = {'character': 0.50, 'pose': 0.20, 'clothing': 0.20, 'background': 0.10}
            alloc = {}
            for cat, pct in weights_pct.items():
                alloc[cat] = max(1, round(count * pct)) if pools[cat] else 0
            # 调整使总数等于count
            total_alloc = sum(alloc.values())
            if total_alloc != count:
                diff = count - total_alloc
                for cat in ['character','pose','clothing','background']:
                    if diff == 0: break
                    if pools[cat] and alloc[cat] + (1 if diff > 0 else -1) >= 1:
                        alloc[cat] += 1 if diff > 0 else -1
                        diff += -1 if diff > 0 else 1

            selected = []
            seen = set()
            for cat in ['character','pose','clothing','background']:
                pool = pools.get(cat, [])
                if not pool or alloc.get(cat, 0) <= 0: continue
                n = min(alloc[cat], len(pool))
                picks = random.sample(pool, n)
                for en, zh in picks:
                    if en not in seen:
                        seen.add(en)
                        selected.append((en, zh))

        elif weighted and CHARACTER_DATA_LOADED:
            # Weight by tag frequency in character data
            weights = [TAG_FREQ.get(en.lower(), 1) for en, zh in tag_pool]
            selected = random.choices(tag_pool, weights=weights, k=min(count * 2, len(tag_pool)))
            # Deduplicate while preserving order
            seen = set()
            deduped = []
            for en, zh in selected:
                if en not in seen:
                    seen.add(en)
                    deduped.append((en, zh))
                if len(deduped) >= count:
                    break
            selected = deduped[:count]
        else:
            selected = random.sample(tag_pool, min(count, len(tag_pool)))

        if lang == "zh":
            results = [{"en": en, "zh": zh} for en, zh in selected]
        elif lang == "both":
            results = [{"en": en, "zh": zh} for en, zh in selected]
        else:
            results = [{"en": en, "zh": zh} for en, zh in selected]

        return {
            "results": results,
            "count": len(results),
            "weighted": weighted,
            "lang": lang,
            "total_pool": len(TAG_DATA)
        }

    # ===== LLM Prompt Expansion API =====
    @app.post("/api/expand-prompt")
    async def expand_prompt(request: Request):
        """Expand/refine a Stable Diffusion prompt using an LLM (DeepSeek/OpenAI).

        Request body (JSON):
            prompt: The base prompt to expand
            mode: "expand" (add details), "translate_cn2en" (Chinese→English tags),
                  "translate_en2cn" (English→Chinese tags), "variation" (create variations)
            style: Optional style guidance (e.g. "anime", "realistic", "oil painting")
            temperature: Creativity level (0.1-2.0, default 0.8)
        """

        # Check API key: env var first, then request body override
        body = {}
        try:
            body = await request.json()
        except Exception:
            return JSONResponse({"error": "Invalid JSON body"}, status_code=400)

        # Allow API config override from frontend localStorage
        api_key = body.get('_api_key') or llm_api_key
        api_base = body.get('_api_base') or llm_api_base
        api_model = body.get('_api_model') or llm_model

        if not api_key:
            return JSONResponse({
                "error": "LLM API key not configured.请在「API 设置」面板中填入 Key，或设置环境变量 LLM_API_KEY。",
                "hint": "Get a free API key from https://platform.deepseek.com/"
            }, status_code=503)

        prompt = (body.get('prompt') or '').strip()
        if not prompt:
            return JSONResponse({"error": "prompt is required"}, status_code=400)
        if len(prompt) > 4000:
            return JSONResponse({"error": "prompt too long (max 4000 characters)"}, status_code=400)

        mode = body.get('mode', 'expand')
        valid_modes = {'expand', 'translate_cn2en', 'translate_en2cn', 'variation'}
        if mode not in valid_modes:
            return JSONResponse({"error": f"Invalid mode '{mode}'. Valid: {', '.join(sorted(valid_modes))}"}, status_code=400)
        style = body.get('style', '')
        try:
            temperature = min(max(float(body.get('temperature', 0.8)), 0.1), 2.0)
        except (ValueError, TypeError):
            return JSONResponse({"error": "temperature must be a number"}, status_code=400)

        # Build system prompt based on mode
        system_prompts = {
            'expand': (
                "You are a Stable Diffusion prompt engineering expert. "
                "Given a base set of Danbooru-style tags, expand the prompt by adding relevant details: "
                "lighting, composition, background, style, mood, clothing details, color palette, "
                "camera angle, and quality tags. "
                "Keep the original tags intact and only ADD new ones separated by commas. "
                "Use ONLY comma-separated Danbooru-style English tags. "
                "Do NOT write sentences or explanations — only output tags. "
                "Return ONLY the expanded comma-separated tag string."
            ),
            'translate_cn2en': (
                "You are a Danbooru tag translation expert. "
                "Translate the given Chinese description into precise Danbooru-style English tags. "
                "Break down each concept into standard Danbooru tags. "
                "Use ONLY comma-separated English tags. No sentences, no explanations. "
                "Return ONLY the comma-separated English tag string."
            ),
            'translate_en2cn': (
                "You are a Danbooru tag translation expert. "
                "Translate the given English Danbooru tags into natural Chinese descriptions. "
                "Keep the tag structure but output Chinese translations separated by commas. "
                "Return ONLY the comma-separated Chinese tag string."
            ),
            'variation': (
                "You are a Stable Diffusion prompt engineering expert. "
                "Given a base prompt, create a creative variation that maintains the core subject "
                "but changes the style, mood, composition, or setting significantly. "
                "Keep the main subject but vary everything else. "
                "Use ONLY comma-separated Danbooru-style English tags. "
                "Return ONLY the comma-separated tag string."
            ),
        }

        system_msg = system_prompts.get(mode, system_prompts['expand'])

        # Build user message
        user_parts = [f"Prompt: {prompt}"]
        if style:
            user_parts.append(f"Style preference: {style}")
        user_msg = '\n'.join(user_parts)

        # Call LLM
        try:
            from openai import OpenAI
            client = OpenAI(api_key=api_key, base_url=api_base)
            response = client.chat.completions.create(
                model=api_model,
                messages=[
                    {"role": "system", "content": system_msg},
                    {"role": "user", "content": user_msg},
                ],
                temperature=temperature,
                max_tokens=2000,
            )
            expanded = response.choices[0].message.content
            if expanded is None:
                return JSONResponse({"error": "LLM returned empty response — please try again."}, status_code=502)
            expanded = expanded.strip()
            # Clean up: remove quotes, markdown code blocks if any
            expanded = expanded.strip('"\'`').strip()
            if expanded.startswith('```'):
                expanded = expanded.split('\n', 1)[-1]
                if expanded.endswith('```'):
                    expanded = expanded[:-3]
                expanded = expanded.strip()

            return {
                "original": prompt,
                "expanded": expanded,
                "mode": mode,
                "model": api_model,
            }
        except Exception as e:
            error_msg = str(e)
            # Log real error server-side for debugging
            print(f"[LLM] API error: {error_msg}")
            if "api_key" in error_msg.lower() or "authentication" in error_msg.lower() or "401" in error_msg:
                return JSONResponse({
                    "error": "LLM API authentication failed — check your API key and base URL.",
                    "hint": "Check your LLM_API_KEY and LLM_API_BASE in .env file."
                }, status_code=502)
            return JSONResponse({
                "error": "LLM API call failed — please try again later."
            }, status_code=502)

    # ===== Image Prompt Reverse Engineering =====
    @app.post("/api/reverse-prompt")
    async def reverse_prompt_endpoint(
        file: UploadFile = File(...),
        threshold: float = Form(0.35),
        character_threshold: float = Form(0.85),
        max_tags: int = Form(9999),
    ):
        """从上传的图片中反推 Danbooru 标签。

        Args:
            file: 上传的图片文件 (PNG/JPEG/WebP/GIF/BMP)
            threshold: 通用标签置信度阈值 (0.0-1.0, 默认 0.35)
            character_threshold: 角色标签置信度阈值 (0.0-1.0, 默认 0.85)
            max_tags: 最大返回标签数 (默认 9999, 最大 9999)
        """
        # 服务端参数校验
        threshold = max(0.0, min(1.0, threshold))
        character_threshold = max(0.0, min(1.0, character_threshold))
        max_tags = max(1, min(9999, max_tags))

        # 验证文件类型
        allowed_types = ('image/png', 'image/jpeg', 'image/webp', 'image/gif', 'image/bmp')
        content_type = file.content_type or ''
        if not content_type or content_type not in allowed_types:
            return JSONResponse({
                "error": f"Unsupported file type '{content_type or '(missing)'}'. Please upload PNG/JPEG/WebP/GIF/BMP."
            }, status_code=400)

        # 限制文件大小（最大 20MB）
        contents = await file.read()
        max_size = 20 * 1024 * 1024
        if len(contents) > max_size:
            return JSONResponse({
                "error": f"File too large ({len(contents) // (1024*1024)}MB). Maximum size is 20MB."
            }, status_code=400)

        # 打开图片（防止解压炸弹）
        try:
            from io import BytesIO
            from PIL import Image
            Image.MAX_IMAGE_PIXELS = 50_000_000  # ~50M pixels max
            image = Image.open(BytesIO(contents))
            image.load()
        except Exception:
            return JSONResponse({
                "error": "Cannot open image. Please upload a valid PNG/JPEG/WebP/GIF/BMP file."
            }, status_code=400)

        # 检查模型就绪
        if not reverse_prompt.is_model_ready():
            return JSONResponse({
                "error": "WD14 model not found. Please run the model download first.",
                "hint": "Place model.onnx and selected_tags.csv in models/eva02/ or restart to auto-download."
            }, status_code=503)

        # 执行反推
        try:
            result = reverse_prompt.reverse_prompt(
                image,
                threshold=threshold,
                character_threshold=character_threshold,
                max_tags=max_tags,
            )
            return {
                "success": True,
                **result,
            }
        except Exception:
            import traceback
            traceback.print_exc()
            return JSONResponse({
                "error": "Inference failed — please try a different image."
            }, status_code=500)

    @app.get("/api/reverse-prompt/status")
    async def reverse_prompt_status():
        """检查反推模型是否就绪。"""
        return {
            "model_ready": reverse_prompt.is_model_ready(),
        }


    # ===== Danbooru API Proxy =====
    @app.get("/api/danbooru/search")
    async def danbooru_search(q: str = "", limit: int = 30, user: str = "", key: str = ""):
        """在线搜索 Danbooru 标签（支持 API Key 认证）。"""
        import aiohttp
        limit = max(1, min(100, limit))
        params = {
            "search[name_matches]": f"{q}*" if q else "*",
            "search[order]": "count",
            "limit": limit,
        }
        if user and key:
            params["login"] = user
            params["api_key"] = key
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    "https://danbooru.donmai.us/tags.json",
                    params=params,
                    timeout=aiohttp.ClientTimeout(total=10),
                    headers={"User-Agent": "PromptAllInOne/2.0"}
                ) as resp:
                    if resp.status != 200:
                        return JSONResponse({"error": f"Danbooru API returned {resp.status}"}, status_code=502)
                    data = await resp.json()
                    results = [{
                        "en": t["name"].replace("_", " "),
                        "count": t.get("post_count", 0),
                        "category": t.get("category", 0),
                    } for t in data if t.get("name")]
                    return {"results": results, "count": len(results)}
        except Exception as e:
            return JSONResponse({"error": f"Danbooru API unreachable: {e}"}, status_code=502)

    @app.post("/api/danbooru/random")
    async def danbooru_random(request: Request):
        """从 Danbooru 随机获取热门标签（支持 API Key 认证提升频率限制）。"""
        import aiohttp
        try:
            body = await request.json()
        except Exception:
            return JSONResponse({"error": "Invalid JSON body"}, status_code=400)
        count = max(1, min(50, body.get("count", 10)))
        user = body.get("user", "")
        key = body.get("key", "")
        # 获取热门标签（按使用量排序），然后随机选取
        try:
            async with aiohttp.ClientSession() as session:
                params = {"search[order]": "count", "limit": 200}
                if user and key:
                    params["login"] = user
                    params["api_key"] = key
                async with session.get(
                    "https://danbooru.donmai.us/tags.json",
                    params=params,
                    timeout=aiohttp.ClientTimeout(total=10),
                    headers={"User-Agent": "PromptAllInOne/2.0"}
                ) as resp:
                    if resp.status != 200:
                        return JSONResponse({"error": f"Danbooru API returned {resp.status}"}, status_code=502)
                    data = await resp.json()
                    import random as _random
                    pool = [t for t in data if t.get("name") and t.get("post_count", 0) > 1000]
                    picks = _random.sample(pool, min(count, len(pool))) if len(pool) >= count else pool
                    results = [{
                        "en": t["name"].replace("_", " "),
                        "count": t.get("post_count", 0),
                        "category": t.get("category", 0),
                    } for t in picks]
                    return {"results": results, "count": len(results)}
        except Exception as e:
            return JSONResponse({"error": f"Danbooru API unreachable: {e}"}, status_code=502)

    # ===== Live Prompt Sync (ComfyUI ↔ Editor) =====
    _live_prompt = {
        "positive": "",
        "negative": "",
        "updated_at": 0,
    }
    MAX_PROMPT_LEN = 10000  # 单条提示词最大字符数

    @app.get("/api/live-prompt")
    async def get_live_prompt(since: float = 0):
        """ComfyUI JS 轮询获取最新提示词。since=时间戳 实现增量更新。"""
        since = max(0.0, since)
        if _live_prompt["updated_at"] > since:
            return {
                "positive": _live_prompt["positive"],
                "negative": _live_prompt["negative"],
                "updated_at": _live_prompt["updated_at"],
            }
        return {"updated_at": _live_prompt["updated_at"]}

    @app.post("/api/live-prompt")
    async def set_live_prompt(request: Request):
        """编辑器网页推送当前提示词。"""
        try:
            data = await request.json()
        except Exception:
            return JSONResponse({"error": "Invalid JSON"}, status_code=400)

        def _sanitize(v, key=""):
            if not isinstance(v, str):
                return ""
            if len(v) > MAX_PROMPT_LEN:
                return v[:MAX_PROMPT_LEN]
            return v

        _live_prompt["positive"] = _sanitize(data.get("positive", ""))
        _live_prompt["negative"] = _sanitize(data.get("negative", ""))
        _live_prompt["updated_at"] = time.time()
        return {"status": "ok", "updated_at": _live_prompt["updated_at"]}

    # =====

    app_started_callback(Optional[Blocks], app)
    # Register original extension API endpoints (/physton_prompt/*)
    on_app_started(None, app)
    app.mount("/", StaticFiles(directory="./static", html=True), name="static")

    print("")
    print(f"Listening on port {app_port}...")
    print(f"Open http://localhost:{app_port}/?__theme=dark to access this app.")

    def open_browser():
        webbrowser.open(f"http://localhost:{app_port}/?__theme=dark")
    threading.Timer(1.0, open_browser).start()

    load_tag_data()
    load_aliases()
    load_character_data()

    uvicorn.run(app, host="0.0.0.0", port=app_port, log_level="warning")
