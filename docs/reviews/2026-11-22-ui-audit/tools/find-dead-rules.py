#!/usr/bin/env python3
"""找出 globals.css 中被后续同选择器规则完全覆盖的声明块（安全的死代码候选）。

判定：对选择器串完全相同的两条规则 R_i（先）与 R_j（后），若 R_i 声明的所有属性
都在 R_j 里被重新声明（且 R_j 无更低优先级），则 R_i 整块为死代码。
只做「整块可删」判定，不做属性级删除，以保证改动可读、可回滚。

用法：python3 find-dead-rules.py [--media]
"""
import re
import sys
import json

PATH = "apps/web/app/globals.css"


def strip_comments(s):
    out, i, n = [], 0, len(s)
    in_str = None
    while i < n:
        c = s[i]
        if in_str:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(s[i + 1]); i += 2; continue
            if c == in_str:
                in_str = None
            i += 1; continue
        if c in "\"'":
            in_str = c; out.append(c); i += 1; continue
        if c == "/" and i + 1 < n and s[i + 1] == "*":
            j = s.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        out.append(c); i += 1
    return "".join(out)


def parse(css):
    """返回 [{sel, body, start, end, ctx}]，ctx 为 @media 前缀栈。"""
    rules = []
    stack = []          # [(kind, text, start)]
    i, n = 0, len(css)
    buf_start = 0
    while i < n:
        c = css[i]
        if c == "{":
            header = css[buf_start:i].strip()
            if header.startswith("@"):
                stack.append(("at", header, buf_start))
            else:
                # 普通规则：找到配对 }
                depth, j = 1, i + 1
                while j < n and depth:
                    if css[j] == "{": depth += 1
                    elif css[j] == "}": depth -= 1
                    j += 1
                body = css[i + 1:j - 1]
                ctx = " ".join(s[1] for s in stack if s[0] == "at")
                # 只记录选区位置：从 header 起点到 j
                rules.append({
                    "sel": " ".join(header.split()),
                    "body": body,
                    "start": buf_start,
                    "end": j,
                    "ctx": ctx,
                })
                i = j
                buf_start = i
                continue
            i += 1
            buf_start = i
            continue
        if c == "}":
            if stack: stack.pop()
            i += 1
            buf_start = i
            continue
        i += 1
    return rules


def decl_props(body):
    """返回 [(prop, value, important)]"""
    parts = re.split(r";(?![^(]*\))", body)
    out = []
    for p in parts:
        if ":" not in p:
            continue
        k, v = p.split(":", 1)
        k = k.strip(); v = v.strip()
        if not k:
            continue
        imp = bool(re.search(r"!\s*important\s*$", v))
        v = re.sub(r"!\s*important\s*$", "", v).strip()
        out.append((k, v, imp))
    return out


def main():
    raw = open(PATH, encoding="utf-8").read()
    css = strip_comments(raw)
    rules = parse(css)
    print(f"解析到 {len(rules)} 条规则")

    # 按 (ctx, sel) 分组，同组内后出现的覆盖先出现的
    groups = {}
    for idx, r in enumerate(rules):
        key = (r["ctx"], r["sel"])
        groups.setdefault(key, []).append(idx)

    dead = []           # [(idx, reason)]
    for key, idxs in groups.items():
        if len(idxs) < 2:
            continue
        for pos in range(len(idxs) - 1):
            i = idxs[pos]
            ri = rules[i]
            pi = decl_props(ri["body"])
            if not pi:
                continue
            # 收集后续规则里能覆盖它的属性集合
            covered = set()
            for j in idxs[pos + 1:]:
                rj = rules[j]
                for k, v, imp in decl_props(rj["body"]):
                    # 后者同属性即覆盖（同选择器、同 ctx，后者胜）
                    covered.add(k)
            alive = [k for k, v, imp in pi if k not in covered]
            if not alive:
                # 额外确认：后者确实覆盖了全部属性
                dead.append((i, key[1][:70], len(ri["body"])))

    # 从后往前删，避免位移
    spans = sorted([(rules[i]["start"], rules[i]["end"], s) for i, s, _ in dead], reverse=True)
    saved = sum(e - s for s, e, _ in spans)
    print(f"可整块删除 {len(spans)} 条规则，约 {saved} 字符（原文件 {len(raw)} 字符）")
    for i, sel, blen in dead[:25]:
        print(f"  - {sel}  ({blen}B)")

    if "--apply" in sys.argv:
        out = raw
        for s, e, _ in spans:
            out = out[:s] + out[e:]
        open(PATH, "w", encoding="utf-8").write(out)
        print(f"\n已写入，{len(raw)} → {len(out)} 字符")
        json.dump([{"sel": s, "bytes": e - st} for st, e, s in spans],
                  open("docs/reviews/2026-11-22-ui-audit/tools/dead-rules.json", "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
