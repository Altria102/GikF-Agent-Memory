window.__ModuleLoader__.load({
  id: '@local/agent-memory-panel',
  factory(require) {
    const React = require('react');
    const zod = require('zod');
    const h = React.createElement;

    const PKG = '@local/agent-memory-panel';
    const PANEL_ID = 'agent-memory-panel';
    const NS = 'agentMemoryPanel';
    const PAGE = 60;
    const SUGGEST_DEBOUNCE_MS = 450;
    const GROUP_ORDER = ['系统', 'DSH', '创作', '宿主', '工作'];

    // Inline dictionaries. The web module table cannot `require` this package's
    // own locale/*.json files, and a throwing locale registration must never
    // take the web boot down with it (see the decoration template contract).
    const L10N = {
      zh: {
        entry: '记忆库',
        title: '记忆库',
        stats: '{total} 条 · {hits} 次命中 · {pinned} 置顶',
        searchPlaceholder: '搜索记忆内容或标签',
        search: '搜索',
        clear: '清空',
        refresh: '刷新',
        write: '新建记忆',
        writeTitle: '新建一条记忆',
        contentPlaceholder: '记忆内容（一条事实，约 200 字以内）',
        tagsPlaceholder: '标签，逗号分隔',
        importance: '重要度',
        folderLabel: '归到夹',
        folderPick: '选择一个夹',
        suggestedTo: '建议归到',
        noSuggestion: '没找到同类记忆，请手动选一个夹',
        similarWarn: '和已有这条很像（相似度 {score}）',
        save: '保存',
        cancel: '取消',
        empty: '暂无记忆。',
        emptySearch: '没有匹配的记忆。',
        emptyFolder: '这个夹还空着。',
        allMemories: '全部记忆',
        latest: '最新',
        sortLatest: '最近更新',
        countUnit: '{n} 条',
        more: '加载更多',
        error: '无法访问记忆库：{message}',
        remoteUnavailable: '记忆库服务不可用（remote 未注入）。',
        embedFailed: '已保存，但向量没生成：{note}',
        pickFolderFirst: '先选一个夹再保存。',
        pin: '置顶',
        unpin: '取消置顶',
        pinnedSection: '置顶',
        latestSection: '全部',
        unfiled: '未归类',
        close: '关闭',
        loading: '加载中…',
      },
      en: {
        entry: 'Memory library',
        title: 'Memory library',
        stats: '{total} memories · {hits} hits · {pinned} pinned',
        searchPlaceholder: 'Search memories or tags',
        search: 'Search',
        clear: 'Clear',
        refresh: 'Refresh',
        write: 'New memory',
        writeTitle: 'New memory',
        contentPlaceholder: 'Memory content (one fact, ~200 characters)',
        tagsPlaceholder: 'Tags, comma separated',
        importance: 'Importance',
        folderLabel: 'Folder',
        folderPick: 'Pick a folder',
        suggestedTo: 'Suggested',
        noSuggestion: 'No similar memory — pick a folder yourself',
        similarWarn: 'Very close to an existing memory (similarity {score})',
        save: 'Save',
        cancel: 'Cancel',
        empty: 'No memories yet.',
        emptySearch: 'No memories match the search.',
        emptyFolder: 'This folder is still empty.',
        allMemories: 'All memories',
        latest: 'Latest',
        sortLatest: 'Recently updated',
        countUnit: '{n}',
        more: 'Load more',
        error: 'Failed to reach the memory store: {message}',
        remoteUnavailable: 'The memory store service is unavailable.',
        embedFailed: 'Saved, but no vector was written: {note}',
        pickFolderFirst: 'Pick a folder before saving.',
        pin: 'Pin',
        unpin: 'Unpin',
        pinnedSection: 'Pinned',
        latestSection: 'All',
        unfiled: 'Unfiled',
        close: 'Close',
        loading: 'Loading…',
      },
    };

    // ---- Typed Remote contribution (strict zod codecs; host side uses src-json) ----
    const strict = (create, jsonSchema) => ({ mode: 'strict', typeSymbol: `${PKG}#codec`, create, jsonSchema });
    const FOLDER_PROP = { type: 'string' };

    const TYPERT_REMOTE = {
      package: PKG,
      descriptors: [
        {
          id: `${PKG}#memoryPanelDb/stats`,
          namespace: 'memoryPanelDb',
          method: 'stats',
          service: 'memoryPanelDb',
          invocation: { kind: 'direct' },
          parameters: [],
          result: { mode: 'src-json' },
        },
        {
          id: `${PKG}#memoryPanelDb/folders`,
          namespace: 'memoryPanelDb',
          method: 'folders',
          service: 'memoryPanelDb',
          invocation: { kind: 'direct' },
          parameters: [],
          result: { mode: 'src-json' },
        },
        {
          id: `${PKG}#memoryPanelDb/list`,
          namespace: 'memoryPanelDb',
          method: 'list',
          service: 'memoryPanelDb',
          invocation: { kind: 'direct' },
          parameters: [
            {
              name: 'input',
              wire: 'input',
              source: 'json',
              codec: strict(
                () => zod.object({
                  limit: zod.number().int().optional(),
                  offset: zod.number().int().optional(),
                  folder: zod.string().optional(),
                  sort: zod.string().optional(),
                }),
                {
                  type: 'object',
                  properties: {
                    limit: { type: 'number' },
                    offset: { type: 'number' },
                    folder: FOLDER_PROP,
                    sort: { type: 'string' },
                  },
                  additionalProperties: false,
                },
              ),
            },
          ],
          result: { mode: 'src-json' },
        },
        {
          id: `${PKG}#memoryPanelDb/search`,
          namespace: 'memoryPanelDb',
          method: 'search',
          service: 'memoryPanelDb',
          invocation: { kind: 'direct' },
          parameters: [
            {
              name: 'input',
              wire: 'input',
              source: 'json',
              codec: strict(
                () => zod.object({
                  query: zod.string(),
                  limit: zod.number().int().optional(),
                  offset: zod.number().int().optional(),
                  folder: zod.string().optional(),
                }),
                {
                  type: 'object',
                  properties: {
                    query: { type: 'string' },
                    limit: { type: 'number' },
                    offset: { type: 'number' },
                    folder: FOLDER_PROP,
                  },
                  required: ['query'],
                  additionalProperties: false,
                },
              ),
            },
          ],
          result: { mode: 'src-json' },
        },
        {
          id: `${PKG}#memoryPanelDb/suggest`,
          namespace: 'memoryPanelDb',
          method: 'suggest',
          service: 'memoryPanelDb',
          invocation: { kind: 'direct' },
          parameters: [
            {
              name: 'input',
              wire: 'input',
              source: 'json',
              codec: strict(
                () => zod.object({ content: zod.string() }),
                { type: 'object', properties: { content: { type: 'string' } }, required: ['content'], additionalProperties: false },
              ),
            },
          ],
          result: { mode: 'src-json' },
        },
        {
          id: `${PKG}#memoryPanelDb/insert`,
          namespace: 'memoryPanelDb',
          method: 'insert',
          service: 'memoryPanelDb',
          invocation: { kind: 'direct' },
          parameters: [
            {
              name: 'input',
              wire: 'input',
              source: 'json',
              codec: strict(
                () => zod.object({
                  content: zod.string().min(1),
                  folder: zod.string().min(1),
                  tags: zod.string().optional(),
                  importance: zod.number().optional(),
                }),
                {
                  type: 'object',
                  properties: {
                    content: { type: 'string' },
                    folder: FOLDER_PROP,
                    tags: { type: 'string' },
                    importance: { type: 'number' },
                  },
                  required: ['content', 'folder'],
                  additionalProperties: false,
                },
              ),
            },
          ],
          result: { mode: 'src-json' },
        },
        {
          id: `${PKG}#memoryPanelDb/pin`,
          namespace: 'memoryPanelDb',
          method: 'pin',
          service: 'memoryPanelDb',
          invocation: { kind: 'direct' },
          parameters: [
            {
              name: 'input',
              wire: 'input',
              source: 'json',
              codec: strict(
                () => zod.object({ id: zod.string().min(1), pinned: zod.boolean() }),
                {
                  type: 'object',
                  properties: { id: { type: 'string' }, pinned: { type: 'boolean' } },
                  required: ['id', 'pinned'],
                  additionalProperties: false,
                },
              ),
            },
          ],
          result: { mode: 'src-json' },
        },
        {
          id: `${PKG}#memoryPanelDb/update`,
          namespace: 'memoryPanelDb',
          method: 'update',
          service: 'memoryPanelDb',
          invocation: { kind: 'direct' },
          parameters: [
            {
              name: 'input',
              wire: 'input',
              source: 'json',
              codec: strict(
                () => zod.object({
                  id: zod.string().min(1),
                  importance: zod.number().optional(),
                  tags: zod.string().optional(),
                  content: zod.string().optional(),
                }),
                {
                  type: 'object',
                  properties: {
                    id: { type: 'string' },
                    importance: { type: 'number' },
                    tags: { type: 'string' },
                    content: { type: 'string' },
                  },
                  required: ['id'],
                  additionalProperties: false,
                },
              ),
            },
          ],
          result: { mode: 'src-json' },
        },
      ],
    };

    // ---- Styles: 中式雅致（宣纸 / 墨 / 朱砂），照 tokens.css 搬进来 ----
    function styles() {
      const c = PKG.replace(/[^a-zA-Z0-9]/g, '');
      const root = `.${c}-panel`;
      const dark = `body[data-ds-dark-theme] ${root}, [data-theme="dark"] ${root}`;
      return h('style', null, `
${root} {
  --mp-bg: #EAF0F6;
  --mp-card: #F7F9FC;
  --mp-fg: #10151C;
  --mp-muted: #4F5B69;
  --mp-line: #D5DEE8;
  --mp-primary: #CC4520;
  --mp-primary-fg: #FFFFFF;
  --mp-accent: #2B6CB0;
  --mp-accent-text: #2B6CB0;
  --mp-hover: #E2E9F1;
  --mp-scrim: rgba(16, 21, 28, .38);
  --mp-glass-fill: rgba(255, 255, 255, .55);
  --mp-glass-line: rgba(255, 255, 255, .75);
  --mp-glass-blur: blur(20px);
  --mp-font-title: "PingFang SC", "HarmonyOS Sans SC", "Microsoft YaHei", system-ui, sans-serif;
  --mp-font-body: "PingFang SC", "HarmonyOS Sans SC", "Microsoft YaHei", system-ui, sans-serif;
  --mp-radius: 18px;
  --mp-shadow: 0 10px 30px rgba(16, 21, 28, .10);
  --mp-wash:
    radial-gradient(circle at 26% 8%, rgba(255, 217, 199, .62) 0, transparent 42%),
    radial-gradient(circle at 86% 74%, rgba(201, 226, 255, .68) 0, transparent 48%),
    radial-gradient(circle at 52% 96%, rgba(255, 217, 199, .34) 0, transparent 40%);
  position: relative; overflow: hidden;
  display: flex; flex-direction: column; height: 100%; min-height: 0;
  background: var(--mp-wash), var(--mp-bg);
  color: var(--mp-fg);
  font-family: var(--mp-font-body);
}
${dark} {
  --mp-bg: #0F141A;
  --mp-card: #161C24;
  --mp-fg: #F2F5F9;
  --mp-muted: #A7B2C0;
  --mp-line: #2A333D;
  --mp-primary: #CC4520;
  --mp-primary-fg: #FFFFFF;
  --mp-accent: #7FB3E8;
  --mp-accent-text: #8FC0F0;
  --mp-hover: #1E2630;
  --mp-scrim: rgba(4, 8, 12, .55);
  --mp-glass-fill: rgba(255, 255, 255, .06);
  --mp-glass-line: rgba(255, 255, 255, .14);
  --mp-shadow: 0 10px 30px rgba(0, 0, 0, .35);
  --mp-wash:
    radial-gradient(circle at 20% 15%, rgba(255, 217, 199, .10) 0, transparent 45%),
    radial-gradient(circle at 85% 70%, rgba(201, 226, 255, .10) 0, transparent 50%),
    radial-gradient(circle at 60% 95%, rgba(255, 217, 199, .06) 0, transparent 42%);
}
.${c}-head { flex: none; padding: 18px 24px 14px; border-bottom: 1px solid var(--mp-line); }
.${c}-hl { display: flex; align-items: center; gap: 16px; }
.${c}-titles { flex: none; }
.${c}-title { margin: 0; font: 600 22px/1.3 var(--mp-font-title); letter-spacing: -.01em; }
.${c}-sub { margin: 4px 0 0; font-size: 12px; color: var(--mp-muted); font-variant-numeric: tabular-nums; }
.${c}-search { flex: 1; min-width: 0; display: flex; align-items: center; gap: 8px; height: 34px; padding: 0 11px; border: 1px solid var(--mp-line); border-radius: var(--mp-radius); background: var(--mp-card); box-shadow: var(--mp-shadow); }
.${c}-search svg { flex: none; width: 15px; height: 15px; color: var(--mp-muted); }
.${c}-search input { flex: 1; min-width: 0; height: 28px; border: 0; background: transparent; color: var(--mp-fg); font: inherit; outline: none; }
.${c}-search input::placeholder { color: var(--mp-muted); }
.${c}-new { flex: none; display: inline-flex; align-items: center; gap: 6px; height: 34px; padding: 0 14px; border: 0; border-radius: var(--mp-radius); background: var(--mp-primary); color: var(--mp-primary-fg); font: inherit; font-size: 13px; cursor: pointer; }
.${c}-new svg { width: 14px; height: 14px; }
.${c}-body { flex: 1; min-height: 0; display: grid; grid-template-columns: 236px minmax(0, 1fr); }
.${c}-tree { min-height: 0; overflow-y: auto; padding: 12px 10px 28px; border-right: 1px solid var(--mp-line); }
.${c}-f { display: flex; justify-content: space-between; align-items: center; width: 100%; height: 30px; padding: 0 8px 0 12px; border: 0; border-radius: var(--mp-radius); background: transparent; color: var(--mp-fg); font: inherit; font-size: 13px; text-align: left; cursor: pointer; }
.${c}-f:hover { background: var(--mp-hover); }
.${c}-f.on { background: var(--mp-hover); font-weight: 600; box-shadow: inset 2px 0 0 var(--mp-primary); }
.${c}-f em { font-style: normal; font-size: 12px; color: var(--mp-muted); font-variant-numeric: tabular-nums; }
.${c}-f.${c}-all { color: var(--mp-primary); font-weight: 600; }
.${c}-badge { margin-left: 7px; font-size: 12px; font-weight: 400; color: var(--mp-accent-text); }
.${c}-div { height: 1px; margin: 7px 8px 11px; background: var(--mp-line); }
.${c}-grp + .grp { margin-top: 16px; }
.${c}-grp-h { display: flex; justify-content: space-between; padding: 0 8px 6px; font-size: 12px; font-weight: 600; letter-spacing: .04em; color: var(--mp-muted); }
.${c}-feed { min-height: 0; overflow-y: auto; padding: 14px 24px 40px; }
.${c}-feed-h { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; padding-bottom: 36px; font-size: 12px; color: var(--mp-muted); }
.${c}-feed-h b { font-size: 14px; font-weight: 600; color: var(--mp-fg); }
.${c}-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 38px 10px; align-items: start; }
.${c}-grid-pinned { margin-bottom: 4px; }
.${c}-sec-h { display: flex; align-items: center; gap: 9px; padding: 2px 0 12px; font-size: 12px; color: var(--mp-muted); }
.${c}-sec-bar { flex: none; width: 3px; height: 13px; border-radius: 2px; background: var(--mp-accent-text); }
.${c}-sec-h b { font-size: 13px; font-weight: 600; color: var(--mp-fg); }
.${c}-sec-n { font-variant-numeric: tabular-nums; }
.${c}-sec-div { height: 1px; margin: 6px 0 18px; background: var(--mp-line); }
.${c}-card { position: relative; display: block; padding: 13px 14px; border: 1px solid var(--mp-glass-line); border-radius: var(--mp-radius); background: var(--mp-glass-fill); backdrop-filter: var(--mp-glass-blur); box-shadow: var(--mp-shadow); color: inherit; }
.${c}-card:hover { border-color: rgba(255, 255, 255, .95); }
.${c}-pinned { border-color: color-mix(in srgb, var(--mp-accent) 45%, var(--mp-glass-line)); }
.${c}-tools { position: absolute; top: -30px; right: 8px; z-index: 1; display: flex; align-items: center; gap: 2px; padding: 2px; border: 1px solid var(--mp-glass-line); border-radius: var(--mp-radius); background: var(--mp-glass-fill); backdrop-filter: var(--mp-glass-blur); box-shadow: var(--mp-shadow); opacity: 0; pointer-events: none; transition: opacity .12s ease; }
.${c}-card:hover .${c}-tools, .${c}-tools:focus-within { opacity: 1; pointer-events: auto; }
.${c}-tool { display: inline-flex; align-items: center; justify-content: center; min-width: 24px; height: 24px; padding: 0 4px; border: 0; border-radius: 2px; background: transparent; color: var(--mp-muted); font: inherit; font-size: 12px; cursor: pointer; }
.${c}-tool:hover { background: var(--mp-hover); color: var(--mp-fg); }
.${c}-tool[disabled] { opacity: .35; cursor: default; }
.${c}-tool.on { color: var(--mp-accent-text); }
.${c}-tool svg { width: 14px; height: 14px; }
.${c}-step { display: inline-flex; align-items: center; gap: 1px; }
.${c}-imp { min-width: 22px; text-align: center; font-size: 12px; color: var(--mp-muted); font-variant-numeric: tabular-nums; }
.${c}-where { display: flex; align-items: center; gap: 5px; margin-bottom: 8px; font-size: 12px; color: var(--mp-accent-text); }
.${c}-where::before { content: ""; width: 5px; height: 5px; border-radius: 50%; background: currentColor; }
.${c}-c { font-size: 13.5px; line-height: 1.62; white-space: pre-wrap; word-break: break-word; }
.${c}-m { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 10px; font-size: 12px; color: var(--mp-muted); }
.${c}-m-right { margin-left: auto; display: inline-flex; gap: 10px; }
.${c}-tag { padding: 1px 7px; border: 1px solid var(--mp-line); border-radius: 999px; line-height: 1.7; }
.${c}-mark { background: color-mix(in srgb, var(--mp-accent) 22%, transparent); color: inherit; border-radius: 2px; }
.${c}-empty { padding: 40px 0; text-align: center; font-size: 13px; color: var(--mp-muted); }
.${c}-more { display: flex; justify-content: center; padding: 14px 0 4px; }
.${c}-btn { height: 32px; padding: 0 16px; border: 1px solid var(--mp-line); border-radius: var(--mp-radius); background: var(--mp-bg); color: var(--mp-fg); font: inherit; font-size: 13px; cursor: pointer; }
.${c}-btn:hover { border-color: var(--mp-primary); }
.${c}-btn.pri { border-color: var(--mp-primary); background: var(--mp-primary); color: var(--mp-primary-fg); font-weight: 600; }
.${c}-btn[disabled] { opacity: .45; cursor: default; }
.${c}-err { color: var(--mp-accent-text); font-size: 12px; white-space: pre-wrap; }
.${c}-notice { font-size: 12px; color: var(--mp-accent-text); }
.${c}-scrim { position: absolute; inset: 0; z-index: 20; background: color-mix(in srgb, var(--mp-bg) 62%, transparent); backdrop-filter: blur(2px); display: flex; align-items: center; justify-content: center; padding: 32px; }
.${c}-dlg { width: min(620px, 100%); max-height: 100%; overflow-y: auto; border: 1px solid var(--mp-glass-line); border-radius: var(--mp-radius); background: var(--mp-glass-fill); backdrop-filter: var(--mp-glass-blur); box-shadow: var(--mp-shadow); display: flex; flex-direction: column; }
.${c}-dlg-h { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 16px 18px 12px; border-bottom: 1px solid var(--mp-line); }
.${c}-dlg-t { margin: 0; font: 600 16px/1.4 var(--mp-font-title); letter-spacing: -.01em; }
.${c}-x { flex: none; display: inline-flex; align-items: center; justify-content: center; width: 28px; height: 28px; border: 0; border-radius: var(--mp-radius); background: transparent; color: var(--mp-muted); cursor: pointer; }
.${c}-x:hover { background: var(--mp-hover); color: var(--mp-fg); }
.${c}-x svg { width: 16px; height: 16px; }
.${c}-dlg-b { padding: 16px 18px 18px; display: flex; flex-direction: column; gap: 14px; }
.${c}-ta { width: 100%; box-sizing: border-box; min-height: 132px; resize: vertical; padding: 11px 13px; border: 1px solid var(--mp-line); border-radius: var(--mp-radius); background: var(--mp-bg); color: var(--mp-fg); font: inherit; font-size: 13.5px; line-height: 1.62; outline: none; }
.${c}-ta:focus { border-color: var(--mp-primary); }
.${c}-hint { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 12.5px; color: var(--mp-muted); }
.${c}-chip { display: inline-flex; align-items: center; gap: 6px; height: 26px; padding: 0 10px; border-radius: 999px; background: var(--mp-card); border: 1px solid color-mix(in srgb, var(--mp-accent) 40%, transparent); color: var(--mp-accent-text); font-weight: 600; }
.${c}-chip::before { content: ""; width: 5px; height: 5px; border-radius: 50%; background: currentColor; }
.${c}-warn { display: flex; gap: 9px; padding: 11px 13px; border-radius: var(--mp-radius); background: color-mix(in srgb, var(--mp-accent) 12%, transparent); color: var(--mp-fg); font-size: 12.5px; line-height: 1.55; }
.${c}-warn svg { flex: none; width: 15px; height: 15px; margin-top: 1px; color: var(--mp-accent-text); }
.${c}-warn b { font-weight: 600; }
.${c}-warn p { margin: 3px 0 0; color: var(--mp-muted); }
.${c}-row { display: flex; gap: 10px; align-items: center; }
.${c}-lbl { flex: none; font-size: 12.5px; color: var(--mp-muted); }
.${c}-sel, .${c}-inp { min-width: 0; height: 32px; padding: 0 9px; border: 1px solid var(--mp-line); border-radius: var(--mp-radius); background: var(--mp-bg); color: var(--mp-fg); font: inherit; font-size: 13px; box-sizing: border-box; }
.${c}-sel { flex: 1; }
.${c}-inp { flex: 1; padding: 0 10px; }
.${c}-inp.${c}-num { flex: none; width: 84px; }
.${c}-sel:focus, .${c}-inp:focus { border-color: var(--mp-primary); outline: none; }
.${c}-acts { display: flex; gap: 10px; justify-content: flex-end; padding-top: 2px; }
`);
    }

    const CLS = `.${PKG.replace(/[^a-zA-Z0-9]/g, '')}`;
    const K = (suffix) => CLS.slice(1) + suffix;

    /** Splits `text` on every case-insensitive occurrence of `needle`. */
    function highlight(text, needle) {
      const body = String(text ?? '');
      const q = String(needle ?? '').trim();
      if (!q) return body;
      const hay = body.toLowerCase();
      const pin = q.toLowerCase();
      const at = [];
      let cursor = 0;
      for (;;) {
        const i = hay.indexOf(pin, cursor);
        if (i < 0) break;
        at.push(i);
        cursor = i + pin.length;
      }
      if (at.length === 0) return body;
      const out = [];
      let pos = 0;
      at.forEach((i, k) => {
        if (i > pos) out.push(body.slice(pos, i));
        out.push(h('mark', { key: `m${k}`, className: K('-mark') }, body.slice(i, i + pin.length)));
        pos = i + pin.length;
      });
      if (pos < body.length) out.push(body.slice(pos));
      return out;
    }

    function daysAgo(iso, lang) {
      if (!iso) return '';
      const t = Date.parse(iso);
      if (Number.isNaN(t)) return '';
      const days = Math.floor((Date.now() - t) / 86400000);
      if (lang === 'en') {
        if (days <= 0) return 'today';
        if (days === 1) return 'yesterday';
        return `${days}d ago`;
      }
      if (days <= 0) return '今天';
      if (days === 1) return '昨天';
      return `${days} 天前`;
    }

    // 「最新」徽标按时间戳判定：记住上次已读到的 created_at，只有库里出现更新的
    // 条目才显示。首次打开只写基准，不弹提示。
    const SEEN_KEY = 'agent-memory-panel:last-seen-at';

    function readSeenAt() {
      try {
        return String(window.localStorage.getItem(SEEN_KEY) || '');
      } catch {
        return '';
      }
    }

    function writeSeenAt(iso) {
      try {
        if (iso) window.localStorage.setItem(SEEN_KEY, iso);
        else window.localStorage.removeItem(SEEN_KEY);
      } catch {
        // private mode / storage disabled: the badge simply never appears
      }
    }

    function shortFolder(name) {
      const parts = String(name || '').split(' \u00b7 ');
      return parts.length > 1 ? parts.slice(1).join(' \u00b7 ') : String(name || '');
    }

    function groupOf(name) {
      return String(name || '').split(' \u00b7 ')[0];
    }

    function Panel({ t, api, lang }) {
      const [stats, setStats] = React.useState(null);
      const [folders, setFolders] = React.useState([]);
      const [items, setItems] = React.useState([]);
      const [view, setView] = React.useState('');
      const [query, setQuery] = React.useState('');
      const [error, setError] = React.useState(null);
      const [busy, setBusy] = React.useState(false);
      const [writing, setWriting] = React.useState(false);
      const [draft, setDraft] = React.useState({ content: '', tags: '', importance: 5, folder: '' });
      const [folderTouched, setFolderTouched] = React.useState(false);
      const [suggest, setSuggest] = React.useState(null);
      const [formError, setFormError] = React.useState(null);
      const [notice, setNotice] = React.useState(null);
      const [hasMore, setHasMore] = React.useState(false);
      const seq = React.useRef(0);
      const itemsRef = React.useRef([]);
      const [seenTick, setSeenTick] = React.useState(0);
      const [latestAt, setLatestAt] = React.useState('');

      const fail = React.useCallback((e) => {
        const msg = e && e.message ? e.message : String(e);
        setError(t.error.replace('{message}', msg));
      }, [t]);

      const loadFolders = React.useCallback(async () => {
        if (!api) return;
        try {
          const res = await api.folders();
          const list = Array.isArray(res?.items) ? res.items : [];
          const groups = [];
          for (const f of list) {
            const gname = f.group || groupOf(f.name);
            let g = groups.find((x) => x.name === gname);
            if (!g) {
              g = { name: gname, total: 0, items: [] };
              groups.push(g);
            }
            g.items.push(f);
            g.total += f.count || 0;
          }
          groups.sort((a, b) => {
            const ia = GROUP_ORDER.indexOf(a.name);
            const ib = GROUP_ORDER.indexOf(b.name);
            return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
          });
          for (const g of groups) g.items.sort((a, b) => (b.count || 0) - (a.count || 0));
          setFolders(groups);
        } catch {
          setFolders([]);
        }
      }, [api]);

      const load = React.useCallback(async (q, folder, append = false) => {
        if (!api) return;
        const n = ++seq.current;
        setBusy(true);
        setError(null);
        try {
          if (!append) {
            const [s, newest] = await Promise.all([
              api.stats(),
              api.list({ limit: 1, sort: 'recent' }).catch(() => ({ items: [] })),
            ]);
            if (seq.current !== n) return;
            setStats(s);
            setLatestAt((newest && newest.items && newest.items[0] && newest.items[0].createdAt) || '');
          }
          const offset = append ? itemsRef.current.length : 0;
          const input = { limit: PAGE, offset };
          if (folder) input.folder = folder;
          const page = q && q.trim().length > 0
            ? await api.search({ ...input, query: q.trim() })
            : await api.list(input);
          if (seq.current !== n) return;
          const next = append ? [...itemsRef.current, ...page.items] : page.items;
          itemsRef.current = next;
          setItems(next);
          setHasMore(page.items.length === PAGE);
        } catch (e) {
          if (seq.current === n) fail(e);
        } finally {
          if (seq.current === n) setBusy(false);
        }
      }, [api, fail]);

      React.useEffect(() => { void loadFolders(); }, [loadFolders]);
      React.useEffect(() => { void load('', view); }, [load, view]);

      // Coming back to the panel re-reads the store, so memories written
      // elsewhere show up without pressing Refresh.
      const viewRef = React.useRef(view);
      viewRef.current = view;
      React.useEffect(() => {
        const refresh = () => {
          if (document.visibilityState === 'hidden') return;
          void loadFolders();
          void load('', viewRef.current);
        };
        window.addEventListener('focus', refresh);
        document.addEventListener('visibilitychange', refresh);
        return () => {
          window.removeEventListener('focus', refresh);
          document.removeEventListener('visibilitychange', refresh);
        };
      }, [load, loadFolders]);

      // Live folder/tag inference while the draft is being typed.
      React.useEffect(() => {
        if (!writing || !api) return undefined;
        const content = draft.content.trim();
        if (content.length < 6) {
          setSuggest(null);
          return undefined;
        }
        const timer = setTimeout(() => {
          api.suggest({ content })
            .then((res) => setSuggest(res))
            .catch(() => setSuggest(null));
        }, SUGGEST_DEBOUNCE_MS);
        return () => clearTimeout(timer);
      }, [writing, draft.content, api]);

      // Fill the folder from the suggestion unless one was already chosen.
      React.useEffect(() => {
        if (!suggest || folderTouched) return;
        if (suggest.suggestedFolder) setDraft((d) => (d.folder ? d : { ...d, folder: suggest.suggestedFolder }));
      }, [suggest, folderTouched]);

      const activeFolder = React.useMemo(() => {
        for (const g of folders) {
          const hit = g.items.find((f) => f.name === view);
          if (hit) return { ...hit, group: g.name };
        }
        return null;
      }, [folders, view]);

      const onSearch = () => { void load(query, view); };
      const onKey = (e) => { if (e.key === 'Enter') onSearch(); };
      const onClear = () => { setQuery(''); void load('', view); };
      const onMore = () => { void load(query, view, true); };
      const pick = (name) => {
        setView(name);
        if (name === '' && hasNew) {
          writeSeenAt(latestAt);
          setSeenTick((x) => x + 1);
        }
      };

      const refreshAfterWrite = React.useCallback(async () => {
        await loadFolders();
        await load(query, view);
      }, [loadFolders, load, query, view]);

      const setPinned = React.useCallback(async (item, pinned) => {
        setBusy(true);
        try {
          await api.pin({ id: item.id, pinned });
          await refreshAfterWrite();
        } catch (e) {
          fail(e);
        } finally {
          setBusy(false);
        }
      }, [api, fail, refreshAfterWrite]);

      const bumpImportance = React.useCallback(async (item, delta) => {
        const next = Math.min(10, Math.max(0, (Number(item.importance) || 0) + delta));
        if (next === Number(item.importance)) return;
        setBusy(true);
        try {
          await api.update({ id: item.id, importance: next });
          await refreshAfterWrite();
        } catch (e) {
          fail(e);
        } finally {
          setBusy(false);
        }
      }, [api, fail, refreshAfterWrite]);

      const openWriter = () => {
        setDraft({ content: '', tags: '', importance: 5, folder: view || '' });
        setFolderTouched(false);
        setSuggest(null);
        setFormError(null);
        setNotice(null);
        setWriting(true);
      };
      const closeWriter = () => { setWriting(false); setFormError(null); setNotice(null); };

      const onSave = async () => {
        const content = draft.content.trim();
        if (!api || !content) return;
        if (!draft.folder) {
          setFormError(t.pickFolderFirst);
          return;
        }
        setBusy(true);
        setFormError(null);
        try {
          const res = await api.insert({
            content,
            folder: draft.folder,
            tags: draft.tags.trim(),
            importance: Number(draft.importance) || 5,
          });
          setWriting(false);
          setDraft({ content: '', tags: '', importance: 5, folder: '' });
          setFolderTouched(false);
          setSuggest(null);
          setNotice(res && res.embedded === false && res.embedNote
            ? t.embedFailed.replace('{note}', res.embedNote)
            : null);
          await loadFolders();
          await load(query, view);
        } catch (e) {
          setFormError(e && e.message ? e.message : String(e));
        } finally {
          setBusy(false);
        }
      };

      const total = stats ? stats.total : 0;
      const seenAt = React.useMemo(() => readSeenAt(), [seenTick]);
      const hasNew = seenAt !== '' && latestAt !== ''
        && Date.parse(latestAt) > Date.parse(seenAt);

      React.useEffect(() => {
        if (!latestAt) return;
        if (readSeenAt() === '') writeSeenAt(latestAt);
        setSeenTick((x) => x + 1);
      }, [latestAt]);
      const allFolders = folders.flatMap((g) => g.items);
      const feedTitle = view === '' ? t.allMemories : shortFolder(view);
      const feedGroup = view === '' ? '' : groupOf(view);
      const feedCount = view === '' ? total : (activeFolder ? activeFolder.count : items.length);
      const emptyText = view !== ''
        ? t.emptyFolder
        : (query.trim().length > 0 ? t.emptySearch : t.empty);

      const countText = (n) => t.countUnit.replace('{n}', n);

      return h('div', { className: K('-panel') },
        styles(),
        h('header', { className: K('-head') },
          h('div', { className: K('-hl') },
            h('div', { className: K('-titles') },
              h('h1', { className: K('-title') }, t.title),
              stats && h('p', { className: K('-sub') },
                t.stats.replace('{total}', stats.total).replace('{hits}', stats.hits).replace('{pinned}', stats.pinned)),
            ),
            h('div', { className: K('-search') },
              h('svg', { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round', 'aria-hidden': true },
                h('circle', { cx: 11, cy: 11, r: 7 }), h('path', { d: 'M20 20l-4-4' })),
              h('input', {
                value: query,
                placeholder: t.searchPlaceholder,
                onChange: (e) => setQuery(e.target.value),
                onKeyDown: onKey,
              }),
            ),
            h('button', { className: K('-new'), onClick: openWriter },
              h('svg', { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 2, strokeLinecap: 'round', 'aria-hidden': true },
                h('path', { d: 'M12 5v14M5 12h14' })),
              t.write),
          ),
        ),
        error && h('div', { className: K('-err'), style: { padding: '0 24px 8px' } }, error),
        notice && h('div', { className: K('-notice'), style: { padding: '0 24px 8px' } }, notice),
        h('div', { className: K('-body') },
          h('nav', { className: K('-tree') },
            h('button', {
              className: K('-f') + ' ' + K('-all') + (view === '' ? ' on' : ''),
              onClick: () => pick(''),
              title: t.allMemories,
            },
              h('span', null, t.allMemories, hasNew ? h('b', { className: K('-badge') }, t.latest) : null),
              h('em', null, String(total))),
            h('div', { className: K('-div') }),
            folders.map((g) => h('div', { key: g.name, className: K('-grp') },
              h('div', { className: K('-grp-h') }, h('span', null, g.name), h('span', null, String(g.total))),
              g.items.map((f) => h('button', {
                key: f.name,
                className: K('-f') + (view === f.name ? ' on' : ''),
                onClick: () => pick(f.name),
                title: f.definition ? `${f.name}\n${f.definition}` : f.name,
              },
                h('span', null, shortFolder(f.name)),
                h('em', null, String(f.count)))),
            )),
          ),
          h('div', { className: K('-feed') },
            h('div', { className: K('-feed-h') },
              h('span', null,
                h('b', null, feedTitle),
                feedGroup ? h('span', null, ' · ' + feedGroup) : null,
                h('span', null, ' · ' + countText(feedCount)),
              ),
              h('span', null, t.sortLatest),
            ),
            items.length === 0
              ? h('div', { className: K('-empty') }, busy ? t.loading : emptyText)
              : renderFeed(items, { t, lang, view, query, onPin: setPinned, onBump: bumpImportance }),
            hasMore && h('div', { className: K('-more') },
              h('button', { className: K('-btn'), disabled: busy, onClick: onMore }, t.more)),
          ),
        ),
        writing && h('div', {
          className: K('-scrim'),
          onClick: (e) => { if (e.target === e.currentTarget) closeWriter(); },
        },
          h('div', { className: K('-dlg') },
            h('div', { className: K('-dlg-h') },
              h('h2', { className: K('-dlg-t') }, t.writeTitle),
              h('button', { className: K('-x'), onClick: closeWriter, title: t.close, 'aria-label': t.close },
                h('svg', { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round', 'aria-hidden': true },
                  h('path', { d: 'M6 6l12 12M18 6L6 18' }))),
            ),
            h('div', { className: K('-dlg-b') },
              h('textarea', {
                className: K('-ta'),
                value: draft.content,
                placeholder: t.contentPlaceholder,
                autoFocus: true,
                onChange: (e) => setDraft((d) => ({ ...d, content: e.target.value })),
              }),
              h('div', { className: K('-hint') },
                h('span', null, t.suggestedTo),
                suggest && suggest.suggestedFolder
                  ? h('span', { className: K('-chip') }, shortFolder(suggest.suggestedFolder))
                  : h('span', null, suggest ? t.noSuggestion : ''),
                suggest && suggest.suggestedTags
                  ? h('span', null, suggest.suggestedTags.split(',').map((x) => `#${x}`).join(' '))
                  : null,
              ),
              suggest && suggest.similarTo && h('div', { className: K('-warn') },
                h('svg', { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true },
                  h('path', { d: 'M12 4.5l8.5 15h-17z' }), h('path', { d: 'M12 10v4M12 17h.01' })),
                h('div', null,
                  h('b', null, t.similarWarn.replace('{score}', Number(suggest.similarTo.similarity).toFixed(2))),
                  h('p', null, `${suggest.similarTo.folder || t.unfiled} · ${suggest.similarTo.preview}…`),
                ),
              ),
              h('div', { className: K('-row') },
                h('span', { className: K('-lbl') }, t.folderLabel),
                h('select', {
                  className: K('-sel'),
                  value: draft.folder,
                  onChange: (e) => {
                    setFolderTouched(true);
                    setDraft((d) => ({ ...d, folder: e.target.value }));
                  },
                },
                  h('option', { value: '' }, t.folderPick),
                  allFolders.map((f) => h('option', { key: f.name, value: f.name }, f.name))),
              ),
              h('div', { className: K('-row') },
                h('input', {
                  className: K('-inp'),
                  value: draft.tags,
                  placeholder: t.tagsPlaceholder,
                  onChange: (e) => setDraft((d) => ({ ...d, tags: e.target.value })),
                }),
                h('span', { className: K('-lbl') }, t.importance),
                h('input', {
                  className: K('-inp') + ' ' + K('-num'),
                  type: 'number', min: 0, max: 10,
                  value: draft.importance,
                  onChange: (e) => setDraft((d) => ({ ...d, importance: e.target.value })),
                }),
              ),
              formError && h('div', { className: K('-err') }, formError),
              h('div', { className: K('-acts') },
                h('button', { className: K('-btn'), onClick: closeWriter }, t.cancel),
                h('button', {
                  className: K('-btn') + ' pri',
                  disabled: busy || !draft.content.trim() || !draft.folder,
                  onClick: onSave,
                }, t.save),
              ),
            ),
          ),
        ),
      );
    }

    /** Pinned memories get their own section with a divider; the rest read
     *  newest-first below it. */
    function renderFeed(items, env) {
      const { t, lang, view, query, onPin, onBump } = env;
      const pinned = items.filter((item) => item.pinned === true);
      const rest = items.filter((item) => item.pinned !== true);
      const rows = [];
      if (pinned.length > 0) {
        rows.push(h('div', { className: K('-sec-h') },
          h('i', { className: K('-sec-bar') }),
          h('b', null, t.pinnedSection),
          h('span', { className: K('-sec-n') }, String(pinned.length)),
        ));
        rows.push(h('div', { className: K('-grid') + ' ' + K('-grid-pinned') },
          pinned.map((item) => card(item, { t, lang, view, query, onPin, onBump }))));
        if (rest.length > 0) {
          rows.push(h('div', { className: K('-sec-div') }));
        }
      }
      if (rest.length > 0) {
        if (pinned.length > 0) {
          rows.push(h('div', { className: K('-sec-h') },
            h('i', { className: K('-sec-bar') }),
            h('b', null, t.latestSection),
            h('span', { className: K('-sec-n') }, String(rest.length)),
          ));
        }
        rows.push(h('div', { className: K('-grid') },
          rest.map((item) => card(item, { t, lang, view, query, onPin, onBump }))));
      }
      return rows;
    }

    function card(item, env) {
      const { t, lang, view, query, onPin, onBump } = env;
      const pinned = item.pinned === true;
      const imp = Number(item.importance) || 0;
      return h('article', { key: item.id, className: K('-card') + (pinned ? ' ' + K('-pinned') : '') },
        h('div', { className: K('-tools') },
          h('button', {
            className: K('-tool') + (pinned ? ' on' : ''),
            title: pinned ? t.unpin : t.pin,
            'aria-label': pinned ? t.unpin : t.pin,
            onClick: () => { void onPin(item, !pinned); },
          },
            h('svg', { viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true },
              h('path', { d: 'M9 4h6l-1 6 3 3H7l3-3z' }),
              h('path', { d: 'M12 13v7' })),
          ),
          h('div', { className: K('-step') },
            h('button', {
              className: K('-tool'),
              title: '-1', 'aria-label': '-1',
              disabled: imp <= 0,
              onClick: () => { void onBump(item, -1); },
            }, '\u2212'),
            h('span', { className: K('-imp') }, `I${imp}`),
            h('button', {
              className: K('-tool'),
              title: '+1', 'aria-label': '+1',
              disabled: imp >= 10,
              onClick: () => { void onBump(item, 1); },
            }, '+'),
          ),
        ),
        view === '' && h('div', { className: K('-where') }, item.folder || t.unfiled),
        h('div', { className: K('-c') }, highlight(item.content, query)),
        h('div', { className: K('-m') },
          item.tags && item.tags.split(',').filter(Boolean).map((tag) =>
            h('span', { key: tag, className: K('-tag') }, tag.trim())),
          h('span', { className: K('-m-right') },
            h('span', null, `hits ${item.hits}`),
            h('span', null, daysAgo(item.createdAt, lang))),
        ),
      );
    }

    function Icon({ size }) {
      return h('svg', {
        viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor',
        strokeWidth: 1.6, strokeLinecap: 'round', strokeLinejoin: 'round',
        width: size, height: size, 'aria-hidden': true,
      },
        h('path', { d: 'M4 6.5A2.5 2.5 0 0 1 6.5 4H19v16H6.5A2.5 2.5 0 0 1 4 17.5z' }),
        h('path', { d: 'M8.5 4v8l2.6-1.8L13.7 12V4' }),
      );
    }

    return {
      inject: ['slots', 'locale', 'remote'],
      apply(ctx) {
        const remote = ctx.remote;
        const locale = ctx.locale;
        const lang = (locale && typeof locale.current === 'string' && locale.current.startsWith('en')) ? 'en' : 'zh';
        const t = L10N[lang];

        try {
          ctx.effect(
            () => locale.register(NS, { zh: L10N.zh, en: L10N.en }),
            'agent-memory-panel: locale',
          );
        } catch {
          // best-effort: inline text still renders when the registry refuses it
        }

        let namespace = null;
        let mountError = null;
        let disposeMount = null;

        ctx.effect(() => {
          let alive = true;
          void (async () => {
            try {
              const dispose = await remote.$mount(TYPERT_REMOTE);
              if (!alive) {
                void Promise.resolve(dispose()).catch(() => {});
                return;
              }
              disposeMount = dispose;
            } catch (error) {
              mountError = error;
            }
          })();
          return () => {
            alive = false;
            if (disposeMount) void Promise.resolve(disposeMount()).catch(() => {});
          };
        }, 'agent-memory-panel: remote');

        ctx.inject(['remote.memoryPanelDb'], (scoped) => {
          namespace = scoped.remote.memoryPanelDb;
          return () => {
            namespace = null;
          };
        });

        const call = async (name, input) => {
          if (mountError) throw mountError;
          if (namespace === null) throw new Error(t.remoteUnavailable);
          const result = input === undefined
            ? await namespace[name]()
            : await namespace[name](input);
          if (!result || result.ok !== true) {
            throw new Error(result?.error?.message ?? `${name} failed`);
          }
          return result.value;
        };

        const api = {
          stats: () => call('stats'),
          folders: () => call('folders'),
          list: (input) => call('list', input),
          search: (input) => call('search', input),
          suggest: (input) => call('suggest', input),
          insert: (input) => call('insert', input),
          pin: (input) => call('pin', input),
          update: (input) => call('update', input),
        };

        ctx.slots.inject('sidebar.panellist', () => ctx.slots.register({
          name: 'sidebar.panellist',
          id: PANEL_ID,
          order: 20,
          locale: NS,
          label: () => t.entry,
        }, Icon));

        ctx.slots.inject('main', () => ctx.slots.register({
          name: 'main',
          key: PANEL_ID,
          locale: NS,
          inject: () => ({ t, api, lang }),
        }, Panel));
      },
    };
  },
});
