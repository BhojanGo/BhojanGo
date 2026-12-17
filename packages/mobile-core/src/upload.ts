// R48 (launch rehearsal): a file upload to core_api (POST /uploads, multipart) for every app.
// The apps' global fetch (Expo's) refuses React Native's {uri, name, type} file parts ("Unsupported FormDataPart
// implementation"): R39 fixed it in the restaurant app only, so a delivery partner's documents and delivery photos,
// and a customer's problem photos, never uploaded. React Native's XMLHttpRequest sends them.
import { urls, useSession } from "./session";

export type UploadPurpose = "partner_document" | "menu_photo" | "rider_document" | "delivery_proof" | "problem_photo";
export interface Uploaded {
  key: string;
  /** Menu photos only: where anyone can load it on core_api ("/api/v1/uploads/menu-photo/..."). */
  public_path?: string;
}

/** One multipart POST through React Native's XMLHttpRequest (not fetch: see above). */
export function postForm(url: string, form: FormData, token: string | null): Promise<{ status: number; text: string }> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", url);
    if (token) xhr.setRequestHeader("authorization", `Bearer ${token}`);
    xhr.onload = () => resolve({ status: xhr.status, text: xhr.responseText });
    xhr.onerror = () => reject(new TypeError("Network request failed"));
    xhr.ontimeout = () => reject(new TypeError("Network request failed"));
    xhr.timeout = 60000;
    xhr.send(form);
  });
}

export function uploadExt(mime: string): string {
  return mime === "application/pdf" ? "pdf" : mime === "image/png" ? "png" : mime === "image/webp" ? "webp" : "jpg";
}

/** Upload one file; a failure throws an Error whose message is the API's reason, or "" (the screen words it). */
export async function uploadFile(uri: string, mime: string, purpose: UploadPurpose, name = "upload"): Promise<Uploaded> {
  const send = (token: string | null) => {
    const form = new FormData();
    form.append("purpose", purpose);
    // React Native's FormData takes {uri, name, type} for a file.
    form.append("file", { uri, name: `${name}.${uploadExt(mime)}`, type: mime } as unknown as Blob);
    return postForm(`${urls.core}/api/v1/uploads`, form, token);
  };
  let res = await send(useSession.getState().accessToken);
  if (res.status === 401) res = await send(await useSession.getState().refresh());
  let body: (Uploaded & { detail?: { message?: string } | string }) | null = null;
  try {
    body = JSON.parse(res.text) as Uploaded & { detail?: { message?: string } | string };
  } catch {
    body = null;
  }
  if (res.status < 200 || res.status >= 300 || !body?.key) {
    const d = body?.detail;
    throw new Error(typeof d === "string" ? d : d?.message ?? "");
  }
  return { key: body.key, public_path: body.public_path };
}
