import type { ButtonHTMLAttributes } from "react";

const variants = {
  primary: "bg-pen text-white hover:bg-pen-deep",
  secondary: "border border-edge bg-sheet text-ink hover:bg-pen-wash",
  quiet: "text-pen hover:bg-pen-wash",
  danger: "bg-stamp text-white hover:brightness-90",
};

export function buttonClass(variant: keyof typeof variants, className = "") {
  return `inline-flex min-h-11 items-center justify-center gap-2 rounded-md px-4 font-semibold transition-colors duration-150 disabled:cursor-default disabled:opacity-45 ${variants[variant]} ${className}`;
}

export function Button({
  variant = "secondary",
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: keyof typeof variants }) {
  return <button type="button" className={buttonClass(variant, className)} {...props} />;
}
