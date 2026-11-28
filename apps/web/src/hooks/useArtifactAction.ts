import { useCallback, useState } from "react";

/**
 * Wraps async artifact/modal inspections with shared error capturing and
 * in-flight tracking so panels never trigger unhandled Promise rejections.
 */
export function useArtifactAction(
  onOpenArtifact: (title: string, content: string, filename: string, subtitle?: string) => void,
) {
  const [actionError, setActionError] = useState<string | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);

  const runArtifactTask = useCallback(
    async <T,>(
      key: string,
      title: string,
      filename: string,
      loader: () => Promise<T>,
      serialize: (value: T) => string,
      subtitle?: string,
    ) => {
      setActionError(null);
      setBusyKey(key);
      try {
        const result = await loader();
        onOpenArtifact(title, serialize(result), filename, subtitle);
      } catch (err) {
        setActionError(err instanceof Error ? err.message : `Failed to load ${filename}.`);
      } finally {
        setBusyKey(null);
      }
    },
    [onOpenArtifact],
  );

  const inspectJsonArtifact = useCallback(
    (key: string, title: string, filename: string, loader: () => Promise<unknown>, subtitle?: string) =>
      runArtifactTask(key, title, filename, loader, (data) => JSON.stringify(data, null, 2), subtitle),
    [runArtifactTask],
  );

  const inspectTextArtifact = useCallback(
    (key: string, title: string, filename: string, loader: () => Promise<string>, subtitle?: string) =>
      runArtifactTask(key, title, filename, loader, (text) => text, subtitle),
    [runArtifactTask],
  );

  return { actionError, setActionError, busyKey, inspectJsonArtifact, inspectTextArtifact };
}
