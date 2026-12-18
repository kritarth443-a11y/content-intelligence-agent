"use client";

import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import type { PreviewState } from "@/lib/types/domain";

export interface DevPreviewContextValue {
  readonly previewState: PreviewState;
  readonly setPreviewState: (state: PreviewState) => void;
  readonly resetPreviewState: () => void;
}

const FALLBACK_CONTEXT: DevPreviewContextValue = {
  previewState: "populated",
  setPreviewState: () => {},
  resetPreviewState: () => {},
};

const DevPreviewContext = createContext<DevPreviewContextValue>(FALLBACK_CONTEXT);

export interface DevPreviewProviderProps {
  readonly children: ReactNode;
  readonly initialState?: PreviewState;
}

export function DevPreviewProvider({
  children,
  initialState = "populated",
}: DevPreviewProviderProps) {
  const [previewState, setPreviewState] = useState<PreviewState>(initialState);

  const resetPreviewState = useCallback(() => {
    setPreviewState("populated");
  }, []);

  const value = useMemo<DevPreviewContextValue>(
    () => ({
      previewState,
      setPreviewState,
      resetPreviewState,
    }),
    [previewState, resetPreviewState],
  );

  return <DevPreviewContext.Provider value={value}>{children}</DevPreviewContext.Provider>;
}

export function useDevPreview(): DevPreviewContextValue {
  return useContext(DevPreviewContext);
}
