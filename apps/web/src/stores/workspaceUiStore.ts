import { create } from "zustand";

export type ToastTone = "info" | "success" | "warning" | "error";

export interface ToastMessage {
  id: string;
  title: string;
  description?: string;
  tone: ToastTone;
  requestId?: string | null;
}

const REDUCED_MOTION_STORAGE_KEY = "idatenops_reduced_motion";

function readReducedMotion(): boolean {
  try {
    return window.localStorage.getItem(REDUCED_MOTION_STORAGE_KEY) === "true";
  } catch {
    return false;
  }
}

interface WorkspaceUiState {
  selectedLocationId: number | null;
  reducedMotion: boolean;
  toasts: ToastMessage[];
  setSelectedLocationId: (locationId: number | null) => void;
  setReducedMotion: (enabled: boolean) => void;
  pushToast: (toast: Omit<ToastMessage, "id">) => void;
  dismissToast: (id: string) => void;
}

export const useWorkspaceUiStore = create<WorkspaceUiState>((set) => ({
  selectedLocationId: null,
  reducedMotion: readReducedMotion(),
  toasts: [],

  setSelectedLocationId: (locationId) => set({ selectedLocationId: locationId }),

  setReducedMotion: (enabled) => {
    try {
      window.localStorage.setItem(REDUCED_MOTION_STORAGE_KEY, String(enabled));
    } catch {
      // Ignore storage errors.
    }
    set({ reducedMotion: enabled });
  },

  pushToast: (toast) => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    set((state) => ({
      toasts: [...state.toasts.slice(-4), { ...toast, id }],
    }));
  },

  dismissToast: (id) =>
    set((state) => ({
      toasts: state.toasts.filter((item) => item.id !== id),
    })),
}));
