// A photo for a problem report (B5): uploaded first, then sent with the report by its key.
// R48 (launch rehearsal): through mobile-core's helper. This used Expo's fetch, which refuses React Native file parts
// ("Unsupported FormDataPart implementation"), so a problem photo never uploaded.
import { uploadFile } from "@bhojango/mobile-core";

export async function uploadPhoto(uri: string, mime: string): Promise<string> {
  try {
    return (await uploadFile(uri, mime, "problem_photo", "problem")).key;
  } catch (e) {
    const m = e instanceof Error ? e.message : "";
    throw new Error(m || "The photo didn't upload. Try again, or send without it.");
  }
}
