"use client";

import { ShieldCheck, Check, X } from "lucide-react";
import { InterruptData } from "@/lib/types";

interface Props {
  data: InterruptData;
  onApprove: () => void;
  onReject: () => void;
}

const ORDER_LABELS: Record<string, string> = {
  orderNumber: "订单编号",
  supplierId: "供应商 ID",
  totalAmount: "总金额",
  status: "订单状态",
  expectedDeliveryDate: "期望到货日期",
  warehouseLocation: "收货仓库",
  remark: "备注",
  orderDetail: "订单明细",
};

function normalizeOrder(raw: unknown): Record<string, unknown> {
  if (!raw || typeof raw !== "object") return {};
  const obj = raw as Record<string, unknown>;
  if (typeof obj.order_data === "string") {
    try {
      return JSON.parse(obj.order_data) as Record<string, unknown>;
    } catch {
      return obj;
    }
  }
  return obj;
}

export default function ApprovalCard({ data, onApprove, onReject }: Props) {
  const orderData = normalizeOrder(data.order_data || data.tool_args);
  const detail = Array.isArray(orderData.orderDetail)
    ? (orderData.orderDetail as Record<string, unknown>[])
    : [];

  return (
    <div className="mx-6 mb-3 animate-fade-in">
      <div className="max-w-3xl mx-auto border border-blue-200 bg-blue-50 rounded-xl p-4">
        <div className="flex items-center gap-2 mb-3">
          <ShieldCheck size={16} className="text-blue-600" />
          <span className="text-sm font-medium text-blue-800">
            订单审批确认
          </span>
        </div>

        <p className="text-xs text-blue-700 mb-3">
          以下操作需要您的审批确认：
          {data.tool_name && <span className="font-medium"> {data.tool_name}</span>}
        </p>

        {Object.keys(orderData).length > 0 && (
          <div className="mb-4 p-3 bg-white/70 rounded-lg border border-blue-100">
            <table className="w-full text-xs">
              <tbody>
                {Object.entries(orderData)
                  .filter(([key]) => key !== "orderDetail")
                  .map(([key, value]) => (
                    <tr key={key} className="border-b border-blue-50 last:border-0">
                      <td className="py-1.5 pr-3 text-gray-500 font-medium whitespace-nowrap">
                        {ORDER_LABELS[key] || key}
                      </td>
                      <td className="py-1.5 text-gray-800 break-all">
                        {typeof value === "object"
                          ? JSON.stringify(value, null, 2)
                          : String(value)}
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>

            {detail.length > 0 && (
              <div className="mt-3">
                <p className="mb-1 text-[11px] font-medium text-gray-500">订单明细</p>
                <div className="overflow-x-auto">
                  <table className="w-full text-xs border border-blue-100">
                    <thead className="bg-blue-50/70">
                      <tr>
                        <th className="px-2 py-1 text-left text-gray-500">零部件 ID</th>
                        <th className="px-2 py-1 text-left text-gray-500">数量</th>
                        <th className="px-2 py-1 text-left text-gray-500">单价</th>
                        <th className="px-2 py-1 text-left text-gray-500">仓库</th>
                      </tr>
                    </thead>
                    <tbody>
                      {detail.map((d, idx) => (
                        <tr key={idx} className="border-t border-blue-50">
                          <td className="px-2 py-1">{String(d.partId ?? "-")}</td>
                          <td className="px-2 py-1">{String(d.quantity ?? "-")}</td>
                          <td className="px-2 py-1">{String(d.unitPrice ?? "-")}</td>
                          <td className="px-2 py-1">
                            {String(d.warehouseLocation ?? orderData.warehouseLocation ?? "-")}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        )}

        <div className="flex gap-3">
          <button
            onClick={onApprove}
            className="flex items-center gap-1.5 px-4 py-2 bg-green-600 hover:bg-green-700 text-white text-sm font-medium rounded-lg transition-colors"
          >
            <Check size={14} />
            批准执行
          </button>
          <button
            onClick={onReject}
            className="flex items-center gap-1.5 px-4 py-2 bg-red-500 hover:bg-red-600 text-white text-sm font-medium rounded-lg transition-colors"
          >
            <X size={14} />
            拒绝
          </button>
        </div>
      </div>
    </div>
  );
}
