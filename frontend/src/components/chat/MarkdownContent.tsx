"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkBreaks from "remark-breaks";
import { normalizeMarkdown, withDownloadTokens } from "@/lib/markdown";

interface Props {
  content: string;
  streaming?: boolean;
}

export default function MarkdownContent({ content, streaming = false }: Props) {
  if (!content.trim()) {
    if (!streaming) return null;
    return (
      <div className="flex items-center gap-1.5 py-1">
        <span className="typing-dot w-2 h-2 bg-blue-500 rounded-full inline-block animate-bounce [animation-delay:0ms]" />
        <span className="typing-dot w-2 h-2 bg-blue-500 rounded-full inline-block animate-bounce [animation-delay:150ms]" />
        <span className="typing-dot w-2 h-2 bg-blue-500 rounded-full inline-block animate-bounce [animation-delay:300ms]" />
      </div>
    );
  }

  const rendered = withDownloadTokens(normalizeMarkdown(content));

  return (
    <div className="text-sm markdown-body">
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkBreaks]}
        components={{
          a: ({ node: _node, ...props }) => (
            <a
              {...props}
              target="_blank"
              rel="noreferrer"
              className="text-blue-600 underline break-all"
            />
          ),
          img: ({ node: _node, ...props }) => (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              {...props}
              alt={props.alt || "生成图片"}
              className="my-3 max-w-full rounded-lg border border-gray-200 shadow-sm"
            />
          ),
          table: ({ node: _node, ...props }) => (
            <div className="my-3 overflow-x-auto">
              <table {...props} />
            </div>
          ),
        }}
      >
        {rendered}
      </ReactMarkdown>
      {streaming && <span className="streaming-cursor" aria-hidden="true" />}
    </div>
  );
}
