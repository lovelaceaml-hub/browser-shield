/**
 * Video Transcription Bridge Module
 * Triggers video download & whisper transcription on local helper (127.0.0.1:8765).
 */

export async function triggerVideoTranscription(videoUrl?: string): Promise<{ success: boolean; message: string }> {
  const url = videoUrl || window.location.href;
  const HELPER_ENDPOINT = "http://127.0.0.1:8765/transcribe";

  try {
    const res = await fetch(HELPER_ENDPOINT, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url })
    });

    if (res.ok) {
      return { success: true, message: "Transcription started on Mac helper server!" };
    } else {
      return { success: false, message: `Helper returned status ${res.status}` };
    }
  } catch {
    return {
      success: false,
      message: "Could not reach local Video Transcriber helper at 127.0.0.1:8765. Make sure helper is running."
    };
  }
}
