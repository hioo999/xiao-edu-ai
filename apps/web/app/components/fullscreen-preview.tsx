"use client";

import { useCallback, useEffect, useRef, useState } from "react";

/**
 * Fullscreen state for a single preview container.
 *
 * The Fullscreen API is applied to the container element that wraps the
 * iframe / img / video (never to the iframe's own document), so games,
 * pictures and videos share one predictable in-page toggle. Browsers that
 * lack the API, or reject the promise, simply keep the inline preview.
 */
export function useFullscreenPreview<T extends HTMLElement = HTMLDivElement>() {
  const containerRef = useRef<T | null>(null);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [supported, setSupported] = useState(false);

  useEffect(() => {
    setSupported(
      typeof document !== "undefined" &&
        typeof document.exitFullscreen === "function" &&
        typeof HTMLElement.prototype.requestFullscreen === "function",
    );
    const sync = () => {
      setIsFullscreen(document.fullscreenElement === containerRef.current);
    };
    document.addEventListener("fullscreenchange", sync);
    document.addEventListener("webkitfullscreenchange", sync);
    return () => {
      document.removeEventListener("fullscreenchange", sync);
      document.removeEventListener("webkitfullscreenchange", sync);
    };
  }, []);

  const toggle = useCallback(() => {
    const container = containerRef.current;
    if (!container) return;
    try {
      if (document.fullscreenElement) {
        void Promise.resolve(document.exitFullscreen()).catch(() => {});
        return;
      }
      if (typeof container.requestFullscreen === "function") {
        void Promise.resolve(container.requestFullscreen()).catch(() => {});
      }
    } catch {
      // Fullscreen is a progressive enhancement: keep the inline preview.
    }
  }, []);

  return { containerRef, isFullscreen, supported, toggle };
}

interface FullscreenButtonProps {
  /** Text shown when the preview is inline, e.g. 全屏玩 / 全屏查看. */
  label: string;
  isFullscreen: boolean;
  onClick: () => void;
  /** Page-specific class so the button matches that page's preview bar. */
  className: string;
}

/** Accessible toggle kept inside the fullscreen container so it stays clickable. */
export function FullscreenButton({ label, isFullscreen, onClick, className }: FullscreenButtonProps) {
  return (
    <button
      type="button"
      className={className}
      onClick={onClick}
      aria-pressed={isFullscreen}
      title={isFullscreen ? "退出全屏" : label}
    >
      {isFullscreen ? "退出全屏" : label}
    </button>
  );
}
