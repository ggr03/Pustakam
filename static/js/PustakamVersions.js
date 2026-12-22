/* Pustakam (पुस्तकम्) — browse the previous versions of a note, see what changed, restore one */
const PustakamVersions = (() => {
    const $ = id => document.getElementById(id);
    let noteId, items = [], chosen = 0, onRestore;

    /** Line by line: which lines were removed, added or kept (longest common subsequence). */
    function diff(a, b) {
        const x = a.split('\n'), y = b.split('\n'), out = [];
        let s = 0, ex = x.length, ey = y.length;
        while (s < ex && s < ey && x[s] === y[s]) s++;
        while (ex > s && ey > s && x[ex - 1] === y[ey - 1]) { ex--; ey--; }
        for (let i = 0; i < s; i++) out.push([' ', x[i]]);
        const n = ex - s, m = ey - s;
        if (n * m > 4e6) {                                       // very long rewrite: show it as one block
            for (let i = s; i < ex; i++) out.push(['-', x[i]]);
            for (let j = s; j < ey; j++) out.push(['+', y[j]]);
        } else {
            const w = m + 1, t = new Uint32Array((n + 1) * w);
            for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--)
                t[i * w + j] = x[s + i] === y[s + j] ? t[(i + 1) * w + j + 1] + 1 : Math.max(t[(i + 1) * w + j], t[i * w + j + 1]);
            let i = 0, j = 0;
            while (i < n || j < m) {
                if (i < n && j < m && x[s + i] === y[s + j]) { out.push([' ', x[s + i]]); i++; j++; }
                else if (i < n && (j >= m || t[(i + 1) * w + j] >= t[i * w + j + 1])) out.push(['-', x[s + i++]]);
                else out.push(['+', y[s + j++]]);
            }
        }
        for (let i = ex; i < x.length; i++) out.push([' ', x[i]]);
        return out;
    }

    const who = s => ({ app: 'you, in the browser', onedrive: 'OneDrive sync', import: 'import' })[s] || s;
    const when = v => { const d = new Date(v.at * 1000), p = n => String(n).padStart(2, '0'); return `${P.isoDate(d)} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`; };

    function line(cls, sign, text) {
        const d = document.createElement('div'), g = document.createElement('span');
        d.className = `dl ${cls}`; g.className = 'dg'; g.textContent = sign; d.append(g, text || '\u200b');
        return d;
    }

    /** Shows what changed when this version was saved, compared with the one before it. */
    function show(i) {
        chosen = i;
        const v = items[i], before = items[i + 1];
        [...$('versions-list').children].forEach((el, k) => el.setAttribute('aria-selected', String(k === i)));
        const facts = [`Saved ${when(v)} by ${who(v.source)}`];
        if (before && before.title !== v.title) facts.push(`Title: “${before.title}” → “${v.title}”`);
        if (before && before.tags.join() !== v.tags.join()) facts.push(`Tags: ${before.tags.join(', ') || 'none'} → ${v.tags.join(', ') || 'none'}`);
        const lines = before ? diff(before.content, v.content) : v.content.split('\n').map(t => [' ', t]);
        const plus = lines.filter(l => l[0] === '+').length, minus = lines.filter(l => l[0] === '-').length;
        facts.push(before ? `${plus} line${plus === 1 ? '' : 's'} added, ${minus} removed` : 'Oldest version kept: nothing earlier to compare with');
        $('versions-info').replaceChildren(...facts.map(t => Object.assign(document.createElement('div'), { textContent: t })));
        const box = $('versions-diff'); box.replaceChildren();
        // unchanged stretches are folded, three lines of context stay
        const near = lines.map((l, k) => !before || lines.slice(Math.max(0, k - 3), k + 4).some(q => q[0] !== ' '));
        for (let k = 0; k < lines.length; k++) {
            if (near[k]) { box.append(line({ '+': 'add', '-': 'del', ' ': '' }[lines[k][0]], lines[k][0], lines[k][1])); continue; }
            const from = k; while (k + 1 < lines.length && !near[k + 1]) k++;
            const hidden = lines.slice(from, k + 1), b = document.createElement('button');
            b.className = 'fold'; b.textContent = `${hidden.length} unchanged line${hidden.length === 1 ? '' : 's'}`;
            b.addEventListener('click', () => b.replaceWith(...hidden.map(l => line('', ' ', l[1]))));
            box.append(b);
        }
        $('versions-restore').hidden = i === 0;
        $('versions-note').textContent = i === 0 ? 'This is the current text.' : 'Restoring keeps the current text as a version.';
    }

    async function open(id, done) {
        let r;
        try { r = await P.api(`/api/notes/${id}/versions`); }
        catch (e) { P.toast(P.offline() ? 'Earlier versions are kept on the server. Open the online version to see them.' : e.message, 'warn'); return; }
        noteId = id; onRestore = done;
        items = [{ ...r.current, content: r.current.content || '', at: r.current.updated_at }, ...r.versions.map(v => ({ ...v, at: v.saved_at }))];
        $('versions-title').textContent = `Versions of “${r.current.title}”`;
        $('versions-list').replaceChildren(...items.map((v, i) => {
            const b = document.createElement('button'), t = document.createElement('b'), s = document.createElement('small');
            b.setAttribute('role', 'option'); t.textContent = i === 0 ? 'Current' : when(v); s.textContent = i === 0 ? when(v) : who(v.source);
            b.append(t, s); b.addEventListener('click', () => show(i));
            return b;
        }));
        show(0); $('versions').showModal();
    }

    document.addEventListener('DOMContentLoaded', () => {
        $('versions-close').addEventListener('click', () => $('versions').close());
        $('versions').addEventListener('click', e => { if (e.target === $('versions')) $('versions').close(); });
        $('versions').addEventListener('keydown', e => e.stopPropagation());     // Esc closes this, not the editor
        $('versions-restore').addEventListener('click', async () => {
            try { await P.api(`/api/notes/${noteId}/versions/${items[chosen].id}/restore`, { method: 'POST' }); }
            catch (e) { P.toast(`Restore failed: ${e.message}`, 'error'); return; }
            $('versions').close(); P.toast('Version restored', 'ok'); onRestore();
        });
    });
    return { open, diff };
})();
