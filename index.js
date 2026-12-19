/** Host half: memory store service exposed to the Web panel through Typert. */
import { Service } from '@deepseek-ai/cordis';
import { bindTypertRemote } from '@deepseek-ai/dsh-typert-protocol';
import { DatabaseSync } from 'node:sqlite';
import { statSync, readFileSync } from 'node:fs';
import { webcrypto } from 'node:crypto';
import { Buffer } from 'node:buffer';
import { homedir } from 'node:os';
import { join } from 'node:path';

const REMOTE_METHOD_DESCRIPTOR = '@deepseek-ai/dsh-typert-protocol/remote-methods';
const DEFAULT_DB_PATH = 'F:/【==Altria·GitHub==】/【==个人项目==】/记忆库/memory.db';
const CONFIG_PATH = join(homedir(), '.dsh', 'agent-memory.json');

/** Declare one public instance method as a direct Remote endpoint (plain-JS path, no decorators). */
function markRemote(prototype, method) {
  const marker = Object.freeze({ method, invocation: Object.freeze({ kind: 'direct' }) });
  const previous = Object.getOwnPropertyDescriptor(prototype, REMOTE_METHOD_DESCRIPTOR)?.value;
  const methods = previous
    ? [...previous.methods.filter((m) => m.method !== method), marker]
    : [marker];
  Object.defineProperty(prototype, REMOTE_METHOD_DESCRIPTOR, {
    configurable: true,
    value: Object.freeze({ version: 1, methods: Object.freeze(methods) }),
  });
}

function randomId() {
  const bytes = new Uint8Array(8);
  webcrypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

/** `2026-11-17T14:00:58+00:00` — the exact shape server.py writes.
 *  Millisecond precision would break the lexical `ORDER BY created_at DESC`
 *  the list uses: `.` sorts after `+`, so a newer row would land lower. */
function nowIso() {
  return new Date().toISOString().replace(/\.\d{3}Z$/, '+00:00');
}

// ---------------------------------------------------------------- folders ---
// Mirrors server.py:589-664. CHANGE BOTH SIDES TOGETHER: normalize_folder /
// validate_folder / folder_error live in 【==个人项目==】/记忆库/server.py.

const FOLDER_SEP = ' \u00b7 ';
/** Characters that look like the separator dot but are not U+00B7. */
const MIDDLE_DOTS = ['\u2027', '\u30fb', '\uff65', '\u2219', '\u22c5', '\uff0e', '\u3002'];
const FOLDER_WS = /[\s\u3000\u00a0]+/g;

/** Pre-v5 folder names → current ones. Hints only, never auto-rewrites. */
const OLD_FOLDER_NAMES = {
  '系统与桌面': '系统 · Windows 行为',
  '内核与配置': 'DSH · 故障与机制',
  '工作区治理': '系统 · 目录与清理',
  '人 · 偏好与协作': '宿主 · 偏好与协作',
};

/** NFC → every dot variant becomes U+00B7 → collapse whitespace → one space each side of the dot. */
function normalizeFolder(raw) {
  let s = String(raw ?? '').normalize('NFC');
  for (const ch of MIDDLE_DOTS) s = s.split(ch).join('\u00b7');
  s = s.replace(FOLDER_WS, ' ').trim();
  return s.replace(/\s*\u00b7\s*/g, FOLDER_SEP);
}

/** Comparison key: all whitespace dropped, case-insensitive. */
function squashFolder(text) {
  return String(text ?? '').replace(/\s+/g, '').toLowerCase();
}

/** Levenshtein ratio — the stand-in for difflib.SequenceMatcher.ratio() used for "closest 3". */
function similarity(a, b) {
  const s = String(a ?? '');
  const t = String(b ?? '');
  if (!s.length && !t.length) return 1;
  const prev = new Array(t.length + 1);
  const cur = new Array(t.length + 1);
  for (let j = 0; j <= t.length; j += 1) prev[j] = j;
  for (let i = 1; i <= s.length; i += 1) {
    cur[0] = i;
    for (let j = 1; j <= t.length; j += 1) {
      const cost = s[i - 1] === t[j - 1] ? 0 : 1;
      cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost);
    }
    for (let j = 0; j <= t.length; j += 1) prev[j] = cur[j];
  }
  const dist = prev[t.length];
  const max = Math.max(s.length, t.length) || 1;
  return 1 - dist / max;
}

function folderNames(db) {
  try {
    return db.prepare("SELECT name FROM folders WHERE status = 'active'").all().map((r) => r.name);
  } catch {
    return [];
  }
}

function folderError(raw, norm, names) {
  if (!names.length) return '记忆库还没有 folders 表，请先执行迁移';
  const top3 = [...names].sort((a, b) => similarity(norm, b) - similarity(norm, a)).slice(0, 3);
  const lines = [
    `[夹名校验失败] folder 必须是下列 ${names.length} 个夹之一。`,
    '',
    `你给的是：${raw || '（未提供）'}`,
    `归一化后：${norm || '（空）'}`,
  ];
  // Renamed folders are called out, never silently rewritten — same policy as
  // server.py:594-600 (hint only, never auto-rewrite).
  if (norm) {
    for (const [old, next] of Object.entries(OLD_FOLDER_NAMES)) {
      if (norm.includes(old) || old.includes(norm)) {
        lines.push(`该名字已改名 → ${next}`);
        break;
      }
    }
  }
  lines.push(
    '',
    '最接近的 3 个：',
    ...top3.map((f) => `  - ${f}`),
    '',
    `完整清单（${names.length} 个）：`,
    ...[...names].sort().map((f) => `  - ${f}`),
    '',
    `调用示例：folder="${top3[0]}"`,
  );
  return lines.join('\n');
}

/** Returns the canonical folder name, or throws with the three-part message. */
function validateFolder(db, raw) {
  const names = folderNames(db);
  if (!names.length) throw new Error('记忆库还没有 folders 表，请先执行迁移');
  const norm = normalizeFolder(raw);
  const canon = new Map(names.map((n) => [squashFolder(n), n]));
  const hit = norm ? canon.get(squashFolder(norm)) : undefined;
  if (hit) return hit;
  throw new Error(folderError(raw, norm, names));
}

// ------------------------------------------------------------ text utils ---
// Mirrors server.py:254-297.

const PUNCT_RE = /[\s\u3000,，。;；:：!！?？、"'“”‘’`~@#$%^&*()[\]{}<>|\\/+=_—\-]+/g;
const FTS_STRIP_RE = /["*()[\]^:{}\\/-]/g;
const TAG_SPLIT_RE = /[,，、]+/;
const MAX_CONTENT = 8000;
const MAX_TAGS = 20;
const MAX_TAG_LEN = 40;
/** 3-gram Jaccard at which the panel warns "this looks like an existing memory".
 *  Report-only — the write is never blocked. */
const SIMILAR_HINT = 0.6;

function normText(s) {
  return String(s ?? '').toLowerCase().replace(PUNCT_RE, '');
}

function grams(s, n = 3) {
  const t = normText(s);
  if (t.length < n) return t ? new Set([t]) : new Set();
  const out = new Set();
  for (let i = 0; i <= t.length - n; i += 1) out.add(t.slice(i, i + n));
  return out;
}

function jaccard(a, b) {
  if (!a || !b || a.size === 0 || b.size === 0) return 0;
  let inter = 0;
  for (const g of a) if (b.has(g)) inter += 1;
  return inter / (a.size + b.size - inter);
}

function buildFtsQuery(q) {
  const s = String(q ?? '').replace(FTS_STRIP_RE, ' ').split(/\s+/).filter(Boolean).join(' ');
  if (s.length < 3) return null;
  const seen = new Set();
  const out = [];
  for (let i = 0; i <= s.length - 3; i += 1) {
    const g = s.slice(i, i + 3);
    if (seen.has(g)) continue;
    seen.add(g);
    out.push(g);
  }
  return out.slice(0, 48).map((g) => `"${g}"`).join(' OR ');
}

function parseTags(raw) {
  if (!raw) return [];
  const items = Array.isArray(raw) ? raw : String(raw).split(TAG_SPLIT_RE);
  return items.map((x) => String(x).trim()).filter(Boolean);
}

// ----------------------------------------------------------------- vector ---
// Mirrors server.py:378-462. Same endpoint, same payload, same L2-normalized
// float32 blob layout — otherwise the MCP side cannot read what the panel wrote.

const DEFAULT_CONFIG = {
  api_key: '',
  base_url: 'https://api.siliconflow.cn/v1',
  embed_model: 'BAAI/bge-m3',
  enable_vector: true,
  request_timeout: 30,
};

let cfgCache = { stamp: null, value: null };

function loadApiConfig() {
  let stamp = null;
  try {
    stamp = String(statSync(CONFIG_PATH).mtimeMs);
  } catch {
    stamp = null;
  }
  if (cfgCache.value && stamp !== null && stamp === cfgCache.stamp) return cfgCache.value;
  let value = { ...DEFAULT_CONFIG };
  if (stamp !== null) {
    try {
      const raw = JSON.parse(readFileSync(CONFIG_PATH, 'utf8'));
      if (raw && typeof raw === 'object') value = { ...value, ...raw };
    } catch {
      // a broken config must not take the panel down; defaults still fail closed
    }
  }
  if (process.env.SILICONFLOW_API_KEY) value.api_key = process.env.SILICONFLOW_API_KEY;
  if (process.env.AGENT_MEMORY_BASE_URL) value.base_url = process.env.AGENT_MEMORY_BASE_URL;
  if (process.env.AGENT_MEMORY_NO_VECTOR) value.enable_vector = false;
  cfgCache = { stamp, value };
  return value;
}

function normalizeVec(vec) {
  let sum = 0;
  for (let i = 0; i < vec.length; i += 1) sum += vec[i] * vec[i];
  const norm = Math.sqrt(sum);
  const out = new Float32Array(vec.length);
  if (norm > 0) for (let i = 0; i < vec.length; i += 1) out[i] = vec[i] / norm;
  return out;
}

async function embedText(cfg, text) {
  const url = `${String(cfg.base_url).replace(/\/+$/, '')}/embeddings`;
  const controller = new AbortController();
  const timeoutMs = Math.max(5, Number(cfg.request_timeout ?? 30)) * 1000;
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(url, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${cfg.api_key}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        model: cfg.embed_model,
        input: [String(text).trim() || ' '],
        encoding_format: 'float',
      }),
      signal: controller.signal,
    });
    if (!res.ok) {
      const body = await res.text().catch(() => '');
      throw new Error(`HTTP ${res.status}: ${body.slice(0, 200)}`);
    }
    const payload = await res.json();
    const rows = Array.isArray(payload?.data)
      ? [...payload.data].sort((a, b) => (a?.index ?? 0) - (b?.index ?? 0))
      : [];
    const vec = rows[0]?.embedding;
    if (!Array.isArray(vec) || vec.length === 0) throw new Error('embedding 响应为空');
    return normalizeVec(vec.map(Number));
  } finally {
    clearTimeout(timer);
  }
}

// --------------------------------------------------------------- rows ------

function mapRow(row) {
  return {
    id: row.id,
    content: row.content,
    scope: row.scope,
    folder: row.folder ?? '',
    tags: row.tags ?? '',
    importance: row.importance,
    pinned: row.pinned === 1,
    source: row.source ?? '',
    createdAt: row.created_at ?? '',
    hits: row.hits ?? 0,
  };
}

const LIST_COLUMNS = 'id, content, scope, folder, tags, importance, pinned, source, created_at, hits';
const LIST_COLUMNS_E = 'e.id, e.content, e.scope, e.folder, e.tags, e.importance, e.pinned, e.source, e.created_at, e.hits';

/**
 * The memory store. Every instance field is a plain property: cordis hands the
 * service to Remote callers through a proxy, and a `#private` field would fail
 * its brand check on that proxy.
 */
class MemoryStoreService extends Service {
  static inject = [];

  dbPath = DEFAULT_DB_PATH;
  db = null;
  dbStamp = '';

  constructor(ctx, config) {
    super(ctx, 'memoryPanelDb');
    if (config && typeof config.dbPath === 'string' && config.dbPath.length > 0) {
      this.dbPath = config.dbPath;
    }
    this.typertRemote = bindTypertRemote(this, this.name);
  }

  /** Fingerprint of the database *files*, not just the main one: under WAL every
   *  insert lands in `-wal`, so a main-file-only mtime never notices the MCP
   *  process writing. */
  stamp() {
    const parts = [];
    for (const suffix of ['', '-wal', '-shm']) {
      try {
        parts.push(String(statSync(this.dbPath + suffix).mtimeMs));
      } catch {
        parts.push('-');
      }
    }
    return parts.join('|');
  }

  openDb() {
    let stamp;
    try {
      stamp = this.stamp();
    } catch {
      throw new Error(`memory database not found at ${this.dbPath}`);
    }
    if (this.db && stamp === this.dbStamp) return this.db;
    try {
      this.db?.close();
    } catch {
      // a stale handle that refuses to close must not block the reopen
    }
    // Read-write: WAL keeps concurrent readers working while the panel inserts.
    this.db = new DatabaseSync(this.dbPath);
    this.db.exec('PRAGMA busy_timeout = 4000');
    this.dbStamp = stamp;
    return this.db;
  }

  async stats() {
    const row = this.openDb()
      .prepare(
        `SELECT COUNT(*) AS total,
                COALESCE(SUM(hits), 0) AS hits,
                COALESCE(SUM(pinned), 0) AS pinned
         FROM entries WHERE status = 'active'`,
      )
      .get();
    return { total: row.total, hits: row.hits, pinned: row.pinned };
  }

  /** Active folders with their live entry counts. `group` is the part before the
   *  separator dot: the folders table has no group column (schema v5 keeps the
   *  grouping inside the name). */
  async folders() {
    const db = this.openDb();
    let rows = [];
    try {
      rows = db
        .prepare(
          `SELECT f.name AS name, f.definition AS definition,
                  (SELECT COUNT(*) FROM entries e
                    WHERE e.folder = f.name AND e.status = 'active') AS count
           FROM folders f WHERE f.status = 'active' ORDER BY f.name`,
        )
        .all();
    } catch {
      rows = [];
    }
    return {
      items: rows.map((r) => ({
        name: r.name,
        count: r.count ?? 0,
        definition: r.definition ?? '',
        group: String(r.name).split(FOLDER_SEP)[0],
      })),
    };
  }

  async list(input) {
    const limit = Math.min(Math.max(input?.limit ?? 50, 1), 200);
    const offset = Math.max(Number(input?.offset ?? 0) || 0, 0);
    const folder = String(input?.folder ?? '').trim();
    // sort=recent: pure newest-first, ignoring pinning. The panel uses this with
    // limit 1 to learn the genuinely latest created_at for its "new memories"
    // badge — the default order puts pinned rows first and would hide it.
    const recent = String(input?.sort ?? '') === 'recent';
    const order = recent ? 'created_at DESC' : 'pinned DESC, created_at DESC';
    const db = this.openDb();
    const rows = folder
      ? db
        .prepare(
          `SELECT ${LIST_COLUMNS} FROM entries WHERE status = 'active' AND folder = ?
           ORDER BY ${order} LIMIT ? OFFSET ?`,
        )
        .all(folder, limit, offset)
      : db
        .prepare(
          `SELECT ${LIST_COLUMNS} FROM entries WHERE status = 'active'
           ORDER BY ${order} LIMIT ? OFFSET ?`,
        )
        .all(limit, offset);
    return { items: rows.map(mapRow) };
  }

  async search(input) {
    const limit = Math.min(Math.max(input?.limit ?? 30, 1), 100);
    const offset = Math.max(Number(input?.offset ?? 0) || 0, 0);
    const query = String(input?.query ?? '').trim();
    const folder = String(input?.folder ?? '').trim();
    const db = this.openDb();
    const folderClause = folder ? ' AND folder = ?' : '';
    if (query.length < 3) {
      const like = `%${query}%`;
      const params = folder ? [like, like, folder, limit, offset] : [like, like, limit, offset];
      const rows = db
        .prepare(
          `SELECT ${LIST_COLUMNS} FROM entries
           WHERE status = 'active' AND (content LIKE ? OR tags LIKE ?)${folderClause}
           ORDER BY pinned DESC, created_at DESC LIMIT ? OFFSET ?`,
        )
        .all(...params);
      return { items: rows.map(mapRow) };
    }
    const escaped = query.replace(/["'()*]/g, ' ');
    let rows;
    try {
      const params = folder ? [escaped, folder, limit, offset] : [escaped, limit, offset];
      rows = db
        .prepare(
          `SELECT ${LIST_COLUMNS_E}
           FROM entries_fts f JOIN entries e ON e.rowid = f.rowid
           WHERE entries_fts MATCH ? AND e.status = 'active'
             ${folder ? 'AND e.folder = ?' : ''}
           ORDER BY e.pinned DESC, rank LIMIT ? OFFSET ?`,
        )
        .all(...params);
    } catch {
      rows = [];
    }
    return { items: rows.map(mapRow) };
  }

  /**
   * Infer folder + tags for a draft WITHOUT writing anything.
   * FTS nearest 5 active rows → majority vote on folder; tags by frequency.
   * No candidates, or a tie at the top: `needsFolder: true` instead of guessing.
   */
  async suggest(input) {
    const content = String(input?.content ?? '').trim();
    const empty = { suggestedFolder: '', suggestedTags: '', candidates: [], needsFolder: false, similarTo: null };
    if (content.length < 6) return empty;
    const db = this.openDb();
    // Vote on FTS hits ONLY. The newest-rows fallback in neighbors() is right
    // for duplicate hunting but poison for inference: with an empty folder in
    // play it would label every brand-new topic as whatever was written last.
    const cands = this.ftsNeighbors(db, content, 5);
    const candidates = cands.map((c) => ({
      id: c.id,
      folder: c.folder ?? '',
      preview: String(c.content ?? '').slice(0, 40),
    }));
    const votes = new Map();
    for (const c of cands) {
      const f = c.folder ?? '';
      if (!f) continue;
      votes.set(f, (votes.get(f) ?? 0) + 1);
    }
    let suggestedFolder = '';
    let needsFolder = true;
    if (votes.size > 0) {
      const ranked = [...votes.entries()].sort((a, b) => b[1] - a[1]);
      const tied = ranked.length > 1 && ranked[0][1] === ranked[1][1];
      if (!tied) {
        suggestedFolder = ranked[0][0];
        needsFolder = false;
      }
    }
    const counts = new Map();
    for (const c of cands) {
      for (const tag of parseTags(c.tags)) counts.set(tag, (counts.get(tag) ?? 0) + 1);
    }
    const suggestedTags = [...counts.entries()]
      .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
      .slice(0, 4)
      .map(([tag]) => tag)
      .join(',');
    // Near-duplicate warning belongs HERE, not only on insert: the point is to
    // warn before the row is written, while the draft is still editable.
    return { suggestedFolder, suggestedTags, candidates, needsFolder, similarTo: this.closest(cands, content) };
  }

  /** Highest 3-gram Jaccard against the candidates, when it clears the hint
   *  threshold. Report-only: server.py's 0.90 hard gate has never fired, so
   *  nothing here blocks a write. */
  closest(cands, content) {
    const g = grams(content);
    let best = null;
    for (const c of cands) {
      const score = jaccard(g, grams(c.content));
      if (score >= SIMILAR_HINT && (!best || score > best.similarity)) {
        best = {
          id: c.id,
          folder: c.folder ?? '',
          preview: String(c.content ?? '').slice(0, 40),
          similarity: Math.round(score * 1000) / 1000,
        };
      }
    }
    return best;
  }

  /** FTS top-N active rows for a draft. Empty when the draft yields no usable
   *  trigram query — which is exactly the "brand-new topic" signal. */
  ftsNeighbors(db, content, limit) {
    const fq = buildFtsQuery(content);
    if (!fq) return [];
    try {
      return db
        .prepare(
          `SELECT e.id, e.content, e.folder, e.tags
           FROM entries_fts f JOIN entries e ON e.rowid = f.rowid
           WHERE entries_fts MATCH ? AND e.status = 'active'
           ORDER BY bm25(entries_fts) LIMIT ?`,
        )
        .all(fq, limit);
    } catch {
      return [];
    }
  }

  /** FTS top-N for a draft, topped up with the newest rows when FTS is short.
   *  Only for duplicate hunting: it must see recent rows even when the trigram
   *  overlap is thin, so it is never used to vote on a folder. */
  neighbors(db, content, limit) {
    const rows = this.ftsNeighbors(db, content, limit);
    if (rows.length < limit) {
      const seen = new Set(rows.map((r) => r.id));
      const fallback = db
        .prepare(
          `SELECT id, content, folder, tags FROM entries
           WHERE status = 'active' ORDER BY updated_at DESC LIMIT ?`,
        )
        .all(30);
      for (const row of fallback) {
        if (rows.length >= limit) break;
        if (seen.has(row.id)) continue;
        rows.push(row);
        seen.add(row.id);
      }
    }
    return rows.slice(0, limit);
  }

  /**
   * Write one memory. Folder is REQUIRED and validated against the folders
   * table; near-duplicates are reported in `similarTo` but never blocked (the
   * 0.90 hard gate in server.py has never fired on real data).
   */
  async insert(input) {
    const contentRaw = String(input?.content ?? '').trim();
    if (contentRaw.length === 0) throw new Error('content must not be empty');
    const db = this.openDb();
    const folder = validateFolder(db, input?.folder ?? '');
    const content = contentRaw.slice(0, MAX_CONTENT);
    const tags = parseTags(input?.tags).slice(0, MAX_TAGS).map((t) => t.slice(0, MAX_TAG_LEN)).join(',');
    const importance = Math.min(Math.max(Math.round(Number(input?.importance ?? 5)) || 5, 0), 10);

    const cands = this.neighbors(db, content, 5);
    const similarTo = this.closest(cands, content);

    const id = `mem_${randomId()}`;
    const ts = nowIso();
    const result = db
      .prepare(
        `INSERT INTO entries (id, content, scope, tags, folder, importance, pinned, status,
                              source, source_path, char_start, char_end, created_at, updated_at,
                              last_hit_at, hits, merged_from)
         VALUES (?, ?, 'global', ?, ?, ?, 0, 'active', 'panel', '', -1, -1, ?, ?, '', 0, '')`,
      )
      .run(id, content, tags, folder, importance, ts, ts);
    // The stamp changes with every write, so the next read reopens the snapshot.
    this.dbStamp = '';

    const embedded = await this.embedInto(id, content);
    return {
      ok: result.changes === 1,
      id,
      folder,
      tags,
      similarTo,
      embedded: embedded.embedded,
      embedNote: embedded.note,
    };
  }

  /** Best-effort embedding. A failure never blocks the insert: the row stays
   *  visible through FTS and `memory_reindex` backfills the vector later. */
  async embedInto(id, content) {
    const cfg = loadApiConfig();
    if (cfg.enable_vector === false) return { embedded: false, note: '向量已关闭（enable_vector=false）' };
    if (!cfg.api_key) return { embedded: false, note: '未配置 api_key，跳过向量' };
    if (!String(cfg.base_url ?? '').startsWith('http')) return { embedded: false, note: 'base_url 无效，跳过向量' };
    try {
      const vec = await embedText(cfg, content);
      const db = this.openDb();
      db.prepare(
        `INSERT OR REPLACE INTO embeddings (entry_id, model, dim, vec, created_at)
         VALUES (?, ?, ?, ?, ?)`,
      ).run(id, String(cfg.embed_model ?? DEFAULT_CONFIG.embed_model), vec.length, Buffer.from(vec.buffer), nowIso());
      this.dbStamp = '';
      return { embedded: true, note: '' };
    } catch (error) {
      const msg = error && error.message ? error.message : String(error);
      return { embedded: false, note: `向量生成失败，可稍后 reindex 回填：${msg}` };
    }
  }

  /** Toggle pinning. Pinned rows sort first in the default list order. */
  async pin(input) {
    const id = String(input?.id ?? '').trim();
    if (!id) throw new Error('id must not be empty');
    const pinned = input?.pinned === true ? 1 : 0;
    const db = this.openDb();
    const result = db
      .prepare('UPDATE entries SET pinned = ?, updated_at = ? WHERE id = ?')
      .run(pinned, nowIso(), id);
    this.dbStamp = '';
    if (result.changes !== 1) throw new Error(`no memory with id ${id}`);
    return { ok: true, id, pinned: pinned === 1 };
  }

  /** Edit one row in place: importance / tags / content.
   *  Folder changes are deliberately out of scope — they move folder counts and
   *  need the folder validation the insert path already does. */
  async update(input) {
    const id = String(input?.id ?? '').trim();
    if (!id) throw new Error('id must not be empty');
    const sets = [];
    const params = [];
    if (input?.importance !== undefined) {
      const importance = Math.min(Math.max(Math.round(Number(input.importance)) || 0, 0), 10);
      sets.push('importance = ?');
      params.push(importance);
    }
    if (input?.content !== undefined) {
      const content = String(input.content).trim();
      if (content.length === 0) throw new Error('content must not be empty');
      sets.push('content = ?');
      params.push(content.slice(0, MAX_CONTENT));
    }
    if (input?.tags !== undefined) {
      const tags = parseTags(input.tags).slice(0, MAX_TAGS).map((t) => t.slice(0, MAX_TAG_LEN)).join(',');
      sets.push('tags = ?');
      params.push(tags);
    }
    if (sets.length === 0) throw new Error('nothing to update');
    sets.push('updated_at = ?');
    params.push(nowIso());
    params.push(id);
    const db = this.openDb();
    const result = db.prepare(`UPDATE entries SET ${sets.join(', ')} WHERE id = ?`).run(...params);
    this.dbStamp = '';
    if (result.changes !== 1) throw new Error(`no memory with id ${id}`);
    return { ok: true, id };
  }
}

markRemote(MemoryStoreService.prototype, 'stats');
markRemote(MemoryStoreService.prototype, 'folders');
markRemote(MemoryStoreService.prototype, 'list');
markRemote(MemoryStoreService.prototype, 'search');
markRemote(MemoryStoreService.prototype, 'suggest');
markRemote(MemoryStoreService.prototype, 'insert');
markRemote(MemoryStoreService.prototype, 'pin');
markRemote(MemoryStoreService.prototype, 'update');

/** The Service class is the plugin body: cordis starts it with (ctx, config). */
export default MemoryStoreService;
