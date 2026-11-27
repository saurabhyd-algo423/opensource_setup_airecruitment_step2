import { useEffect, useRef, useState } from "react";
import "./AvatarVideo.css";

const ENABLE_AVATAR_VIDEO = true;

export default function AvatarVideo({
  isSpeaking,
  stillSrc = `${import.meta.env.BASE_URL}avatar/avatar-still.png`,
  videoSrc = `${import.meta.env.BASE_URL}avatar/avatar-speaking.mp4`,
}) {
  const videoRef = useRef(null);
  const [videoVisible, setVideoVisible] = useState(false);
  const [videoFailed, setVideoFailed] = useState(false);

  useEffect(() => {
    const video = videoRef.current;
    if (!ENABLE_AVATAR_VIDEO || !video || videoFailed) return undefined;

    let fadeOutTimer;
    let cancelled = false;

    if (isSpeaking) {
      video.currentTime = 0;
      try {
        const playResult = video.play();
        Promise.resolve(playResult).then(
          () => {
            if (!cancelled) setVideoVisible(true);
          },
          () => {
            if (!cancelled) {
              console.error("[DIAG] avatar video failed");
              setVideoFailed(true);
              setVideoVisible(false);
            }
          },
        );
      } catch {
        console.error("[DIAG] avatar video failed");
        setVideoFailed(true);
        setVideoVisible(false);
      }
    } else {
      setVideoVisible(false);
      fadeOutTimer = window.setTimeout(() => {
        video.pause();
        video.currentTime = 0;
      }, 300);
    }

    return () => {
      cancelled = true;
      window.clearTimeout(fadeOutTimer);
    };
  }, [isSpeaking, videoFailed]);

  const handleVideoError = () => {
    console.error("[DIAG] avatar video failed");
    setVideoFailed(true);
    setVideoVisible(false);
  };

  return (
    <div className="avatar-video">
      <img className="avatar-video__layer" src={stillSrc} alt="" />
      {ENABLE_AVATAR_VIDEO && !videoFailed && (
        <video
          ref={videoRef}
          className={`avatar-video__layer avatar-video__motion${videoVisible ? " is-visible" : ""}`}
          src={videoSrc}
          muted
          playsInline
          loop
          preload="auto"
          aria-hidden="true"
          onError={handleVideoError}
        />
      )}
    </div>
  );
}
