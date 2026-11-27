import { SSEEvent } from "./types";

/**
 * SSE 流解析器
 *
 * 生产修复点：
 * - `event:` / `data:` 状态跨 chunk 保留（网络分片可能把两个字段拆开）
 * - 支持 `\r\n` / `\r`
 * - `flush()` 在流结束时吐出最后一个未以空行结尾的事件（如 done）
 */
export class SSEParser {
  private buffer: string = "";
  private currentEvent: string = "";
  private currentData: string = "";

  parse(chunk: string): SSEEvent[] {
    const events: SSEEvent[] = [];
    this.buffer += chunk.replace(/\r\n/g, "\n").replace(/\r/g, "\n");

    let index = this.buffer.indexOf("\n");
    while (index !== -1) {
      const line = this.buffer.slice(0, index);
      this.buffer = this.buffer.slice(index + 1);
      this.handleLine(line, events);
      index = this.buffer.indexOf("\n");
    }

    return events;
  }

  /** 流结束时调用，处理最后一个没有空行结尾的事件。 */
  flush(): SSEEvent[] {
    const events: SSEEvent[] = [];
    if (this.buffer) {
      this.handleLine(this.buffer, events);
      this.buffer = "";
    }
    this.emitPending(events);
    return events;
  }

  reset(): void {
    this.buffer = "";
    this.currentEvent = "";
    this.currentData = "";
  }

  private handleLine(line: string, events: SSEEvent[]): void {
    if (line === "") {
      this.emitPending(events);
      return;
    }
    if (line.startsWith("event:")) {
      this.currentEvent = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      const value = line.slice(5).trim();
      this.currentData = this.currentData ? `${this.currentData}\n${value}` : value;
    }
  }

  private emitPending(events: SSEEvent[]): void {
    if (!this.currentEvent) {
      this.currentData = "";
      return;
    }
    const type = this.currentEvent;
    const data = this.currentData;
    this.currentEvent = "";
    this.currentData = "";
    if (!data) return;

    try {
      const parsed = JSON.parse(data);
      events.push({ type, ...parsed } as SSEEvent);
    } catch {
      if (type === "token") {
        events.push({ type: "token", content: data, source: "main" });
      }
    }
  }
}
