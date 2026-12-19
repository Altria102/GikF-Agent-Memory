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
        detailTitle: '条目详情',
        detailEmpty: '从中间列表选择一条记忆查看全文。',
        ovTag: '📎',
        ovTitle: '总览',
        ovCollapse: '收起总览',
        ovExpand: '展开总览',
        healthOv: '总览',
        healthNever: '从未命中',
        healthNeverGo: '点击查看从未命中的条目',
        healthArchived: '已归档',
        healthLast: '最近整理',
        archivedTitle: '归档',
        archivedEmpty: '归档区是空的。',
        restore: '还原',
        tagCloudTitle: '标签',
        denseToggle: '切换密度',
        denseCompact: '紧凑',
        denseComfort: '舒适',
        staleMark: '从未命中',
        mergedBadge: '⧉ 由 {n} 条合并而来',
        mergedView: '查看留底原文',
        mergedHide: '收起留底',
        srcOpen: '打开来源：',
        impHigh: '重要度高',
        impMid: '重要度中',
        impLow: '重要度低',
        pin: '置顶',
        unpin: '取消置顶',
        cancelPin: '取消置顶',
        mergedBadge: '⧉ 由 {n} 条合并',
        mergedView: '查看留底原文',
        mergedHide: '收起留底',
        mergedEmpty: '该条目没有合并历史。',
        unfiled: '未归类',
        close: '关闭',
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
        detailTitle: 'Entry detail',
        detailEmpty: 'Select an entry in the middle list to read it here.',
        ovTag: '📎',
        ovTitle: 'Overview',
        ovCollapse: 'Collapse overview',
        ovExpand: 'Expand overview',
        healthOv: 'Overviews',
        healthNever: 'Never hit',
        healthNeverGo: 'Show never-hit entries',
        healthArchived: 'Archived',
        healthLast: 'Last sweep',
        archivedTitle: 'Archive',
        archivedEmpty: 'The archive is empty.',
        restore: 'Restore',
        tagCloudTitle: 'Tags',
        denseToggle: 'Toggle density',
        denseCompact: 'Compact',
        denseComfort: 'Comfortable',
        staleMark: 'never hit',
        mergedBadge: '⧉ merged from {n}',
        mergedView: 'View prior versions',
        mergedHide: 'Hide prior versions',
        srcOpen: 'Open source:',
        impHigh: 'High importance',
        impMid: 'Medium importance',
        impLow: 'Low importance',
        pin: 'Pin',
        unpin: 'Unpin',
        cancelPin: 'Unpin',
        mergedBadge: '⧉ merged from {n}',
        mergedView: 'View prior versions',
        mergedHide: 'Hide prior versions',
        mergedEmpty: 'This entry has no merge history.',
        unfiled: 'Unfiled',
        close: 'Close',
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
          id: `${PKG}#memoryPanelDb/archived`,
          namespace: 'memoryPanelDb',
          method: 'archived',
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
                }),
                {
                  type: 'object',
                  properties: {
                    limit: { type: 'number' },
                    offset: { type: 'number' },
                    folder: FOLDER_PROP,
                  },
                  additionalProperties: false,
                },
              ),
            },
          ],
          result: { mode: 'src-json' },
        },
        {
          id: `${PKG}#memoryPanelDb/restore`,
          namespace: 'memoryPanelDb',
          method: 'restore',
          service: 'memoryPanelDb',
          invocation: { kind: 'direct' },
          parameters: [
            {
              name: 'input',
              wire: 'input',
              source: 'json',
              codec: strict(
                () => zod.object({ id: zod.string().min(1) }),
                {
                  type: 'object',
                  properties: { id: { type: 'string' } },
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

    // ---- Styles: B1 Linear 精密仪表（深色优先 / 细边框 / 单强调色），spec #7 ----
    function styles() {
      const c = PKG.replace(/[^a-zA-Z0-9]/g, '');
      const root = `.${c}-panel`;
      const dark = `body[data-ds-dark-theme] ${root}, [data-theme="dark"] ${root}`;
      return h('style', null, `
${root} {
  --mp-bg: #F2F4F7;
  --mp-card: #FFFFFF;
  --mp-fg: #1A2029;
  --mp-muted: #67747F;
  --mp-line: #E3E7EC;
  --mp-primary: #CC4520;
  --mp-primary-fg: #FFFFFF;
  --mp-accent: #CC4520;
  --mp-accent-text: #B23A17;
  --mp-hover: #E9EDF1;
  --mp-font-title: "PingFang SC", "HarmonyOS Sans SC", "Microsoft YaHei", system-ui, sans-serif;
  --mp-font-body: "PingFang SC", "HarmonyOS Sans SC", "Microsoft YaHei", system-ui, sans-serif;
  --mp-radius: 8px;
  --mp-shadow: 0 1px 3px rgba(16, 21, 28, .06);
  position: relative; overflow: hidden;
  display: flex; flex-direction: column; height: 100%; min-height: 0;
  background: var(--mp-bg);
  color: var(--mp-fg);
  font-family: var(--mp-font-body);
}
${dark} {
  --mp-bg: #0E1116;
  --mp-card: #151A21;
  --mp-fg: #E8ECF1;
  --mp-muted: #7D8A9C;
  --mp-line: #232B36;
  --mp-primary: #CC4520;
  --mp-primary-fg: #FFFFFF;
  --mp-accent: #CC4520;
  --mp-accent-text: #E06B47;
  --mp-hover: #1A222C;
  --mp-shadow: 0 1px 3px rgba(0, 0, 0, .30);
}
.${c}-head { flex: none; padding: 16px 20px 12px; border-bottom: 1px solid var(--mp-line); background: var(--mp-card); }
.${c}-hl { display: flex; align-items: center; gap: 16px; }
.${c}-titles { flex: none; }
.${c}-title { margin: 0; font: 600 20px/1.3 var(--mp-font-title); letter-spacing: -.01em; }
.${c}-sub { margin: 4px 0 0; font-size: 12px; color: var(--mp-muted); font-variant-numeric: tabular-nums; }
.${c}-search { flex: 1; min-width: 0; display: flex; align-items: center; gap: 8px; height: 32px; padding: 0 11px; border: 1px solid var(--mp-line); border-radius: var(--mp-radius); background: var(--mp-bg); }
.${c}-search svg { flex: none; width: 15px; height: 15px; color: var(--mp-muted); }
.${c}-search input { flex: 1; min-width: 0; height: 26px; border: 0; background: transparent; color: var(--mp-fg); font: inherit; outline: none; }
.${c}-search input:focus { outline: none; }
.${c}-search:focus-within { border-color: var(--mp-primary); }
.${c}-search input::placeholder { color: var(--mp-muted); }
.${c}-body { flex: 1; min-height: 0; display: grid; grid-template-columns: 216px minmax(0, 1fr) 300px; }
@media (max-width: 1100px) { .${c}-body { grid-template-columns: 200px minmax(0, 1fr); } .${c}-detail { display: none; } }
.${c}-tree { min-height: 0; overflow-y: auto; padding: 12px 10px 28px; border-right: 1px solid var(--mp-line); background: var(--mp-card); }
.${c}-f { display: flex; justify-content: space-between; align-items: center; width: 100%; height: 30px; padding: 0 8px 0 12px; border: 0; border-radius: var(--mp-radius); background: transparent; color: var(--mp-fg); font: inherit; font-size: 13px; text-align: left; cursor: pointer; }
.${c}-f:hover { background: var(--mp-hover); }
.${c}-f.on { background: var(--mp-hover); font-weight: 600; box-shadow: inset 2px 0 0 var(--mp-primary); }
.${c}-f em { font-style: normal; font-size: 12px; color: var(--mp-muted); font-variant-numeric: tabular-nums; }
.${c}-f.${c}-all { color: var(--mp-primary); font-weight: 600; }
.${c}-badge { margin-left: 7px; font-size: 12px; font-weight: 400; color: var(--mp-accent-text); }
.${c}-div { height: 1px; margin: 7px 8px 11px; background: var(--mp-line); }
.${c}-grp + .grp { margin-top: 16px; }
.${c}-grp-h { display: flex; justify-content: space-between; padding: 0 8px 6px; font-size: 12px; font-weight: 600; letter-spacing: .04em; color: var(--mp-muted); }
.${c}-feed { min-height: 0; overflow-y: auto; padding: 14px 18px 40px; }
.${c}-feed-h { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; padding-bottom: 12px; font-size: 12px; color: var(--mp-muted); }
.${c}-feed-h b { font-size: 14px; font-weight: 600; color: var(--mp-fg); }
.${c}-rows { display: flex; flex-direction: column; }
.${c}-sec-h { display: flex; align-items: center; gap: 9px; padding: 2px 0 8px; font-size: 12px; color: var(--mp-muted); }
.${c}-sec-bar { flex: none; width: 3px; height: 13px; border-radius: 2px; background: var(--mp-accent-text); }
.${c}-sec-h b { font-size: 13px; font-weight: 600; color: var(--mp-fg); }
.${c}-sec-n { font-variant-numeric: tabular-nums; }
.${c}-sec-div { height: 1px; margin: 8px 0 10px; background: var(--mp-line); }
.${c}-row { display: flex; align-items: center; gap: 8px; width: 100%; padding: 7px 10px; border: 0; border-radius: 8px; background: transparent; color: var(--mp-fg); font: inherit; font-size: 12.5px; text-align: left; cursor: pointer; }
.${c}-row:hover { background: var(--mp-hover); }
.${c}-row-sel { background: var(--mp-hover); box-shadow: inset 2px 0 0 var(--mp-primary); }
.${c}-row-pinned .${c}-row-c::before { content: "●"; color: var(--mp-accent-text); font-size: 9px; margin-right: 6px; vertical-align: 2px; }
.${c}-row-where { flex: none; max-width: 110px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 11px; color: var(--mp-muted); }
.${c}-row-c { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.${c}-row-t { flex: none; font-size: 11px; color: var(--mp-muted); font-variant-numeric: tabular-nums; }
.${c}-mark { background: color-mix(in srgb, var(--mp-accent) 22%, transparent); color: inherit; border-radius: 2px; }
.${c}-health { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 0 0 10px; font-size: 11.5px; color: var(--mp-muted); font-variant-numeric: tabular-nums; }
.${c}-health-i { display: inline-flex; align-items: center; gap: 4px; padding: 2px 8px; border: 1px solid var(--mp-line); border-radius: 999px; }
.${c}-health-btn { border: 0; background: transparent; font: inherit; color: var(--mp-muted); cursor: pointer; padding: 2px 8px; }
.${c}-health-btn:hover { background: var(--mp-hover); color: var(--mp-fg); }
.${c}-health-warn { border-color: color-mix(in srgb, var(--mp-primary) 45%, var(--mp-line)); }
.${c}-health-stale { color: var(--mp-primary); }
.${c}-ov { margin: 0 0 10px; border: 1px solid var(--mp-line); border-radius: 10px; background: var(--mp-card); }
.${c}-ov-h { display: flex; align-items: center; gap: 8px; width: 100%; padding: 7px 10px; border: 0; border-radius: 10px; background: transparent; color: var(--mp-fg); font: inherit; font-size: 12.5px; text-align: left; cursor: pointer; }
.${c}-ov-h:hover { background: var(--mp-hover); }
.${c}-ov-tag { flex: none; }
.${c}-ov-t { font-weight: 600; }
.${c}-ov-arrow { margin-left: auto; color: var(--mp-muted); font-size: 11px; }
.${c}-ov-b { padding: 0 12px 10px; font-size: 12.5px; line-height: 1.65; color: var(--mp-muted); white-space: pre-wrap; word-break: break-word; max-height: 200px; overflow-y: auto; }
.${c}-tagcloud { margin-top: 14px; }
.${c}-tagc { display: inline-block; margin: 0 4px 4px 0; padding: 1px 9px; border: 1px solid var(--mp-line); border-radius: 999px; background: transparent; color: var(--mp-muted); font: inherit; font-size: 11.5px; cursor: pointer; }
.${c}-tagc:hover { border-color: var(--mp-primary); color: var(--mp-fg); }
.${c}-tagc.on { border-color: var(--mp-primary); background: color-mix(in srgb, var(--mp-primary) 14%, transparent); color: var(--mp-primary); font-weight: 600; }
.${c}-dens { border: 0; background: transparent; color: var(--mp-muted); font: inherit; font-size: 11.5px; cursor: pointer; padding: 2px 6px; border-radius: 6px; }
.${c}-dens:hover { background: var(--mp-hover); color: var(--mp-fg); }
.${c}-row-dense { padding: 3px 10px; }
.${c}-row-stale { color: var(--mp-primary); }
.${c}-merged { border: 1px solid var(--mp-line); border-radius: 10px; padding: 8px 10px; }
.${c}-merged-badge { font-size: 12px; color: var(--mp-accent-text); font-weight: 600; margin-bottom: 6px; }
.${c}-merged-tog { border: 0; background: transparent; color: var(--mp-accent-text); font: inherit; font-size: 11.5px; cursor: pointer; padding: 0; text-decoration: underline; }
.${c}-merged-body { margin-top: 8px; max-height: 220px; overflow-y: auto; display: flex; flex-direction: column; gap: 8px; }
.${c}-merged-item { font-size: 11.5px; line-height: 1.55; color: var(--mp-muted); border-top: 1px dashed var(--mp-line); padding-top: 6px; white-space: pre-wrap; word-break: break-word; }
.${c}-merged-item b { color: var(--mp-accent-text); }
.${c}-src { border: 0; background: transparent; color: var(--mp-accent-text); font: inherit; font-size: 11.5px; cursor: pointer; padding: 0; text-align: left; text-decoration: underline; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.${c}-heat { display: inline-flex; height: 5px; width: 44px; border-radius: 3px; overflow: hidden; flex: none; }
.${c}-heat i { display: block; height: 100%; }
.${c}-heat-hi { background: #3FB984; }
.${c}-heat-mid { background: #D4A03C; }
.${c}-heat-low { background: var(--mp-line); }
.${c}-empty-go { display: flex; justify-content: center; gap: 8px; margin-top: 12px; }
.${c}-detail { min-height: 0; overflow-y: auto; padding: 14px 14px 40px; border-left: 1px solid var(--mp-line); background: var(--mp-card); display: flex; flex-direction: column; gap: 12px; }
.${c}-detail-h { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; }
.${c}-detail-h b { font-size: 13px; font-weight: 600; color: var(--mp-fg); }
.${c}-detail-meta { font-size: 11px; color: var(--mp-muted); font-variant-numeric: tabular-nums; }
.${c}-detail-none { font-size: 12.5px; color: var(--mp-muted); padding: 18px 0; }
.${c}-detail-where { font-size: 12px; color: var(--mp-muted); }
.${c}-detail-c { font-size: 13px; line-height: 1.7; white-space: pre-wrap; word-break: break-word; color: var(--mp-fg); }
.${c}-detail-tags { display: flex; flex-wrap: wrap; gap: 6px; }
.${c}-detail-acts { display: flex; gap: 8px; margin-top: auto; padding-top: 10px; }
.${c}-tag { padding: 1px 7px; border: 1px solid var(--mp-line); border-radius: 999px; line-height: 1.7; font-size: 12px; color: var(--mp-muted); }
.${c}-empty { padding: 40px 0; text-align: center; font-size: 13px; color: var(--mp-muted); }
.${c}-more { display: flex; justify-content: center; padding: 14px 0 4px; }
.${c}-btn { height: 30px; padding: 0 14px; border: 1px solid var(--mp-line); border-radius: 8px; background: var(--mp-bg); color: var(--mp-fg); font: inherit; font-size: 12.5px; cursor: pointer; }
.${c}-btn:hover { border-color: var(--mp-primary); }
.${c}-btn.pri { border-color: var(--mp-primary); background: var(--mp-primary); color: var(--mp-primary-fg); font-weight: 600; }
.${c}-btn[disabled] { opacity: .45; cursor: default; }
.${c}-err { color: var(--mp-accent-text); font-size: 12px; white-space: pre-wrap; }
.${c}-notice { font-size: 12px; color: var(--mp-accent-text); }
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
      const [selected, setSelected] = React.useState(null);
      const [showPrior, setShowPrior] = React.useState(false);
      const [notice, setNotice] = React.useState(null);
      const [hasMore, setHasMore] = React.useState(false);
      const [overview, setOverview] = React.useState(null);
      const [showArchived, setShowArchived] = React.useState(false);
      const [dense, setDense] = React.useState(() => {
        try { return window.localStorage.getItem('amp-dense') === '1'; } catch { return false; }
      });
      const [activeTag, setActiveTag] = React.useState('');
      const searchRef = React.useRef(null);
      const [ovCollapsed, setOvCollapsed] = React.useState(() => {
        try { return window.localStorage.getItem('amp-overview-collapsed') === '1'; } catch { return false; }
      });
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

      const load = React.useCallback(async (q, folder, append = false, arch = false) => {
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
          let page;
          if (arch && !(q && q.trim())) {
            page = await api.archived(input);
          } else if (q && q.trim()) {
            page = await api.search({ ...input, query: q.trim() });
          } else {
            page = await api.list(input);
          }
          if (seq.current !== n) return;
          const next = append ? [...itemsRef.current, ...page.items] : page.items;
          itemsRef.current = next;
          setItems(next);
          setOverview(!arch && (!q || !q.trim()) ? (page.overview || null) : null);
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

      const activeFolder = React.useMemo(() => {
        for (const g of folders) {
          const hit = g.items.find((f) => f.name === view);
          if (hit) return { ...hit, group: g.name };
        }
        return null;
      }, [folders, view]);

      const onSearch = () => { void load(query, view, false, showArchived); };
      const onKey = (e) => { if (e.key === 'Enter') onSearch(); };
      const onMore = () => { void load(query, view, true, showArchived); };

      // Keyboard: / focuses search, Esc clears selection, 1-9 jumps to the
      // first nine folders of the sidebar. Inert while typing in an input.
      React.useEffect(() => {
        const flat = folders.flatMap((g) => g.items);
        const onGlobalKey = (e) => {
          const tag = (e.target && e.target.tagName || '').toLowerCase();
          if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
          if (e.key === '/') {
            e.preventDefault();
            if (searchRef.current) searchRef.current.focus();
          } else if (e.key === 'Escape') {
            setSelected(null);
            setShowPrior(false);
          } else if (/^[1-9]$/.test(e.key)) {
            const target = flat[Number(e.key) - 1];
            if (target) pick(target.name);
          }
        };
        window.addEventListener('keydown', onGlobalKey);
        return () => window.removeEventListener('keydown', onGlobalKey);
      }, [folders]);
      const pick = (name) => {
        setView(name);
        setSelected(null);
        setShowArchived(false);
        if (name === '' && hasNew) {
          writeSeenAt(latestAt);
          setSeenTick((x) => x + 1);
        }
      };
      const openArchived = () => {
        setShowArchived(true);
        setSelected(null);
        void load('', view, false, true);
      };

      const refreshAfterWrite = React.useCallback(async () => {
        await loadFolders();
        await load(query, view);
      }, [loadFolders, load, query, view]);

      const setPinned = React.useCallback(async (item, pinned) => {
        setBusy(true);
        try {
          await api.pin({ id: item.id, pinned });
          setSelected((s) => (s && s.id === item.id ? { ...s, pinned } : s));
          await refreshAfterWrite();
        } catch (e) {
          fail(e);
        } finally {
          setBusy(false);
        }
      }, [api, fail, refreshAfterWrite]);

      const restoreOne = React.useCallback(async (item) => {
        setBusy(true);
        try {
          await api.restore({ id: item.id });
          setSelected(null);
          await refreshAfterWrite();
          if (showArchived) await load('', view, false, true);
          setNotice(null);
        } catch (e) {
          fail(e);
        } finally {
          setBusy(false);
        }
      }, [api, fail, refreshAfterWrite, showArchived, view]);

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
      const feedTitle = showArchived ? t.archivedTitle : (view === '' ? t.allMemories : shortFolder(view));
      const feedGroup = showArchived ? '' : (view === '' ? '' : groupOf(view));
      const feedCount = showArchived ? items.length : (view === '' ? total : (activeFolder ? activeFolder.count : items.length));
      const emptyText = showArchived ? t.archivedEmpty
        : (view !== ''
          ? t.emptyFolder
          : (query.trim().length > 0 ? t.emptySearch : t.empty));

      const countText = (n) => t.countUnit.replace('{n}', n);

      const emptyNode = busy
        ? h('div', { className: K('-empty') }, t.loading)
        : h('div', { className: K('-empty') },
          emptyText,
          !showArchived && h('div', { className: K('-empty-go') },
            h('button', { className: K('-tagc'), onClick: () => { setQuery(''); setView(''); setActiveTag(''); void load('', '', false, false); } }, t.allMemories),
            h('button', { className: K('-tagc'), onClick: openArchived }, t.archivedTitle)));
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
                ref: searchRef,
                value: query,
                placeholder: t.searchPlaceholder,
                onChange: (e) => setQuery(e.target.value),
                onKeyDown: onKey,
              }),
            ),
          ),
        ),
        error && h('div', { className: K('-err'), style: { padding: '0 24px 8px' } }, error),
        notice && h('div', { className: K('-notice'), style: { padding: '0 24px 8px' } }, notice),
        h('div', { className: K('-body') },
          h('nav', { className: K('-tree') },
            h('button', {
              className: K('-f') + ' ' + K('-all') + (view === '' && !showArchived ? ' on' : ''),
              onClick: () => pick(''),
              title: t.allMemories,
            },
              h('span', null, t.allMemories, hasNew ? h('b', { className: K('-badge') }, t.latest) : null),
              h('em', null, String(total))),
            h('button', {
              className: K('-f') + (showArchived ? ' on' : ''),
              onClick: openArchived,
              title: t.archivedTitle,
            },
              h('span', null, t.archivedTitle),
              h('em', null, String(stats ? stats.archived : 0))),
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
                f.heat && (f.heat.hi + f.heat.mid + f.heat.low) > 0 && h('span', { className: K('-heat') },
                  h('i', { className: K('-heat-hi'), style: { width: `${(f.heat.hi / f.count) * 100}%` } }),
                  h('i', { className: K('-heat-mid'), style: { width: `${(f.heat.mid / f.count) * 100}%` } }),
                  h('i', { className: K('-heat-low'), style: { width: `${(f.heat.low / f.count) * 100}%` } }))),
            )),
            stats && stats.topTags && stats.topTags.length > 0 && h('div', { className: K('-tagcloud') },
              h('div', { className: K('-grp-h') }, h('span', null, t.tagCloudTitle)),
              stats.topTags.flatMap((tt) => tt.tags.split(',').filter(Boolean))
                .filter((tag, i, arr) => arr.indexOf(tag) === i).slice(0, 10)
                .map((tag) => h('button', {
                  key: tag,
                  className: K('-tagc') + (activeTag === tag ? ' on' : ''),
                  onClick: () => {
                    const next = activeTag === tag ? '' : tag;
                    setActiveTag(next);
                    setSelected(null);
                    void load(next ? `__tag__:${next}` : '', view, false, showArchived);
                  },
                }, `#${tag}`))),
            ),
          ),
          h('div', { className: K('-feed') },
            h('div', { className: K('-feed-h') },
              h('span', null,
                h('b', null, feedTitle),
                feedGroup ? h('span', null, ' · ' + feedGroup) : null,
                h('span', null, ' · ' + countText(feedCount)),
              ),
              h('button', {
                className: K('-dens'),
                onClick: () => {
                  setDense((d) => {
                    try { window.localStorage.setItem('amp-dense', d ? '0' : '1'); } catch {}
                    return !d;
                  });
                },
                title: t.denseToggle,
              }, dense ? t.denseComfort : t.denseCompact),
            ),
            stats && h('div', { className: K('-health') },
              h('span', { className: K('-health-i') + (stats.foldersWithOverview >= stats.foldersTotal ? '' : ' ' + K('-health-warn')) },
                `${t.healthOv}: ${stats.foldersWithOverview}/${stats.foldersTotal}`),
              h('button', {
                className: K('-health-i') + ' ' + K('-health-btn') + (stats.neverHit > 0 ? ' ' + K('-health-stale') : ''),
                title: t.healthNeverGo,
                onClick: () => { setQuery('__never_hit__'); void load('__never_hit__', view); },
              }, `${t.healthNever}: ${stats.neverHit}`),
              h('span', { className: K('-health-i') },
                `${t.healthArchived}: ${stats.archived}`),
              stats.lastConsolidated && h('span', { className: K('-health-i') },
                `${t.healthLast}: ${daysAgo(stats.lastConsolidated, lang)}`),
            ),
            view !== '' && !query.trim() && overview && h('div', { className: K('-ov') },
              h('button', {
                className: K('-ov-h'),
                onClick: () => {
                  setOvCollapsed((c) => {
                    try { window.localStorage.setItem('amp-overview-collapsed', c ? '0' : '1'); } catch {}
                    return !c;
                  });
                },
                title: ovCollapsed ? t.ovExpand : t.ovCollapse,
              },
                h('span', { className: K('-ov-tag') }, t.ovTag),
                h('span', { className: K('-ov-t') }, t.ovTitle),
                h('span', { className: K('-ov-arrow') }, ovCollapsed ? '▸' : '▾')),
              !ovCollapsed && h('div', { className: K('-ov-b') },
                String(overview.content || '').replace(/^【总览[^】]*】[^：]*：?/, '').trim()),
            ),
            items.length === 0
              ? emptyNode
              : renderFeed(items, { t, lang, view, query, selected, onSelect: setSelected, showArchived, dense }),
            hasMore && h('div', { className: K('-more') },
              h('button', { className: K('-btn'), disabled: busy, onClick: onMore }, t.more)),
          ),
          renderDetail(selected, { t, lang, query, onPin: setPinned, busy, showArchived, onRestore: restoreOne }),
        ),
      );
    }

    /** Middle list: one compact row per entry. Pinned first (divider), then
     *  newest-first. Row = title line (clamped) + time. No importance, no hits. */
    function renderFeed(items, env) {
      const { t, lang, view, query, selected, onSelect, showArchived } = env;
      const pinned = showArchived ? [] : items.filter((item) => item.pinned === true);
      const rest = showArchived ? items : items.filter((item) => item.pinned !== true);
      const rows = [];
      if (pinned.length > 0) {
        rows.push(h('div', { className: K('-sec-h') },
          h('i', { className: K('-sec-bar') }),
          h('b', null, t.pin),
          h('span', { className: K('-sec-n') }, String(pinned.length)),
        ));
        rows.push(h('div', { className: K('-rows') + ' ' + K('-rows-pinned') },
          pinned.map((item) => row(item, { t, lang, view, query, selected, onSelect }))));
      }
      if (rest.length > 0) {
        if (pinned.length > 0) {
          rows.push(h('div', { className: K('-sec-div') }));
        }
        rows.push(h('div', { className: K('-rows') },
          rest.map((item) => row(item, { t, lang, view, query, selected, onSelect }))));
      }
      return rows;
    }

    /** One compact list row. Stale = never hit and older than 60 days. */
    function row(item, env) {
      const { t, lang, view, query, selected, onSelect, dense } = env;
      const isSel = selected && selected.id === item.id;
      const title = String(item.content || '').replace(/\s+/g, ' ').trim();
      const stale = (Number(item.hits) || 0) === 0 && ageDaysOf(item.createdAt) > 60;
      return h('button', {
        key: item.id,
        className: K('-row') + (isSel ? ' ' + K('-row-sel') : '') + (item.pinned ? ' ' + K('-row-pinned') : '') + (dense ? ' ' + K('-row-dense') : ''),
        onClick: () => onSelect(item),
        title: title,
      },
        view === '' && h('span', { className: K('-row-where') }, item.folder ? shortFolder(item.folder) : t.unfiled),
        h('span', { className: K('-row-c') }, highlight(title, query)),
        h('span', { className: K('-row-t') + (stale ? ' ' + K('-row-stale') : '') },
          stale ? `${daysAgo(item.createdAt, lang)} · ${t.staleMark}` : daysAgo(item.createdAt, lang)),
      );
    }

    function ageDaysOf(iso) {
      const t = Date.parse(iso);
      if (!Number.isFinite(t)) return 0;
      return Math.max(0, Math.round((Date.now() - t) / 86400000));
    }

    /** Right detail column: full text of the selected entry + actions. */
    function renderDetail(sel, env) {
      const { t, lang, query, onPin, busy, showArchived, onRestore } = env;
      if (!sel) {
        return h('aside', { className: K('-detail') + ' ' + K('-detail-empty') },
          h('div', { className: K('-detail-h') }, h('b', null, t.detailTitle)),
          h('div', { className: K('-detail-none') }, t.detailEmpty),
        );
      }
      const pinned = sel.pinned === true;
      const mergedFrom = String(sel.mergedFrom || '');
      const priorParts = mergedFrom ? mergedFrom.split('|').filter((p) => p.trim().length > 0) : [];
      const imp = Number(sel.importance) || 0;
      const impTier = imp >= 8 ? t.impHigh : imp >= 4 ? t.impMid : t.impLow;
      return h('aside', { className: K('-detail') },
        h('div', { className: K('-detail-h') },
          h('b', null, t.detailTitle),
          h('span', { className: K('-detail-meta') },
            `${daysAgo(sel.createdAt, lang)} · ${impTier}`),
        ),
        h('div', { className: K('-detail-where') }, sel.folder || t.unfiled),
        h('div', { className: K('-detail-c') }, highlight(sel.content, query)),
        priorParts.length > 0 && h('div', { className: K('-merged') },
          h('div', { className: K('-merged-badge') }, t.mergedBadge.replace('{n}', String(priorParts.length))),
          h('button', {
            className: K('-merged-tog'),
            onClick: () => setShowPrior((s) => !s),
          }, showPrior ? t.mergedHide : t.mergedView),
          showPrior && h('div', { className: K('-merged-body') },
            priorParts.map((p, i) => h('div', { key: i, className: K('-merged-item') },
              h('b', null, `#${i + 1}`), ' ', p)))),
        sel.sourcePath && h('button', {
          className: K('-src'),
          title: sel.sourcePath,
          onClick: () => {
            try { window.open(`file:///${sel.sourcePath.replace(/\\/g, '/')}`); } catch {}
          },
        }, `${t.srcOpen} ${sel.sourcePath.split(/[\\/]/).pop()}`),
        (sel.tags && sel.tags.split(',').filter(Boolean).length > 0) && h('div', { className: K('-detail-tags') },
          sel.tags.split(',').filter(Boolean).map((tag) =>
            h('span', { key: tag, className: K('-tag') }, tag.trim()))),
        h('div', { className: K('-detail-acts') },
          showArchived
            ? h('button', {
                className: K('-btn') + ' pri',
                disabled: busy,
                onClick: () => { void onRestore(sel); },
              }, t.restore)
            : h('button', {
                className: K('-btn') + (pinned ? ' pri' : ''),
                disabled: busy,
                onClick: () => { void onPin(sel, !pinned); },
              }, pinned ? t.unpin : t.pin),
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
          pin: (input) => call('pin', input),
          archived: (input) => call('archived', input),
          restore: (input) => call('restore', input),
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
