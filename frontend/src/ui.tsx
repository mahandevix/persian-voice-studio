import { cva, type VariantProps } from "class-variance-authority"
import { clsx } from "clsx"
import type { ButtonHTMLAttributes, SelectHTMLAttributes } from "react"
import { twMerge } from "tailwind-merge"
import { DownIcon } from "./solar-icons"

const buttonVariants = cva(
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-lg px-4 py-2 text-sm font-medium transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:pointer-events-none disabled:opacity-50",
  {
    variants: {
      variant: {
        default: "bg-primary text-primary-foreground hover:bg-primary/90",
        outline: "border border-border text-foreground hover:bg-muted",
        ghost: "text-foreground hover:bg-muted",
      },
    },
    defaultVariants: { variant: "default" },
  },
)

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & VariantProps<typeof buttonVariants>

export function Button({ className, variant, type = "button", ...props }: ButtonProps) {
  return <button type={type} className={twMerge(clsx(buttonVariants({ variant }), className))} {...props} />
}

export function Select(props: SelectHTMLAttributes<HTMLSelectElement>) {
  return <span className="select-field">
    <select {...props} />
    <DownIcon className="select-chevron" size={18} />
  </span>
}
