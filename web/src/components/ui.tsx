// shadcn-style primitives on Radix + Tailwind: small, local, no extra runtime.
import * as RDialog from "@radix-ui/react-dialog";
import { clsx, type ClassValue } from "clsx";
import { X } from "lucide-react";
import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode, SelectHTMLAttributes, TextareaHTMLAttributes } from "react";
import { twMerge } from "tailwind-merge";

export const cn = (...v: ClassValue[]) => twMerge(clsx(v));

type Variant = "primary" | "ghost" | "outline" | "danger" | "soft";
type Size = "sm" | "md" | "lg";
// Pill-ish, tactile buttons: accent primary with a soft glow, a gentle press, clear focus ring.
export function Button({ variant = "outline", size = "md", className, ...p }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: Size }) {
  return (
    <button
      {...p}
      className={cn(
        "inline-flex select-none items-center justify-center gap-1.5 rounded-xl font-medium transition-all duration-150 active:scale-[.97]",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/50 disabled:pointer-events-none disabled:opacity-40",
        size === "sm" && "h-7 px-2.5 text-xs", size === "md" && "h-9 px-3.5 text-sm", size === "lg" && "h-11 px-5 text-[15px]",
        variant === "primary" && "bg-accent text-white shadow-[0_6px_16px_-6px] shadow-accent/60 hover:brightness-110",
        variant === "outline" && "border border-line bg-paper shadow-sm hover:border-accent/40 hover:bg-wash",
        variant === "soft" && "bg-accent/10 text-accent hover:bg-accent/15",
        variant === "ghost" && "text-ink/80 hover:bg-hover",
        variant === "danger" && "bg-tier1 text-white shadow-[0_6px_16px_-6px] shadow-tier1/60 hover:brightness-110",
        className,
      )}
    />
  );
}

// Tiles: rounded, soft-shadowed surfaces; interactive ones lift a little on hover.
export function Card({ className, style, children, interactive, onClick }: {
  className?: string; style?: React.CSSProperties; children: ReactNode; interactive?: boolean; onClick?: () => void;
}) {
  return (
    <section onClick={onClick} style={style}
      className={cn("rounded-2xl border border-line/80 bg-paper p-4 shadow-[0_1px_2px_rgba(16,24,40,.04),0_1px_3px_rgba(16,24,40,.06)]",
        interactive && "cursor-pointer transition-all duration-200 hover:-translate-y-0.5 hover:shadow-[0_10px_24px_-12px_rgba(16,24,40,.25)]",
        className)}>
      {children}
    </section>
  );
}

export function Badge({ className, children }: { className?: string; children: ReactNode }) {
  return <span className={cn("inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium", className)}>{children}</span>;
}

export function TierBadge({ tier }: { tier: number }) {
  const c = tier === 1 ? "bg-tier1/15 text-tier1" : tier === 2 ? "bg-tier2/15 text-tier2" : "bg-tier3/20 text-muted";
  return <Badge className={c}>T{tier}</Badge>;
}

const field = "w-full rounded-xl border border-line bg-paper px-3 py-2 text-sm outline-none transition focus:border-accent focus:ring-4 focus:ring-accent/10";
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
        <RDialog.Overlay className="fixed inset-0 z-40 bg-black/30 backdrop-blur-[2px]" />
        <RDialog.Content
          className={cn("rise fixed left-1/2 top-[8vh] z-50 max-h-[84vh] w-[92vw] -translate-x-1/2 overflow-y-auto rounded-2xl border border-line bg-paper p-6 shadow-2xl",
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
