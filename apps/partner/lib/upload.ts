// Upload a photo or document to core_api (POST /uploads, multipart): the shared helper (mobile-core, R48).
// A failure throws an Error whose message is the API's reason, or "" (the screen then says "partner.upload.failed").
import { uploadFile as upload, urls, type Uploaded } from "@bhojango/mobile-core";

export type { Uploaded };

export function uploadFile(uri: string, mime: string, purpose: "partner_document" | "menu_photo"): Promise<Uploaded> {
  return upload(uri, mime, purpose);
}

/** A menu photo's address for the item's image_url: core_api's public path, made absolute. */
export function menuPhotoUrl(publicPath: string): string {
  return `${urls.core}${publicPath}`;
}
