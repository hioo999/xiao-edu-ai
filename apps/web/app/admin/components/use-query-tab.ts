"use client";

import { useEffect } from "react";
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

/** 把 ?tab= 同步到本地选中态，只接受白名单里的值；参数消失时回落到默认 tab。 */
export function useTabFromQuery<T extends string>(
  allowed: readonly T[],
  apply: (tab: T) => void,
  fallback: T,
): void {
  const requested = useQueryValue("tab");
  useEffect(() => {
    if (requested && (allowed as readonly string[]).includes(requested)) {
      apply(requested as T);
      return;
    }
    // 从带 ?tab= 的地址点侧栏回到干净 URL 时，不能把上一次的 tab 留在页面上。
    apply(fallback);
  }, [allowed, apply, fallback, requested]);
}
