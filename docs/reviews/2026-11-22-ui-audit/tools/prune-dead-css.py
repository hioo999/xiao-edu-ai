#!/usr/bin/env python3
"""按「死 class 白名单」修剪 globals.css。

判定粒度是选择器列表里的单项：
  - 项内所有 class 都在死名单 → 该项死
  - 项内无 class（纯元素选择器，如 h1 / table）→ 保留
  - 项内至少一个 class 未列死 → 保留
整条列表全死才删整条规则，否则只摘掉死的项。

用法：python3 prune-dead-css.py --dry
      python3 prune-dead-css.py --apply
"""
import json
import re
import sys

CSS = "apps/web/app/globals.css"
DEAD = "/tmp/dead-high.json"


def strip_comments_keep(src):
    """去注释但保留长度（用空格填充），保证 offset 不变。"""
    out = list(src)
    i, n = 0, len(src)
    while i < n:
        if src[i] == "/" and i + 1 < n and src[i + 1] == "*":
            j = src.find("*/", i + 2)
            j = n if j < 0 else j + 2
            for k in range(i, j):
                if out[k] != "\n":
                    out[k] = " "
            i = j
            continue
        i += 1
    return "".join(out)


def parse_rules(css):
    rules = []
    stack = []
    i, n = 0, len(css)
    buf = 0
    while i < n:
        c = css[i]
        if c == "{":
            header = css[buf:i]
            if header.strip().startswith("@"):
                stack.append(header.strip())
                i += 1
                buf = i
                continue
            depth, j = 1, i + 1
            while j < n and depth:
                if css[j] == "{":
                    depth += 1
                elif css[j] == "}":
                    depth -= 1
                j += 1
            rules.append({"hstart": buf, "hend": i, "end": j, "sel": header, "ctx": " ".join(stack)})
            i = j
            buf = i
            continue
        if c == "}":
            if stack:
                stack.pop()
            i += 1
            buf = i
            continue
        i += 1
    return rules


def split_items(sel):
    """按顶层逗号拆分选择器列表，返回 [(start, end)] 相对偏移。"""
    items = []
    depth = 0
    start = 0
    for i, ch in enumerate(sel):
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        elif ch == "," and depth == 0:
            items.append((start, i))
            start = i + 1
    items.append((start, len(sel)))
    return items


def classes_of(item):
    # 排除 :not(...) 里的内容？保守起见全部计入
    return re.findall(r"\.([a-zA-Z_][\w-]*)", item)


STATE_RE = re.compile(r"^(is|has|can)-")


def item_is_dead(item, dead):
    """判定单个选择器项是否已死。

    状态类（.is-selected 等）不能单独当宿主：.dead-host.is-active 的宿主死了，
    这条规则跟着死。但只有状态类、没有宿主的选择器（.is-active）不动，
    它可能挂在任何活元素上。
    """
    cls = classes_of(item)
    if not cls:
        return False  # 纯元素选择器，保留
    normal = [c for c in cls if not STATE_RE.match(c)]
    if normal:
        return all(c in dead for c in normal)
    return all(c in dead for c in cls)


def main():
    dead = set(json.load(open(DEAD)))
    raw = open(CSS, encoding="utf-8").read()
    masked = strip_comments_keep(raw)
    rules = parse_rules(masked)
    print(f"解析 {len(rules)} 条规则，死 class {len(dead)} 个")

    edits = []      # (start, end, newtext)
    n_full, n_trim, saved = 0, 0, 0
    for r in rules:
        sel = r["sel"]
        items = split_items(sel)
        keep, drop = [], []
        for s, e in items:
            item = sel[s:e]
            cls = classes_of(item)
            stripped = item.strip()
            if not stripped:
                continue
            if item_is_dead(item, dead):
                drop.append((s, e, stripped))
            else:
                keep.append((s, e, stripped))
        if not drop:
            continue
        if not keep:
            edits.append((r["hstart"], r["end"], ""))
            n_full += 1
            saved += r["end"] - r["hstart"]
        else:
            new_sel = ",".join(k[2] for k in keep)
            # 保留原 header 的前导空白
            lead = re.match(r"\s*", sel).group(0)
            edits.append((r["hstart"], r["hend"], lead + new_sel))
            n_trim += 1
            saved += r["hend"] - r["hstart"] - len(lead + new_sel)

    print(f"整条删除 {n_full} 条，修剪选择器 {n_trim} 条，预计省 {saved} 字符")

    if "--apply" not in sys.argv:
        # 抽样展示
        for st, en, new in edits[:8]:
            old = raw[st:en]
            print(f"\n  [{ 'DROP' if not new else 'TRIM'}] {old.strip()[:90]}")
            if new:
                print(f"        → {new.strip()[:90]}")
        return

    out = raw
    for st, en, new in sorted(edits, key=lambda x: -x[0]):
        out = out[:st] + new + out[en:]
    open(CSS, "w", encoding="utf-8").write(out)
    print(f"写入完成：{len(raw)} → {len(out)} 字符（-{len(raw)-len(out)}）")
    json.dump({"full": n_full, "trim": n_trim, "saved": len(raw) - len(out)},
              open("docs/reviews/2026-11-22-ui-audit/tools/prune-result.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
