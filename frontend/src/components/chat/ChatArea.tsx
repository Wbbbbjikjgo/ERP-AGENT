"use client";

import { useState } from "react";
import { ChatMessage, InterruptData, TodoItem } from "@/lib/types";
import MessageList from "./MessageList";
import WelcomeScreen from "./WelcomeScreen";
import InputBar from "./InputBar";
import ThinkingIndicator from "./ThinkingIndicator";
import TodoListPanel from "./TodoListPanel";
import HarnessPhaseBar from "./HarnessPhaseBar";
import InterruptBanner from "@/components/interrupt/InterruptBanner";
import UserMenu from "@/components/auth/UserMenu";

interface Props {
  messages: ChatMessage[];
  streaming: boolean;
  thinking: boolean;
  interrupted: boolean;
  interruptData: InterruptData | null;
  todoItems: TodoItem[];
  todoVisible: boolean;
  pendingQueue: string[];
  phase: string;
  phaseLabel: string;
  onSend: (msg: string) => void;
  onSupplement: (text: string) => void;
  onApprove: () => void;
  onReject: () => void;
  onStop: () => void;
}

export default function ChatArea({
  messages,
  streaming,
  thinking,
  interrupted,
  interruptData,
  todoItems,
  todoVisible,
  pendingQueue,
  phase,
  phaseLabel,
  onSend,
  onSupplement,
  onApprove,
  onReject,
  onStop,
}: Props) {
  const [showProcess, setShowProcess] = useState(false);
  const hasMessages = messages.length > 0;

  return (
    <main className="flex-1 flex flex-col h-screen bg-gray-50/50 min-w-0">
      {/* 顶部工具栏（默认只展示结果，执行过程按需展开） */}
      <div className="flex items-center justify-between px-6 py-2 border-b border-gray-100 bg-white/80 backdrop-blur-sm">
        <span className="text-xs text-gray-400">DeepAgent 智能助手</span>
        <div className="flex items-center gap-3">
          <button
            onClick={() => setShowProcess((v) => !v)}
            className={`rounded-md px-2 py-1 text-[11px] transition-colors ${
              showProcess
                ? "bg-blue-50 text-blue-600"
                : "text-gray-500 hover:bg-gray-100"
            }`}
          >
            {showProcess ? "隐藏执行过程" : "查看执行过程"}
          </button>
          <UserMenu />
        </div>
      </div>

      {/* 任务计划：默认隐藏，点击“查看执行过程”才展示 */}
      <TodoListPanel items={todoItems} visible={todoVisible && showProcess} />

      {/* 阶段指示器：默认隐藏 */}
      <HarnessPhaseBar
        phase={phase}
        phaseLabel={phaseLabel}
        visible={showProcess && (streaming || phase === "done")}
      />

      {/* 消息区域 / 欢迎页 */}
      {hasMessages ? (
        <MessageList messages={messages} streaming={streaming} />
      ) : (
        <WelcomeScreen onPromptClick={onSend} />
      )}

      {/* 深度思考动画 */}
      {thinking && <ThinkingIndicator visible={thinking} />}

      {/* 中断交互区 */}
      {interrupted && interruptData && (
        <InterruptBanner
          key={JSON.stringify(interruptData)}
          data={interruptData}
          onSupplement={onSupplement}
          onApprove={onApprove}
          onReject={onReject}
        />
      )}

      {/* 输入区 */}
      <InputBar
        onSend={onSend}
        disabled={streaming}
        streaming={streaming}
        onStop={onStop}
        queued={pendingQueue.length}
      />
    </main>
  );
}
