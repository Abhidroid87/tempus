// shadcn-style primitives on Radix + Tailwind: small, local, no extra runtime.
import * as RDialog from "@radix-ui/react-dialog";
import { clsx, type ClassValue } from "clsx";
import { X } from "lucide-react";
import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode, SelectHTMLAttributes, TextareaHTMLAttributes } from "react";
import { twMerge } from "tailwind-merge";

export const cn = (...v: ClassValue[]) => twMerge(clsx(v));

type Variant = "primary" | "ghost" | "outline" | "danger";
export function Button({ variant = "outline", className, ...p }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return (
    <button
      {...p}
      className={cn(
        "inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium transition disabled:opacity-40 disabled:pointer-events-none",
        variant === "primary" && "bg-ink text-paper hover:opacity-90",
        variant === "outline" && "border border-line bg-paper hover:bg-wash",
        variant === "ghost" && "hover:bg-wash",
        variant === "danger" && "bg-tier1 text-white hover:opacity-90",
        className,
      )}
    />
  );
}

export function Card({ className, style, children }: { className?: string; style?: React.CSSProperties; children: ReactNode }) {
  return <section className={cn("rounded-aw border border-line bg-paper p-4", className)} style={style}>{children}</section>;
}

export function Badge({ className, children }: { className?: string; children: ReactNode }) {
  return <span className={cn("inline-flex items-center rounded px-1.5 py-0.5 text-[11px] font-medium", className)}>{children}</span>;
}

export function TierBadge({ tier }: { tier: number }) {
  const c = tier === 1 ? "bg-tier1/15 text-tier1" : tier === 2 ? "bg-tier2/15 text-tier2" : "bg-tier3/20 text-muted";
  return <Badge className={c}>T{tier}</Badge>;
}

const field = "w-full rounded-md border border-line bg-paper px-2.5 py-1.5 text-sm outline-none focus:border-accent";
export const Input = (p: InputHTMLAttributes<HTMLInputElement>) => <input {...p} className={cn(field, p.className)} />;
export const Textarea = (p: TextareaHTMLAttributes<HTMLTextAreaElement>) => <textarea {...p} className={cn(field, "min-h-16", p.className)} />;
export const Select = (p: SelectHTMLAttributes<HTMLSelectElement>) => <select {...p} className={cn(field, p.className)} />;

export function Label({ text, children, hint }: { text: string; children: ReactNode; hint?: string }) {
  return (
    <label className="block space-y-1">
      <span className="text-xs font-medium text-muted">{text}</span>
      {children}
      {hint && <span className="block text-[11px] text-muted">{hint}</span>}
    </label>
  );
}

export function Dialog({ open, onOpenChange, title, children, wide }: {
  open: boolean; onOpenChange: (o: boolean) => void; title: string; children: ReactNode; wide?: boolean;
}) {
  return (
    <RDialog.Root open={open} onOpenChange={onOpenChange}>
      <RDialog.Portal>
        <RDialog.Overlay className="fixed inset-0 z-40 bg-black/30" />
        <RDialog.Content
          className={cn("fixed left-1/2 top-[8vh] z-50 max-h-[84vh] w-[92vw] -translate-x-1/2 overflow-y-auto rounded-xl border border-line bg-paper p-5 shadow-xl",
            wide ? "max-w-3xl" : "max-w-md")}
        >
          <div className="mb-4 flex items-center justify-between">
            <RDialog.Title className="text-base font-semibold">{title}</RDialog.Title>
            <RDialog.Close className="rounded p-1 hover:bg-wash" aria-label="Close"><X size={16} /></RDialog.Close>
          </div>
          <RDialog.Description className="sr-only">{title}</RDialog.Description>
          {children}
        </RDialog.Content>
      </RDialog.Portal>
    </RDialog.Root>
  );
}

export function Choice<T extends string>({ value, options, onChange }: { value: T; options: { value: T; label: string }[]; onChange: (v: T) => void }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {options.map((o) => (
        <button key={o.value} type="button" onClick={() => onChange(o.value)}
          className={cn("rounded-md border px-2.5 py-1 text-sm", value === o.value ? "border-ink bg-ink text-paper" : "border-line hover:bg-wash")}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function ErrorText({ error }: { error: string | null }) {
  return error ? <p className="rounded-md bg-tier1/10 px-2.5 py-1.5 text-sm text-tier1">{error}</p> : null;
}
