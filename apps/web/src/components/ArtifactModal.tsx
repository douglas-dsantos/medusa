import { useEffect } from "react";

export function ArtifactModal({
  title,
  subtitle,
  content,
  filename,
  onClose,
}: {
  title: string;
  subtitle?: string;
  content: string;
  filename: string;
  onClose: () => void;
}) {
  useEffect(() => {
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  const handleDownload = () => {
    if (typeof URL.createObjectURL !== "function") return;
    const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label={title}
      onClick={(ev) => {
        if (ev.target === ev.currentTarget) onClose();
      }}
    >
      <div className="modal-panel">
        <div className="modal-panel__head">
          <div>
            <h2 className="card__title" style={{ margin: 0 }}>
              {title}
            </h2>
            {subtitle && (
              <div className="mono" style={{ fontSize: "0.78rem", color: "#475569" }}>
                {subtitle}
              </div>
            )}
          </div>
          <div style={{ display: "flex", gap: "8px" }}>
            <button type="button" className="btn btn--sm" onClick={handleDownload}>
              Download
            </button>
            <button type="button" className="btn btn--sm btn--primary" onClick={onClose}>
              Close
            </button>
          </div>
        </div>
        <div className="modal-panel__body">
          <pre className="code-pre">{content}</pre>
        </div>
      </div>
    </div>
  );
}

