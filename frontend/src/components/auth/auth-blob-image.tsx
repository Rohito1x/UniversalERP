"use client";

import { useEffect, useState } from "react";

import { authHeaders } from "@/services/auth-api";

export function AuthBlobImage({
  url,
  accessToken,
  alt,
  className,
}: {
  url: string;
  accessToken: string;
  alt: string;
  className?: string;
}) {
  const [objectUrl, setObjectUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    let created: string | null = null;
    setFailed(false);

    fetch(url, { headers: authHeaders(accessToken), cache: "no-store" })
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.blob();
      })
      .then((blob) => {
        if (!active) return;
        created = URL.createObjectURL(blob);
        setObjectUrl(created);
      })
      .catch(() => {
        if (active) setFailed(true);
      });

    return () => {
      active = false;
      if (created) URL.revokeObjectURL(created);
    };
  }, [url, accessToken]);

  if (failed) {
    return (
      <div
        className={`flex items-center justify-center rounded-lg border text-xs ${className ?? ""}`}
        style={{ borderColor: "var(--tenant-border)", color: "var(--tenant-text-muted)" }}
      >
        Preview unavailable
      </div>
    );
  }
  if (!objectUrl) {
    return (
      <div
        className={`flex items-center justify-center rounded-lg border text-xs ${className ?? ""}`}
        style={{ borderColor: "var(--tenant-border)", color: "var(--tenant-text-muted)" }}
      >
        Loading logo...
      </div>
    );
  }
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={objectUrl} alt={alt} className={className} />;
}
