"use client";

import { useEffect } from "react";

import { installSessionExpiryWatcher } from "../../src/session-expiry";

// 纯副作用组件：挂一次全局 401 监听，不渲染任何界面。
export function SessionExpiryWatcher() {
  useEffect(() => installSessionExpiryWatcher(), []);
  return null;
}
