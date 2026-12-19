// 文案规范回归锁（规范见根目录README第5节）：扫 src 里用户能看到的文字，
// 命中禁用词、「」、分号、数字范围里的 – ~、汉字与字母数字之间的空格就红。
import { describe, expect, it } from 'vitest';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join, relative, resolve } from 'node:path';

const SRC = resolve(__dirname, '..');
const HAN = /[\u4e00-\u9fff]/;
const RULES = [
  ['禁用词', /请(?!求)|即可|您|稍后再试|当前|(?<!不)支持|将/],
  ['直角引号', /[「」『』【】〔〕]/],
  ['分号', /；/],
  ['范围符号', /\d[–~]\d/],
  ['汉字旁多了空格', /[\u4e00-\u9fff][ \u00A0]+[A-Za-z0-9]|[A-Za-z0-9][ \u00A0]+[\u4e00-\u9fff]/],
];

function walk(dir, out = []) {
  for (const name of readdirSync(dir)) {
    if (name === '__tests__' || name === 'legacy' || name === 'node_modules') continue;
    const full = join(dir, name);
    if (statSync(full).isDirectory()) walk(full, out);
    else if (/\.(vue|js)$/.test(name) && !/\.test\.js$/.test(name)) out.push(full);
  }
  return out;
}

// 模板里用户看得到的：文本节点 + placeholder/title/aria-label/alt 属性 + CSS content。
function templateText(tpl) {
  const out = [];
  const clean = tpl.replace(/<!--[\s\S]*?-->/g, '');
  for (const m of clean.matchAll(/>([^<]+)</g)) out.push(m[1]);
  for (const m of clean.matchAll(/(?:placeholder|title|aria-label|alt)="([^"]*)"/g)) out.push(m[1]);
  for (const m of clean.matchAll(/content:\s*['"]([^'"]+)['"]/g)) out.push(m[1]);
  return out;
}

// 脚本里含中文的字符串字面量；整行注释跳过。
function scriptText(script) {
  const out = [];
  for (const line of script.split('\n')) {
    const t = line.trim();
    if (t.startsWith('//') || t.startsWith('/*') || t.startsWith('*')) continue;
    for (const m of line.matchAll(/'((?:[^'\\\n]|\\.)*)'|"((?:[^"\\\n]|\\.)*)"|`((?:[^`\\]|\\.)*)`/g)) {
      out.push(m[1] ?? m[2] ?? m[3] ?? '');
    }
  }
  return out;
}

describe('文案规范', () => {
  it('src 里没有禁用词、直角引号、分号、范围符号和汉字旁的空格', () => {
    const hits = [];
    for (const file of walk(SRC)) {
      const raw = readFileSync(file, 'utf8');
      const rel = relative(SRC, file).replace(/\\/g, '/');
      let pieces = [];
      if (file.endsWith('.vue')) {
        const a = raw.indexOf('<template>');
        const b = raw.lastIndexOf('</template>');
        const s = raw.indexOf('<script');
        const e = raw.indexOf('</script>');
        pieces = templateText(raw.slice(a, b));
        if (s >= 0 && e > s) pieces = pieces.concat(scriptText(raw.slice(s, e)));
      } else {
        pieces = scriptText(raw);
      }
      for (const piece of pieces) {
        const text = piece.replace(/\{\{[\s\S]*?\}\}/g, '\u0000').replace(/\$\{[\s\S]*?\}/g, '\u0001').trim();
        if (!HAN.test(text)) continue;
        for (const [name, rx] of RULES) {
          if (rx.test(text)) hits.push(`${rel}: [${name}] ${text}`);
        }
      }
    }
    expect(hits).toEqual([]);
  });
});
