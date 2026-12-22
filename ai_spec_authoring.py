"""79章 7.2 章テンプレート: 章ごとの必須確認項目の判定と章タスク/参照循環の処理。"""
import hashlib
import json

TEMPLATE_VERSION = "79-7.2-v0.20"

CHAPTER_TEMPLATE = {
    "scope": ("機能範囲", "非対象", "前提", "依存IP"),
    "interface": ("信号", "幅", "方向", "domain", "protocol"),
    "configuration": ("parameter", "合法範囲", "構成差"),
    "normal": ("要求", "受付", "開始", "完了", "応答"),
    "state_resource": ("状態", "遷移", "資源割当/解放", "保持"),
    "interaction": ("同時", "順序", "重複", "優先", "同一/異資源"),
    "reset_error": ("初期化", "動作中介入", "回復", "禁止刺激"),
    "timing_performance": ("sample/post", "latency", "帯域", "測定条件"),
    "verification": ("受入条件", "観測", "検証義務", "未決"),
}

CONFIRMED, NOT_APPLICABLE, UNKNOWN, INVALID = "confirmed", "not_applicable", "unknown", "invalid"


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def judge_item(entry):
    """項目1件の判定。根拠・理由が足りなければ確定扱いにしない。"""
    if not isinstance(entry, dict):
        return {"status": UNKNOWN, "diagnostics": ["no_judgement"]}
    status = entry.get("status")
    if status == NOT_APPLICABLE:
        if not _text(entry.get("reason")):
            return {"status": INVALID, "diagnostics": ["not_applicable_without_reason"]}
        return {"status": NOT_APPLICABLE, "reason": _text(entry["reason"]), "diagnostics": []}
    if status == CONFIRMED:
        refs = [r for r in (entry.get("sourceUnitRefs") or []) if _text(r)]
        if not refs:
            return {"status": INVALID, "diagnostics": ["confirmed_without_source_ref"]}
        return {"status": CONFIRMED, "sourceUnitRefs": refs, "diagnostics": []}
    return {"status": UNKNOWN, "diagnostics": ["unresolved" if status in (None, "tbd", UNKNOWN) else "unsupported_status"]}


def judge_chapter(chapter_key, draft=None):
    """章の状態。章draftが存在するだけでは confirmed にしない。"""
    if chapter_key not in CHAPTER_TEMPLATE:
        raise ValueError(f"unknown chapter key: {chapter_key!r}")
    required = CHAPTER_TEMPLATE[chapter_key]
    items_in = draft.get("items") if isinstance(draft, dict) else None
    items_in = items_in if isinstance(items_in, dict) else {}
    items = {name: judge_item(items_in.get(name)) for name in required}
    extra = sorted(set(items_in) - set(required))
    statuses = {i["status"] for i in items.values()}
    if draft is None:
        state = "unjudged"
    elif INVALID in statuses:
        state = "invalid"
    elif UNKNOWN in statuses:
        state = "unknown"
    else:
        state = "confirmed"
    return {"chapterKey": chapter_key, "state": state, "items": items,
            "draftExists": draft is not None, "unexpectedItems": extra}


def judge_all_chapters(drafts):
    """AUT-D01: 全9章の適用判断記録。draftのない章も unjudged として必ず載せる。"""
    drafts = drafts or {}
    unknown_keys = sorted(set(drafts) - set(CHAPTER_TEMPLATE))
    chapters = [judge_chapter(k, drafts.get(k)) for k in CHAPTER_TEMPLATE]
    complete = all(c["state"] == "confirmed" for c in chapters) and not unknown_keys
    return {"templateVersion": TEMPLATE_VERSION, "chapters": chapters,
            "unknownChapterKeys": unknown_keys, "complete": complete}


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf8")).hexdigest()


def build_chapter_tasks(plan, shared_terminology, shared_interface, template_version=TEMPLATE_VERSION):
    """章ごとに独立タスクを作り、用語と共通I/Fの版(digest)を全タスクで同一に固定する。"""
    if template_version != TEMPLATE_VERSION:
        raise ValueError(f"unsupported chapter template version: {template_version!r}")
    pinned = {"terminologyDigest": _digest(shared_terminology),
              "sharedInterfaceDigest": _digest(shared_interface),
              "chapterTemplateVersion": template_version}
    return [{"id": f"{plan}:{key}", "chapterKey": key, "requiredItems": list(items), **pinned}
            for key, items in CHAPTER_TEMPLATE.items()]


def resolve_cross_references(references):
    """章間参照 {章: [参照先章...]}。循環があっても参照候補は捨てず、循環に関わる章を承認待ちにする。"""
    refs = {k: list(dict.fromkeys(v or [])) for k, v in (references or {}).items()}
    dangling = sorted({t for v in refs.values() for t in v if t not in CHAPTER_TEMPLATE} |
                      {k for k in refs if k not in CHAPTER_TEMPLATE})
    graph = {k: [t for t in v if t in CHAPTER_TEMPLATE] for k, v in refs.items() if k in CHAPTER_TEMPLATE}

    def reachable(start):
        seen, stack = set(), list(graph.get(start, []))
        while stack:
            n = stack.pop()
            if n not in seen:
                seen.add(n)
                stack.extend(graph.get(n, []))
        return seen

    cyclic = sorted(k for k in graph if k in reachable(k))
    return {"candidates": refs, "cyclicChapters": cyclic,
            "state": {k: ("awaiting_approval" if k in cyclic else "resolved") for k in graph},
            "unknownReferences": dangling}
