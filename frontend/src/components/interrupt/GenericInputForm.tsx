"use client";

import { useMemo, useState } from "react";
import { Check, ClipboardList, Send } from "lucide-react";
import { InputFieldSpec, InterruptData } from "@/lib/types";

interface Props {
  data: InterruptData;
  onSubmit: (supplement: string) => void;
}

const FALLBACK_FIELDS: InputFieldSpec[] = [
  {
    key: "input",
    label: "请补充信息",
    type: "textarea",
    required: true,
    placeholder: "请输入后提交",
  },
];

export default function GenericInputForm({ data, onSubmit }: Props) {
  const fields = useMemo(
    () => (data.fields && data.fields.length > 0 ? data.fields : FALLBACK_FIELDS),
    [data.fields]
  );

  const initialValues = useMemo(() => {
    const values: Record<string, string> = {};
    for (const field of fields) {
      values[field.key] = field.defaultValue ? String(field.defaultValue) : "";
    }
    return values;
  }, [fields]);

  const [values, setValues] = useState<Record<string, string>>(initialValues);
  const [error, setError] = useState("");

  const setValue = (key: string, value: string) => {
    setValues((prev) => ({ ...prev, [key]: value }));
  };

  const handleSubmit = () => {
    setError("");

    for (const field of fields) {
      const value = (values[field.key] || "").trim();
      if (field.type === "confirm") {
        if (field.required && value !== "true") {
          setError(`请先勾选：${field.label}`);
          return;
        }
      } else if (field.required && !value) {
        setError(`请填写：${field.label}`);
        return;
      }
      if (field.type === "number" && value && Number.isNaN(Number(value))) {
        setError(`${field.label} 必须是数字`);
        return;
      }
    }

    const payload: Record<string, unknown> = {};
    for (const field of fields) {
      const raw = (values[field.key] || "").trim();
      if (field.type === "confirm") {
        payload[field.key] = raw === "true";
      } else if (raw) {
        payload[field.key] =
          field.type === "number" ? Number(raw) : raw;
      }
    }

    onSubmit(JSON.stringify(payload));
  };

  return (
    <div className="mx-6 mb-3 animate-fade-in">
      <div className="max-w-3xl mx-auto border border-indigo-200 bg-indigo-50 rounded-xl p-4">
        <div className="flex items-center gap-2 mb-2">
          <ClipboardList size={16} className="text-indigo-600" />
          <span className="text-sm font-medium text-indigo-800">
            {data.title || "请补充信息"}
          </span>
        </div>

        {data.description && (
          <p className="text-xs text-indigo-700 mb-3 whitespace-pre-wrap">
            {data.description}
          </p>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 mb-3">
          {fields.map((field) => {
            if (field.type === "confirm") {
              return (
                <label
                  key={field.key}
                  className="sm:col-span-2 flex items-start gap-2 rounded-lg border border-indigo-200 bg-white px-3 py-2 text-xs text-gray-700"
                >
                  <input
                    type="checkbox"
                    checked={values[field.key] === "true"}
                    onChange={(e) =>
                      setValue(field.key, e.target.checked ? "true" : "false")
                    }
                    className="mt-0.5 h-4 w-4 accent-indigo-600"
                  />
                  <span>
                    {field.label}
                    {field.help && (
                      <span className="block mt-0.5 text-[11px] text-gray-400">
                        {field.help}
                      </span>
                    )}
                  </span>
                </label>
              );
            }

            const inputClass =
              "mt-1 w-full rounded-lg border border-indigo-200 bg-white px-3 py-2 text-sm text-gray-800 focus:outline-none focus:ring-2 focus:ring-indigo-400/30";

            return (
              <label
                key={field.key}
                className={
                  field.type === "textarea"
                    ? "sm:col-span-2 block text-xs text-gray-600"
                    : "block text-xs text-gray-600"
                }
              >
                <span>
                  {field.label}
                  {field.required && <span className="text-red-500"> *</span>}
                </span>

                {field.type === "select" ? (
                  <select
                    value={values[field.key] || ""}
                    onChange={(e) => setValue(field.key, e.target.value)}
                    className={inputClass}
                  >
                    <option value="">请选择</option>
                    {(field.options || []).map((opt) => (
                      <option key={opt.value} value={opt.value}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                ) : field.type === "textarea" ? (
                  <textarea
                    value={values[field.key] || ""}
                    onChange={(e) => setValue(field.key, e.target.value)}
                    placeholder={field.placeholder}
                    rows={3}
                    className={inputClass}
                  />
                ) : (
                  <input
                    type={
                      field.type === "number"
                        ? "number"
                        : field.type === "date"
                        ? "date"
                        : "text"
                    }
                    value={values[field.key] || ""}
                    onChange={(e) => setValue(field.key, e.target.value)}
                    placeholder={field.placeholder}
                    className={inputClass}
                  />
                )}

                {field.help && (
                  <span className="mt-1 block text-[11px] text-gray-400">
                    {field.help}
                  </span>
                )}
              </label>
            );
          })}
        </div>

        {error && <p className="mb-2 text-xs text-red-600">{error}</p>}

        <div className="flex items-center gap-2">
          <button
            onClick={handleSubmit}
            className="flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-2 text-sm text-white hover:bg-indigo-700"
          >
            <Send size={14} />
            提交
          </button>
          <span className="flex items-center gap-1 text-[11px] text-indigo-600">
            <Check size={12} />
            提交后系统会继续处理
          </span>
        </div>
      </div>
    </div>
  );
}
