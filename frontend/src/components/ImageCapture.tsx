import { useCallback, useEffect, useRef, useState } from "react";
import { Camera, SwitchCamera, Upload } from "lucide-react";
import type { ImageSource } from "../api";
import { Message, Modal, Spinner } from "./ui";

export interface PickedImage {
  blob: Blob;
  url: string;
  source: ImageSource;
}

const canStream = () => typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia && window.isSecureContext;

/** Live camera with a shutter button. Falls back to the native camera input when streaming is unavailable. */
function CameraModal({ open, onClose, onCapture }: { open: boolean; onClose: () => void; onCapture: (b: Blob) => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const [facing, setFacing] = useState<"environment" | "user">("environment");
  const [error, setError] = useState<string | null>(null);
  const [ready, setReady] = useState(false);

  const stop = () => {
    stream.current?.getTracks().forEach((t) => t.stop());
    stream.current = null;
  };

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setReady(false);
    setError(null);
    navigator.mediaDevices
      .getUserMedia({ video: { facingMode: { ideal: facing }, width: { ideal: 1920 }, height: { ideal: 1080 } }, audio: false })
      .then((s) => {
        if (cancelled) return s.getTracks().forEach((t) => t.stop());
        stream.current = s;
        if (video.current) {
          video.current.srcObject = s;
          video.current.play().then(() => setReady(true)).catch(() => setReady(true));
        }
      })
      .catch(() => setError("Camera not available. Allow camera access or use Upload Image."));
    return () => {
      cancelled = true;
      stop();
    };
  }, [open, facing]);

  const shoot = () => {
    const v = video.current;
    if (!v || !v.videoWidth) return;
    const canvas = document.createElement("canvas");
    canvas.width = v.videoWidth;
    canvas.height = v.videoHeight;
    canvas.getContext("2d")!.drawImage(v, 0, 0);
    canvas.toBlob((b) => {
      if (b) {
        stop();
        onCapture(b);
      }
    }, "image/jpeg", 0.92);
  };

  return (
    <Modal open={open} onClose={onClose} title="Capture Image" size="lg"
      footer={
        <>
          <button className="btn-ghost" onClick={() => setFacing((f) => (f === "environment" ? "user" : "environment"))}>
            <SwitchCamera className="size-4" /> Switch
          </button>
          <button className="btn-primary btn-lg" onClick={shoot} disabled={!ready}>
            <Camera className="size-5" /> Capture
          </button>
        </>
      }>
      {error ? (
        <Message>{error}</Message>
      ) : (
        <div className="relative rounded-lg overflow-hidden bg-ink aspect-[4/3] flex items-center justify-center">
          <video ref={video} playsInline muted className="w-full h-full object-contain" />
          {!ready && <Spinner className="absolute size-6 text-white" />}
        </div>
      )}
    </Modal>
  );
}

/** Capture Image (camera) and optional Upload Image (development) buttons. */
export function PhotoButtons({ onPick, allowUpload, disabled, compact }: {
  onPick: (img: PickedImage) => void;
  allowUpload: boolean;
  disabled?: boolean;
  compact?: boolean;
}) {
  const cameraInput = useRef<HTMLInputElement>(null);
  const uploadInput = useRef<HTMLInputElement>(null);
  const [cameraOpen, setCameraOpen] = useState(false);

  const emit = useCallback((blob: Blob, source: ImageSource) => {
    onPick({ blob, url: URL.createObjectURL(blob), source });
  }, [onPick]);

  const openCamera = () => (canStream() ? setCameraOpen(true) : cameraInput.current?.click());

  const fileHandler = (source: ImageSource) => (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (file) emit(file, source);
  };

  return (
    <>
      <div className={compact ? "flex gap-2" : "flex flex-col sm:flex-row gap-2.5 w-full sm:w-auto"}>
        <button type="button" className={compact ? "btn-secondary" : "btn-primary btn-lg"} onClick={openCamera} disabled={disabled}>
          <Camera className={compact ? "size-4" : "size-5"} /> Capture Image
        </button>
        {allowUpload && (
          <button type="button" className={compact ? "btn-ghost" : "btn-secondary btn-lg"} onClick={() => uploadInput.current?.click()} disabled={disabled}>
            <Upload className={compact ? "size-4" : "size-5"} /> Upload Image
          </button>
        )}
      </div>
      <input ref={cameraInput} type="file" accept="image/*" capture="environment" hidden onChange={fileHandler("camera")} />
      <input ref={uploadInput} type="file" accept="image/jpeg,image/png" hidden onChange={fileHandler("upload")} />
      {cameraOpen && (
        <CameraModal open onClose={() => setCameraOpen(false)}
          onCapture={(b) => { setCameraOpen(false); emit(b, "camera"); }} />
      )}
    </>
  );
}
