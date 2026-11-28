"use client";

import { useMemo, useState } from "react";
import { AlertCircle, Check, Send } from "lucide-react";
import { InterruptData } from "@/lib/types";

interface FieldMeta {
  label: string;
  type?: "text" | "number" | "date";
  placeholder?: string;
  confirm?: boolean;
}

const FIELD_META: Record<string, FieldMeta> = {
  orderNumber: { label: "订单编号", placeholder: "如 PO20261125001" },
  supplierId: { label: "供应商 ID", type: "number", placeholder: "如 1" },
  expectedDeliveryDate: { label: "期望到货日期", type: "date" },
  warehouseLocation: { label: "收货仓库", placeholder: "如 A区-1号库 / WH-A-01-05" },
  partId: { label: "零部件 ID", type: "number", placeholder: "如 5" },
  quantity: { label: "数量", type: "number", placeholder: "如 100" },
  unitPrice: { label: "单价（元）", type: "number", placeholder: "如 25.5" },
  supplier_part_mismatch_confirm: {
    label: "我已知悉：供应商与物料主数据不一致的风险",
    confirm: true,
  },
  unitPrice_anomaly_confirm: {
    label: "我已知悉：单价与主数据差异异常的风险",
    confirm: true,
  },
};

const DETAIL_KEYS = ["partId", "quantity", "unitPrice"];

function labelFor(field: string): string {
  if (field.startsWith("orderDetail")) return "订单明细（至少填写一条）";
  return FIELD_META[field]?.label || field;
}

interface Props {
  data: InterruptData;
  onSubmit: (supplement: string) => void;
}

export default function SupplementForm({ data, onSubmit }: Props) {
  const missing = data.missing_fields || [];
  const extracted = (data.extracted_data || {}) as Record<string, unknown>;
  const existingDetail =
    Array.isArray(extracted.orderDetail) && extracted.orderDetail[0]
      ? (extracted.orderDetail[0] as Record<string, unknown>)
      : {};

  // 需要渲染的字段（缺失字段 + orderDetail 拆分出的三项）
  const fields = useMemo(() => {
    const set = new Set<string>(
      missing.filter((f) => !f.startsWith("orderDetail"))
    );
    if (missing.some((f) => f.startsWith("orderDetail"))) {
      DETAIL_KEYS.forEach((k) => set.add(k));
    }
    return Array.from(set);
  }, [missing]);

  const initialValues = useMemo(() => {
    const values: Record<string, string> = {};
    for (const field of fields) {
      const source =
        DETAIL_KEYS.includes(field) ? existingDetail[field] : extracted[field];
      values[field] =
        source === undefined || source === null ? "" : String(source);
    }
    return values;
  }, [fields, existingDetail, extracted]);

  const [values, setValues] = useState<Record<string, string>>(initialValues);
  const [error, setError] = useState("");

  const setValue = (field: string, value: string) => {
    setValues((prev) => ({ ...prev, [field]: value }));
  };

  const handleSubmit = () => {
    setError("");
    const confirmFields = fields.filter((f) => FIELD_META[f]?.confirm);
    for (const f of confirmFields) {
      if (values[f] !== "true") {
        setError(`请先勾选确认：${FIELD_META[f].label}`);
        return;
      }
    }

    for (const field of fields) {
      if (FIELD_META[field]?.confirm) continue;
      if (!values[field]?.trim()) {
        setError(`请填写：${labelFor(field)}`);
        return;
      }
    }

    const payload: Record<string, unknown> = {};
    const detail: Record<string, unknown> = { ...existingDetail };

    for (const field of fields) {
      const value = values[field]?.trim();
      const meta = FIELD_META[field];

      if (meta?.confirm) {
        payload[field] = value === "true";
      } else if (DETAIL_KEYS.includes(field)) {
        if (value) detail[field] = Number(value);
      } else if (field.startsWith("orderDetail")) {
        // 忽略占位字段，使用 DETAIL_KEYS 组装
        continue;
      } else if (meta?.type === "number") {
        payload[field] = Number(value);
      } else {
        payload[field] = value;
      }
    }

    if (Object.keys(detail).length > 0) {
      payload.orderDetail = [detail];
    }

    onSubmit(JSON.stringify(payload));
    setValues(initialValues);
  };

  return (
    <div className="mx-6 mb-3 animate-fade-in">
      <div className="max-w-3xl mx-auto border border-amber-200 bg-amber-50 rounded-xl p-4">
        <div className="flex items-center gap-2 mb-3">
          <AlertCircle size={16} className="text-amber-600" />
          <span className="text-sm font-medium text-amber-800">
            请补充/确认订单信息
          </span>
        </div>

        <p className="text-xs text-amber-700 mb-2">
          请补充或确认以下信息（中文字段），提交后系统会继续校验并进入审批。
        </p>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 mb-3">
          {fields.map((field) => {
            const meta = FIELD_META[field];
            if (meta?.confirm) {
              return (
                <label
                  key={field}
                  className="sm:col-span-2 flex items-center gap-2 rounded-lg border border-amber-200 bg-white px-3 py-2 text-xs text-gray-700"
                >
                  <input
                    type="checkbox"
                    checked={values[field] === "true"}
                    onChange={(e) =>
                      setValue(field, e.target.checked ? "true" : "false")
                    }
                    className="h-4 w-4 accent-amber-600"
                  />
                  {meta.label}
                </label>
              );
            }

            return (
              <label key={field} className="block text-xs text-gray-600">
                {labelFor(field)}
                <input
                  type={meta?.type || "text"}
                  value={values[field] || ""}
                  onChange={(e) => setValue(field, e.target.value)}
                  placeholder={meta?.placeholder}
                  className="mt-1 w-full rounded-lg border border-amber-200 bg-white px-3 py-2 text-sm text-gray-800 focus:outline-none focus:ring-2 focus:ring-amber-400/30"
                />
              </label>
            );
          })}
        </div>

        {error && <p className="mb-2 text-xs text-red-600">{error}</p>}

        <div className="flex items-center gap-2">
          <button
            onClick={handleSubmit}
            className="flex items-center gap-1.5 rounded-lg bg-amber-600 px-3 py-2 text-sm text-white hover:bg-amber-700"
          >
            <Send size={14} />
            提交补充
          </button>
          <span className="flex items-center gap-1 text-[11px] text-amber-600">
            <Check size={12} />
            提交后系统会继续校验并进入审批
          </span>
        </div>
      </div>
    </div>
  );
}
