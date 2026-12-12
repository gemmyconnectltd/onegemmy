// Exports the website's current built-in content (products, industries, blog posts, menus, legal pages) to the CMS seed file the
// backend imports once (backend/app/modules/website/seed/content.json), so the CMS starts with exactly what the site shows today.
//   node scripts/export-cms-content.mjs
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const require = createRequire(path.join(root, "package.json"));
const ts = require("typescript");
const React = require("react");
const { renderToStaticMarkup } = require("react-dom/server");

const icons = new Proxy({}, { get: (_t, name) => (name === "__esModule" ? false : Object.assign(() => null, { iconName: String(name) })) });
const cache = {};
function load(rel, stubs = {}) {
  const file = path.join(root, "src", rel);
  if (cache[file]) return cache[file];
  const source = fs.readFileSync(file, "utf8");
  const out = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } }).outputText;
  const exports = {};
  const req = (id) => {
    if (id in stubs) return stubs[id];
    if (id === "lucide-react") return icons;
    if (id.startsWith("@/")) {
      const base = id.slice(2);
      for (const ext of [".ts", ".tsx"]) if (fs.existsSync(path.join(root, "src", base + ext))) return load(base + ext, stubs);
    }
    if (id === "next" || id === "next/image" || id === "next/link") return {};
    return require(id);
  };
  vm.runInNewContext(out, { exports, require: req, module: { exports }, process: { env: {} }, console });
  cache[file] = exports;
  return exports;
}

const iconName = (icon) => (icon && icon.iconName) || null;
const nav = load("lib/navigation.ts");
const details = load("lib/marketing-details.ts").marketingDetails;
const blog = load("lib/blogPosts.ts").blogPosts;
const media = load("lib/navigation-media.generated.ts").navigationMedia ?? {};

const navItem = (item) => ({ id: item.id, title: item.title, description: item.description, href: item.href, icon: iconName(item.icon),
  image: item.menuImage ?? item.image ?? null, showcase: !!item.showcase });

// Legal pages: render their JSX (with the layout stubbed) and turn the HTML into CMS rich-text blocks.
function legal(rel) {
  let meta = {};
  const Layout = ({ title, lastUpdated, children }) => { meta = { title, lastUpdated }; return React.createElement("div", null, children); };
  const mod = load(rel, { "@/components/layout/LegalLayout": { LegalLayout: Layout } });
  const html = renderToStaticMarkup(React.createElement(mod.default));
  const inline = (s) => s.replace(/<a [^>]*href="([^"]+)"[^>]*>(.*?)<\/a>/g, "[$2]($1)").replace(/<(strong|b)>(.*?)<\/\1>/g, "**$2**")
    .replace(/<(em|i)>(.*?)<\/\1>/g, "*$2*").replace(/<[^>]+>/g, "").replace(/&quot;/g, '"').replace(/&#x27;/g, "'").replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/\s+/g, " ").trim();
  const blocks = [];
  for (const m of html.matchAll(/<(h2|h3|p|ul|ol)[^>]*>([\s\S]*?)<\/\1>/g)) {
    if (m[1] === "ul" || m[1] === "ol") blocks.push({ type: "list", text: "", items: [...m[2].matchAll(/<li[^>]*>([\s\S]*?)<\/li>/g)].map((li) => inline(li[1])) });
    else blocks.push({ type: m[1] === "p" ? "paragraph" : "heading", text: inline(m[2]), items: [] });
  }
  return { ...meta, blocks };
}

const out = {
  generated_from: "website/src (built-in content)",
  products: nav.products.map(navItem),
  industries: nav.industries.map(navItem),
  business_needs: nav.businessNeeds.map(navItem),
  resources: nav.resources.map(navItem),
  details,
  media,
  posts: blog.map((p) => ({ slug: p.slug, image: p.image, icon: iconName(p.icon), category: p.category, readTime: p.readTime, title: p.title, excerpt: p.excerpt, body: p.body })),
  legal: { "/privacy": legal("app/privacy/page.tsx"), "/terms": legal("app/terms/page.tsx") },
};
const target = path.resolve(root, "../backend/app/modules/website/seed/content.json");
fs.writeFileSync(target, JSON.stringify(out, null, 1) + "\n");
console.log(`Wrote ${path.relative(process.cwd(), target)}: ${out.products.length} products, ${out.industries.length} industries, ${out.posts.length} posts, ` +
  `${out.legal["/privacy"].blocks.length}+${out.legal["/terms"].blocks.length} legal blocks`);
