import type { ButtonHTMLAttributes } from "react";
import { MessageCircle } from "lucide-react";

export default function GlassmorphismCta({ children = "Start Chat Now", ...props }: ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button type="button" {...props} className="uf-start">
    <span aria-hidden="true" className="uf-orbit"><i /></span>
    <span aria-hidden="true" className="uf-beam" />
    <span aria-hidden="true" className="uf-glass" />
    <span className="uf-start-label"><MessageCircle aria-hidden="true" size={21} />{children}</span>
  </button>;
}
