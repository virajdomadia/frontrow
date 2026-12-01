import QRCode from "qrcode";
import { useMemo } from "react";
import { View } from "react-native";
import { qrRuns } from "@/book/logic";

/** A ticket QR drawn with plain views (dark runs on white, a 4-module quiet zone). */
export function Qr({ value, size }: { value: string; size: number }) {
  const { n, runs } = useMemo(() => {
    const qr = QRCode.create(value, { errorCorrectionLevel: "M" });
    const n = qr.modules.size;
    return { n, runs: qrRuns(n, (x, y) => !!qr.modules.get(y, x)) };
  }, [value]);
  const m = size / (n + 8);
  return (
    <View style={{ width: size, height: size, backgroundColor: "#fff" }} accessibilityRole="image" accessibilityLabel="Ticket QR code">
      {runs.map((r) => (
        <View
          key={`${r.y}-${r.x}`}
          style={{ position: "absolute", left: (r.x + 4) * m, top: (r.y + 4) * m, width: r.w * m + 0.5, height: m + 0.5, backgroundColor: "#111" }}
        />
      ))}
    </View>
  );
}
