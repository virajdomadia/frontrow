import { Search } from "lucide-react";
import { cn } from "@/lib/utils";

/** Search by film title or genre — a plain GET form to /movies, so it works without JS. Staff
 * support (L7) reuses it for bookings. */
export function SearchBox({
  defaultValue,
  className,
  action = "/movies",
  label = "Search movies",
  placeholder = "Search movies, e.g. Ramayana or comedy",
  maxLength = 60,
  button = "Search",
}: {
  defaultValue?: string;
  className?: string;
  action?: string;
  label?: string;
  placeholder?: string;
  maxLength?: number;
  button?: string;
}) {
  return (
    <form action={action} role="search" className={cn("flex", className)}>
      <label className="relative flex-1">
        <span className="sr-only">{label}</span>
        <Search aria-hidden="true" className="pointer-events-none absolute top-1/2 left-3.5 size-5 -translate-y-1/2 text-ink-3" />
        <input
          type="search"
          name="q"
          defaultValue={defaultValue}
          maxLength={maxLength}
          placeholder={placeholder}
          className="w-full rounded-l-btn border border-r-0 border-ink/25 bg-white/85 py-3 pr-3 pl-11 text-[16px] text-ink placeholder:text-ink-3 focus-visible:border-ink focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-amber"
        />
      </label>
      <button
        type="submit"
        className="cursor-pointer rounded-r-btn bg-ink px-5 font-cond text-lg font-bold tracking-[.05em] text-paper uppercase hover:bg-[#3A1230]"
      >
        {button}
      </button>
    </form>
  );
}
