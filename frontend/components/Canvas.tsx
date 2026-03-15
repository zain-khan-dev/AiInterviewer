"use client";

import dynamic from "next/dynamic";
import { useMemo } from "react";
import "@excalidraw/excalidraw/index.css";

export type CanvasElementLite = {
  id?: string;
  version?: number;
  [key: string]: unknown;
};

type CanvasProps = {
  onElementsChange?: (elements: CanvasElementLite[]) => void;
};

const Excalidraw = dynamic(
  async () => {
    const mod = await import("@excalidraw/excalidraw");
    return mod.Excalidraw;
  },
  { ssr: false },
);

export default function Canvas({ onElementsChange }: CanvasProps) {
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
      <Excalidraw
        initialData={initialData}
        onChange={(elements) => {
          const normalized = [...elements] as CanvasElementLite[];
          onElementsChange?.(normalized);
        }}
      />
    </div>
  );
}
