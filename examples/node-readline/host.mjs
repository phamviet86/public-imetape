import { appendFileSync } from "node:fs";
import { createInterface } from "node:readline";

const rl = createInterface({ input: process.stdin, output: process.stdout, prompt: "ready> " });
rl.on("line", (text) => {
  appendFileSync(process.env.IMETAPE_RESULT_FILE, JSON.stringify(text) + "\n");
  rl.prompt();
});
rl.prompt();
