"use client";

import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkBreaks from "remark-breaks";
import { Bot, User } from "lucide-react";
import { ChatMessage } from "@/lib/types";
import ToolCallDisplay from "./ToolCallDisplay";
import StreamingText from "./StreamingText";
import { normalizeMarkdown, withDownloadTokens } from "@/lib/markdown";

interface Props {
  message: ChatMessage;
  isStreaming?: boolean;
}

export default function MessageBubble({ message, isStreaming }: Props) {
  const isUser = message.role === "user";
  const hasToolCalls = Boolean(message.toolCalls && message.toolCalls.length > 0);
  const renderedContent = isUser
    ? message.content
    : withDownloadTokens(normalizeMarkdown(message.content));

  return (
    <div
      className={`flex gap-3 animate-fade-in ${isUser ? "justify-end" : "justify-start"}`}
    >
      {!isUser && (
        <div className="w-8 h-8 rounded-full bg-blue-100 flex items-center justify-center shrink-0 mt-1">
          <Bot size={16} className="text-blue-600" />
        </div>
      )}

      <div
        className={`max-w-[75%] rounded-2xl px-4 py-3 ${
          isUser
            ? "bg-[#2563EB] text-white rounded-br-md"
            : "bg-white border border-gray-200 text-gray-800 rounded-bl-md shadow-sm"
        }`}
      >
        {/* 工具调用：默认折叠，点击“执行详情”才展开 */}
        {!isUser && hasToolCalls && (
          <details className="mb-2 rounded-lg border border-gray-100 bg-gray-50/60 px-2.5 py-1.5">
            <summary className="cursor-pointer select-none text-[11px] text-gray-500">
              执行详情（{message.toolCalls!.length} 个工具）
            </summary>
            <div className="mt-1.5 space-y-1">
              {message.toolCalls!.map((tc) => (
                <ToolCallDisplay key={tc.id} toolCall={tc} />
              ))}
            </div>
          </details>
        )}

        {/* 消息内容：统一使用 Markdown 渲染（支持表格） */}
        {isUser ? (
          <p className="text-sm whitespace-pre-wrap">{message.content}</p>
        ) : isStreaming && !message.content ? (
          <StreamingText text="" />
        ) : isStreaming ? (
          <div className="text-sm markdown-body">
            <StreamingText text={message.content} />
          </div>
        ) : (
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
              {renderedContent}
            </ReactMarkdown>
          </div>
        )}

        {/* 来源标识 */}
        {!isUser && message.source && message.source !== "main" && (
          <div className="mt-2 pt-1.5 border-t border-gray-100">
            <span className="text-[10px] text-gray-400">
              来自: {message.source === "analyst" ? "采购分析专家" : "采购订单专家"}
            </span>
          </div>
        )}
      </div>

      {isUser && (
        <div className="w-8 h-8 rounded-full bg-gray-200 flex items-center justify-center shrink-0 mt-1">
          <User size={16} className="text-gray-600" />
        </div>
      )}
    </div>
  );
}
