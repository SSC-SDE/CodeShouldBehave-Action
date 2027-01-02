"""GitHub Markdown from fixed copy and allowlisted Rust identifiers only."""

import re

IDENT = r"[A-Za-z_][A-Za-z0-9_]{0,47}"
SYMBOL = re.compile(rf":function_item:({IDENT})(?::\d+:\d+)?$")
# RC6's verified guard record. Never interpolate the condition, result or HTML.
TRACE = re.compile(
    rf"<div class='trace' data-entry='({IDENT})' data-target='({IDENT})' "
    r"data-condition='[^'\n]*' data-exit='([^'\n]*)' data-blank='(true|false)' "
    r"data-old='([^'\n]*)' data-new='([^'\n]*)' data-receiver='[^'\n]*'>"
)
BUILD = {
    'signature_changed': 'Function signature changed',
    'visibility_changed': 'Visibility changed',
    'declaration_removed': 'Declaration removed',
    'declaration_added': 'Declaration added',
    'module_modified': 'Module structure changed',
    'declaration_modified': 'Declaration changed',
}
FLOW = {
    'error_propagation_syntax_changed': ('Error handling changed', 'Which steps could an error skip?',
        'Does the successful path still finish?', 'Could an early exit bypass cleanup?'),
    'branch_or_loop_syntax_changed': ('A branch or loop changed', 'Which inputs now take a different path?',
        'Does the usual input still reach the expected result?', 'Which boundary input could take the wrong branch?'),
    'return_syntax_changed': ('A return changed', 'What result do callers expect?',
        'Which input produces the intended result?', 'Could an early return skip a required step?'),
    'local_call_added': ('A call was added', 'What work does the new call perform?',
        'Does the new call run where it is needed?', 'Could it repeat work the caller already did?'),
    'local_call_removed': ('A call was removed', 'Where does the removed work happen now?',
        'Is that work already handled elsewhere?', 'Could a required side effect be missing?'),
}


def details(title, body):
    return f'<details>\n<summary><strong>{title}</strong></summary>\n\n{body}\n\n</details>'


def symbol(finding):
    for pin in finding['evidence']:
        if isinstance(pin, dict) and (match := SYMBOL.search(pin.get('symbol', ''))):
            return match[1]
    return None


def trace_for(record, findings):
    match = TRACE.fullmatch(record)
    if not match:
        return None
    entry, target, exit_value, blank, old, new = match.groups()
    needed = {'signature_changed', 'branch_or_loop_syntax_changed'}
    if not needed <= {f['claim'] for f in findings if symbol(f) == entry}:
        return None
    result = old == '()' and new == 'Ok(())' and re.fullmatch(rf'Err\({IDENT}\)', exit_value) is not None
    return entry, target, blank == 'true', result


def sequence(trace):
    entry, target, blank, result = trace
    stop = 'Blank or whitespace-only input' if blank else 'Early-return path'
    proceed = 'Nonblank input' if blank else 'Continuation path'
    response = 'Return an error' if result else 'Return early'
    # Fixed participant IDs; no PR-controlled directives or Mermaid markup.
    diagram = f'''```mermaid
sequenceDiagram
    participant C as Caller
    participant S as Service
    participant T as Target
    Note over C,T: Before · {'Blank input' if blank else 'Same input'}
    C->>S: {entry}
    S->>T: {target}
    Note over C,T: After · Same input
    C->>S: {entry}
    S-->>C: {response}
```'''
    table = (f'| Input | Before | After |\n| --- | --- | --- |\n'
             f'| {stop} | Calls `{target}` | Returns before `{target}` |\n'
             f'| {proceed} | Calls `{target}` | Calls `{target}` after the check |')
    return diagram, details('Compare inputs', table)


def describe(findings, trace, incomplete, relations):
    by_claim = {}
    for finding in findings:
        by_claim.setdefault(finding['claim'], finding)
    default = 'Not determined' if incomplete else 'No change detected'
    build = runtime = (default, 'Insufficient evidence' if incomplete else 'Within the reviewed scope')
    questions = None
    title = 'No interface or flow changes detected' if not incomplete else 'Some changes could not be assessed'
    lead = ''
    build_claim = next((c for c in BUILD if c in by_claim), None)
    flow_claim = next((c for c in FLOW if c in by_claim), None)
    if relations:
        title = 'Static dependencies changed'
        runtime = ('Not determined', 'A dependency alone does not establish execution')
        questions = ('Which callers rely on the previous dependency?', 'Does the new arrangement preserve the call order?',
                     'Could the change break a failure path?')
    if build_claim:
        name = symbol(by_claim[build_claim])
        title = BUILD[build_claim] + (f' in `{name}`' if name else '')
        build = ('Changed', title)
        questions = ('Which callers depend on the previous interface?', 'Which callers already match the new interface?',
                     'Could an existing caller stop compiling?')
    if flow_claim:
        description, *questions = FLOW[flow_claim]
        name = symbol(by_claim[flow_claim])
        title = description + (f' in `{name}`' if name else '')
        runtime = ('Not determined', title)
    if trace:
        entry, target, blank, result = trace
        title = (f'Blank input no longer reaches `{target}`' if blank
                 else f'`{entry}` can now skip `{target}`')
        signatures = sum(f['claim'] == 'signature_changed' for f in findings)
        if signatures > 1:
            lead = f'One example from {signatures:,} signature changes.'
        build = ('Changed', f'`{entry}` now returns a `Result` instead of `()`' if result
                 else f'The signature of `{entry}` changed')
        exit_path = 'returns an error' if result else 'returns early'
        runtime = ('Changed', f'Nonblank input still reaches `{target}`. Blank or whitespace-only input {exit_path}'
                   if blank else f'`{entry}` can return before `{target}`. The continuation path still calls it')
        questions = (f'Could a caller report success when `{entry}` {exit_path}?',
                     f'Does {"nonblank input" if blank else "the continuation path"} still reach `{target}` exactly once?',
                     f'Could a caller ignore the result of `{entry}` and assume `{target}` ran?')
    elif not (build_claim or flow_claim or relations) and findings:
        title = 'Review the source changes'
        build = runtime = ('Not determined', 'No comparable execution or interface evidence')
    parts = [f'## {title}']
    if questions:
        parts.append(f'**Review first:** {questions[0]}')
    if trace:
        diagram, inputs = sequence(trace)
        parts.append(diagram)
    parts.append(lead)
    lines = []
    for area, (status, change) in (('Build time', build), ('Runtime', runtime)):
        message = change if status == 'Changed' else f'{status}: {change}'
        lines.append(f'**{area}** · {message}.')
    parts.append('  \n'.join(lines))
    if trace:
        parts.append(inputs)
    if questions:
        parts.append(details('Optimistic and pessimistic perspectives',
                             f'**Optimistic:** {questions[1]}\n\n**Pessimistic:** {questions[2]}'))
    return parts
