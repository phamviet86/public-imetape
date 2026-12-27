// A one-line terminal input that survives any way its bytes are cut.
import { StringDecoder } from "node:string_decoder";

const TOKEN = /\x1b\[[0-?]*[ -/]*[@-~]|\x1bO.|[^\x1b]/gsu;
const UNFINISHED = /\x1b(\[[0-?]*[ -/]*|O)?$/;

export class LineInput {
  chars = []; // one item per code point, never half an emoji
  cursor = 0;
  #decoder = new StringDecoder("utf8");
  #rest = ""; // an escape sequence whose end has not arrived

  // Apply one read. Return the lines that were submitted in it.
  feed(data) {
    // 1. Keep incomplete characters and escape sequences for the next read.
    let text = this.#rest + this.#decoder.write(data);
    const cut = text.search(UNFINISHED);
    this.#rest = cut < 0 ? "" : text.slice(cut);
    if (cut >= 0) text = text.slice(0, cut);
    // 2. Apply every key in order, each one to the state the last one left.
    const submitted = [];
    for (const [key] of text.matchAll(TOKEN)) {
      if (key === "\r") {
        submitted.push(this.chars.join(""));
        this.chars = [];
        this.cursor = 0;
      } else if (key === "\x7f" || key === "\b") {
        if (this.cursor > 0) this.chars.splice(--this.cursor, 1);
      } else if (key === "\x1b[D") {
        this.cursor = Math.max(0, this.cursor - 1);
      } else if (key === "\x1b[C") {
        this.cursor = Math.min(this.chars.length, this.cursor + 1);
      } else if (key >= " " && key[0] !== "\x1b") {
        this.chars.splice(this.cursor++, 0, key);
      }
    }
    return submitted;
  }
}

if (import.meta.main) {
  const line = new LineInput();
  process.stdin.setRawMode(true);
  process.stdout.write("> ");
  process.stdin.on("data", (data) => {
    if (data.includes(3)) process.exit();
    for (const text of line.feed(data)) {
      process.stdout.write(`\r\x1b[KRESULT=${JSON.stringify(text)}\r\n`);
    }
    // Draw once per read, after all of it has been applied.
    process.stdout.write(`\r\x1b[K> ${line.chars.join("")}`);
  });
}
