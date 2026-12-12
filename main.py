#!/usr/bin/env python3
"""
برنامج تعليمي مبسط لفكرة TkT.

يقرأ سجلات أحداث فيها وقت بداية (B) ووقت نهاية (E)، ويتأكد من صحتها،
ثم يتعلم ترتيب الأحداث ومددها من أمثلة التدريب، وبعدها يختبر سجلًا جديدًا.
هذا مثال تعليمي مستوحى من البحث، وليس الأداة البحثية الكاملة.
"""
from __future__ import annotations

# مكتبات بايثون القياسية التي نحتاجها لقراءة الملفات، والتعامل مع JSON،
# وتجميع القيم، وإنشاء خيارات تشغيل البرنامج.
import argparse
import json
from collections import defaultdict, deque
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

# شكل الحدث الواحد: نوع الحدث واسمه ووقته.
Event = dict[str, Any]


def load_traces(path: Path) -> list[list[Event]]:
    """اقرأ ملف التدريب وأرجع سجلات الأحداث الموجودة فيه."""
    data = json.loads(path.read_text(encoding="utf-8"))
    traces = data.get("traces")
    if not isinstance(traces, list) or not traces:
        raise ValueError("Input JSON must contain a non-empty 'traces' list.")
    return traces


def validate_and_measure(trace: list[Event], trace_no: int = 1) -> dict[str, Any]:
    """
    افحص سجلًا واحدًا واحسب مدة كل عملية بطريقتين.

    المدة الشاملة تحسب العملية مع العمليات التي تحدث بداخلها.
    المدة الصافية تستبعد وقت العمليات الداخلية.
    """
    if not isinstance(trace, list) or not trace:
        raise ValueError(f"Trace {trace_no}: trace must be a non-empty list.")

    # المكدس يتذكر العمليات التي بدأت ولم تنتهِ بعد.
    # نستخدمه لمعرفة أي عملية انتهت أخيرًا، وحساب وقت العمليات المتداخلة.
    stack: list[dict[str, Any]] = []
    last_time = None

    # نحفظ هنا المدد الشاملة والصافية لكل عملية، كل واحدة في قائمة.
    inclusive: dict[str, list[float]] = defaultdict(list)
    exclusive: dict[str, list[float]] = defaultdict(list)

    # نسخة من الأحداث بعد جعل وقت أول حدث يساوي صفرًا.
    normalized = []

    first_time = trace[0].get("time")
    if not isinstance(first_time, (int, float)):
        raise ValueError(f"Trace {trace_no}, event 1: time must be numeric.")

    # افحص الأحداث بالترتيب: النوع والاسم والوقت وترتيب البداية والنهاية.
    for i, raw in enumerate(trace, start=1):
        if not isinstance(raw, dict):
            raise ValueError(f"Trace {trace_no}, event {i}: event must be an object.")
        typ, op, timestamp = raw.get("type"), raw.get("op"), raw.get("time")
        if typ not in ("B", "E"):
            raise ValueError(f"Trace {trace_no}, event {i}: type must be 'B' or 'E'.")
        if not isinstance(op, str) or not op.strip():
            raise ValueError(f"Trace {trace_no}, event {i}: op must be a non-empty string.")
        if not isinstance(timestamp, (int, float)):
            raise ValueError(f"Trace {trace_no}, event {i}: time must be numeric.")
        if last_time is not None and timestamp < last_time:
            raise ValueError(f"Trace {trace_no}, event {i}: timestamps must not decrease.")
        last_time = timestamp

        # طرح وقت البداية يجعل كل سجل يبدأ من الزمن صفر، ويسهل مقارنة السجلات.
        normalized.append({"type": typ, "op": op, "time": timestamp - first_time})

        if typ == "B":
            # عند بداية العملية، احفظ وقتها وابدأ عدّ وقت العمليات التي بداخلها.
            stack.append({"op": op, "start": timestamp, "child_time": 0.0})
        else:
            if not stack:
                raise ValueError(f"Trace {trace_no}, event {i}: end event has no matching begin.")
            current = stack[-1]
            if current["op"] != op:
                raise ValueError(
                    f"Trace {trace_no}, event {i}: nesting mismatch; "
                    f"expected E for '{current['op']}', got '{op}'."
                )
            stack.pop()

            # المدة الشاملة = وقت النهاية - وقت البداية.
            # المدة الصافية = الشاملة - الوقت الذي استغرقته العمليات الداخلية.
            total = float(timestamp - current["start"])
            own = total - float(current["child_time"])
            if total < 0 or own < 0:
                raise ValueError(f"Trace {trace_no}, event {i}: invalid operation duration.")
            inclusive[op].append(total)
            exclusive[op].append(own)

            # أضف مدة العملية المنتهية إلى العملية الأم، إن كانت هناك عملية أم.
            if stack:
                stack[-1]["child_time"] += total

    # إذا بقيت عملية في المكدس فهذا يعني أنها بدأت ولم يصل حدث نهايتها.
    if stack:
        open_ops = " -> ".join(x["op"] for x in stack)
        raise ValueError(f"Trace {trace_no}: missing end event(s) for: {open_ops}")

    # أعد الأحداث والمدد التي حسبناها ليستخدمها باقي البرنامج.
    return {
        "events": normalized,
        "inclusive": dict(inclusive),
        "exclusive": dict(exclusive),
    }


def event_symbol(event: Event) -> str:
    """حوّل الحدث إلى اسم مختصر مثل B:checkout ليسهل تخزينه ومقارنته."""
    return f"{event['type']}:{event['op']}"


def build_prefix_tree(traces: list[list[Event]]) -> tuple[dict[int, dict[str, int]], int]:
    """
    أنشئ شجرة تمثل ترتيب الأحداث في سجلات التدريب.

    كل حالة تمثل نقطة وصلنا إليها في تسلسل الأحداث، وكل انتقال يمثل حدثًا.
    """
    transitions: dict[int, dict[str, int]] = {0: {}}
    next_state = 1
    for trace in traces:
        # ابدأ كل سجل من الحالة الأولى، وأضف انتقالًا لكل حدث بالترتيب.
        state = 0
        for event in trace:
            symbol = event_symbol(event)
            if symbol not in transitions[state]:
                # إذا لم يكن لهذا الحدث انتقال من الحالة الحالية، أنشئ حالة جديدة.
                transitions[state][symbol] = next_state
                transitions[next_state] = {}
                next_state += 1
            state = transitions[state][symbol]
    return transitions, next_state


def k_future(state: int, transitions: dict[int, dict[str, int]], k: int) -> tuple:
    """اجمع تسلسلات الأحداث التي يمكن أن تأتي بعد الحالة، بطول أقصاه k."""
    # نبدأ بتسلسل فارغ، ثم نضيف إليه الأحداث الممكنة خطوة بعد خطوة.
    futures = {()}
    frontier = [(state, ())]
    for _ in range(k):
        new_frontier = []
        for current, prefix in frontier:
            for symbol, target in transitions.get(current, {}).items():
                seq = prefix + (symbol,)
                futures.add(seq)
                new_frontier.append((target, seq))
        frontier = new_frontier
    return tuple(sorted(futures))


def infer_k_tail(traces: list[list[Event]], k: int = 2) -> dict[str, Any]:
    """
    ابنِ نموذج ترتيب الأحداث وادمج الحالات التي لها المستقبل نفسه حتى k أحداث.

    ببساطة: إذا كان ما يمكن أن يحدث بعد حالتين متشابهًا، يمكن اعتبارهما حالة واحدة.
    """
    transitions, state_count = build_prefix_tree(traces)

    # احسب المستقبل الممكن لكل حالة؛ سنستخدمه لمعرفة الحالات المتشابهة.
    signatures = {s: k_future(s, transitions, k) for s in transitions}
    groups: dict[tuple, list[int]] = defaultdict(list)
    for state, sig in signatures.items():
        groups[sig].append(state)

    # أعطِ الحالات التي لها المستقبل نفسه رقمًا موحدًا بعد الدمج.
    ordered_groups = sorted(groups.values(), key=lambda group: min(group))
    state_map = {}
    for merged_id, group in enumerate(ordered_groups):
        for old in group:
            state_map[old] = merged_id

    # أنشئ الانتقالات بين أرقام الحالات الجديدة بعد الدمج.
    merged: dict[int, dict[str, int]] = {i: {} for i in range(len(ordered_groups))}
    for old_state, outgoing in transitions.items():
        src = state_map[old_state]
        for symbol, old_target in outgoing.items():
            dst = state_map[old_target]
            existing = merged[src].get(symbol)
            if existing is not None and existing != dst:
                # إذا ظهر انتقالان متعارضان للحدث نفسه، احتفظ بالأول لضمان نموذج واضح.
                continue
            merged[src][symbol] = dst

    # احذف الحالات التي لم يعد بالإمكان الوصول إليها بعد الدمج.
    start = state_map[0]
    reachable, queue = set(), deque([start])
    while queue:
        s = queue.popleft()
        if s in reachable:
            continue
        reachable.add(s)
        queue.extend(merged.get(s, {}).values())
    remap = {old: new for new, old in enumerate(sorted(reachable))}
    final_transitions = {
        remap[s]: {sym: remap[t] for sym, t in merged[s].items() if t in remap}
        for s in sorted(reachable)
    }
    return {
        "k": k,
        "initial_state": remap[start],
        "state_count_before_merge": state_count,
        "state_count_after_merge": len(final_transitions),
        # حوّل الانتقالات إلى قائمة سهلة الحفظ في ملف JSON.
        "transitions": [
            {"from": s, "event": sym, "to": t}
            for s in sorted(final_transitions)
            for sym, t in sorted(final_transitions[s].items())
        ],
        "_transition_map": final_transitions,
    }


def build_timing_guards(measurements: list[dict[str, Any]], mode: str) -> dict[str, dict[str, float]]:
    """
    استخرج أقل وأكبر مدة تدريب لكل عملية.

    mode يحدد طريقة الحساب: TA للمدة الشاملة أو EPTA للمدة الصافية.
    """
    values: dict[str, list[float]] = defaultdict(list)
    # اختر نوع المدد الذي يناسب طريقة الحساب المطلوبة.
    key = "inclusive" if mode == "TA" else "exclusive"
    for item in measurements:
        for op, durations in item[key].items():
            values[op].extend(float(x) for x in durations)

    # النطاق المتعلم لكل عملية هو أصغر مدة وأكبر مدة ظهرتا في التدريب.
    return {
        op: {"min": min(samples), "max": max(samples), "count": len(samples)}
        for op, samples in sorted(values.items()) if samples
    }


def check_trace(trace: list[Event], model: dict[str, Any], guards: dict[str, dict[str, float]],
                mode: str, trace_no: int = 0) -> dict[str, Any]:
    """
    اختبر سجلًا جديدًا: هل ترتيب أحداثه صحيح؟ وهل مدد عملياته ضمن النطاقات؟
    """
    measured = validate_and_measure(trace, trace_no or 1)
    transition_map = model["_transition_map"]
    state = model["initial_state"]
    sequence_ok = True
    failed_event = None

    # تأكد أن كل حدث في السجل له انتقال مسموح في النموذج المتعلم.
    for event in measured["events"]:
        symbol = event_symbol(event)
        target = transition_map.get(state, {}).get(symbol)
        if target is None:
            sequence_ok = False
            failed_event = symbol
            break
        state = target

    # اختر المدد الشاملة أو الصافية، ثم قارن كل مدة بالنطاق الذي تعلمه البرنامج.
    duration_key = "inclusive" if mode == "TA" else "exclusive"
    timing_issues = []
    for op, durations in measured[duration_key].items():
        guard = guards.get(op)
        if guard is None:
            timing_issues.append({"operation": op, "issue": "No learned timing guard"})
            continue
        for duration in durations:
            if duration < guard["min"] or duration > guard["max"]:
                timing_issues.append({
                    "operation": op, "duration": duration,
                    "allowed_min": guard["min"], "allowed_max": guard["max"]
                })

    # يقبل السجل فقط إذا كان ترتيب الأحداث صحيحًا وكل المدد ضمن النطاقات.
    return {
        "sequence_accepted": sequence_ok,
        "failed_event": failed_event,
        "timing_accepted": len(timing_issues) == 0,
        "timing_issues": timing_issues,
        "overall_accepted": sequence_ok and len(timing_issues) == 0,
    }


def make_demo_report(data: dict[str, Any], k: int = 2) -> dict[str, Any]:
    """شغّل خطوات التعلم والاختبار، ثم جهّز النتائج لحفظها في JSON."""
    raw_traces = data["traces"]

    # افحص كل سجلات التدريب واحسب مدتها، ثم جهّز أحداثها لبناء النموذج.
    measured = [validate_and_measure(t, i + 1) for i, t in enumerate(raw_traces)]
    normalized_traces = [m["events"] for m in measured]
    model = infer_k_tail(normalized_traces, k=k)

    # لا نحفظ الخريطة الداخلية الخاصة بالانتقالات؛ نحتفظ بالبيانات المفيدة في التقرير.
    clean_model = {key: value for key, value in model.items() if not key.startswith("_")}

    # تعلم نطاقات التوقيت بطريقتي TA وEPTA كلٌّ على حدة.
    ta_guards = build_timing_guards(measured, "TA")
    epta_guards = build_timing_guards(measured, "EPTA")
    report = {
        "project": "TkT Educational Demonstrator",
        "student": {"name": "Ahmed Hossam", "id": "24030339"},
        "trace_count": len(raw_traces),
        "k_tail_model": clean_model,
        "TA_timing_guards_inclusive": ta_guards,
        "EPTA_timing_guards_exclusive": epta_guards,
        "note": "Educational approximation inspired by the TkT paper; not the authors' full implementation."
    }
    if "test_trace" in data:
        # إذا وجد سجل اختبار في ملف الإدخال، اختبره بالطريقتين وأضف النتيجة للتقرير.
        report["test_trace_results"] = {
            "TA": check_trace(data["test_trace"], model, ta_guards, "TA"),
            "EPTA": check_trace(data["test_trace"], model, epta_guards, "EPTA"),
        }
    return report


def export_protege_owl(report: dict[str, Any], path: Path) -> None:
    """احفظ تقرير TkT بصيغة OWL 2 RDF/XML قابلة للفتح في Protégé."""
    ontology = "http://example.org/tkt#"

    ET.register_namespace("", ontology)
    ET.register_namespace("owl", "http://www.w3.org/2002/07/owl#")
    ET.register_namespace("rdf", "http://www.w3.org/1999/02/22-rdf-syntax-ns#")
    ET.register_namespace("rdfs", "http://www.w3.org/2000/01/rdf-schema#")
    ET.register_namespace("xsd", "http://www.w3.org/2001/XMLSchema#")

    rdf = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
    owl = "http://www.w3.org/2002/07/owl#"
    rdfs = "http://www.w3.org/2000/01/rdf-schema#"

    def qname(namespace: str, name: str) -> str:
        return f"{{{namespace}}}{name}"

    def add_resource(parent: ET.Element, tag: str, resource: str) -> None:
        ET.SubElement(parent, qname(rdf, tag), {qname(rdf, "resource"): resource})

    root = ET.Element(qname(rdf, "RDF"))
    ontology_elem = ET.SubElement(root, qname(owl, "Ontology"))
    ontology_elem.set(qname(rdf, "about"), ontology)

    for class_name in ("TkTModel", "State", "Transition", "Operation", "TimingGuard",
                       "TAGuard", "EPTAGuard"):
        element = ET.SubElement(root, qname(owl, "Class"))
        element.set(qname(rdf, "about"), ontology + class_name)

    properties = (
        ("hasTransition", "ObjectProperty"),
        ("fromState", "ObjectProperty"),
        ("toState", "ObjectProperty"),
        ("guardFor", "ObjectProperty"),
        ("symbol", "DatatypeProperty"),
        ("operationName", "DatatypeProperty"),
        ("minimum", "DatatypeProperty"),
        ("maximum", "DatatypeProperty"),
        ("sampleCount", "DatatypeProperty"),
        ("kValue", "DatatypeProperty"),
    )
    for name, kind in properties:
        element = ET.SubElement(root, qname(owl, kind))
        element.set(qname(rdf, "about"), ontology + name)

    model_elem = ET.SubElement(root, qname(owl, "NamedIndividual"))
    model_elem.set(qname(rdf, "about"), ontology + "TkTModel")
    add_resource(model_elem, "type", ontology + "TkTModel")
    k_value = ET.SubElement(model_elem, qname(ontology, "kValue"))
    k_value.set(qname(rdf, "datatype"), "http://www.w3.org/2001/XMLSchema#integer")
    k_value.text = str(report["k_tail_model"]["k"])

    k_tail = report["k_tail_model"]
    for state in range(k_tail["state_count_after_merge"]):
        state_elem = ET.SubElement(root, qname(owl, "NamedIndividual"))
        state_elem.set(qname(rdf, "about"), ontology + f"State_{state}")
        add_resource(state_elem, "type", ontology + "State")

    for index, transition in enumerate(k_tail["transitions"]):
        transition_elem = ET.SubElement(root, qname(owl, "NamedIndividual"))
        transition_elem.set(qname(rdf, "about"), ontology + f"Transition_{index}")
        add_resource(transition_elem, "type", ontology + "Transition")
        add_resource(transition_elem, "fromState", ontology + f"State_{transition['from']}")
        add_resource(transition_elem, "toState", ontology + f"State_{transition['to']}")
        symbol = ET.SubElement(transition_elem, qname(ontology, "symbol"))
        symbol.set(qname(rdf, "datatype"), "http://www.w3.org/2001/XMLSchema#string")
        symbol.text = transition["event"]

    guard_modes = (
        ("TA_timing_guards_inclusive", "TAGuard"),
        ("EPTA_timing_guards_exclusive", "EPTAGuard"),
    )
    guard_index = 0
    operations = set()
    for report_key, guard_class in guard_modes:
        for operation_name, guard in report[report_key].items():
            operations.add(operation_name)
            guard_elem = ET.SubElement(root, qname(owl, "NamedIndividual"))
            guard_elem.set(qname(rdf, "about"), ontology + f"Guard_{guard_index}")
            add_resource(guard_elem, "type", ontology + guard_class)
            add_resource(guard_elem, "guardFor", ontology + "Operation_" + operation_name)

            minimum = ET.SubElement(guard_elem, qname(ontology, "minimum"))
            minimum.set(qname(rdf, "datatype"), "http://www.w3.org/2001/XMLSchema#decimal")
            minimum.text = str(guard["min"])
            maximum = ET.SubElement(guard_elem, qname(ontology, "maximum"))
            maximum.set(qname(rdf, "datatype"), "http://www.w3.org/2001/XMLSchema#decimal")
            maximum.text = str(guard["max"])
            count = ET.SubElement(guard_elem, qname(ontology, "sampleCount"))
            count.set(qname(rdf, "datatype"), "http://www.w3.org/2001/XMLSchema#integer")
            count.text = str(guard["count"])
            guard_index += 1

    for operation_name in sorted(operations):
        operation_elem = ET.SubElement(root, qname(owl, "NamedIndividual"))
        operation_elem.set(qname(rdf, "about"), ontology + "Operation_" + operation_name)
        add_resource(operation_elem, "type", ontology + "Operation")
        name = ET.SubElement(operation_elem, qname(ontology, "operationName"))
        name.set(qname(rdf, "datatype"), "http://www.w3.org/2001/XMLSchema#string")
        name.text = operation_name

    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    tree.write(path, encoding="utf-8", xml_declaration=True)


def main() -> None:
    """اقرأ خيارات المستخدم، شغّل البرنامج، اطبع ملخصًا واحفظ التقرير."""
    parser = argparse.ArgumentParser(description="Infer a small timed model from execution traces.")

    # هذه الخيارات تسمح بتغيير ملفات الإدخال والإخراج وقيمة k من سطر الأوامر.
    parser.add_argument("--input", default="sample_traces.json", help="JSON file with training traces.")
    parser.add_argument("--output", default="tkt_model.json", help="Where to save the inferred model.")
    parser.add_argument("--owl", default="tkt_model.owl", help="Where to save the Protégé OWL model.")
    parser.add_argument("-k", type=int, default=2, help="k value for k-tail state merging (default: 2).")
    args = parser.parse_args()

    # قيمة k يجب أن تكون واحدًا أو أكثر.
    if args.k < 1:
        parser.error("k must be at least 1.")
    try:
        # اقرأ ملف JSON وتأكد من وجود قائمة سجلات تدريب قبل بدء التحليل.
        data = json.loads(Path(args.input).read_text(encoding="utf-8"))
        if not isinstance(data.get("traces"), list) or not data["traces"]:
            raise ValueError("Input JSON must contain a non-empty 'traces' list.")

        # أنشئ التقرير واحفظه في الملف الذي حدده المستخدم.
        report = make_demo_report(data, k=args.k)
        Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
        export_protege_owl(report, Path(args.owl))

        # اطبع أهم النتائج كي يراها المستخدم مباشرة في نافذة التشغيل.
        print("TkT Educational Demonstrator")
        print("Student: Ahmed Hossam | ID: 24030339")
        print(f"Training traces: {report['trace_count']}")
        print(f"States before merge: {report['k_tail_model']['state_count_before_merge']}")
        print(f"States after merge:  {report['k_tail_model']['state_count_after_merge']}")
        print(f"TA guards learned:   {len(report['TA_timing_guards_inclusive'])}")
        print(f"EPTA guards learned: {len(report['EPTA_timing_guards_exclusive'])}")
        if "test_trace_results" in report:
            for mode, result in report["test_trace_results"].items():
                print(f"{mode} test accepted: {result['overall_accepted']}")
                if result["timing_issues"]:
                    print(f"  Timing issues: {result['timing_issues']}")
        print(f"Model saved to: {args.output}")
        print(f"Protégé OWL saved to: {args.owl}")
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        # اطبع سبب المشكلة بوضوح، وأنهِ التشغيل بحالة خطأ.
        print(f"Error: {exc}")
        raise SystemExit(1)


# هذه النقطة تمنع تشغيل main تلقائيًا إذا استورد ملف main.py من ملف آخر.
if __name__ == "__main__":
    main()
