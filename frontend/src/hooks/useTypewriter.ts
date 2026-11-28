"use client";

import { useEffect, useRef, useState } from "react";

/**
 * 打字机效果：按帧追赶目标文本，并限制重绘频率，避免 Markdown 每帧重解析。
 */
export function useTypewriter(text: string, speed = 2) {
  const [displayedCount, setDisplayedCount] = useState(0);
  const countRef = useRef(0);
  const targetRef = useRef(0);
  const rafRef = useRef<number>(0);
  const lastPaintRef = useRef(0);
  const runningRef = useRef(false);

  targetRef.current = text.length;

  useEffect(() => {
    if (runningRef.current) return;
    runningRef.current = true;

    const animate = (now: number) => {
      const target = targetRef.current;
      const current = countRef.current;

      if (current < target) {
        const gap = target - current;
        const increment =
          gap > 80 ? speed * 4 : gap > 40 ? speed * 3 : gap > 15 ? speed * 2 : speed;
        countRef.current = Math.min(current + increment, target);

        if (now - lastPaintRef.current > 33 || countRef.current >= target) {
          lastPaintRef.current = now;
          setDisplayedCount(countRef.current);
        }
      }

      rafRef.current = requestAnimationFrame(animate);
    };

    rafRef.current = requestAnimationFrame(animate);

    return () => {
      runningRef.current = false;
      if (rafRef.current) {
        cancelAnimationFrame(rafRef.current);
        rafRef.current = 0;
      }
    };
  }, [speed]);

  useEffect(() => {
    if (text.length === 0) {
      countRef.current = 0;
      setDisplayedCount(0);
    } else if (text.length < countRef.current) {
      countRef.current = text.length;
      setDisplayedCount(text.length);
    }
  }, [text]);

  return {
    displayedText: text.slice(0, Math.min(displayedCount, text.length)),
    isComplete: displayedCount >= text.length,
  };
}
