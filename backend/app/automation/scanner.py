"""Bounded, incremental Git-object scanner for the approved order/login pilot."""
from __future__ import annotations

import hashlib
import json
import posixpath
import re
import shutil
import subprocess
from copy import deepcopy
from pathlib import Path

from lxml import etree, html

from ..runtime.service import digest
from .assets import validate_package, versions
from .contracts import Asset

MAX_FILES, MAX_FILE_BYTES, MAX_TOTAL_BYTES = 43, 150_000, 3_000_000
HELPER = Path(__file__).resolve().parents[3] / "scripts" / "automation_source_scan.cjs"
PARSER_IMPLEMENTATION_VERSION = "bounded-source-parser-v3"
_SAFE_DOM_ATTRIBUTES = {"data-order-card", "data-order-detail-link", "data-submit-button", "data-submit-handler",
                        "placeholder", "v-for-source", "v-model"}
MAX_DOM_NODES = 20_000


def _git(repo, *args):
    return subprocess.run(["git", "--no-replace-objects", "-c", "core.hooksPath=/dev/null", "-C", str(repo), *args],
                          check=True, capture_output=True, timeout=30).stdout


def _snapshot(repo, ref):
    """Read frozen tree metadata only; source blobs are fetched on cache misses."""
    commit = _git(repo, "rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()
    entries = _git(repo, "ls-tree", "-rlz", commit, "--", "shang-mall/src").split(b"\0")
    selected, size = {}, 0
    for entry in entries:
        if not entry:
            continue
        metadata, raw_path = entry.split(b"\t", 1)
        mode, kind, oid, length = metadata.decode().split()
        file = raw_path.decode("utf-8")
        if mode not in {"100644", "100755"} or kind != "blob" or not file.endswith((".vue", ".ts")):
            continue
        length = int(length)
        size += length
        selected[file] = {"blobOid": oid, "size": length}
        if length > MAX_FILE_BYTES or len(selected) > MAX_FILES or size > MAX_TOTAL_BYTES:
            raise ValueError("NEEDS_REVIEW: source scan size limit exceeded")
    if not selected:
        raise ValueError("NEEDS_REVIEW: no frozen shang-mall Vue/TypeScript source")
    return commit, selected


def _parser_version(node):
    """Bind cached facts to this parser implementation, helper bytes and TS version."""
    try:
        helper_hash = hashlib.sha256(HELPER.read_bytes()).hexdigest()
        result = subprocess.run([node, "-p", "require('typescript').version"], text=True,
                                capture_output=True, check=True, timeout=15,
                                cwd=HELPER.parent.parent)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("NEEDS_REVIEW: platform TypeScript parser unavailable") from exc
    typescript_version = result.stdout.strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.-]+)?", typescript_version):
        raise ValueError("NEEDS_REVIEW: platform TypeScript parser version unavailable")
    return digest({"implementation": PARSER_IMPLEMENTATION_VERSION,
                   "helperSha256": helper_hash, "typescriptVersion": typescript_version,
                   "lxmlVersion": etree.LXML_VERSION})


def _read_blob(repo, oid):
    raw = _git(repo, "cat-file", "blob", oid)
    try:
        return raw.decode("utf-8"), digest(raw)
    except UnicodeDecodeError as exc:
        raise ValueError("NEEDS_REVIEW: source is not valid UTF-8") from exc


def _dom_facts(tree):
    """Keep only bounded locator-relevant DOM structure; never cache markup or script text."""
    result = []
    for index, element in enumerate(tree.iter()):
        if index >= MAX_DOM_NODES:
            raise ValueError("NEEDS_REVIEW: Vue DOM node limit exceeded")
        tag = element.tag
        if not isinstance(tag, str):
            continue
        tag = tag.lower()
        if not re.fullmatch(r"[a-z][a-z0-9-]*", tag):
            continue
        attrs = {}
        for name in ("placeholder", "v-model"):
            value = element.get(name)
            if isinstance(value, str) and len(value) <= 1500 and "\x00" not in value:
                attrs[name] = value
        classes = (element.get("class") or "").split()
        if tag == "van-tab" and element.get("v-for") is not None:
            match = re.search(r"\s+in\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*$", element.get("v-for"))
            if match:
                attrs["v-for-source"] = match[1]
        if tag == "routerlink":
            attrs["data-order-detail-link"] = "true" if "/orders/${" in (element.get(":to") or "") else "false"
        if "order-card" in classes:
            attrs["data-order-card"] = "true"
        if tag == "button" and "submit" in classes:
            attrs["data-submit-button"] = "true"
        if tag == "button":
            attrs["data-submit-handler"] = "true" if "submit()" in (element.get("@click") or "") else "false"
        result.append({"tag": tag, "attrs": attrs})
    return result


def _validate_dom_facts(nodes):
    if not isinstance(nodes, list) or len(nodes) > MAX_DOM_NODES:
        raise ValueError("NEEDS_REVIEW: invalid cached Vue structure")
    for node in nodes:
        if not isinstance(node, dict) or set(node) != {"tag", "attrs"}:
            raise ValueError("NEEDS_REVIEW: invalid cached Vue structure")
        if not isinstance(node["tag"], str) or not re.fullmatch(r"[a-z][a-z0-9-]*", node["tag"]):
            raise ValueError("NEEDS_REVIEW: invalid cached Vue element")
        attrs = node["attrs"]
        if not isinstance(attrs, dict) or set(attrs) - _SAFE_DOM_ATTRIBUTES:
            raise ValueError("NEEDS_REVIEW: invalid cached Vue attributes")
        if any(not isinstance(value, str) or len(value) > 1500 or "\x00" in value
               for value in attrs.values()):
            raise ValueError("NEEDS_REVIEW: invalid cached Vue attribute value")
        if any(attrs.get(name) not in {"true", "false"} for name in
               ("data-order-card", "data-order-detail-link", "data-submit-button", "data-submit-handler")
               if name in attrs):
            raise ValueError("NEEDS_REVIEW: invalid cached Vue feature flag")
    return nodes


def _validate_parse_facts(file, facts):
    if not isinstance(facts, dict) or set(facts) != {"file", "imports", "constants", "routes", "endpoints"}:
        return False
    if facts["file"] != file or not isinstance(facts["imports"], dict) or not isinstance(facts["constants"], dict):
        return False
    if any(not isinstance(key, str) or not isinstance(value, str)
           for key, value in facts["imports"].items()):
        return False
    if not isinstance(facts["routes"], list) or not isinstance(facts["endpoints"], list):
        return False
    for route in facts["routes"]:
        if (not isinstance(route, dict) or not isinstance(route.get("path"), str) or
                not isinstance(route.get("component"), str) or not isinstance(route.get("parents"), list) or
                any(not isinstance(parent, str) for parent in route["parents"]) or
                route.get("name") is not None and not isinstance(route["name"], str)):
            return False
    for endpoint in facts["endpoints"]:
        if (not isinstance(endpoint, dict) or any(not isinstance(endpoint.get(name), str)
                for name in ("symbol", "path", "method")) or not isinstance(endpoint.get("parameters"), list) or
                any(not isinstance(parameter, str) for parameter in endpoint["parameters"])):
            return False
    try:
        encoded = json.dumps(facts, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError):
        return False
    return len(encoded) <= MAX_FILE_BYTES * 4


def _parse(texts):
    scripts, dom = [], {}
    for file, text in texts.items():
        if file.endswith(".vue"):
            try:
                tree = html.fromstring(text)
            except (ValueError, TypeError) as exc:
                raise ValueError("NEEDS_REVIEW: Vue template structure is invalid") from exc
            dom[file] = _dom_facts(tree)
            script = "\n".join(node.text or "" for node in tree.xpath("//script"))
        else:
            script = text
        scripts.append({"file": file, "content": script})
    node = shutil.which("node")
    if not node:
        raise ValueError("NEEDS_REVIEW: platform TypeScript parser unavailable")
    process = subprocess.run([node, str(HELPER)], input=json.dumps(scripts), text=True,
                             capture_output=True, check=True, timeout=30,
                             cwd=HELPER.parent.parent)
    parsed = {item["file"]: item for item in json.loads(process.stdout)}
    if parsed.keys() != texts.keys():
        raise ValueError("NEEDS_REVIEW: TypeScript parser returned an incomplete snapshot")
    for file in texts:
        dom.setdefault(file, [])
        if not _validate_parse_facts(file, parsed[file]):
            raise ValueError("NEEDS_REVIEW: invalid TypeScript parser facts")
        _validate_dom_facts(dom[file])
    return parsed, dom


def _source_candidates(file, target):
    if target.startswith("@/"):
        candidate = "shang-mall/src/" + target[2:]
    elif target.startswith("."):
        candidate = posixpath.normpath(posixpath.join(posixpath.dirname(file), target))
    else:
        return []
    return [candidate, candidate + ".ts", candidate + ".vue", candidate + "/index.ts"]


def _resolve(file, target, texts):
    return next((path for path in _source_candidates(file, target) if path in texts), None)


def _is_ancestor(repo, old_commit, current_commit):
    result = subprocess.run(["git", "--no-replace-objects", "-c", "core.hooksPath=/dev/null", "-C", str(repo),
                             "merge-base", "--is-ancestor", old_commit, current_commit],
                            capture_output=True, timeout=30)
    if result.returncode not in {0, 1}:
        raise ValueError("NEEDS_REVIEW: cannot establish previous commit ancestry")
    return result.returncode == 0


def _previous_cache(previous, repository, parser_version, source_hashes):
    """Accept only a complete, self-consistent cache frozen with its package."""
    cache = previous.get("parseCache")
    if not isinstance(cache, dict) or cache.get("repository") != repository:
        return None
    if cache.get("commit") != previous.get("commit") or cache.get("parserVersion") != parser_version:
        return None
    entries = cache.get("files")
    if not isinstance(entries, dict) or set(entries) != set(source_hashes):
        return None
    for file, entry in entries.items():
        if not isinstance(entry, dict) or set(entry) != {"blobOid", "sha256", "facts", "dom"}:
            return None
        oid = entry["blobOid"]
        if not isinstance(oid, str) or not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", oid):
            return None
        if entry["sha256"] != source_hashes[file]:
            return None
        facts = entry["facts"]
        if not _validate_parse_facts(file, facts):
            return None
        try:
            _validate_dom_facts(entry["dom"])
            encoded_dom = json.dumps(entry["dom"], ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError):
            return None
        if len(encoded_dom) > MAX_FILE_BYTES * 4:
            return None
    return entries


def scan_project(project_id, repo_path, ref="HEAD", previous=None):
    repository = str(Path(repo_path).resolve(strict=True))
    if previous:
        validate_package(previous, project_id)
        if previous["repository"] != repository:
            raise ValueError("NEEDS_REVIEW: previous repository mismatch")
    commit, tree = _snapshot(repository, ref)
    node = shutil.which("node")
    if not node:
        raise ValueError("NEEDS_REVIEW: platform TypeScript parser unavailable")
    parser_version = _parser_version(node)
    prior_hashes = {source["file"]: source["sha256"] for source in previous.get("sources", [])} if previous else {}
    cache = _previous_cache(previous, repository, parser_version, prior_hashes) if previous else None
    if cache:
        if not _is_ancestor(repository, previous["commit"], commit):
            cache = None
        else:
            _, previous_tree = _snapshot(repository, previous["commit"])
            previous_oids = {file: item["blobOid"] for file, item in previous_tree.items()}
            if set(cache) != set(previous_oids) or any(
                    cache[file]["blobOid"] != previous_oids[file] for file in previous_oids):
                cache = None

    # A same-commit request can reuse immutable generated assets, but only with a complete
    # parser-compatible cache; old packages without one take the cold, verified path below.
    if previous and cache and previous["commit"] == commit and all(
            cache[file]["blobOid"] == item["blobOid"] for file, item in tree.items()):
        package = deepcopy(previous)
        package["changes"] = {"added": [], "modified": [], "removed": [],
                              "unchanged": sorted(a["asset_id"] for a in package["assets"])}
        package["usage"] = {"filesRead": 0, "filesParsed": 0, "cacheHits": len(tree),
                            "inputTokens": 0, "outputTokens": 0, "calls": 0,
                            "mode": "deterministic-reuse"}
        return package

    facts, dom, texts, hashes = {}, {}, {}, {}
    parse_entries, read_count, parsed_count, cache_hits = {}, 0, 0, 0
    for file, metadata in tree.items():
        old = cache.get(file) if cache else None
        if old and old["blobOid"] == metadata["blobOid"]:
            entry = deepcopy(old)
            facts[file] = entry["facts"]
            dom[file] = entry["dom"]
            hashes[file] = entry["sha256"]
            parse_entries[file] = entry
            cache_hits += 1
            continue
        text, sha256 = _read_blob(repository, metadata["blobOid"])
        read_count += 1
        texts[file] = text
        hashes[file] = sha256
        # Filled after the batch parser runs; blob bytes are never read again on a cache hit.
        parse_entries[file] = {"blobOid": metadata["blobOid"], "sha256": sha256}

    if texts:
        parsed_now, dom_now = _parse(texts)
        parsed_count = len(texts)
        facts.update(parsed_now)
        dom.update(dom_now)
        for file in texts:
            parse_entries[file].update({"facts": parsed_now[file], "dom": dom_now[file]})
    sources = [{"file": file, "sha256": hashes[file]} for file in sorted(hashes)]
    if set(facts) != set(tree) or set(dom) != set(tree):
        raise ValueError("NEEDS_REVIEW: incomplete cached source facts")

    def dependencies(file, visiting=None):
        visiting = set() if visiting is None else visiting
        if file in visiting:
            return set()
        if file not in facts:
            return None
        visiting.add(file)
        result = {file}
        for target in facts[file]["imports"].values():
            child = _resolve(file, target, tree)
            if child:
                nested = dependencies(child, visiting)
                if nested is None:
                    return None
                result.update(nested)
            elif _source_candidates(file, target) and posixpath.splitext(target)[1] in {"", ".ts", ".vue"}:
                # Dangling local source imports remain invalid on later scans too; they must
                # not resurrect merely because the deleted path left the previous cache.
                return None
        visiting.remove(file)
        return result

    assets = []

    def add(key, kind, file, symbol, operations, deps=()):
        closure = dependencies(file)
        if closure is None:
            return
        source_deps = set(closure)
        for dependency in deps:
            if dependency in tree:
                nested = dependencies(dependency)
                if nested is None:
                    return
                source_deps.update(nested)
        assets.append(Asset(asset_id=key, asset_name=key, asset_type=kind, project_id=project_id,
            business_domain="login" if "login" in key else "orders",
            source={"repository": repository, "commit": commit, "file": file, "symbol": symbol, "sha256": hashes[file]},
            dependencies=sorted(source_deps | set(deps)), operations=operations,
            asset_version="0" * 64).model_dump())

    endpoints = [(file, ep) for file, item in facts.items() for ep in item["endpoints"] if ep["method"] == "GET"]
    lists = [(file, ep) for file, ep in endpoints if ep["path"] == "/api/orders"]
    details = [(file, ep) for file, ep in endpoints if ep["path"] == "/api/orders/{id}"]
    if len(lists) == len(details) == 1 and lists[0][0] == details[0][0]:
        api_file, list_ep = lists[0]
        detail_ep = details[0][1]
        add("api.orders", "api", api_file, list_ep["symbol"] + "/" + detail_ep["symbol"], [
            {"name": "list", "action": "api_get", "path": list_ep["path"], "parameters": list_ep["parameters"]},
            {"name": "detail", "action": "api_get", "path": detail_ep["path"], "parameters": detail_ep["parameters"]}])
    has_orders_api = any(asset["asset_id"] == "api.orders" for asset in assets)
    routes = [(file, route) for file, item in facts.items() for route in item["routes"]]
    for router_file, route in routes:
        file = _resolve(router_file, route["component"], tree)
        parents = [_resolve(router_file, target, tree) for target in route.get("parents", [])]
        if not file or not file.endswith(".vue") or any(parent is None for parent in parents):
            continue
        nodes, item = dom[file], facts[file]
        route_deps = [router_file, *parents]
        if route["path"] == "/orders" and has_orders_api and any(
                ep["symbol"] in item["imports"] for _, ep in lists):
            operations = [{"name": "open", "action": "navigate", "path": route["path"]}]
            tabs = [n for n in nodes if n["tag"] == "van-tab" and "v-for-source" in n["attrs"]]
            if len(tabs) == 1:
                symbol = tabs[0]["attrs"]["v-for-source"]
                for tab in item["constants"].get(symbol, []):
                    if not isinstance(tab, dict) or not isinstance(tab.get("title"), str):
                        continue
                    status = tab.get("name", "")
                    if not re.fullmatch(r"[A-Z_]*", status):
                        continue
                    operations.append({"name": "filter_" + (status.lower() or "all"), "action": "click",
                        "locator": {"strategy": "role", "value": "tab", "name": tab["title"], "exact": True}})
            cards = [n for n in nodes if n["tag"] == "routerlink" and
                     n["attrs"].get("data-order-detail-link") == "true"]
            if len(cards) == 1 and cards[0]["attrs"].get("data-order-card") == "true":
                operations.append({"name": "open_detail", "action": "click", "parameters": ["id"],
                    "locator": {"strategy": "css", "value": 'a.order-card[href="/orders/{id}"]'}})
            add("page.orders", "page", file, route.get("name") or "orders", operations,
                route_deps + ["api.orders"])
        elif route["path"] == "/orders/:id" and has_orders_api and any(
                ep["symbol"] in item["imports"] for _, ep in details):
            add("page.order_detail", "page", file, route.get("name") or "order_detail",
                [{"name": "open", "action": "navigate", "path": "/orders/{id}", "parameters": ["id"]}],
                route_deps + ["api.orders"])
        elif route["path"] == "/login":
            operations = [{"name": "open", "action": "navigate", "path": route["path"]}]
            for component, target in item["imports"].items():
                child = _resolve(file, target, tree)
                if not child or component.lower() not in {n["tag"] for n in nodes}:
                    continue
                child_nodes = dom[child]
                for field in ("phone", "code"):
                    inputs = [n for n in child_nodes if n["tag"] == "input" and
                              n["attrs"].get("v-model") == field and n["attrs"].get("placeholder")]
                    if len(inputs) == 1:
                        operations.append({"name": "fill_" + field, "action": "fill", "parameters": ["value"],
                            "locator": {"strategy": "placeholder", "value": inputs[0]["attrs"]["placeholder"], "exact": True}})
            buttons = [n for n in nodes if n["tag"] == "button" and
                       n["attrs"].get("data-submit-handler") == "true"]
            if len(buttons) == 1 and buttons[0]["attrs"].get("data-submit-button") == "true":
                operations.append({"name": "submit", "action": "click",
                                  "locator": {"strategy": "css", "value": "button.submit"}})
            if {op["name"] for op in operations} == {"open", "fill_phone", "fill_code", "submit"}:
                add("page.login", "page", file, route.get("name") or "login", operations, route_deps)

    index = {asset["asset_id"]: asset for asset in assets}
    if {"page.orders", "page.order_detail", "api.orders"} <= index.keys():
        add("business.orders", "business", index["page.orders"]["source"]["file"], "order_queries", [
            {"name": "list", "action": "compose", "calls": [
                {"asset_id": "page.orders", "operation": "open", "arguments": {}},
                {"asset_id": "api.orders", "operation": "list", "arguments": {}}]},
            {"name": "detail", "action": "compose", "parameters": ["id"], "calls": [
                {"asset_id": "page.order_detail", "operation": "open", "arguments": {"id": "{id}"}},
                {"asset_id": "api.orders", "operation": "detail", "arguments": {"id": "{id}"}}]}],
            ["page.orders", "page.order_detail", "api.orders"])
    if "page.login" in index:
        add("business.login", "business", index["page.login"]["source"]["file"], "login", [
            {"name": "login", "action": "compose", "parameters": ["phone", "code"], "calls": [
                {"asset_id": "page.login", "operation": "open", "arguments": {}},
                {"asset_id": "page.login", "operation": "fill_phone", "arguments": {"value": "{phone}"}},
                {"asset_id": "page.login", "operation": "fill_code", "arguments": {"value": "{code}"}},
                {"asset_id": "page.login", "operation": "submit", "arguments": {}}]}], ["page.login"])

    assets.sort(key=lambda asset: asset["asset_id"])
    fingerprints = versions(assets, sources)
    for asset in assets:
        asset["asset_version"] = fingerprints[asset["asset_id"]]
    old = {}
    if previous:
        old = {asset["asset_id"]: asset["asset_version"] for asset in previous["assets"]}
    changes = {"added": sorted(fingerprints.keys() - old.keys()),
               "removed": sorted(old.keys() - fingerprints.keys()),
               "modified": sorted(key for key in fingerprints.keys() & old.keys()
                                  if fingerprints[key] != old[key]),
               "unchanged": sorted(key for key in fingerprints.keys() & old.keys()
                                    if fingerprints[key] == old[key])}
    parse_cache = {"repository": repository, "commit": commit, "parserVersion": parser_version,
                   "files": parse_entries}
    return {"projectId": project_id, "repository": repository, "commit": commit,
            "sources": sources, "assets": assets, "parseCache": parse_cache, "changes": changes,
            "usage": {"filesRead": read_count, "filesParsed": parsed_count, "cacheHits": cache_hits,
                      "inputTokens": 0, "outputTokens": 0, "calls": 0, "mode": "deterministic"},
            "limitations": ["Source-derived candidates require runtime uniqueness/behavior verification; no model assisted mapping."]}
