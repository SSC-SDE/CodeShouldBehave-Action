"""GitHub-facing projection of verified RC6 data. Never trust generated Markdown."""

import re

from presentation import describe, details, trace_for

ROWS = 5
PATH = re.compile(r"(?:[A-Za-z0-9_-][A-Za-z0-9_.-]{0,39}/){0,6}[A-Za-z0-9_-][A-Za-z0-9_.-]{0,39}")
LABEL = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,47}")
COUNTS = ("indexed", "unsupported", "excluded", "failed", "deferred")
OUTCOMES = {
    "SUCCESS_WITH_FINDINGS": "Review completed · advisory findings",
    "SUCCESS_NO_FINDINGS": "Review completed · no static findings",
    "LIMITED": "Incomplete coverage · review required",
    "UNSUPPORTED": "Unsupported input · no reliable conclusions",
    "FAILED": "Review failed · no reliable conclusions",
    "PARTIAL_FAILURE": "Partial engine failure · review required",
}
DECLARATIONS = frozenset(("signature_changed", "visibility_changed", "declaration_modified", "module_modified"))


def label(value, pattern):
    return f"`{value}`" if pattern.fullmatch(value) else "(label omitted)"


def sample(items, fmt):
    rows = sorted(items)
    visible = []
    for row in rows[:ROWS]:
        item = fmt(row)
        if sum(map(len, visible)) + len(item) > 1000:
            break
        visible.append(item)
    extra = len(rows) - len(visible)
    return ", ".join(visible) + (f" (+{extra} more)" if extra else "")


def file_label(path):
    return label(path, PATH)


def relationship(edge):
    source, destination, name = edge
    return f"{file_label(source)} → {file_label(destination)} ({label(name, LABEL)})"


def was_observed(side, edge):
    source, target, name = edge
    return name in side.get(source, {}).get("calls", ()) and name in side.get(target, {}).get("definitions", ())


def destination(repository, base, head, url):
    if not repository:
        return ""
    owner, repo = repository.split("/")
    pages = f"https://{owner.lower()}.github.io/{repo}/"
    if (len(url) <= 512 and url.startswith(pages)
            and re.fullmatch(rf"(?:[A-Za-z0-9_-]+/)*{head}/(?:index\.html)?", url[len(pages):])):
        return f"**[Open interactive report →]({url})**"
    return f"**[Compare changes on GitHub →](https://github.com/{repository}/compare/{base}..{head})**"


def coverage_limits(review, canonical):
    # The published RC6 index does not capture every comparison limitation.
    # Never interpolate the original messages: they can contain private data.
    if type(canonical["truncated"]) is not bool or not isinstance(review["files"], list):
        raise ValueError("Invalid review metadata")
    warnings = review["warnings"]
    if not isinstance(warnings, list):
        raise ValueError("Invalid comparison warnings")
    noted = 0
    for file in review["files"]:
        if not isinstance(file["notes"], list):
            raise ValueError("Invalid file notes")
        noted += bool(file["notes"])
    limits = []
    if warnings:
        limits.append(f"Comparison warnings: {len(warnings):,}.")
    if noted:
        limits.append(f"Files with review notes: {noted:,}.")
    if canonical["truncated"]:
        limits.append("Finding limit reached.")
    return " ".join(limits)


def render(index, review, canonical, base, head, repository="", report_url=""):
    if (index["schema"] != "csb-local-review-v1" or review["schema"] != index["schema"]
            or index["generated_by"] != {"name": "csb", "version": "0.2.0-rc.6"}
            or canonical["selected_baseline"] != base or canonical["effective_baseline"] != base
            or index["baseline"] != base or review["baseline"] != base
            or any(doc["proposal"] != head for doc in (canonical, index, review))):
        raise ValueError("Engine output does not belong to this review")
    outcome = canonical["outcome"]
    state = OUTCOMES[outcome]
    coverage = index["coverage"]
    if type(index["incomplete"]) is not bool or type(coverage["enumeration_complete"]) is not bool:
        raise ValueError("Invalid coverage flags")
    for name in COUNTS:
        if type(coverage[name]) is not int or not 0 <= coverage[name] <= 1_000_000:
            raise ValueError("Invalid coverage count")
    failed = outcome in ("FAILED", "PARTIAL_FAILURE") or coverage["failed"] > 0
    limits = coverage_limits(review, canonical)
    incomplete = (index["incomplete"] or bool(limits) or not coverage["enumeration_complete"]
                  or any(coverage[k] for k in COUNTS if k != "indexed")
                  or not outcome.startswith("SUCCESS_"))
    if failed and outcome != "FAILED":
        state = OUTCOMES["PARTIAL_FAILURE"]
    elif incomplete and outcome.startswith("SUCCESS_"):
        state = OUTCOMES["LIMITED"]
    architecture = review["architecture"]
    before, after = (
        {row["path"]: row for row in architecture[key] if row["path"].endswith(".rs")}
        for key in ("before", "after")
    )
    edges = {status: [] for status in ("retained", "added", "removed", "unknown", "added_candidate", "removed_candidate")}
    for row in architecture["edges"]:
        edge = row["from"], row["to"], row["name"]
        if not edge[0].endswith(".rs") or not edge[1].endswith(".rs"):
            continue
        status = row["status"]
        if status == "unknown":
            old, new = was_observed(before, edge), was_observed(after, edge)
            if old != new:
                status = "added_candidate" if new else "removed_candidate"
        edges[status].append(edge)
    added, removed = after.keys() - before.keys(), before.keys() - after.keys()
    findings = [row for row in canonical["findings"] if row.get("classification") == "VERIFIED"]
    declared = {item["path"] for row in findings if row["claim"] in DECLARATIONS
                for item in row["evidence"]}
    modified, content_only = [], 0
    for item in before.keys() & after.keys():
        old, new = before[item], after[item]
        if old["oid"] == new["oid"]:
            continue
        if item in declared or any(set(old[key]) != set(new[key]) for key in ("definitions", "calls")):
            modified.append(item)
        else:
            content_only += 1
    observed_edges = len(edges["added"]) + len(edges["removed"])
    count = len(review["files"])
    unit = "file" if count == 1 else "files"
    header = f"**CodeShouldBehave** · {count:,} changed {unit} in scope"
    if incomplete:
        header += f" · **{state}**"
    parts = [header]
    if outcome not in ("FAILED", "UNSUPPORTED"):
        trace = trace_for(index.get("guard_record", ""), findings)
        uncertain = any(edges[k] for k in ("unknown", "added_candidate", "removed_candidate"))
        unknown = any(row.get("classification") == "UNKNOWN" for row in canonical["findings"])
        parts.extend(describe(findings, trace, incomplete or uncertain or unknown, observed_edges))
        changes = []
        for name, rows in (("Added", added), ("Removed", removed), ("Modified", modified)):
            if rows:
                suffix = " candidates" if incomplete and name != "Modified" else ""
                changes.append(f"- **{name}{suffix} ({len(rows)}):** {sample(rows, file_label)}")
        for status, name in (("added", "Added relations"), ("removed", "Removed relations"),
                             ("added_candidate", "Added candidates"), ("removed_candidate", "Removed candidates"),
                             ("unknown", "Unresolved relations")):
            if edges[status]:
                changes.append(f"- **{name} ({len(edges[status])}):** {sample(edges[status], relationship)}")
        if content_only:
            changes.append(f"- Other content edits: {content_only}")
        if changes:
            if observed_edges or uncertain:
                changes.append("\nStatic name matches do not establish runtime calls.")
            parts.append(details("Architecture changes", "\n".join(changes)))
    counts = " · ".join(f"{coverage[k]:,} {k}" for k in COUNTS if coverage[k] or k == "indexed")
    enumeration = "complete within scope" if coverage["enumeration_complete"] else "incomplete"
    parts.append(details("Coverage and provenance",
                         f"{state}. {counts}. Enumeration: {enumeration}."
                         + (f" {limits}" if limits else "") + "\n\n"
                         f"Base `{base}` → head `{head}` (exact snapshots).\n\n"
                         "Static Rust analysis · `v0.2.0-rc.6`. No compilation or runtime measurements."))
    if not failed and outcome != "UNSUPPORTED":
        parts.append(destination(repository, base, head, report_url))
    parts.append("*Made for humans by humans with love.*")
    text = "\n\n".join(filter(None, parts)) + "\n"
    if len(text.encode("utf-8")) > 16 * 1024:
        raise ValueError("Summary overflow")
    return text, failed
