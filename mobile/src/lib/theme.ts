// Frontrow's paper + oxblood look (web/src/app/globals.css), as React Native values.
export const color = {
  oxblood: "#7E1A22",
  oxblood2: "#65141B",
  oxbloodInk: "#FFF6EE",
  paper: "#FFFBF4",
  paper2: "#F1E7D8",
  plum: "#EFE7DA",
  plum2: "#FBF7F0",
  plum3: "#E5DACA",
  ink: "#2A0B1E",
  ink2: "#5A3A50",
  ink3: "#6E5468",
  red: "#C92D3A",
  redInk: "#B02430", // red text on the sand page (AA at 14px)
  amber: "#C9711F",
  mint: "#3FA88A",
  mintInk: "#1F6B55", // mint text on paper (AA)
  amberInk: "#8A4A10", // amber text on paper (AA)
  line: "rgba(42,11,30,0.14)",
  // Seat map (web globals.css): tier colours, someone else's hold, sold.
  classic: "#5E9BD3",
  prime: "#D9A42C",
  recliner: "#A35BDB",
  held: "#A8949F",
  sold: "#3A1230",
} as const;

export const radius = { chip: 5, btn: 6, card: 10 } as const;

// Barlow Condensed for headings and numbers, the system face for body (as the web's Barlow).
export const font = {
  cond: "BarlowCondensed_700Bold",
  condSemi: "BarlowCondensed_600SemiBold",
} as const;
