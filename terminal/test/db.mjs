import { DatabaseSync } from "node:sqlite";
import { readFileSync } from "node:fs";
import { createHmac, randomBytes, randomUUID } from "node:crypto";
export function database() {
  const sql = new DatabaseSync(":memory:");
  sql.exec(
    readFileSync(new URL("../../worker/schema.sql", import.meta.url), "utf8"),
  );
  const migration = readFileSync(
    new URL("../../worker/terminal.sql", import.meta.url),
    "utf8",
  );
  sql.exec(migration);
  sql.exec(migration);
  function prepare(query, args = []) {
    const stmt = sql.prepare(query);
    return {
      bind: (...values) => prepare(query, values),
      first: () => stmt.get(...args),
      all: () => ({ results: stmt.all(...args) }),
      run: () => ({ meta: stmt.run(...args) }),
    };
  }
  return {
    prepare,
    batch: async (stmts) => {
      sql.exec("BEGIN");
      try {
        const r = stmts.map((s) => s.run());
        sql.exec("COMMIT");
        return r;
      } catch (e) {
        sql.exec("ROLLBACK");
        throw e;
      }
    },
  };
}
export const env = () => ({
  TELEGRAM_CHAT_ID: "123",
  TELEGRAM_BOT_TOKEN: "test-only",
  JOURNAL_KEY: randomBytes(32).toString("hex"),
  DB: database(),
});
export function launch(e, id = 123, when = Date.now() / 1000) {
  const p = new URLSearchParams({
    auth_date: String(Math.floor(when)),
    user: JSON.stringify({ id }),
    query_id: randomUUID(),
  });
  p.sort();
  const key = createHmac("sha256", "WebAppData")
    .update(e.TELEGRAM_BOT_TOKEN)
    .digest();
  p.set(
    "hash",
    createHmac("sha256", key)
      .update([...p].map(([k, v]) => k + "=" + v).join("\n"))
      .digest("hex"),
  );
  return p.toString();
}
