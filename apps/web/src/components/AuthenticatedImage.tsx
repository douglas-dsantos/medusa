import { useEffect, useState } from "react";
import type { MedusaApiClient } from "../api/client";

export function AuthenticatedImage({
  client,
  apiUrl,
  alt,
  className,
}: {
  client: MedusaApiClient;
  apiUrl: string;
  alt: string;
  className?: string;
}) {
  const [objectUrl, setObjectUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    let createdUrl: string | null = null;
    setFailed(false);
    setObjectUrl(null);

    if (typeof URL.createObjectURL !== "function") {
      setFailed(true);
      return;
    }

    client
      .requestBlob(apiUrl)
      .then((blob) => {
        if (!active) return;
        createdUrl = URL.createObjectURL(blob);
        setObjectUrl(createdUrl);
      })
      .catch(() => {
        if (active) setFailed(true);
      });

    return () => {
      active = false;
      if (createdUrl && typeof URL.revokeObjectURL === "function") {
        URL.revokeObjectURL(createdUrl);
      }
    };
  }, [client, apiUrl]);

  if (failed || !objectUrl) {
    return (
      <div
        className={className}
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          color: "#cbd5e1",
          fontSize: "0.78rem",
          padding: "8px",
          textAlign: "center",
        }}
        role="img"
        aria-label={alt}
      >
        {failed ? `Plate preview unavailable (${alt})` : "Loading anatomical plate..."}
      </div>
    );
  }

  return <img src={objectUrl} alt={alt} className={className} />;
}

