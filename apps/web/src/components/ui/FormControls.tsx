"use client";

import {
  type InputHTMLAttributes,
  type SelectHTMLAttributes,
  type ReactNode,
} from "react";
import { Check, Search, X } from "lucide-react";

interface FieldWrapperProps {
  label?: string;
  htmlFor?: string;
  hint?: string;
  error?: string | null;
  children: ReactNode;
  className?: string;
}

export function Field({
  label,
  htmlFor,
  hint,
  error,
  children,
  className = "",
}: FieldWrapperProps) {
  return (
    <div className={`space-y-1 ${className}`}>
      {label && (
        <label
          htmlFor={htmlFor}
          className="block font-sans text-xs font-medium text-stark-muted"
        >
          {label}
        </label>
      )}
      {children}
      {error ? (
        <p className="font-sans text-[11px] text-stark-fault">{error}</p>
      ) : hint ? (
        <p className="font-sans text-[11px] text-stark-dim">{hint}</p>
      ) : null}
    </div>
  );
}

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label?: string;
  hint?: string;
  error?: string | null;
  monoNumeric?: boolean;
}

export function Input({
  label,
  hint,
  error,
  monoNumeric = false,
  className = "",
  ...props
}: InputProps) {
  const inputEl = (
    <input
      className={`h-8 w-full rounded-starkSm border bg-stark-surface px-2.5 text-xs text-stark-text placeholder:text-stark-dim transition-colors focus:border-stark-accent focus:outline-none disabled:cursor-not-allowed disabled:opacity-50 ${
        error ? "border-stark-fault/70" : "border-stark-borderStrong"
      } ${monoNumeric ? "font-mono stark-tabular" : "font-sans"} ${className}`}
      {...props}
    />
  );

  if (!label && !hint && !error) return inputEl;
  return (
    <Field label={label} hint={hint} error={error}>
      {inputEl}
    </Field>
  );
}

export interface SearchInputProps extends Omit<InputHTMLAttributes<HTMLInputElement>, "onChange"> {
  value: string;
  onChange: (value: string) => void;
  onClear?: () => void;
}

export function SearchInput({
  value,
  onChange,
  onClear,
  placeholder = "Search...",
  className = "",
  ...props
}: SearchInputProps) {
  return (
    <div className={`relative ${className}`}>
      <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-stark-dim" />
      <input
        type="search"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        className="h-8 w-full rounded-starkSm border border-stark-borderStrong bg-stark-surface pl-8 pr-7 font-sans text-xs text-stark-text placeholder:text-stark-dim transition-colors focus:border-stark-accent focus:outline-none"
        {...props}
      />
      {value && (
        <button
          type="button"
          onClick={() => {
            onChange("");
            onClear?.();
          }}
          aria-label="Clear search"
          className="absolute right-2 top-1/2 -translate-y-1/2 rounded p-0.5 text-stark-dim hover:bg-stark-elevated hover:text-stark-text"
        >
          <X className="h-3 w-3" />
        </button>
      )}
    </div>
  );
}

export interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  label?: string;
  hint?: string;
  error?: string | null;
  children: ReactNode;
}

export function Select({
  label,
  hint,
  error,
  children,
  className = "",
  ...props
}: SelectProps) {
  const selectEl = (
    <select
      className={`h-8 w-full rounded-starkSm border bg-stark-surface px-2.5 font-sans text-xs text-stark-text transition-colors focus:border-stark-accent focus:outline-none disabled:cursor-not-allowed disabled:opacity-50 ${
        error ? "border-stark-fault/70" : "border-stark-borderStrong"
      } ${className}`}
      {...props}
    >
      {children}
    </select>
  );

  if (!label && !hint && !error) return selectEl;
  return (
    <Field label={label} hint={hint} error={error}>
      {selectEl}
    </Field>
  );
}

export interface CheckboxProps {
  checked: boolean;
  onChange: (checked: boolean) => void;
  label: string;
  description?: string;
  disabled?: boolean;
  className?: string;
}

export function Checkbox({
  checked,
  onChange,
  label,
  description,
  disabled = false,
  className = "",
}: CheckboxProps) {
  return (
    <label
      className={`inline-flex cursor-pointer items-start gap-2 select-none ${
        disabled ? "cursor-not-allowed opacity-50" : ""
      } ${className}`}
    >
      <button
        type="button"
        role="checkbox"
        aria-checked={checked}
        disabled={disabled}
        onClick={() => !disabled && onChange(!checked)}
        className={`mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded border transition-colors ${
          checked
            ? "border-stark-accentStrong bg-stark-accentStrong text-white"
            : "border-stark-borderStrong bg-stark-surface hover:border-stark-accent"
        }`}
      >
        {checked && <Check className="h-3 w-3 stroke-[2.5]" />}
      </button>
      <span className="leading-tight">
        <span className="block font-sans text-xs text-stark-text">{label}</span>
        {description && (
          <span className="block font-sans text-[11px] text-stark-dim">
            {description}
          </span>
        )}
      </span>
    </label>
  );
}

export interface RadioGroupOption<T extends string> {
  value: T;
  label: string;
  description?: string;
}

export function RadioGroup<T extends string>({
  value,
  onChange,
  options,
  name,
  className = "",
}: {
  value: T;
  onChange: (val: T) => void;
  options: RadioGroupOption<T>[];
  name: string;
  className?: string;
}) {
  return (
    <div role="radiogroup" aria-label={name} className={`space-y-1.5 ${className}`}>
      {options.map((opt) => {
        const active = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
            role="radio"
            aria-checked={active}
            onClick={() => onChange(opt.value)}
            className={`flex w-full items-start gap-2.5 rounded-starkSm border px-3 py-2 text-left transition-colors ${
              active
                ? "border-stark-accent/60 bg-stark-accentMuted/25"
                : "border-stark-border bg-stark-surface hover:border-stark-borderStrong"
            }`}
          >
            <span
              className={`mt-0.5 flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-full border ${
                active ? "border-stark-accent" : "border-stark-borderStrong"
              }`}
            >
              {active && <span className="h-1.5 w-1.5 rounded-full bg-stark-accent" />}
            </span>
            <span>
              <span className="block font-sans text-xs font-medium text-stark-text">
                {opt.label}
              </span>
              {opt.description && (
                <span className="block font-sans text-[11px] text-stark-muted">
                  {opt.description}
                </span>
              )}
            </span>
          </button>
        );
      })}
    </div>
  );
}

export function Slider({
  label,
  value,
  min,
  max,
  step = 0.01,
  unit = "",
  onChange,
  disabled = false,
}: {
  label?: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  unit?: string;
  onChange: (value: number) => void;
  disabled?: boolean;
}) {
  return (
    <div className="space-y-1">
      {label && (
        <div className="flex items-center justify-between text-xs">
          <span className="font-sans text-stark-muted">{label}</span>
          <span className="font-mono text-[11px] text-stark-text stark-tabular">
            {Number.isInteger(step) ? value : value.toFixed(2)}
            {unit}
          </span>
        </div>
      )}
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        disabled={disabled}
        onChange={(e) => onChange(Number(e.target.value))}
        className="h-1.5 w-full cursor-pointer appearance-none rounded-full bg-stark-borderStrong accent-stark-accent disabled:opacity-50"
      />
    </div>
  );
}
