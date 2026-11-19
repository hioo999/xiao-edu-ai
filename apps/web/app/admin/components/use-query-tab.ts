"use client";

import { useEffect, useRef } from "react";
import { useSearchParams } from "next/navigation";

/**
 * 后台外壳常驻布局后，同路径只改 query 的跳转不再整页刷新。
 * 原先「挂载时读一次 window.location.search」的写法会失效，这里统一改成
 * 订阅 searchParams：参数一变就重新同步，不依赖页面重新挂载。
 */
export function useQueryValue(name: string): string | null {
  const searchParams = useSearchParams();
  return searchParams?.get(name) ?? null;
}

/**
 * 把 ?tab= 同步到本地选中态，只接受白名单里的值；参数消失时回落到默认 tab。
 *
 * 两个必须注意的点（都踩过）：
 * 1. **不要用数组引用当依赖**。调用方普遍写成 `useTabFromQuery(["a","b"], setTab, "a")`，
 *    数组字面量每次渲染都是新引用，effect 会跟着每次渲染重跑，把页面里
 *    程序设置的 tab（比如「一门课都没有时自动落到课程管理」）立刻顶回兜底值。
 *    这里改用 join 出来的字符串做依赖。
 * 2. **首次挂载才应用兜底值**。用户手动切 tab 之后，URL 里本来就没有 ?tab=，
 *    每次渲染都重新 apply(fallback) 会把点击结果抹掉。
 */
export function useTabFromQuery<T extends string>(
  allowed: readonly T[],
  apply: (tab: T) => void,
  fallback: T,
): void {
  const requested = useQueryValue("tab");
  const allowedKey = allowed.join(",");
  // apply 通常是 setState，本身稳定；用 ref 兜一层，防止调用方传内联函数时抖动。
  const applyRef = useRef(apply);
  applyRef.current = apply;

  useEffect(() => {
    const list = allowedKey ? allowedKey.split(",") : [];
    applyRef.current(requested && list.includes(requested) ? requested as T : fallback);
  }, [allowedKey, fallback, requested]);
}
