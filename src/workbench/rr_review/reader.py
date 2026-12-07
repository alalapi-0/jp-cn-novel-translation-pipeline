"""Project-side projection of the daily catalogue. No browser-specified paths or actions."""
import hashlib
import json
import re


def require(ok):
    if not ok:
        raise ValueError("novel_selection_unavailable")


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      separators=(",", ":")).encode()


def fields(data, names):
    require(isinstance(data, dict))
    out = {key: data[key] for key in names.split() if key in data}
    require(all(v is None or type(v) in (str, int, bool) for v in out.values()))
    return out


def identifier(value):
    require(isinstance(value, str) and 0 < len(value) <= 256 and value.isprintable())
    return value


def project(summary, work, review, quality):
    key = identifier(summary["id"])
    require(re.fullmatch(r"[a-zA-Z0-9_-]+", key) and key not in (".", ".."))
    require(key == work["project"]["id"] == review["project_id"] == quality["project_id"])
    state = review["review_state"]
    record = fields(summary, "id name language_direction status chapters")
    segments, issues = {}, {}
    for row in work["segments"]:
        sid = identifier(row["id"])
        require(sid not in segments and all(isinstance(row[k], str) for k in ("source", "draft")))
        item = fields(row, "id chapter source draft status")
        item["saved"] = fields(state["segments"].get(sid, {}), "status at")
        item["decision"] = fields(state["decision_summaries"][sid],
                                  "actor_type candidate_accepted provenance_status approval_identity_matches "
                                  "scope human_reviewed human_approved_final")
        segments[sid] = item
    for row in quality["issues"]:
        iid = identifier(row["issue_id"])
        require(iid not in issues and row["project_id"] == key)
        item = fields(row, "issue_id segment_id chapter_id issue_type severity description status suggested_fix")
        item["saved"] = fields(state["issues"].get(iid, {}), "status at")
        issues[iid] = item
    record.update(segments=list(segments.values()), issues=list(issues.values()))
    record["revision"] = hashlib.sha256(encode(record)).hexdigest()
    return record


def catalogue(books):
    require(len(books) <= 512 and len({b["id"] for b in books}) == len(books))
    result = {"books": books}
    require(len(encode(result)) <= 4 << 20)
    return result


HISTORY = "/api/novel/history"


def history_key(path):
    match = re.fullmatch(r"/api/novel/history[?]book=([A-Za-z0-9_-]{1,128})", path)
    return match[1] if match else None


def read(root, history=None):
    """None selects daily books, empty string lists history, otherwise read one historical work."""
    from workbench.project_registry import list_project_manifests, get_project_review_state_payload
    from workbench.project_id import is_history_project_id
    from quality_review.workbench_adapter import run_review_for_workbench

    books = []
    for manifest in list_project_manifests(root, include_test=False, include_history=history is not None):
        key = manifest.project_id
        if is_history_project_id(key) != (history is not None):
            continue
        if history == "":
            require(re.fullmatch("[A-Za-z0-9_-]{1,128}", key))
            summary = fields(manifest.to_summary(), "id name")
            require(summary["id"] == key)
            books.append(summary)
            continue
        if history is not None and key != history:
            continue
        quality = run_review_for_workbench(
            project_id=key, language_direction=manifest.language_direction,
            segments=list(manifest.segments), source_inventory=manifest.source_inventory)
        books.append(project(manifest.to_summary(), manifest.to_workbench_payload(),
                             dict(project_id=key, review_state=get_project_review_state_payload(root, key)),
                             quality.to_dict()))
    if history:
        require(len(books) == 1)
    return catalogue(books)


def stable(root, history=None):
    first = read(root, history)
    require(first == read(root, history))
    return first


def references(books):
    for book in books:
        for group, field in (("segments", "id"), ("issues", "issue_id")):
            for row in book[group]:
                yield "LN1 " + json.dumps([book["id"], group, row[field], book["revision"]],
                                          ensure_ascii=False, separators=(",", ":"))


def verify_target(root, store, device, payload, refused):
    if not isinstance(payload, dict):
        raise refused(400, "invalid_request")
    steps = payload.get("steps")
    if not isinstance(steps, str) or not steps.startswith("LN1 "):
        return
    request = payload.get("client_request_id")
    if not isinstance(request, str):
        raise refused(400, "invalid_request")
    # An already saved request still goes through the original payload and attachment
    # equality checks. Never require a historical book version to remain current.
    try:
        store.get(request, device, True)
    except refused as error:
        if error.status != 404:
            raise
    else:
        return
    from workbench.project_id import is_history_project_id
    line = steps.partition("\n")[0]
    try:
        parts = json.loads(line[4:])
        require(type(parts) is list and len(parts) == 4)
        key = identifier(parts[0])
    except (ValueError, RecursionError):
        raise refused(400, "invalid_request") from None
    history = key if is_history_project_id(key) else None
    try:
        books = stable(root, history)["books"]
    except ValueError:
        raise refused(409, "novel_selection_changed") from None
    if line not in references(books):
        raise refused(409, "novel_selection_changed")
