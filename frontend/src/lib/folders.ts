import { useEffect, useState } from 'react';

// Semester folders are a view-only grouping kept in this browser; the vault never sees them.
const STORAGE_KEY = `${import.meta.env.VITE_STORAGE_NAMESPACE}:folders:v1`;

export interface Folder {
  id: string;
  name: string;
  collapsed: boolean;
}

export interface FolderState {
  folders: Folder[];
  /** course id → folder id. A course with no entry, or whose folder is gone, is unfiled. */
  placement: Record<string, string>;
}

const EMPTY: FolderState = { folders: [], placement: {} };

function load(): FolderState {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return EMPTY;
    const parsed = JSON.parse(raw) as Partial<FolderState>;
    const folders = Array.isArray(parsed.folders)
      ? parsed.folders.filter(
          (f): f is Folder => typeof f?.id === 'string' && typeof f.name === 'string' && typeof f.collapsed === 'boolean',
        )
      : [];
    const placement: Record<string, string> = {};
    if (parsed.placement && typeof parsed.placement === 'object') {
      for (const [course, folder] of Object.entries(parsed.placement)) {
        if (typeof folder === 'string') placement[course] = folder;
      }
    }
    return { folders, placement };
  } catch {
    // Corrupt storage only loses the grouping; every course shows as unfiled.
    return EMPTY;
  }
}

export function useFolders() {
  const [state, setState] = useState<FolderState>(load);
  useEffect(() => localStorage.setItem(STORAGE_KEY, JSON.stringify(state)), [state]);

  const patchFolder = (id: string, patch: Partial<Folder>) =>
    setState((s) => ({ ...s, folders: s.folders.map((f) => (f.id === id ? { ...f, ...patch } : f)) }));

  return {
    folders: state.folders,
    folderOf: (course: string): string | null => {
      const id = state.placement[course];
      return id !== undefined && state.folders.some((f) => f.id === id) ? id : null;
    },
    create: (name: string) =>
      setState((s) => ({ ...s, folders: [...s.folders, { id: crypto.randomUUID(), name, collapsed: false }] })),
    rename: (id: string, name: string) => patchFolder(id, { name }),
    toggle: (id: string) =>
      setState((s) => ({ ...s, folders: s.folders.map((f) => (f.id === id ? { ...f, collapsed: !f.collapsed } : f)) })),
    // Removing a folder drops only its placements, so its courses fall back to unfiled.
    remove: (id: string) =>
      setState((s) => ({
        folders: s.folders.filter((f) => f.id !== id),
        placement: Object.fromEntries(Object.entries(s.placement).filter(([, folder]) => folder !== id)),
      })),
    move: (course: string, folder: string | null) =>
      setState((s) => {
        const placement = { ...s.placement };
        if (folder === null) delete placement[course];
        else placement[course] = folder;
        return { ...s, placement };
      }),
  };
}
