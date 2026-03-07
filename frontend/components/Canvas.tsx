"use client";

import dynamic from "next/dynamic";
import { useMemo } from "react";
import "@excalidraw/excalidraw/index.css";

const Excalidraw = dynamic(
  async () => {
    const mod = await import("@excalidraw/excalidraw");
    return mod.Excalidraw;
  },
  { ssr: false },
);

export default function Canvas() {
  const initialData = useMemo(
    () => ({
      appState: {
        viewBackgroundColor: "#f8fafc",
      },
    }),
    [],
  );

  return (
    <div
      style={{
        height: "100%",
        width: "100%",
        borderRadius: 12,
        overflow: "hidden",
        border: "1px solid #e2e8f0",
        background: "white",
      }}
    >
      <Excalidraw initialData={initialData} />
    </div>
  );
}
