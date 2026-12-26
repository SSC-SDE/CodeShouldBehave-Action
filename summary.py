"""GitHub-facing projection of verified RC5 JSON. No generated Markdown is trusted."""

import re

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
BEHAVIOUR = {
    "branch_or_loop_syntax_changed": "Branch or loop syntax changed. Check which inputs reach an affected path.",
    "return_syntax_changed": "A return changed. Verify caller-visible outcomes and early exits.",
    "error_propagation_syntax_changed": "Error propagation changed. Verify failure paths and cleanup.",
    "local_call_added": "A statically paired local call was added. Check its effects and failure paths.",
    "local_call_removed": "A statically paired local call was removed. Check whether its effects are still needed.",
}


def label(value, pattern):
    return f"`{value}`" if pattern.fullmatch(value) else "(label omitted)"


def sample(items, fmt):
    rows = sorted(items)
    text = ", ".join(map(fmt, rows[:ROWS])) or "none detected"
    return text + (f" (+{len(rows) - ROWS} more)" if len(rows) > ROWS else "")


def file_label(path):
    return label(path, PATH)


def relationship(edge):
    source, destination, name = edge
    return f"{file_label(source)} → {file_label(destination)} ({label(name, LABEL)})"


def was_observed(side, edge):
    source, target, name = edge
    return name in side.get(source, {}).get("calls", ()) and name in side.get(target, {}).get("definitions", ())


def render(index, review, canonical, base, head):
    if (index["schema"] != "csb-local-review-v1" or review["schema"] != index["schema"]
            or index["generated_by"] != {"name": "csb", "version": "0.2.0-rc.5"}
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
    incomplete = index["incomplete"] or outcome not in ("SUCCESS_NO_FINDINGS", "SUCCESS_WITH_FINDINGS")
    if index["incomplete"] and outcome.startswith("SUCCESS_"):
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
    findings = {row["claim"] for row in canonical["findings"]}
    declared = {item["path"] for row in canonical["findings"] if row["claim"] in DECLARATIONS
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
    lines = [
        "## CodeShouldBehave · Architecture review", "", f"**{state}.**", "",
        "Advisory static Rust review. No application code was built or run.", "",
        f"Base `{base}` → PR head `{head}` (exact snapshots; not a merge-base diff).", "",
        "### Architecture changes", "", "| Before: base snapshot | After: PR head snapshot |",
        "| --- | --- |",
        f"| {len(before)} observed components | {len(after)} observed components |",
        f"| {sample(before, file_label)} | {sample(after, file_label)} |", "",
        f"- **Added{' candidates' if incomplete else ''} ({len(added)}):** {sample(added, file_label)}",
        f"- **Removed{' candidates' if incomplete else ''} ({len(removed)}):** {sample(removed, file_label)}",
        f"- **Modified ({len(modified)}):** {sample(modified, file_label)}",
        f"- **Other content edits:** {content_only} files with no observed component shape change.", "",
        "### Dependency changes", "",
        f"- **Added relations ({len(edges['added'])}):** {sample(edges['added'], relationship)}",
        f"- **Removed relations ({len(edges['removed'])}):** {sample(edges['removed'], relationship)}",
        f"- **Added candidates ({len(edges['added_candidate'])}):** {sample(edges['added_candidate'], relationship)}",
        f"- **Removed candidates ({len(edges['removed_candidate'])}):** {sample(edges['removed_candidate'], relationship)}",
        f"- **Other uncertain relations ({len(edges['unknown'])}):** {sample(edges['unknown'], relationship)}",
        f"- **Retained relations:** {len(edges['retained'])}. Static name matches are not verified runtime calls.",
        "", "### Behavioural implications · inferred, not runtime-verified", "",
    ]
    behaviour = [text for claim, text in BEHAVIOUR.items() if claim in findings]
    if observed_edges:
        behaviour.append("The observed connections changed. Check whether ordering and error handling still match expectations.")
    if not behaviour:
        behaviour.append("No supported behavioural change was identified. This does not establish equivalent behaviour.")
    lines.extend(f"- {text}" for text in behaviour)
    lines.extend(("", "### Architectural risks", ""))
    risks = []
    if findings & DECLARATIONS:
        risks.append("Declared structure or interfaces changed. Check compatibility for affected callers.")
    if observed_edges or any(edges[k] for k in ("added_candidate", "removed_candidate", "unknown")):
        risks.append("Changed or uncertain static coupling. Verify dependency direction, ordering and failure behaviour manually.")
    if incomplete:
        risks.append("Coverage gaps can hide additional changes; review unsupported, unresolved or failed areas manually.")
    lines.extend(f"- {text}" for text in (risks or ["No high-signal architectural risk was identified in this bounded projection."]))
    lines.extend(("", "### Analysis coverage", "",
                  "- " + " · ".join(f"{coverage[name]} {name}" for name in COUNTS) + ".",
                  f"- Enumeration {'complete within RC5 scope' if coverage['enumeration_complete'] else 'incomplete'}.",
                  "- Samples show at most five items per row. Source excerpts, patches and commit messages are not published.",
                  "- Rust static evidence only. Runtime calls, infrastructure, cross-language behaviour and semantic equivalence are not verified.",
                  "- Engine: CodeShouldBehave `v0.2.0-rc.5`.", ""))
    text = "\n".join(lines)
    if len(text.encode("utf-8")) > 16 * 1024:
        raise ValueError("Summary overflow")
    return text, outcome in ("FAILED", "PARTIAL_FAILURE") or coverage["failed"] > 0
