// A small stand-in for Cloudflare D1 on node:sqlite, enough for the fetcher's queries: prepare/bind/all/first/run
// and batch (as one transaction, like D1). Schema comes from ../../migrations, applied the way cloudstore.migrate
// does it (comment-only lines dropped, the rest run as one script).
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { DatabaseSync } from "node:sqlite";

type V = string | number | null | bigint | Uint8Array;

class Stmt {
  constructor(private db: DatabaseSync, readonly sql: string, readonly params: V[] = []) {}
  bind(...ps: unknown[]) {
    return new Stmt(this.db, this.sql, ps.map((p) => (p === undefined ? null : typeof p === "boolean" ? Number(p) : (p as V))));
  }
  async all<T>() {
    return { results: this.db.prepare(this.sql).all(...this.params) as T[], success: true, meta: {} };
  }
  async first<T>() {
    return (this.db.prepare(this.sql).get(...this.params) ?? null) as T | null;
  }
  async run() {
    const r = this.db.prepare(this.sql).run(...this.params);
    return { success: true, results: [], meta: { changes: Number(r.changes) } };
  }
  runSync() {
    return this.db.prepare(this.sql).run(...this.params);
  }
}

export class D1Shim {
  readonly db = new DatabaseSync(":memory:");
  batches = 0;
  prepare(sql: string) {
    return new Stmt(this.db, sql);
  }
  async batch(stmts: Stmt[]) {
    this.batches++;
    this.db.exec("BEGIN");
    try {
      const out = stmts.map((s) => s.runSync());
      this.db.exec("COMMIT");
      return out.map((r) => ({ success: true, results: [], meta: { changes: Number(r.changes) } }));
    } catch (e) {
      this.db.exec("ROLLBACK");
      throw e;
    }
  }
  rows<T = Record<string, unknown>>(sql: string, ...ps: V[]): T[] {
    return this.db.prepare(sql).all(...ps) as T[];
  }
  asD1(): D1Database {
    return this as unknown as D1Database;
  }
}

export function migratedDb(): D1Shim {
  const shim = new D1Shim();
  const dir = join(import.meta.dirname, "..", "..", "migrations");
  for (const f of readdirSync(dir).filter((f) => f.endsWith(".sql")).sort()) {
    const sql = readFileSync(join(dir, f), "utf8").split("\n").filter((l) => !l.trimStart().startsWith("--")).join("\n");
    shim.db.exec(sql);
  }
  return shim;
}
