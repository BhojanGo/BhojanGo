// Upload a photo or document to core_api (POST /uploads, multipart). A failure throws an Error whose message is the
// API's reason, or "" (the screen then says "rider.upload.failed" in the rider's language).
// R48 (launch rehearsal): through mobile-core's helper. This used Expo's fetch, which refuses React Native file parts
// ("Unsupported FormDataPart implementation"): no document or delivery photo ever uploaded from this app.
import { uploadFile as upload } from "@bhojango/mobile-core";

export async function uploadFile(uri: string, mime: string, purpose: "delivery_proof" | "rider_document"): Promise<string> {
  return (await upload(uri, mime, purpose)).key;
}
