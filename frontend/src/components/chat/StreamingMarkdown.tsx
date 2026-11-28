"use client";

import { useTypewriter } from "@/hooks/useTypewriter";
import MarkdownContent from "./MarkdownContent";

export default function StreamingMarkdown({ text }: { text: string }) {
  const { displayedText } = useTypewriter(text);
  return <MarkdownContent content={displayedText} streaming />;
}
