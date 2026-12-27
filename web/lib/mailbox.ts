import type { SupabaseClient } from "@supabase/supabase-js";
import { ImapFlow, type MessageStructureObject } from "imapflow";
import { getDocumentProxy } from "unpdf";
import { type File, type Item, holdings, readFile } from "./broker";

type Known = Record<string, File>;
type Memory = { load(): Promise<Known>; save(known: Known): Promise<void> };
type Box<T> = { list(): Promise<number[]>; pdf(id: number): Promise<T> };
const LARGEST = 1_000_000;

/** Reads the emails not read before. A file that looks different is counted and tried again next
 * time. When the mailbox itself fails, everything stops: half a list would show wrong shares. */
export async function readMails<T>(box: Box<T>, known: Known, read: (pdf: T) => Promise<File>) {
  const files: File[] = [];
  let unread = 0;
  for (const id of await box.list()) {
    const pdf = known[id] ? null : await box.pdf(id);
    try {
      files.push((known[id] ??= await read(pdf!)));
    } catch {
      unread++;
    }
  }
  return { files, unread };
}

export async function readPdf(data: Uint8Array): Promise<File> {
  const pdf = await getDocumentProxy(data);
  const pages: Item[][] = [];
  for (let n = 1; n <= Math.min(pdf.numPages, 50); n++) {
    const { items } = await (await pdf.getPage(n)).getTextContent();
    pages.push(items.flatMap((i) => ("str" in i ? [{ x: i.transform[4], y: i.transform[5], str: i.str }] : [])));
  }
  return readFile(pages);
}

const findPdf = (part?: MessageStructureObject): string | undefined => {
  const name = part?.dispositionParameters?.filename ?? part?.parameters?.name ?? "";
  if (/\.pdf$/i.test(name) && (part!.size ?? 0) < LARGEST * 1.4) return part!.part ?? "1";
  for (const child of part?.childNodes ?? []) {
    const found = findPdf(child);
    if (found) return found;
  }
};

/** What was read before, in the person's own row. Without it a visit is only slower. */
export function mailMemory(db: SupabaseClient, id: string): Memory {
  return {
    load: async () => (await db.from("mail_files").select("files").eq("id", id).maybeSingle()).data?.files ?? {},
    save: async (files) => void (await db.from("mail_files").upsert({ id, files })),
  };
}

async function fromGmail(user: string, pass: string, memory: Memory) {
  const known = await memory.load();
  const before = Object.keys(known).length;
  const mail = new ImapFlow({
    host: "imap.gmail.com", port: 993, secure: true, auth: { user, pass }, logger: false,
    connectionTimeout: 10_000, greetingTimeout: 10_000, socketTimeout: 20_000,
  });
  mail.on("error", () => {}); // the waiting call below fails by itself
  const stop = setTimeout(() => mail.close(), 60_000);
  try {
    await mail.connect();
    const everything = (await mail.list()).find((f) => f.specialUse === "\\All")?.path ?? "INBOX";
    await mail.mailboxOpen(everything, { readOnly: true });
    const found = await readMails<Uint8Array>(
      {
        list: async () =>
          (await mail.search(
            { gmraw: 'from:js.com has:attachment {subject:"Equity Trade Confirmation" subject:"Statement of Account"}' },
            { uid: true },
          )) || [],
        pdf: async (id) => {
          const m = await mail.fetchOne(String(id), { bodyStructure: true }, { uid: true });
          const part = m && findPdf(m.bodyStructure);
          if (!part) throw new Error("no PDF file");
          const { content } = // empty when the email has just been deleted
            await mail.download(String(id), part, { uid: true, maxBytes: LARGEST });
          const bits: Buffer[] = [];
          for await (const bit of content ?? []) bits.push(bit as Buffer);
          return new Uint8Array(Buffer.concat(bits));
        },
      },
      known,
      readPdf,
    );
    return { ...holdings(found.files), emails: found.files.length, unread: found.unread };
  } finally {
    clearTimeout(stop);
    mail.close();
    // Also after a failure, so a slow first visit continues where it stopped.
    if (Object.keys(known).length > before) await memory.save(known);
  }
}

let running: ReturnType<typeof fromGmail> | null = null;

/** Two open tabs share one visit to the mailbox, so they never wait for each other. */
export function sharesFromMail(user: string, pass: string, memory: Memory) {
  running ??= fromGmail(user, pass, memory).finally(() => (running = null));
  return running;
}
