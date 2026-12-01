import QRCode from "qrcode";
import { buttonVariants } from "@/components/ui/button";
import { appLinks } from "@/lib/app-links";

/** v4 "Get the app": the door app for cinema staff. Renders nothing until a real link is set. */
export async function GetTheApp() {
  const links = appLinks();
  if (!links) return null;
  // The SVG comes from the qrcode library, built from our own configured link.
  const qr = await QRCode.toString(links.qr, { type: "svg", errorCorrectionLevel: "M", margin: 1, color: { dark: "#2A0B1E", light: "#FFFBF4" } });
  return (
    <section aria-labelledby="app" className="mx-auto mt-14 w-[min(1240px,100%-32px)]">
      <div className="grid items-center gap-8 rounded-card border border-border bg-paper px-6 py-10 sm:px-10 md:grid-cols-[1fr_auto]">
        <div>
          <h2 id="app" className="font-cond text-[clamp(32px,4vw,52px)] font-extrabold uppercase">
            Frontrow on your phone
          </h2>
          <p className="mt-2 max-w-[56ch] text-muted-foreground">
            Customers book and keep their tickets on the phone, and they open with no signal. Cinema staff scan at the door, even
            offline: when two phones sync, the server counts each ticket once and flags any ticket used twice.
          </p>
          <div className="mt-6 flex flex-wrap gap-3">
            {links.expoGo ? (
              <a href={links.expoGo} className={buttonVariants({ size: "lg" })}>
                Open in Expo Go
              </a>
            ) : null}
            {links.apk ? (
              <a href={links.apk} className={buttonVariants({ variant: "paper", size: "lg" })} rel="noopener">
                Android app
              </a>
            ) : null}
          </div>
          <p className="mt-4 text-sm text-muted-foreground">
            Try it with the demo customer, theatre owner or staff buttons.
            {links.expoGo ? " Opening it needs the free Expo Go app on your phone first." : ""}
          </p>
        </div>
        <figure className="mx-auto w-[180px] md:mx-0">
          <div
            className="rounded-card border border-border bg-paper p-2"
            role="img"
            aria-label={links.expoGo ? "QR code that opens the app in Expo Go" : "QR code for the Android app"}
            dangerouslySetInnerHTML={{ __html: qr }}
          />
          <figcaption className="mt-2 text-center text-sm text-muted-foreground">
            {links.expoGo ? "Scan with Expo Go" : "Scan with your phone"}
          </figcaption>
        </figure>
      </div>
    </section>
  );
}
