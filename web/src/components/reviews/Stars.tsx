import { Star } from "lucide-react";
import { cn } from "@/lib/utils";

/** A read-only 1–5 star row; the number is what assistive tech reads. */
export function Stars({ rating, className }: { rating: number; className?: string }) {
  return (
    <span role="img" aria-label={`${rating} out of 5`} className={cn("inline-flex gap-0.5 text-red-dark", className)}>
      {[1, 2, 3, 4, 5].map((n) => (
        <Star key={n} aria-hidden="true" className={cn("size-4", n <= Math.round(rating) ? "fill-current" : "opacity-30")} />
      ))}
    </span>
  );
}
