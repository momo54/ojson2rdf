#!/usr/bin/env python3
import json, re, sys, os

def expand_prefixed(iri_or_pref, prefixes):
    if re.match(r'^[a-zA-Z_][\w\-]*:[^/].*$', iri_or_pref):
        pref, local = iri_or_pref.split(':', 1)
        base = prefixes.get(pref)
        if not base:
            return iri_or_pref
        return base + local
    return iri_or_pref

def as_iri(s, prefixes):
    s = expand_prefixed(s, prefixes)
    return f"<{s}>"

def escape_literal(s):
    return s.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n').replace('\r', '\\r')

def to_literal(value, lang=None, datatype=None, prefixes=None):
    if value is None:
        return None
    if isinstance(value, bool):
        lit = "true" if value else "false"
        datatype = datatype or "http://www.w3.org/2001/XMLSchema#boolean"
        return f'"{lit}"^^<{datatype}>'
    if isinstance(value, (int, float)) and datatype is None:
        if isinstance(value, int):
            datatype = "http://www.w3.org/2001/XMLSchema#integer"
        else:
            datatype = "http://www.w3.org/2001/XMLSchema#double"
        return f'"{value}"^^<{datatype}>'
    s = str(value)
    if lang:
        return f'"{escape_literal(s)}"@{lang}'
    if datatype:
        dt = expand_prefixed(datatype, prefixes or {})
        return f'"{escape_literal(s)}"^^<{dt}>'
    return f'"{escape_literal(s)}"'

def eval_json_path(item, expr):
    if not expr.startswith('$.'):
        return None
    parts = expr[2:].split('.')
    cur = item
    for p in parts:
        if isinstance(cur, dict) and p in cur:
            cur = cur[p]
        else:
            return None
    return cur

def materialize_triple(subject_iri, p_spec, o_spec, item, prefixes):
    p_is_iri = p_spec.endswith("@iri")
    p_raw = p_spec.replace("@iri", "") if p_is_iri else p_spec
    p_expanded = expand_prefixed(p_raw, prefixes)
    p_nt = as_iri(p_expanded, prefixes)

    o = o_spec
    obj_is_iri = False
    lang = None
    datatype = None

    if re.search(r'@[a-zA-Z\-]+$', o) and not o.endswith("@iri"):
        lang = o.split('@')[-1]
        o = o[:-(len(lang)+1)]

    m = re.search(r'\^\^([a-zA-Z_][\w\-]*:[^/]+|http[s]?://[^>]+)$', o)
    if m:
        datatype = m.group(1)
        o = o[:-(len(m.group(0)))]

    if o.endswith("@iri"):
        obj_is_iri = True
        o = o[:-4]

    val = None
    if o.startswith('$.'):
        val = eval_json_path(item, o)
    else:
        val = o

    if val is None:
        return None

    if obj_is_iri:
        obj = as_iri(expand_prefixed(str(val), prefixes), prefixes)
    else:
        obj = to_literal(val, lang=lang, datatype=datatype, prefixes=prefixes)

    if obj is None:
        return None

    return f"{subject_iri} {p_nt} {obj} ."

def run_mapper(input_path, mapping_path, output_path):
    with open(mapping_path, "r", encoding="utf-8") as f:
        mapping = json.load(f)
    with open(input_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    prefixes = mapping.get("prefixes", {})
    triples = []

    for m in mapping.get("mappings", []):
        jsonpath = m["logicalSource"]["jsonpath"]
        items = data.get(jsonpath, [])
        subject_tmpl = m["subject"]
        for it in items:
            def repl(mo):
                key = mo.group(1)
                return str(it.get(key, ""))
            subj_str = re.sub(r'\{([^}]+)\}', lambda mo: repl(mo), subject_tmpl)
            subj_nt = as_iri(subj_str, prefixes)

            for po in m.get("po", []):
                t = materialize_triple(subj_nt, po["p"], po["o"], it, prefixes)
                if t:
                    triples.append(t)

    triples_sorted = sorted(set(triples))
    with open(output_path, "w", encoding="utf-8") as f:
        for t in triples_sorted:
            f.write(t + "\n")

if __name__ == "__main__":
    if len(sys.argv) != 4:
        print("Usage: python json2rdf.py input.json mapping.json output.nt")
        sys.exit(1)
    run_mapper(sys.argv[1], sys.argv[2], sys.argv[3])
    print(f"RDF generated -> {sys.argv[3]}")
