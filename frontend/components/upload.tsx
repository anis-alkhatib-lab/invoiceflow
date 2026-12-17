"use client";

import { CircleAlert, FileText, UploadCloud, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRef, useState } from "react";
import { Button } from "./ui/button";
import { Modal } from "./ui/dialog";
import errors from "@/messages/en.json";

export function ErrorText({ code }: { code: string }) {
  const t = useTranslations("error");
  const key = Object.hasOwn(errors.error, code) ? code : "request_failed";
  return t(key);
}

export function UploadDialog({ open, onClose, onUploaded }: {
  open: boolean; onClose: () => void; onUploaded: (id: string) => void;
}) {
  const t = useTranslations();
  const [files, setFiles] = useState<File[]>([]);
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [progress, setProgress] = useState<number | null>(null);
  const [over, setOver] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const activeRequest = useRef<XMLHttpRequest | null>(null);
  const key = useRef<string | null>(null);
  const busy = progress !== null;

  function changeFiles(next: File[]) {
    if (busy) return;
    if (next.length > 30) {
      setError("file_count");
      return;
    }
    key.current = null;
    setError("");
    setFiles(next);
  }

  function send() {
    if (busy || !files.length) return;
    key.current ??= crypto.randomUUID();
    const data = new FormData();
    data.set("request_key", key.current);
    data.set("name", name.trim() || t("defaultBatch"));
    for (const file of files) data.append("files", file);
    const request = new XMLHttpRequest();
    activeRequest.current = request;
    request.open("POST", "/api/batches");
    request.responseType = "json";
    request.timeout = 90_000;
    setProgress(0);
    setError("");
    request.upload.onprogress = (event) => {
      if (event.lengthComputable) setProgress(Math.round(event.loaded / event.total * 100));
    };
    function interrupted() {
      activeRequest.current = null;
      setProgress(null);
      setError("upload_interrupted");
    }
    request.onerror = interrupted;
    request.onabort = interrupted;
    request.ontimeout = interrupted;
    request.onload = () => {
      activeRequest.current = null;
      setProgress(null);
      if (request.status === 201 && request.response?.id) {
        setFiles([]);
        setName("");
        key.current = null;
        onUploaded(request.response.id);
      } else {
        setError(typeof request.response?.detail === "string" ? request.response.detail : "request_failed");
      }
    };
    request.send(data);
  }

  return (
    <Modal open={open} onOpenChange={(next) => { if (!next && !busy) onClose(); }}
      title={t("uploadTitle")} description={t("uploadDescription")}>
      <form className="upload-form" onSubmit={(event) => { event.preventDefault(); send(); }}>
        <label className="field-control">
          <span>{t("batchName")}</span>
          <input value={name} onChange={(event) => { setName(event.target.value); key.current = null; }}
            maxLength={100} disabled={busy} placeholder={t("batchPlaceholder")} />
        </label>
        <input ref={picker} type="file" multiple hidden
          onChange={(event) => {
            changeFiles([...files, ...Array.from(event.currentTarget.files ?? [])]);
            event.currentTarget.value = "";
          }} />
        <button type="button" className={over ? "drop-zone dragging" : "drop-zone"} disabled={busy}
          onClick={() => picker.current?.click()} onDragOver={(event) => { event.preventDefault(); setOver(true); }}
          onDragLeave={() => setOver(false)}
          onDrop={(event) => { event.preventDefault(); setOver(false); changeFiles([...files, ...Array.from(event.dataTransfer.files)]); }}>
          <UploadCloud size={24} /> <span>{t("drop")}</span>
        </button>
        {files.length > 0 && (
          <div className="chosen">
            <div className="muted">{t("chosen", { count: files.length })}</div>
            <ul>{files.map((file, index) => (
              <li key={index}><FileText size={15} /><bdi>{file.name}</bdi>
                <Button type="button" variant="ghost" size="icon" disabled={busy}
                  aria-label={t("removeFile", { name: file.name })}
                  onClick={() => changeFiles(files.filter((_, position) => position !== index))}><X size={15} /></Button>
              </li>
            ))}</ul>
          </div>
        )}
        {progress !== null && <div className="upload-progress">
          <progress value={progress} max={100} aria-label={t("uploadProgress", { progress })} />
          <span role="status">{t("uploadProgress", { progress })}</span>
        </div>}
        {error && <p className="notice notice-error" role="alert"><CircleAlert size={16} /><ErrorText code={error} /></p>}
        <div className="dialog-actions">
          <Button type="button" onClick={() => busy ? activeRequest.current?.abort() : onClose()}>{t("cancel")}</Button>
          <Button variant="primary" type="submit" disabled={busy || files.length === 0}>
            {error === "upload_interrupted" ? t("retryUpload") : t("upload")}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
